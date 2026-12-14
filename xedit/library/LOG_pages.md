# LOG — PAGES family (library/pages.json, 14 templates) — PAGES builder, 2026-10-15

Source: the r14 MrBeast 1:1 replica (replicas/r14_mrbeast) and the WW2 Pearl Harbor intro (replicas/ww2_pages, Robin: "dej to do
enginu jako styl na intra"). Pack: js/skills_pages.js. Captures: xedit/pagecap.py. Generator: _src/pages.py → pages.json.

## How a template finds its marks
- Page slots are `document` + `pagecap: true`: a real capture + its sidecar `<file>.json` (pagecap measures boxes / words / chars with
  DOM Ranges). Templates name standard keys: `hl` `hl2` `quote` `headline` `headline2` `avatar` `num` (+ parts) `strike` `circle`
  `title` `bar` `dur` (+ parts) `origin` `blur…`. The capture step (director / engine) measures the page under those names.
- Cameras name a BOX, not page px: `{at: 'hl', fit: 0.62 | fit_h | zoom, ax, ay, fdx, fdy}` (skills_pages v3 anchors) — one template
  works on any page size.
- spec.pages comes from `pages_prep.attach(spec)` after expand()/compose(). expand.py does not call it yet (request in
  frontier_refs/xedit/CORE_REQUESTS.md: two additive lines); without it the pack draws the bare picture (no marks) and warns.

## Decisions
- No retyped text anywhere: markers multiply over the page's own letters, the selection redraws the page's own letters in white, the
  counter draws the page's own glyphs (atlas captured from the page's font) over a clean plate of the same pixels.
- Photo cards hold REAL photos (Robin: real objects, not pictograms); the red X over a card is an option (never over people).
- Private individuals (viewers, commenters) are blurred: `censor_scroll` blurs every `blur…` box; the example kit is blurred in the pixels.
- Colours are PAGES constants (marker red #ED0C2A, highlighter yellow #F5E914, brush #E2000D, X / circle #D0101E) chosen by options;
  the family has no _families.json entry yet (requested), so the brand only sets the ground.
- Dropped: a "scan close-up" template (a hi-res scan registered over its picture in an article, as in ww2_pages 8.6-14.5 s) — the scan's
  offset / scale come from the article's figure box and a template cannot express that yet (a `pages: [{page, at}]` entry would);
  colorize_on_name (needs a person mask per thumbnail).
- Weak: the director must measure the right keys at capture time (pagecap.capture(..., texts={'hl': (root, needle)})); a page whose
  key is missing renders the plane without that mark (a warning, not a crash).
