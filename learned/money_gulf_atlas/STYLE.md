# STYLE — learned from a viral Dubai documentary (the "cinematic money documentary" grammar)

Reference: FINAiUS, "Al Maktoums - Trillionaire Family That Built Dubai | 2025 Documentary" (youtu.be/SnoGHGFTnzo,
2025-11-29, 38:32, 1.2M views, ~2x the channel's recent median). Analysed: 0:00-4:40, 17:40-18:50, 33:10-34:20 at 720p
(ref/, 74 shots, 13 step strips). Technique only — no logo, channel name, intro sting or wording is reused.

## The rules of the style
1. **Every sentence gets a literal picture.** Bedouin -> camels in dunes; dredging -> a dredger; a loan from Kuwait ->
   a gold-filled briefcase beside a Kuwaiti flag; the British -> their flag planted in a map. Nothing abstract.
2. **Three picture worlds, one warm light.** (a) real archive, B&W or bleached to cream sepia; (b) modern drone /
   stock, left natural (blue sky, teal water); (c) built scenes — warm-lit tableaux, maps, a portrait on a table —
   all in amber tungsten light with deep black falloff. Graphics live in (c): never a flat colour card.
3. **Maps are physical places, not diagrams.** Real shaded relief (desert tan, black sea), dust drifting across,
   a slow camera (zoom 1.0 -> 1.35 over 8-12 s, smooth), heavy vignette. Labels are small and quiet.
4. **Type is small except twice:** the film title (glowing serif caps) and chapter words (huge heavy italic). All
   other text is <= 3.5 % of frame height: serif tags on maps, mono name bars, condensed lower thirds.
5. **One accent per device:** red for a name bar / a country outline / route arcs; gold-orange for the lower-third
   rule; white glow for photo frames on maps. Never two accents in one shot.
6. **Pacing:** hook 0-39 s = modern spectacle (12 s 3D city flyover, then 2-4 s stock) -> the ruler's face -> TITLE
   at 0:39 (8 s) -> 2.5 s of SILENCE -> archive. Body median shot 5-6 s (maps and tableaux hold 8-15 s); a crisis
   montage drops to 0.8-1.4 s cuts. Graphics/maps ~27 % of screen time, built tableaux ~25 %, footage ~48 %.
7. **Sound:** a cinematic bed that swells into the title (-10 LUFS-ish peak) and cuts to dead silence; soft whooshes
   on map moves, a low hit on chapter words, a tick per mono letter on the name bar.

## Signature edits (positions at 1920x1080, times from the scene start)
**S1 TITLE — glowing serif over a skyline.** Black ground, faint dust particles. Serif caps (ref: decorative
western serif; ours: Cinzel 900) cap height 64 px, centred at y=362, warm cream #FFE2B0 with a 3-layer glow
(#FFB547 at 8/24/60 px, 0.9/0.6/0.35). Below: a dark skyline silhouette strip (#3A3A44 -> #1C1C22, 760 px wide,
95 px tall) on a thin plinth line at y=455. In: 0-0.8 s fade from 0 with glow at 40 %, glow breathes 40 -> 100 % by
2.4 s (smooth). Hold. Out: last 1.3 s opacity -> 0 (smoothstep), then silence. Length 6-8 s.
**S2 HEX PIN — photo pinned on the relief map.** Relief map fills the frame; camera eases in 1.00 -> 1.30 around the
place (smoothstep over the whole scene). Hexagon (pointy top, 300 px wide) with a 10 px cream border #E9DCC6 and a
small cream triangle above it; the photo inside, slightly faded (sat 0.75). From the hexagon's top a 6 px white dot,
then a 2 px white leader line: up-right 40 px, then horizontal 160 px to a tag. Tags: pastel fill (rose #D9BFB3 /
sage #B9CDB6 / sky #A9C3D3, opacity 0.92), 6 px radius 2, serif (EB Garamond 500) 30 px #3B2E26, padding 6x14.
Order: hex rises+fades 0.3-1.0 s, dot 1.0 s, line draws 1.1-1.6 s, tag wipes in 1.6-2.0 s; next tag +0.5 s. Dust
(two layers of soft smoke) drifts 30 px/s right; vignette 70 %.
**S3 NAME BAR — mono name on red.** Charcoal map (#1B1D20) with glowing white coastlines (2 px, blur 6) and a faint
perspective grid; a pulsing grey ping circle (r 70 px, #FFFFFF 18 %) on the place with a red dot. Over it the
person as a white high-key figure. Text: upper line Space Mono Bold 44 px white (the first names), lower line on a
red bar #E3141B: Space Mono Bold 52 px #0B0B0B, bar padding 8x18. Bar wipes in left->right 0.4-0.75 s, text types
at 22 chars/s from 0.8 s, upper line types at 1.2 s. Out: the bar re-wipes from the left as a solid red block that
eats the text (last 0.6 s). Camera: slow drift 20 px/s + zoom 1.0 -> 1.08.
**S4 PORTRAIT ON THE TABLE.** The person's picture in a dark walnut frame (#4A3424, 22 px, inner bevel) standing on
a table in a dark room: background = warm bokeh (3-5 amber discs #FFB25A blur 30 px, 160-260 px), table edge at
y=920 with a warm sheen. Frame 560x720 centred. Camera push 1.00 -> 1.06 over the scene (smoothstep), focus on the
frame, slight flicker in the candle bokeh (+-6 %).
**S5 LOWER THIRD.** Over sharp footage/photo: name Bebas Neue 92 px white at x=160,y=820 (baseline), a 5 px rule
#E8A325 under it (x 160 -> 160+nameW+60) drawn 0.35-0.9 s, role Montserrat 400 40 px white at y=890. Name slides
up 24 px + fades 0.15-0.55 s. Out: fade 0.4 s. No box, a soft dark bottom gradient (0 -> 35 %) for legibility.
**S6 CHAPTER WORDS.** Montserrat 900 slanted -10 deg, white, 150 px, two lines, left-aligned block centred around
x=960,y=480, line gap 0.92, a 0-12 px soft shadow 35 %. In: each letter un-skews from a blurred streak, left to right
35 ms apart (0.2-0.9 s); hold; out: letters break up left -> right (last 0.5 s). Over sharp footage.
**S7 CITY MAP WITH PHOTO CARDS.** The real street map of the place: tan paper #B98E57 -> #8C6A3E, streets dark
#2B1E12 (major 2.4 px, minor 1 px), a halftone dot texture, black vignette; the creek/water filled pale #E8E2EE at
0.85. The plane is tilted (rotateX 38 deg, rotateZ -18 deg) and the camera pulls back + turns 6 deg over the
scene. 2-4 photo cards (210x170) with 6 px white borders and a white glow (0 0 18 px #FFFFFF 0.8) pop in one by one
(scale 0.9 -> 1, 0.35 s, 0.45 s apart), joined to dots on the water by 2 px white right-angle lines. Last 1.2 s the
map dims to 15 % and only the glowing frames stay.
**S8 NIGHT GLOBE WITH ROUTES.** Dark blue-grey space #1A2330, an orthographic Earth (ocean #0B1520, land #11161C)
with city lights (warm #FFC979 dots by population), a soft atmosphere rim. Red arcs (#FF3B4E, 3 px, glow 10 px)
draw from the hub to 5-7 cities (0.3 s apart, 0.9 s each), a white flare at the hub with a tiny white tag.
Rotation 3 deg/s, last 2 s the globe pulls back (scale 1 -> 0.7).
**S9 COUNTRY OUTLINE + FLAG.** Dark relief map (relief at 55 % brightness). The country outline draws on as a white
neon stroke (2.5 px white core + #FF3045 glow for a 'foreign power' or white glow otherwise), 1.2 s; then a flag on a
thin black pole plants from above (drop 0.5 s, smoothstep) at the label point and waves (sine cloth). A pastel serif
tag names the sea/place (S2 tag style). Camera: slow zoom 1.0 -> 1.15.
**S10 3D WORD ON A TABLE.** A cream wall #D9D0C0 and a light table top (perspective plane, #E8E1D4 -> #CFC6B6), soft
window light from the left. A number or name in extruded 3D letters (Montserrat 900, face #1E6FD9, 18 extruded
layers darkening to #0B3B80, contact shadow), standing on the table, slightly turned (rotateY -18 deg). Camera
dolly: x +60 px and rotateY -18 -> -10 deg over the scene. Optional small serif caption tag.

## Footage treatment
- Archive stills/film: bleached cream sepia (shadows #2A2418, highlights #F2EBD9, sat 0.15), soft vignette 25 %,
  slow push 1.00 -> 1.06. Modern drone/stock: natural, slight warm grade, no texture.
- Literal match beats beauty: a shot that does not show the sentence's subject is a wrong shot.
- No burned-in text from sources (Robin's rule); our own labels only.
- Captions: the reference has none (none in all 74 shots). Ours: off.
