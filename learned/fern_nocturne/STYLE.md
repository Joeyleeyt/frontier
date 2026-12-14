# NOCTURNE — measured style spec (learned from fern, "The Only Nazi Hitler Feared")

Status: DRAFT (Frontier 3D v3, 2026-10-04). Built-in style `styles/nocturne.json` (hidden from the channel picker),
3D look preset `nocturne` (lookreg/threed.py, status draft; engine: core/presets_v3.js + director/looks.json from the
v3 engine merge). Full study with every measurement and recipe: `/Volumes/T7/f3d_v3/ref/REF_FERN.md` (contact sheets in
`/Volumes/T7/f3d_v3/ref/sheets/` and `open40/`). This file is the distilled spec the director, the autostyle brain and
a reviewer can hold a render against. This folder never ships (`learned/` is in .shipignore).

Reference: fern — The Only Nazi Hitler Feared (VKXQnBlzqzs), 1920x960, 25 fps, 18:50. Cross-checked against fern's
"The Hunt for El Mencho" and "The Unsolved Murder in Room 1046" (first 3 min each).

---------------------------------------------------------------------------------------------------------------------

## 1. Style DNA (what makes it this style — all three fern videos share it)

1. **Cold open in one dated moment, told in 3D.** A paper strip states the date (and hour or place) and holds 3-5 s.
   The narration starts only after 2-3 s of picture (measured pre-roll 2.8 s).
2. **Low-key 3D lit by one light you can explain**, a hard colour key, heavy vignette, grain, soft bloom. Most frames
   are 60-80 % near-black. Geometry may be stylised: silhouette, light, atmosphere and motion carry the realism.
3. **Red = danger, death, the perpetrator.** Blue/grey = the heroes, night, the neutral world. Amber = home, warmth.
4. **The subject in a black void**, lit only by a coloured slit, rim or spot; a title types in beside him.
5. **Physical labels**: off-white paper strips and typewriter type with a decode/scramble reveal.
6. **Evidence logic**: real photos, documents and maps are PROPS in the 3D world (desk dossier, pinned wall), never
   pasted flat over the frame.
7. **Maps carry the geography** (old atlas scans for history, red outline draw + ink fill).
8. **Real footage in short bursts**, full frame, 1-2 s per shot, always with a tiny source credit.
9. **Faces handled with care** (fern: low-key game faces, eyes down, no lip-sync). OURS: faceless mannequins; a real
   likeness ONLY from real archival photos (desk prints, photo relief). Never a lit close-up of a mannequin face.
10. **Hidden cuts / long continuous pushes in the opening** (cloud and darkness occlusion wipes).
11. **Symbolic inserts**: one object or gesture in a dark void turns a biographical sentence into an image.

## 2. Pacing numbers (measured)

| measure | value |
|---|---|
| whole video, combined detector | 287 shots, ASL 3.94 s, median 2.92 s (true count ~20 % higher: wipes hide cuts) |
| 0:00-4:00 by eye | 77 shots, ASL 3.12 s, median 2.08 s |
| cold open cut rate | 29 cuts/min, ASL 2.1 s, median 1.2 s (twice the body) |
| body acts | 14-15 cuts/min (action act 20/min) |
| archival burst shot | mean 1.52 s, median 1.34 s (inside a dense burst 0.7-1.2 s) |
| 3D scene / action shot | mean 5.7 s, median 4.3 s |
| void / symbolic shot | ~4 s |
| map | long takes, median ~17 s (6-26 s) |
| desk / photo set | mean 4.6 s, median 3.4 s |

Picture share, whole story (sponsor and ident excluded): 3D 45 %, archival film 23 %, maps 16 %, desk/photo sets 12 %,
modern colour footage 3 % -> ~74 % engine-rendered, ~26 % real material full frame (~45 % with the real photos inside
the desk and map scenes). Cold open: 55 % 3D, 35 % archival, 9 % desk. Action act: 89 % 3D.

**The formula:** a 3D scene states the beat (4-12 s) -> an archival burst proves it is real (2-22 shots of 1-1.5 s)
-> a void / symbolic stage carries the judgement line (4-8 s) -> desk and map long takes carry exposition (10-26 s).
3D and archival never sit side by side for long; each burst is bookended by a held 3D shot.

Frontier mapping: `look.threed.share 0.65 / min 0.55 / max 0.72`, `archive_share 0.3` (archive_reserve keeps the
sentences that name people/events for real footage), `archive_burst_s 14`, `archive_after_s 8` (cold open stays 3D),
`map_max_s 5` (raise for atlas long takes when the maps DLC has the atlas skin).

## 3. Camera

- Default = slow push / drift, starting on the first frame and still moving on the last: void bust 0.5 %/s (2.5 %/s
  when the reveal comes), desks and portraits 2-3 %/s, maps 3-5 %/s with sideways drift. Straight dolly, 2-5 deg off
  axis so the props show parallax.
- The fastest moves are the transitions (fly-through occlusions, map-to-3D dive). Handheld jitter only in action.
- FPV one-takes with taste: bank from lateral acceleration (typ. 8-18 deg, max 30), speed profiles peak <= 1.5x mean,
  at most one "wow" move per 20-30 s, emotional lines get held slow shots.
- Cold-open moves (v3 engine): cloud-tunnel aircraft reveal -> fly into the hull (occlusion wipe) -> free-fall follow
  (camera shares the fall, clouds give the parallax) -> canopies opening seen from below.

## 4. Colour script (per act)

- Cold open: blue night monochrome (3D) <-> clean B&W (archival) <-> warm sepia desk <-> black void with a red key
  and blue rims.
- Biography: dark brown/black symbolic voids with warm practicals; red spreads as the antagonist's power grows.
- Operation/prep: cold blue snow night, blue cave with warm firelight on faces, sepia maps, tungsten interiors.
- The deed: the only daylight (desaturated cool green, dappled hard sun), then red for the death, then the evidence desk.
- Reprisals: warm brown radio room, blue night raid with orange fire, the traitor lit red, candle-lit crypt.
- Epilogue: B&W archival, then present-day colour — colour returns as closure.

Grades (v3 engine `look.grade` per beat): `nocturne` (blue duotone: crushed blacks, moon-blue mids #6f8fe0, soft
bloom, heavy vignette), `dossier` (warm sepia desk), `void_red`, `void_blue`, `interior_warm`, `archive_bw`.
Palette: red #ff2a14 (lights) / #C8322A (type), blue #3a62ff (rims) / #6F8FE0 (mids), amber #ffb060, neutral #d8dde6,
paper #efeae0.

## 5. Typography

- **Date strip (Y1):** torn off-white strip #efeae0, bold black typewriter, `Month D, YYYY | H:MM AM`, centred low
  (y ~83 %), text ~2.4 % of frame height, decode left to right in 0.35-0.5 s (random glyphs + blur 6 px -> 0), hold
  3-5 s. Also lying in the world on a desk.
- **Labels on photo borders (Y2):** name in regular typewriter on the print's white border; the epithet decodes in bold
  under it ~1 s BEFORE it is spoken.
- **Lower third on archival (Y3):** two-line paper strip at x 4 % / y 86 % (bold name 2.2 %, role 1.5 %), decode 0.4 s.
- **Glowing title words (Y4):** big typewriter words, white glow or red neon with RGB split + 8-12 Hz flicker for 0.5 s.
- **Source credit (Y7):** tiny grey sans, bottom left, on EVERY shot with real material. Frontier: `look.credits`
  (Montserrat Light 40 % white at x 99 / y 1027). Sources named, never linked.
- Fonts we have: CourierPrime, SpecialElite (typewriter), EB Garamond (titles), Inter / Montserrat Light (credits).

## 6. Transitions

- **X1 flash cut 3D <-> archival (MUST):** fern punches the first archival frame in 1.6x and blurs it, then 1 negative
  frame, then the clip; out of archival 1 negative frame. Frontier: `threed._edge_fx` on the 3D clip's own frames —
  footage after it: last-but-one frame punched in 1.6x + blurred, last frame negative (+0.06 lift); footage before it:
  first frame negative. `look.threed.edge_fx` (default on when archive_share > 0). Pair with a hit / whoosh.
- **X2 match cut:** the photo on the desk -> the same image full frame (end the desk push on the hero print).
- **X3 stutter:** before a hard tonal change, 5 already-used archival images x 2 frames (0.5 s), black, the void.
- **X4 occlusion / darkness wipes** for every 3D-to-3D join in the cold open (3-10 frames, the lens enters an object).
- Dissolves only in the paper world (maps, photos). 3D-to-3D joins are hard or occluded. Inside a burst: hard cuts.

## 7. Archival treatment

- Full frame 16:9 (scale + crop, never pillarboxed), clean B&W, contrast lifted, light grain, no heavy vignette, each
  burst clip 0.7-1.5 s; stills get a slow push 2-3 %/s.
- What triggers archival: proper nouns, institutions and mass events (the party, the SS, a named leader, a pogrom,
  deaths, deportations). 3D carries the protagonists' private moments, which have no footage.
- Frontier: `look.footage_grade` mono curves + `look.fx` {grade mono_silver, frame full, push slow_in 0.03, finish
  grain 35mm 0.3 + weave + soft vignette, treatment film_gate_weave on archive}; `look.youtube` sources archive first,
  strict_text, min_height archive 360, a 1930s-40s newsreel brief. Never repeat a clip; footage must match the words.

## 8. The dossier / desk and the void

- **Desk (D1):** dark walnut desk top-down at 75-85 deg; overlapping real prints with white borders (6-8 %), a map of
  the region, an insignia, a car photo, rotated +-15 deg; the hero print centre-left with a typed label; prints slide in
  from a frame edge over 0.8-1.2 s and settle (6-10 deg rotation settles, 1 cm drop); one warm soft key #ffe2c0 from
  top left, contact shadows; FOV 30-35, push 0.5-3 %/s, DOF on the hero print. ~12 % of screen time, 1-3 per act.
  Frontier: `look.threed.photos` -> `threed.photo_pool` puts real photos in job/threed/assets; the director lays them
  with `"photo": "<id>"` on `archive.desk` / `archive.photo` / `archive.wall` (v3 engine kinds).
- **Void (S1):** black void, the antagonist frontal and still, lit only by a vertical red slit (~5 % of frame width)
  across one eye, faint red shoulder rims, push 0.5 %/s; on the silence after the line, figures fade up behind with
  blue rims (0.8 s ease) and a dark blue floor gradient; push rises to 2.5 %/s. OURS: the real portrait as a photo
  relief (archive.relief) or a faceless bust lit by the slit — never a CG face.

## 9. Word-sync rules (measured in the cold open — the director follows them)

1. Cuts land 0.3-0.6 s BEFORE the keyword.
2. Text labels arrive ~1 s before the words they show.
3. The literal image lands on the noun (two soldiers -> two silhouettes; the regime -> the march; deaths -> graves).
4. Narration pauses of 1.5-2 s are filled with an archival burst or a stutter — never dead air.
5. The reveal comes on the silence after the line (+1.3 s).
6. 2.8 s of pre-roll with no narration on the strongest 3D shot.

## 10. Sound (inferred)

Ambience rises from silence (-45 -> -22 dB over 2.5 s) before the first word; hits/whooshes on every flash cut and
fly-through; typewriter clacks on every decode; a low drone under the void; the loudest moment at the ident. Leave
room for a sound accent on cuts that land in narration pauses.

## 11. X+ — where we go further (real-time engine, still tasteful)

1. Fly the drop as ONE take (bomber -> under the tail -> through the hatch -> out with the jumpers -> fall -> canopies
   -> terrain); keep the archival flash cuts as punctuation BETWEEN long takes.
2. Archival inside the 3D world, sparingly: a newsreel ghost in the cloud deck, footage on a projector screen in the
   void, a dolly INTO a desk photo (2.5D depth layers) before the match cut.
3. Photo-projected relief bust: the real portrait displaced and lit by the moving red slit (real likeness, no CG face).
4. Atlas morphs into terrain (and back) — the landing field flattens into the map on the desk.
5. Time effects about once a minute, never decoration: freeze-and-orbit 1.5 s at the canopy opening, 1 -> 0.2 -> 1x ramps.
6. Light-driven transitions: the red slit widens to fill the frame red -> the red map; the hatch light blows out to white.
7. Motion match cuts 3D <-> archival (falling canopy -> archival parachute moving the same way, boots -> marching).
8. A desk you can fly through (FPV 3 cm above the prints), at most once per video, for a chapter intro.
9. Weather and particles fern under-uses: snow on the landing, rain in the city at night, dust in light shafts.
10. `cast.key` red/blue continuity everywhere (scenes, map labels, line-ups).

## 12. What NOT to copy

- fern's name, logo, glitch ident, warning card, brand block, sponsor segment, self-promo cards.
- The fine print "our animations are made by humans" (their line) — no equivalent claim of ours either.
- Their narration (word for word or close paraphrase), their titles and their thumbnail designs.
- Their licensed TV-documentary footage (ZDF, SWR, BR): we use public-domain / CC archive (archive.org NARA, US War
  Department, Wikimedia Commons Bundesarchiv CC BY-SA with credit).
- CG human faces / lip-sync: we never build them (faceless mannequins; real faces only as real photos).

## 13. Fits / avoid

Fits: war, espionage, assassinations, resistance, true crime with archival coverage, the Cold War, modern history,
biographies of 20th-century figures, regimes. Avoid: stories with no archival coverage before 1900 (use history /
almanac), upbeat / playful topics, children, tech and business explainers, anything needing modern colour footage
throughout.
