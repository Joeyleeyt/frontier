# Synthesis brief — style copier

## Why
Frontier makes YouTube videos automatically. The user wants the style of "[REF_TITLE]" ([DURATION_MMSS], [RES])
copied 1:1. [N_SEG] analysts logged the video segment by segment[SPECIALISTS_NOTE]. You merge their work into the
three files every builder works from. Technique only: never the channel name, logo, watermark, mascot name, presenter
face or voice, never the narration text (quotes ≤ 8 words, only to anchor a timestamp). The channel's own watermark, wordmark, logo bug or end-card branding is identity, not technique: never a device in the catalogue, library or spec (at most one `avoid` line: "no channel mark").

## Files (in the job folder = your working directory)
- Logs: [INPUTS]
- `measure.json` — measured numbers for the whole video. Summary:
  [MEASURE]
[FILES]
Tools (the only commands you may run; run `--help` first): `[PY] -m stylecopy.tools sheet|still|clip …` with
JOB = `[JOB]` (this folder) and every OUT under `learned/`. Open images with the Read tool. Scratch: `learned/tmp/synth/`.

## Method
1. Read every log in full. Build one list of devices: merge duplicates seen under different names, keep every
   timestamp, count occurrences over the whole video.
2. Where logs disagree (a hex, a duration, a font, whether something exists), look at the pixels yourself (a still at
   the cited times) and decide; mark it **[verified]** with the evidence.
3. Make sure the library covers every item of this list that the video really has (the logs may have
   missed some; check the pixels):

[CHECKLIST]

4. Prioritise: **A** = signature — frequent, or unmistakably this style (the always-on layers count: camera idle,
   grade, vignette, ambient life); **B** = used regularly; **C** = rare. An A-list of 8-15 devices; a viewer who knows
   the reference must recognise a 30-s sample built from the A-list alone.
5. Pick the SHAPE from screen-time shares in the shot tables (map / footage / photo / graphic / illustration /
   presenter seconds ÷ runtime) and write the evidence.

## Deliverables (write each early, then refine)
1. `learned/STYLE_BIBLE.md` — numbered sections: 0 concept (one paragraph: what the whole video IS, visually);
   1 the laws (8-12 non-negotiable rules); 2 palette + grade + texture (hex, numbers); 3 typography (faces mapped to
   the bundled list: [FONTS]); 4 camera grammar; 5 transitions; 6 the graphics system (anatomy shared by all devices:
   outline, shadow, art style, entrance grammar); 7 text treatments + captions; 8 data devices; 9 sound + mix;
   10 pacing (per 10 s, hook vs body); 11 script structure (hook, chapters, sentence rules, ending — as a template for a
   NEW video); 12 disagreements + verdicts. Measured numbers everywhere; "~" on estimates. Aim for [BIBLE_WORDS] words.
2. `learned/DEVICE_LIBRARY.md` — every distinct device, numbered and grouped (camera, transitions, ground/grade,
   graphics, characters/icons, text, data, ambient, sound). For each: `### NN `snake_id` — name [A|B|C]`, then
   trigger, look (hex, px at 1080p), timing/easing in frames at 30 fps, sound cue, 2-3 reference timestamps, build
   sketch. End with **§S — the A-list and a 25-s sample storyboard** (8-12 beats, each: seconds, narration idea in
   your own words, devices used) that shows every A device.
3. `learned/STYLE_SPEC.json` — the machine contract, EXACTLY this shape:
[SPEC_SHAPE]
   `graphics` mirrors the library (A and B devices; `type` = the library's snake_id). `palette`, `pacing` and `grade`
   numbers come from the logs and measure.json, not from taste. Fonts only from the bundled list.

## Rules
- Write only under `learned/`. Shared Mac: single stills only, never a whole-video pass, nothing in parallel.
- Budget: about [MINUTES] minutes. The JSON must parse — write it last, in one Write, and Read it back once.
- Final message: 5-10 lines — the shape and why, the A-list ids, the 3 biggest open questions.
