# STYLE — learned from a viral business documentary (v21/ms)

Reference: MagnatesMedia, "The INSANE Truth About OpenAI" (dsDcQmJHwQc, 2025-08-22, 1.23M views, 39:38; channel
median 775K). Watched: 0:00-4:35, 11:00-12:00, 20:45-21:45 (720p). Technique only — none of the channel's name,
logo, intro sting or watermark is reused.

## The rules (what makes it this style)
1. **One glow colour per film, taken from the subject's brand.** The OpenAI film glows mint #91FFCD over near-black
   #050505-#0F0F0F. Text cores are almost white (#EBFFFF) with a wide soft glow of the brand colour. Red #E10505 is
   kept for ONE emotional word at a time ("terrified"); a lime-yellow highlighter #F5FF23 for a key phrase.
2. **The camera never stops.** 41-52 % of all frames move: slow push-ins, drifts, dives into prints. Hard-cut median
   3.1 s (first 30 s: 2.1 s; quieter chapters 6-7 s), but most "shots" are continuous composites of 5-15 s.
3. **Literal to the word.** Every named thing appears within ~0.3 s of the word: the person (B&W photo), the brand
   (its real wordmark), the year (big numerals), the emotion (one red word). The text on screen is a KEYWORD,
   a name, a number or a quote — never the sentence retyped.
4. **People are black-and-white photographs** on a dark ground, cut out or vignetted into the dark, high contrast,
   their brand mark overlapping their chest; names in bold white geometric sans.
5. **Grounds are designed, not stock:** black with a faint 1 px grid (#232323 lines, ~105 px cells at 1080p),
   a slate prompt-UI ground (#192323-#2D3737) with floating dust, a warm brown desk (#412D23) for photo prints,
   sunset gradients for nostalgic prints.
6. **Silhouettes from behind** (an audience, three people at monitors, a man over the shoulder) are the staging for
   "people facing a power": backlit, rim-lit, filling the bottom third.
7. **Chapters** are "PART N" cards in heavy extended caps with metallic brand-tinted fill and glow, inside a HUD of
   ticks, after 1.5-2 s of black. A chapter may be introduced by an AI prompt bar typing its question.
8. **Real footage** (interviews, events) carries ~15 % of the screen in the opening, with a soft vignette, slightly
   lifted blacks, light grain; real photos ~20 %; the rest are composites. No captions of its own.
9. **Sound:** 0.5 s of total silence -> riser -> a -10 dB impact on each chapter card and year card; typing ticks
   and a click on UI; whooshes on camera dives; dark hybrid-trailer bed at about -22 dB under the voice.

## Fonts -> bundled (cs/pl/de checked in lookreg/fonts.json)
- Heavy extended caps (chapter, kicker words "AI", year): **Montserrat 800-900** (assets/kits/fonts/MontserratVar.ttf).
- Names / labels / quote body: **Montserrat 600-700**; UI (prompt bar, post card): **Inter 400-600** (InterVar.ttf).
- Handwritten labels with drawn arrows: **Caveat 500-700** (Caveat.ttf).

## Signature edits (1920x1080, seconds from the scene start)
**S1 Chapter card** (2:49.6-2:58.0). 0.0-0.5 black (silence). 0.5 emblem (brand mark, metallic, centre, 520 px)
flashes in: scale 1.25->1.0 + blur 18->0 in 0.35 s, exposure overshoots to white at 0.55 then settles. 0.9-1.4 a dark
translucent plate (1150x230 at centre, rgba(10,14,12,.72), 1 px brand-tinted edge) wipes in from the centre outwards;
"PART 2" (Montserrat 800, 46 px, tracking .04 em) above TITLE (Montserrat 900, 150 px, metallic vertical gradient
#FFFFFF->#CFFFF0->#7FD9B5, glow 0 0 28 px brand). Title blur-in 14->0 + scale 1.06->1 (eo5). The emblem stays
behind at 35 % opacity, rotating 4 deg. 1.6-6.5 HUD: 8 thin ticks at 45 deg, 2 arc segments, dots — rotate slowly
(6 deg/s), whole card scale 1.0->0.94 (smoothstep) over the hold. Last 1.0 s: fade to black. Sound: silence 0-0.45,
riser 0.0, hit 0.5, sub at 0.5.
**S2 Prompt bar** (0:48-0:58). Slate ground with floating dust (40 specks, drift up 12 px/s, depth blur).
"What can I help with?" centre 30 px; bar 1040x150 radius 30, rgba(255,255,255,.06), 1 px rgba(255,255,255,.18);
camera pushes in from 0.62 to 1.0 scale (smoothstep 1.6 s) onto the bar; typing ~14 chars/s with a caret; cursor
arrow moves to the send button, click (button scale .92 for 0.1 s), white flash on the button; cut to reveal: small
white tag "PART 1" (black 18 px text, box 140x26) above the NAME in Inter Light 110 px white with glow, drifting
toward camera (scale 1->1.04). Sound: typekey per 2 letters, click, swell into the reveal.
**S3 Year + face + red word** (3:00-3:05). Black + 1 px grid. YEAR (Montserrat 800, 120 px, white) pops at
x 960 (scale 1.15->1 in 0.18 s, blur 10->0). +1.0 s: B&W face cut-out slides in from the right edge to x ~1470
(0.45 s, eo3), wipe-reveal top->bottom. +1.8 s on the word: RED WORD (Montserrat 800, 100 px, #E10505) letter-rise
under the year. Hold, whole frame drifts 1.0->0.96. Sound: hit on the year, whoosh on the face, tap on the word.
**S4 Crowd + giant word** (3:05-3:12). Back-lit silhouettes (heads and shoulders from behind, rim light) fill the
bottom 55 %; two glowing icons at x 560 / 1360; the WORD (Montserrat 900, 300 px, white, soft glow) rises from behind
the crowd (y +120 -> 0, 0.6 s, eo5); +3.2 s red smoke (#7E121E-#E10505) blooms up from the bottom corners.
**S5 Brand + desks + side labels** (3:29-3:41). Grid ground, three silhouettes at glowing monitors from behind at the
bottom; the brand wordmark (real colours, 200 px) fades in, a KICKER word (Montserrat 900, 210 px, white) drops in
above it (y -60 -> 0, blur); left: white tag "label" (black 22 px Montserrat 700) + a small logo line; right: a pie
meter fills (white, 140 px) with a tag under it. Labels land 1.2 s apart.
**S6 Person callout** (3:42-4:01). B&W cut-out at left third (h ~ 980 px, bottom-anchored), brand mark overlapping
the chest; NAME (Montserrat 700, 64 px) types in at x ~ 760, y ~ 300; under it one 22 px line with ONE keyword in
yellow #F5FF23; an over-the-shoulder silhouette right; slow push 1.0->1.06.
**S7 Print dive** (1:28-1:40). Warm-white bordered print (border 3.2 % of width) tilted -6..+8 deg on a warm brown
desk with light leaks and dust; the camera drifts and the print turns 3 deg; second prints out of focus; final 1.2 s
the camera dives INTO the print (scale to 2.6, border passes the frame) -> the photo is the full frame. Handwritten
labels (Caveat 56 px, white) write on with curved hand-drawn arrows to the people.
**S8 Quote card + highlighter** (21:42). A glowing brand line draws a vertical stroke, grows into a box, a bright
bar wipes across and reveals a dark card (#192D19 family) with a post header (avatar circle, name 20 px bold,
handle); quote 30 px white; a yellow highlighter sweeps behind the key phrase. Variant over a photo: a brand-colour
box outline draws, fills (#1E724E family), white text with bold keywords.
**S9 Money number** (20:48-20:50). Silhouettes / a scene darkened under a brand backlight; out-of-focus bills drift
down; the sum in chrome (silver gradient, 110 px) slides in with motion blur and holds.
**S10 Word swap** (21:27-21:33). White neon wordmark over a dark B&W face; the word changes (old word lifts and
blurs out, new word drops in) — "OpenAI" -> "Closed AI".
**S11 Network on a map** (1:07-1:13). A soft teal-blue city map (land #7FB6C0 family, water, thin red roads); a
white circle node (150 px) with the company name zooms in from a photo bubble; white 2 px lines grow out to blue pin
icons (people), one every 0.15 s; slow drift; then the pins fade and the node remains.
**S12 Hook words over footage** (0:00-0:09). A white flash; big bold white caps (Montserrat 800, 64 px, 3 lines,
centred in the EMPTY half of an interview frame) appear word by word as the words are spoken; the footage keeps a
soft vignette; a B&W VHS glitch closes the hook.

## Footage treatment
Grade: soft contrast, lifted blacks (~#0F0F0F), slight desaturation, warm skin; vignette ~20 %; light grain; people
photos B&W. Framing: interviews tight; photos are always MOVING (push 4-6 % or drift). No source captions (our rule).

## Captions
None in the reference (only its sources' own subtitles). Frontier: captions off, or the quietest mode.

## Sound / music vibe
Dark hybrid trailer / tech-tension bed, low drones and pulses; silence-riser-impact on chapter and year cards;
UI typing ticks; whooshes on camera dives; a sub drop under red-word moments.

## Pacing
Cut median 3.1 s (hook 2.1 s); a designed composite (graphic) every 10-20 s; graphics and composites carry 65-85 %
of the screen. Hook: soundbite with kinetic words (0-9 s) -> brand emblem montage -> title card at ~0:27 -> black
-> chapter 1 by prompt bar at ~0:48.

## What Frontier keeps vs. changes (Robin's documentary rules)
Kept: the brand-glow system, B&W people, literal keywords, silhouettes, prints, chapter cards, highlighter quotes,
camera always moving, silence-hit sound. Changed: no AI-generated people/scenes (the reference uses many) — the
silhouettes are drawn shapes and every face is a real photograph; real filmed footage keeps a larger share than in
the reference (Frontier footage first), graphics hold longer.
