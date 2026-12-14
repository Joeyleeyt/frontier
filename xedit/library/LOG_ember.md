# LOG — EMBER templates (library builder 1, 2026-10-15)

**15 / 15 templates, every one LOOKED at (3-frame strips), fixed and re-rendered.** date_card, person_intro, number_card, quote_card, three_suspects, portrait_title, crane_reveal,
caption_scene, text_behind, occluder_pan, over_shoulder, guilty_ink, cut_on_drop, ink_swap, verdict_tear.
Source pack: skills_ember.js (r08 "The Atomic Spies" film + the style-bible compositions). Samples: 08_EMBER_The_Atomic_Spies.mp4, replicas/r08_ember (library.json, spec.json = the working node
params every template starts from). Generator: `_src/ember.py` → `ember.json`.

## Decisions
- Every template starts with `amber_candle_grade` and carries the film's spec extras (`dof.strength 0`, `bloom_gain 0.62`, `bloom_contrast 2.6`).
- Real people are toned amber and bottom-faded by the SLOT (`tone: ember`, `crop: tight`, `fade.bottom`) — `expand.toned()` does the gradient map #170C08 / #6B4230 / #F7E4C4 at 88 %
  (same finishing `assets.py` bakes), so a raw cut-out works.
- Text on black is banned (Robin 10-15). The reel's number / quote / portrait cards put words on OPAQUE black ink and the painted set ended 1 s in. Here these three need a `place`, keep the scene
  alive under the card and draw the ink at 50 % (`lib_ink_card`, `INK_OP` in `_src/ember.py`): the hairy white-rimmed tendrils stay, the words sit on the dimmed painted set. Deliberate departure from the reel.
- Dropped `ember.chapter_break` (ember_chapter_break = black ink + title text only = a text card on black) → replaced by `ember.ink_swap` (ink swallows a set, the next set comes out of it)
  and `ember.verdict_tear` (ink closes, tears open onto a final scene with ONE orange word).
- EMBER captions are InterVar inside the pack: a video brand with another text font cannot re-skin them yet (CORE_REQUESTS: `S.brand`).

## Fixed after LOOKING at the strips
- number_card / quote_card / portrait_title: see above (`place` required, see-through ink). quote_card sized its words from the whole quote (tiny text) → `maxline_quote` (new expression variable).
- three_suspects: the busts floated beside their niches and the names collided; the film's long truck cut the first bust in half → plain `ember_scene` with the busts placed at the niche centres, one
  `ember_caption` per niche (left to right), a gentle camera drift (±0.03 of the plate, zoom 1.25) so all three stay in the frame; busts 0.46 H (≥ 45 % rule).
- crane_reveal / text_behind: the title moved so heads overlap only the lower edge of the letters. caption_scene / cut_on_drop / occluder_pan: captions on the dark wall side, never over a face;
  occluder_pan takes the optional table strip (`foreground`) so the person sits behind the table.
- guilty_ink: faces bigger (face_h 0.18) — the three seated men were 0.39-0.44 of the height.
- ink_swap: the old world vanished the moment the new shot's camera took over (black frame with ghost outlines) → ink-out first (the set is really swallowed), then ink-in with the new set;
  the caption is drawn above the ink group (`lib_caption`). ≈ 0.4 s of near-black ink beat (1.15-1.5 s, no text on it) remains by design.
- verdict_tear: preview at 1.07 s shows the ink closing over the courtroom (not the full black beat).

## What is weak / to watch
- Inter-only captions (above). The orange key word / verdict is `COL.orange` in the pack, not the brand accent (CORE_REQUESTS 1).
- over_shoulder is the heaviest still (≈ 150 ms at the pan frame: two plates + a big cut-out + 30 dust motes); ink cards ≈ 70-100 ms.
- `dry` flags that are by design: occluder_pan (the first person leaves behind the column), over_shoulder (the man's back crosses the lens).
- The painted plates need the right composition: date_card wants a desk with a candle (+ optional `foreground` cut-out of the flame), three_suspects three niches between pillars, crane_reveal / text_behind
  a set with a table strip. The director picks a template by the plates that exist.
- Example assets are the r08 replica kit (AI-painted sets, real portraits of the spy ring).
