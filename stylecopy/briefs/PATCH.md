# Patch brief — style copier

## Why
The critic checked the synthesis of "[REF_TITLE]" against the pixels and wrote `learned/CRITIC.md`. Apply its fixes so
the three files builders trust are right: `learned/STYLE_BIBLE.md`, `learned/DEVICE_LIBRARY.md`,
`learned/STYLE_SPEC.json`.

## Files (in the job folder = your working directory)
[FILES]
Tools (the only commands you may run; `--help` first): `[PY] -m stylecopy.tools sheet|still|clip …`, JOB = `[JOB]` (this folder),
every OUT under `learned/`. Open images with the Read tool. Scratch: `learned/tmp/patch/`.

## Method
1. Read CRITIC.md and the three files.
2. For each fix, most important first: if it cites evidence you can confirm with one still, confirm it; then apply it
   with Edit (small, targeted edits — never rewrite a file from memory). Mark changed passages **[patch]**.
   A GAP becomes a new numbered device in the library (and a `graphics` entry in the spec when it is A or B).
   A fix the pixels contradict is skipped — say why in `learned/PATCH_LOG.md`.
3. Keep STYLE_SPEC.json in exactly this shape and valid JSON (Read it back after the last edit):
[SPEC_SHAPE]

## Deliverable
The three files patched, plus `learned/PATCH_LOG.md`: one line per fix — applied / skipped (why).

## Rules
- Write only under `learned/`. Shared Mac: single stills only, nothing in parallel. Budget: about [MINUTES] minutes.
- Final message: how many fixes applied/skipped and the 3 that mattered most.
