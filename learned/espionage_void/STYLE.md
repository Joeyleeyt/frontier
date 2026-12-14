# STYLE — learned from a viral spy documentary (for "The FBI Agent Who Spied for Moscow for 22 Years")

Reference: "How the FBI Caught America's Greatest Traitor" (YouTube 4eLVEJbaFHY, 16:33, 2025-04-10), 1.66M views on a
37K-subscriber channel whose other uploads sit at 2K-370K (median ~75K): a ~20x outlier, same story. Analysed: 0:00-4:30,
6:00-7:00, 10:30-11:30 at 720p (ref/), 113 detected shots, 19 frame-by-frame strips (ref/step_*.jpg), the auto-captions.
Technique only: the channel's name, logo sting (yellow glitch word + a snake mark at 1:09-1:12), disclaimer card and
borrowed film clips are NOT reused.

## The grammar in one paragraph
A **black void** that the camera never stops travelling through. Real people and things arrive in it as **cut-outs with
a white glow** — a smiling portrait, police stars and agency seals, a hammer and sickle, white line icons, silhouettes —
and the narration's key words float beside them in **lowercase heavy grotesk**, white or **lemon yellow**, assembling
letter by letter with a tracking-in. When the story steps out of the void it goes to **dark cinematic footage** with the
same lowercase words appearing **word by word as they are spoken** (small, placed in the quiet part of the frame, an
italic second line, a yellow highlight box under the key word, or a full-width black bar). Between scenes: **pure black
beats** where 1-4 words appear one at a time ("so / he / did / it / again"), a one-frame grey flash, and **analog VHS
glitch** passages for doubt. Hook = a **3D grey-mannequin reconstruction** of the dead drop at the footbridge (65 s).

## Measurements
| | value |
|---|---|
| hook 0-65 s | 3D mannequin recreation, 9 shots, median 5.5 s (slow dolly/orbit), one 1 s red-flash montage of the arrest at 1:01 |
| void collage | 1:16-2:38 = ONE continuous 82 s camera move, no cut; a new element every 2.0-3.5 s |
| body footage | median shot 2.7 s (2.0-3.1 by window), 13-18 cuts/min; footage 85-90 % of the body |
| share 0-4:30 | 3D 24 % · void graphics 30 % · film/archive footage 39 % · black type beats 3 % · sting/disclaimer 4 % |
| words on screen | nearly continuous: 1-6 narration words at a time, ~70 % of all seconds carry type |
| literalness | archive: real portraits, his house, his family (60 Minutes archive), his newsgroup post; the rest = mood-matched dramatised film (a man walking past cars = "he operated in the shadows") |
| source credit | every borrowed clip/photo carries a tiny credit bottom-left (x 10, y 1062 at 1080p, 12 px, white 70 %) |
| faces | actors' faces in dramatised film are pixelated (mosaic ~14 px cells over the eyes/face); family photo = black eye bars |

## Palette (sampled)
| token | hex | where |
|---|---|---|
| void | `#000000` (tv black), haze lift to `#141414` behind the focal cluster | every graphic |
| type | `#F4F4F4` top -> `#D2D2D2` bottom (a faint vertical gradient), glow white 45 % | words, numbers |
| lemon | `#F2EE1E` (text), `#F6F024` (highlight box) | key words, money, names |
| emblem gold | `#F0D206` | hammer & sickle, Soviet star rim |
| emblem red | `#D8232A` | the star, flags |
| glow | white `rgba(255,255,255,.55)` 14 px + `.25` 40 px | every cut-out and word in the void |
| fill grey | `#9A9A9A` | small "of", secondary words |

## Type
Reference face: a neo-grotesk Bold (Helvetica-Now-Display-like), lowercase, tracking -0.035 em, bold-oblique for
emphasis ("again", "Never"), regular weight for third lines ("their source"). Bundled match: **Inter variable**
(`assets/kits/fonts/InterVar.ttf`, wght 100-900, opsz) — cs/pl/de complete; oblique synthesised at 10 deg like
Helvetica's. Typewriter = **Special Elite** (cs/pl/de). Captions in libass: **Inter Bold** (`Inter`, 700).
Sizes at 1080p: void hero numerals 150-190 px (1979), void words 54-90 px, "Executed"-type hero 210-260 px,
captions over footage 44-52 px (small!), black-beat words 46 px (single) / 140 px bold-oblique for the payoff word.

## Motion (all measured at 30 fps)
- **Camera**: always moving. Void: constant lateral truck 40-70 px/s plus a 1.5 %/s push; between clusters a pan of
  900-1300 px in 1.0-1.3 s (smoothstep, motion blur). Elements leave by the pan, never fade on the spot.
- **Arrivals**: (a) rise from below the frame to place in 0.33 s with motion blur, then drift; (b) fly-in from a corner
  with a 0.45 s settle, coins/seals spinning on Y (ellipse -> circle); (c) words assemble by **tracking-in**: letters
  start at +0.45 em spacing and 0 opacity, close to -0.035 em in 0.55 s, lines staggered 0.22 s.
- **Glow pulse**: none — glow is constant; the soft haze breathes with the camera only.
- **Kinetic words over footage**: hard on per word (no fade), timed to the voice; exit = cut or a 0.6 s blur-out.
- **Black beats**: one word replaces the last at centre, 0.3-0.4 s each; the payoff word bigger, bold-oblique, glowing;
  then a 2-frame grey flash `#CFCFCF` into footage while the payoff word blurs out over the shot (0.8 s).
- **Glitch**: 3 s of analog breakup — white horizontal noise rows, vertical barcode bars, black frames, the phrase
  flickering through; it ends on clean black with the phrase.

## Signature edits (spec per edit, 1920x1080)
1. **VOID YEAR** (1:16.8) — "1979" Inter 800, 170 px, white gradient + glow, rises from y 1180 to 540 in 0.33 s
   (eo3 + motion blur), then drifts -60 px/s x, -12 px/s y; at +2.0 s the next element enters from the right and the
   camera pans with it. Sound: low whoosh + sub hit on landing.
2. **PORTRAIT + INSIGNIA** (1:36) — the person's photo as a glowing cut-out, centre-right (x 960-1180, 620 px tall),
   slow push 1.5 %/s; emblems (police star, agency seal) fly in from top-left / top-right corners 0.45 s, seals spin
   from 80 deg to 0; a kicker ("3 years earlier", 64 px white) assembles by tracking-in between them.
3. **EMBLEM + STACK** (1:43, 2:24) — an emblem (gold/red, glowing) left, a right-aligned 3-line stack beside it:
   line 1 bold-oblique 96 px, line 2 bold 72 px, line 3 regular 72 px ("Never / Reveal / their source"), each line
   tracking-in, stagger 0.25 s. The camera trucks right throughout.
4. **LEMON MONEY** (1:48) — "$20,000" Inter 800 120 px lemon + lemon glow, slides in from the right with the pan,
   tracking-in; cash/coin line icon under it.
5. **SILHOUETTES -> FLAG** (1:50-1:57) — three white glowing human silhouettes slide up; the ground behind them burns
   (fire) and then becomes a waving US flag while the silhouettes turn black (0.5 s); "Executed" 240 px light-grey
   with a dark inner gradient settles from 106 % to 100 % over 1.5 s; the camera then tilts down past it (fly-through).
6. **HEDCUT NAME** (1:58) — a B&W engraved-look portrait (grayscale, contrast 1.5, line screen) on a white card with
   glow rises into frame; the NAME in lemon 64 px assembles above the card by tracking-in.
7. **LINE ICONS** (2:10-2:23) — white line icons (stroke 7 px, round caps, glow) in a row: handcuffs, hanged figure,
   target; a lemon two-line phrase slides through them; a pushing-figure icon over "career ending mistake".
8. **KINETIC WORDS ON FOOTAGE** (2:41-3:30, 6:26-6:56, 10:57-11:22) — 44-52 px lowercase bold, word by word as said,
   placed in the shot's quiet zone (top-left, centre, lower-right); second line italic and offset right; the key
   word in a lemon highlight box (black text, box padding 4/10 px) or as a big lemon bold-oblique word; or a full-width
   black bar (h 76 px at y 330-406) with one centred word replaced as spoken ("he was / quiet / reserved").
9. **BLACK BEAT** (2:39, 3:56, 6:50, 11:22) — pure black, single small words replacing each other at centre, the
   payoff in 140 px bold-oblique with a white glow, a 2-frame grey flash out.
10. **PROP SCREEN** (3:16, 10:54) — a red 1970s portable TV on a pale grey table holds archive photos/footage; new
   photos push in from the left with motion blur every ~1.2 s.
11. **TYPEWRITER MACRO** (3:11) — extreme close-up of typebars striking white paper: "SECRET FBI" typed letter by
   letter, the paper stepping left, purple-ink typebars blurring up between letters.
12. **GLITCH DOUBT** (3:50) — VHS breakup with "maybe it was paranoia / maybe it was guilt".
13. **3D RECONSTRUCTION** (0:00-1:05) — grey faceless mannequins, desaturated forest-green park, the footbridge, slow
   dolly; a red-tinted 4-frame flash montage of the arrest before the title.

## Footage treatment
Dark, cool, slightly crushed cinema grade; 16:9 full frame; 4:3 archive pillarboxed on black; slow push on stills;
no frames/insets; tiny source credit bottom-left; pixelate faces of actors in dramatisations (Frontier has none —
its footage is real archive, so this rule becomes: never show a stranger's face as Hanssen).

## Captions
The reference has no subtitle track — its words ARE the captions, placed by the editor. Frontier mapping: caption mode
`pop` (a few centred words, key word in accent) in Inter Bold 48 px, lowercase, lemon key word — the closest engine
mode; the kit's `onfootage`/`bar`/`beat` scenes carry the designed moments.

## Sound
Dark ambient + pulsing low synth under the narration, soft risers into reveals, a sub hit on each void arrival, an
air whoosh on every pan, typewriter clacks on the macro, tape-noise bursts on the glitch, silence + a single low boom
on "executed". Music never stops between sections; the void collage rides one continuous bed.
