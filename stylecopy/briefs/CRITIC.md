# Critic brief — style copier

## Why
A synthesis of the reference "[REF_TITLE]" ([DURATION_MMSS]) is written: `learned/STYLE_BIBLE.md`,
`learned/DEVICE_LIBRARY.md`, `learned/STYLE_SPEC.json`. Builders will trust it blindly and never open the reference.
Your job: catch what it got wrong and what it missed, BEFORE anything is built. You are the pixels' advocate.

## Files (in the job folder = your working directory)
[FILES]
Tools (the only commands you may run; `--help` first): `[PY] -m stylecopy.tools sheet|still|clip …`, JOB = `[JOB]` (this folder),
every OUT under `learned/`. Open images with the Read tool. Scratch: `learned/tmp/critic/`.

## Method
1. Read the three files. Note every A device and every number a builder would type (hex, px, frames, wpm, rates).
2. Spot-check the A-list: for each A device open a still at one of its cited timestamps (and one frame-step strip
   around its entrance). Does the description match the pixels — look, size, colour, timing, easing?
3. Blind sample: [N_SPOTS] timestamps spread evenly over the whole video ([SPOTS]). At each, list what is on screen
   and find it in the library. Anything on screen that the library does not describe is a GAP. Anything the library
   says is always there but is not, is an ERROR.
4. Go through this list and check the files cover every item that the video really has:

[CHECKLIST]

5. Check the shape, the palette (crop flat areas), the fonts (letterforms), captions (are there any?), pacing numbers
   against measure.json, and that no channel name, logo, watermark or narration sentence leaked into the files — a device that IS the
   channel's own watermark/wordmark/logo bug is a LEAK (fix: delete it, add "no channel mark" to `avoid`).

## Deliverable: `learned/CRITIC.md`
- A score 0-10 for each: completeness, accuracy of looks, accuracy of motion/timing, shape choice, script/pacing.
- **Fixes**, numbered, most important first. Each: `[GAP|ERROR|VAGUE|LEAK] file → section/device — what is wrong —
  evidence (t=…, what the still shows, measured value) — the exact replacement text or numbers`.
- At most 40 fixes; a vague "be more detailed" is not a fix.

## Rules
- Do not edit the three files yourself — only write `learned/CRITIC.md` (scratch goes to `learned/tmp/critic/`).
- Shared Mac: single stills and sheets only, nothing in parallel. Budget: about [MINUTES] minutes.
- Final message: the scores and the 5 most important fixes, one line each.
