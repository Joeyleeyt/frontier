# Specialist study brief — style copier ([TOPIC])

## Why
Frontier makes YouTube videos automatically. The user picked a reference whose STYLE they want copied 1:1. [N_SEG]
segment analysts have each logged one time slice (`learned/segments/seg*.md`). You are the **[TOPIC]** specialist:
you look ACROSS the whole video at one craft and write the definitive spec for it, so a builder can reproduce it
without ever opening the reference. Technique only: never the channel name, logo, watermark, mascot name, presenter
face or voice; narration quotes at most 8 words. The channel's own watermark, wordmark, logo bug or end-card branding is identity, not technique: never a device in the catalogue, library or spec (at most one `avoid` line: "no channel mark").

Reference: "[REF_TITLE]" ([DURATION_MMSS], [RES]).

## Files (in the job folder = your working directory)
[FILES]
- `measure.json` — measured numbers for the whole video. Summary:
  [MEASURE]
- `learned/segments/seg*.md` — read them first (they may still be growing; re-read before you finish).

## Tools (the only commands you may run)
Run `[PY] -m stylecopy.tools --help` first. JOB is always `[JOB]` (this folder); every OUT is a path under
`learned/` (other paths are refused):
- `[PY] -m stylecopy.tools sheet JOB START END STEP OUT.jpg [--src f2|f5]` — timestamped contact sheet.
- `[PY] -m stylecopy.tools still JOB T OUT.png [--crop x,y,w,h] [--scale s]` — full-res frame at any time.
- `[PY] -m stylecopy.tools clip JOB START END OUT.mp4` — a short clip (`info [JOB]`: duration, size, fps).
- `[PY] -m stylecopy.tools color JOB T x,y,w,h` (measured hex of a patch), `diff JOB T1 T2` (what changed, in px),
  `words JOB START END`, `cuts JOB START END`.
Open every image you make with the Read tool. Scratch: `learned/tmp/[SLUG]/`. Mark eyeballed numbers with "~".

## Your focus
[FOCUS]

## Method
1. Read every segment log; list each claim about your craft, with its times.
2. Re-check on the pixels: sample at least 10 moments spread over the WHOLE video (not just the start) plus every
   moment where two logs disagree. Full-res stills one frame apart for timing; tight crops for colour and size.
3. Where logs disagree, decide on the pixels and say so: "**[verified]** t=…: …".
4. Count: how often each thing happens per minute, and where (hook vs body vs ending).

## Deliverable: `learned/specialists/[SLUG].md`
Write it early, append as you go. Numbered sections, each one: what it is → exact spec (hex, px at 1080p, frames at
30 fps, easing) → when it is used (the narration trigger) → 2-3 reference timestamps → how to build it. End with
**Director rules**: 5-12 short rules a director (an LLM placing devices on a new script) must follow for your craft.

## Rules
- Write only under `learned/` inside this job folder; scratch stays in `learned/tmp/` (Frontier deletes it). Keep
  ≤ 10 named stills in `learned/stills/[SLUG]_*.png`.
- Shared Mac: single stills and sheets only, never a whole-video pass, never anything in parallel.
- Budget: about [MINUTES] minutes.
- Final message: 5-10 lines — the most important findings and the path of your md.
