# SURGE — fast-cut documentary shorts (the FAST style)

SURGE is a Frontier style learned frame by frame from two fast-cut "attention economy" explainers (Robin's refs
t1 and t2; the bible is `~/frontier_refs/bibles/FAST_STYLE.md`). Technique only: never the channel's name, emblem,
narrator voice, script lines or its subjects as identity.

The whole narration becomes **one rhythm-first cut film** that covers the video from frame 0 to the end:
a 24-36-image hook burst under the first sentence, then a new picture every ~0.5 s for the whole video — each shot
shows the most concrete noun said inside it, real photos and footage (YouTube, Pexels, Wikimedia, archive.org),
vision-checked and never repeated. Only REVEAL words (a name, a money figure, a record, an era) are hard-placed:
the cut lands 2-3 frames before the word, after a 0.55 s voice pause, with a sub hit. One short caption line sits
still in the middle of the frame while everything around it cuts (this style only — every other style keeps the
captions at the bottom — Robin's decision).

Channel: `styles/surge.json` (label "SURGE", order 102). Not in `styles.BUILTIN`: `surge.py`, `fast/` and the
style ship only when Robin adds `surge` there (see `.shipignore`). Sample: `~/Movies/Frontier samples/SURGE_sample_v2.mp4`.

## Two families (the director picks one per title; `look.fast.family` or `FAST_FAMILY=glow|paper` forces it)
- **GLOW** (t1: a person's rise or fall) — plum-black card grounds, italic serif captions (Gelasio) with one bold
  sans stress word (Inter) and a soft white halo, dark ink on bright plates, negatives / white burns / whips /
  black breath frames on idea turns, a hero word with a comet and a red tracking box after a HUD lead-in, a
  drumless sub bed and a ~107 BPM kick for the last ~9 s.
- **PAPER** (t2: money, systems, institutions) — white paper pages, a heavy italic caption with a hard drop shadow,
  karaoke pages, one highlighter accent, a sub-only bed that ends in silence.

## How a SURGE video is made
1. **Script + voice** — the style's prompts write ~200 wpm narration with the t1/t2 hook skeleton (claim, contradicting
   question, the name in <= 6 words). Voice = ElevenLabs v4 (or the documentary default).
2. **Pace** (`surge.after_voice`) — v4 ignores speed, so the pauses found in the AUDIO are cut to the refs' breaths and
   the voice is sped up (atempo <= 1.18) to `fast/sound.WPM` (GLOW 210 / PAPER 198 whisper-base tokens;
   `look.fast.wpm` overrides when set). The director's reveal list (`job/fast/reveals.json`) decides where a 0.55 s
   pause is kept: the cut list uses the same list, so pause, cut and sub hit agree.
3. **Director** (`surge.direct`, one Claude call per ~150 s, cached in `job/fast/director.json`) — family, the hook's
   subject + topics, reveal words, and a literal search description for every noun.
4. **Cut list** (`fast/timeline.py` + `fast/devices.py`) — frame-exact @30 fps: hook burst, rhythm filler drawn
   shot by shot, reveals, breath frames in every pause, <= ~5 holds/min, specials every ~2 s, GLOW kick snap;
   devices: M1 card montage on counts ("tens of thousands of its chips"), G3 strobe on a colon line, record line ->
   2D slabs + triptych, G-HUD lead-in, G4 giant letters, owned banknote flipbooks. `T.validate` checks the bible §15
   numbers (`job/fast/edl.json` -> "validate").
5. **Supply** (`fast/sources.py`) — searches, cuts and vision-judges pieces per noun (literal / illustrative /
   generic / wrong), face identity check against the named person's reference photos, place/brand/staged-stock/
   watermark/same-story filters, per-file dedupe; cached under `job/fast/supply_key.json`.
6. **Render** (`surge.render_film` -> `fast/timeline.render_cuts`, kit devices through Chromium) ->
   `job/fast/threed_fast_<sha>.mp4`, handed to make_video as the only segment.
7. **Captions** (`fast/captions.py`, libass) and **sound** (`fast/sound.py`: bed levelled per 4 s window, sub hits on
   reveals, one sub drop on the hero, micro-silences, kick outro, -14 LUFS).

Run one job by hand (always through the GPU lock on this Mac):
`/usr/bin/python3 ~/pharos3d/gpurun.py surge nice -n 10 /usr/bin/python3 surge.py all "<job>" [--scale 0.5]`
(`pace | plan | supply | render | status` run single stages).

## Knobs (`styles/surge.json` -> `look.fast`)
| key | default | what it does |
|---|---|---|
| `family` | `auto` | `glow` / `paper` / `auto` (the director picks from the title) |
| `wpm` | `null` | pace target; null = `fast/sound.WPM` (GLOW 210, PAPER 198, auto 206 whisper-base tokens) |
| `cruise`, `cruise_after_s` | `false`, 300 | videos longer than 5 min: the body slows to ~60-80 picture changes/min (first 75 s and the first 15 s after every long pause stay full pace). Off = FAST stays fast for the whole video (Robin's call) |
| `sources` | yt, pexels, wiki, ia | where footage comes from |
| `judge` | `true` | vision check of every piece (OpenLux / claude) |
| `kit` | `true` | card montage, hero word, slabs, collage through Chromium (gpurun) |
| `scale` | 1.0 | 0.5 = half-size draft (`FAST_SCALE=0.5` too) |
| `remember` | `true` | marks used pieces in `~/.frontier/fast_used.json` so a later video never repeats them |

## Files
- `surge.py` — the scene DLC (plan, supply, media, render, pace, CLI). Hooked in `make_video.py`: `SCENE_DLCS` (+`surge`,
  last), `_threed_fills` (the film takes every slot), `surge.after_voice` right after the voice, captions mode `fast`.
- `fast/timeline.py` (cut list, validator, render_cuts, grade), `fast/devices.py` (montage / strobe / slabs / HUD / G4 /
  banknotes / warm tunnel), `fast/sources.py` (search, cut, judge, faces, assign), `fast/captions.py` (CAP-A glow duo,
  CAP-B shadow italic, paper pages, plate reading), `fast/sound.py` (beds, cues, pace, mix), `fast/graphics.py` +
  `assets/kits/surge/*.js` (kit devices, stepped at 10 fps).
- Fonts: `assets/fonts/Gelasio-MediumItalic/SemiBoldItalic.ttf` (OFL) + Inter. Beds: `assets/music/fast/{glow,paper}`
  (Epidemic, shipignored; a buyer gets the synthesised bed).
- Caches: `job/fast/` (director, edl, supply, kit, parts, plate), `~/.frontier/fast_owned/` (warm tunnel open,
  USD banknote pool = public-domain BEP scans, code still), `~/.frontier/fast_sound/`, `fast_used.json`.
- Optional: `tesseract` (brew) lets captions move off on-screen text; without it nothing moves.

## Rules kept from Robin's memory
Captions mid-frame in SURGE only; no repeated footage (per file, not per piece); no text burned into footage, no logo
or ad cards, no posed stock models or strangers' faces as people of the story (YuNet + SFace identity check against
the named person's reference photos); no other creator's video on the same story; real pictures only (AI never as
evidence); one heavy render at a time through `~/pharos3d/gpurun.py`.

## The sample (v2, 2026-10-14)
`~/Movies/Frontier samples/SURGE_sample_v2.mp4` — "How Nvidia Went From Video Games to the Most Valuable Company on
Earth", GLOW, 35.9 s, ElevenLabs v4 "callum" with a `[rushed]` tag, paced 166 -> 206 wpm (tempo 1.18). 95 cuts,
99/102 pictures supplied (47 literal), a warm tunnel on frame 0, real Denny's photos + banknote macros in the hook,
PAST DUE / empty wallet on "thirty days", HUD lead-in -> black breath -> comet + hero word "Nvidia" with the sub drop,
founders = Jensen Huang (identity-checked), a public-domain USD flipbook on "$40,000", G3 strobe on "one bet:",
a 14-card glow montage on "tens of thousands of its chips", real server racks, TSMC Fab 18/14B in Taiwan, G4 "TA",
2D slabs Nvidia vs the German market + the DAX board, a kick from 25.4 s, Denny's sign + the last-line hold.
Contact sheet: `~/frontier_refs/fast/final/sheet.jpg`; measurements: `~/frontier_refs/fast/final/measure/`.

Measured against the refs with the review's own detectors: hook 32 changes in 3 s (median 3 f, exits exactly on
sentence 2); 255 changes/min on the frame detector (t1 ~268 over its first 36 s, 229 over 72 s), 75/min on the
stylecopy detector (t1 74.8); held median 0.43 s; 5 holds/min; captions one line, mean 2.3 words, baseline 538 px
(t1 539), on time (-0.06 s vs the word clock); 3 voice pauses >= 0.5 s, each before a reveal cut + sub hit; footage
grade p1 13.6 / p99 223 / saturation 0.20 / vignette 0.62 (t1 11.5 / 226 / 0.21 / 0.61); no file shown twice.

## What still differs from the references (honest list)
1. **Pictures are illustrative more often than t1.** 47 of 102 literal; the hook's leftovers include a casino sign
   crop (4 f), a banknote photo with "BUSINESSES" letter tiles (5 f) and a Denny's race car; "emptied the shelves"
   is bitcoins, "rooms cleaner than an operating room" is one hospital-like cleanroom that runs 15 f into "Today
   Nvidia", the last line is a generic restaurant kitchen (no Denny's kitchen picture was found for "washed dishes"), the
   triptych had one usable picture so it shows one photo for 8 f. t1 shows its subject in ~45 % of shots; a film
   about a company has fewer real pictures of the thing being said.
2. **Captions sit on faces.** t1 splits the line to the frame edges or slides it when a face is centred; SURGE only
   moves off text (tesseract). Jensen's face is under the caption for ~3.5 s in total.
3. **Rhythm tail.** Held shots are a little short (median 0.43 s, p90 0.9-1.0 s vs t1 0.50 / 1.14-1.17); the 20-30 s
   window has 20 changes (t1 ~35: its body keeps 1-3 f micro-images that SURGE adds more sparingly). `T.validate`
   flags 194 changes/min (target 151 +-20 %) — the 32-image hook weighs heavily on a 36 s film.
4. **Kick ending.** Only ~53 % of the cuts after the kick land 0-100 ms before a kick (t1: every one): the reveal's
   slabs/triptych, noun cuts and a 1.7 s merged hold sit inside the kick section; the last-line hold is not snapped.
5. **Sound.** The pre-kick bed is ~1.5 dB hotter under the voice than t1; t1's two-word hero setup ("single
   sentence.") and its whispered G-QUIET line have no SURGE counterpart; G2 polarity strobes, M5 period-TV soundbites,
   G-WALL and G-TERM inserts are not in this sample (the script has no quote, no rebuttal, no pundits).
6. **The hero word** is drawn by the kit (serif, comet, red box) — close to t1, but its HUD tags are generic and the
   glitch exit is shorter.
7. PAPER family: built and tested on the earlier drafts, not re-rendered in v2.

Fixed in this pass (marked `final 10-14`, backups `*.bak-final-1014`): the reveal word's caption no longer appears in
the pause before it; borrowed homonyms (poker chips) and same-name things (GPU cards for a server rack) stay out; a
missing shot no longer leaves a black hole; the record slabs and the HUD lead-in fire again on a 205 wpm voice;
`look.fast.wpm` null so the family pace applies.
