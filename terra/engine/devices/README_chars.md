# TERRA devices — stickers, characters, rings, people, clouds, sparkles (builder: chars)
Library code: `engine/lib/sticker.js` (screen-px billboard quads, entries/exits, rings, anchors, regions) and
`engine/lib/flagchar.js` (the flag character). Every device: `{"t": seconds, "device": "<name>", ...}` in
`timeline.beats`. All motion is a pure function of t; randomness = the seeded `ctx.rnd`.

## Shared conventions (every device below)
- `at` — anchor: `{"lon":127.5,"lat":38.0}` (optional `"h"` metres, `"dx"`/`"dy"` px offsets) · `[lon, lat]` ·
  `{"screen":[x,y]}` / `"screen:x,y"` (1920x1080 px, never scales) · `"<beat id>"` or `{"id":"<beat id>","part":"top"}`
  (anchor to another chars device that has an `id`).
- `size` — px on a 1080p frame at the camera of the beat's own time. Map-anchored things scale with the map zoom
  (`law` 1 = glued to the map; clouds use 0.1, rings 0.3), clamped (`min`/`max`).
- `exit` — time the object leaves. Default: it dies with the NEXT camera move (= the next shot's `t`), like the
  reference. `"exit": false` keeps it to the end. `out`: `fade` (0.2 s, default) | `sink` | `shrink` | `flick` | `cut`;
  `out_dur` overrides the length.
- `id` — registers the object for `on` / `lookAt` / `at:"<id>"` of other chars devices.
- `sfx` — `false` mutes; a string replaces the default cue; `db` its level. Cues use the STYLE_BIBLE §15 kit names:
  POP, DING, SHIMMER, AIR, WHOOSH, THUD, COMEDY, TICKS, BOOM.
- Draw order: later beats draw on top (renderOrder = 300 + 2·t); shadows sit right under their object; cloud shadows
  under every sticker; clouds above stickers; sparkles on top. Vignette/mood grade them (they are in the 3D scene).

## sticker (DEVICE_LIBRARY 58-62)
One library icon (white die-cut rim + paper lip baked by icons.py) or any image (`img`: rim + lip added in code),
upright billboard, separate soft shadow (+3,+5 px, blur 7, black .45). Reference stickers do NOT bob.
| field | default | meaning |
|---|---|---|
| `icon` / `img` | — | library slug (`terra/assets/icons/<slug>_outline.png`) / image path |
| `size` | 110 | long side of the visible sticker (rim included), px |
| `entry` | `pop` | `pop` ghost-pop (f0 glass .58 α.4 -> .88 -> 1.07 -> 1.02 -> 1, 0.13 s) · `ghost` big ghost 1.15 α.35 settling down (`from`) · `rise` rise-from-map (footprint sy .25 -> 1.06 -> 1 from the base + white ground ring + glint) · `drop` drop-and-squash (falls `fall` 300 px in 3 f, squash .45 / stretch 1.1, landing ring) · `slam` 1.6x blurred -> 1.0 in 1 f + stamp ring + dashes · `grow` 0.3 -> 1.05 -> 1 from the base · `none` |
| `from`, `rot0` | — | pop: ghost scale / settling rotation (deg) |
| `fall`, `squash`, `stretch` | 300, .45, 1.1 | drop |
| `winner` | false | drop: yellow glow ring + SHIMMER instead of the dark heavy ring |
| `ring` | by entry | ring preset(s) from rings_bursts (`false` = none); aliases work here too: `red_shock` -> `shock_red` (+ `dashes` on a slam), `winner` -> winner glow, `shock` -> `shockwave`, `stamp` -> `stamp_ring` |
| `rays` | false | `true` or `{n:10, color:'#ffe093', r:1.25 (x size), speed:14 °/s}` treasure rays behind |
| `tint` | `none` | `glass`/`ghost` (white glass α .5) · `red` (never-built #E0573A + halo) · `charcoal` · `burnt` · `cold` · `silver` · `orange` |
| `tint_at` | — | `{t, tint, dur:0.07}` switch tint at t (hard swap = dur 0.03) |
| `idle` | `none` | `bob` · `rock` · `spin` (`spin` °/s) |
| `pivot` | by entry | `center` or `bottom` (rise/drop/grow use the base) |
| `blob` | true | inside 3D (camera pitch > 6°, full at 22°: terrain plunge, sets) the sticker stands on a soft dark BLOB shadow (wide pool + contact core, nudged down-right = sun upper-left; STYLE_BIBLE 7c). Nothing changes on the top-down map. `false` = off |
| `smoke` | `auto` | chimney SMOKE WISPS from landing on (white soft puffs α .42, rise ~38 px/s, wind drift right, 1.6 s life, a column every 0.28 s per stack; ref 135.5-136.4). `auto` = on for icons with measured stacks (`factory`, `coal_power_plant`), `false` = off, or `[[fx,fy],...]` emitter points in the art box (0..1, y down) |
Sounds: drop/slam THUD, rise SHIMMER, pop only for heroes (size ≥150) POP. Examples:
`{"t":19.42,"device":"sticker","id":"trophy","icon":"trophy","at":{"lon":126.9,"lat":40.1},"size":120,"entry":"drop","winner":true}`
`{"t":16.42,"device":"sticker","id":"seal","icon":"wax_seal","at":{"lon":127.6,"lat":38.0},"size":120,"entry":"slam","ring":"red_shock"}`
(seal slams 1.6x blurred -> 1.0, red shock ring runs off-frame + yellow dashes)

## icon_noun_stagger (63)
`count` copies of one icon class over a region, popping in a SPATIAL sweep (never random time).
| field | default | meaning |
|---|---|---|
| `icon` | — | slug, or a list (cycled) |
| `count` | 5 | = the spoken number when possible |
| `region` | — | region id/a3 in a stage pack's regions.json (`"PRK"`) or a lon/lat polygon `[[lon,lat],...]` |
| `points` | — | explicit `[[lon,lat],...]` instead of a region |
| `at`+`radius_km`+`layout` | 60, cluster | around a point; `layout:"ring"` = on a circle (50 houses on a ring) |
| `sweep` | `W-E` | `W-E` `E-W` `N-S` `S-N` `ring` (clockwise from 12) `dist` (from `from`) |
| `stagger` | 0.08 | s between copies (ref 0.03-0.1) |
| `avoid` | — | `[{lon, lat, r_km:80}]` keep copies off a character / label |
| `size`, `entry`, `spacing`, `margin` | 80, pop, 0.8, 0 | sticker size; entry as `sticker`; Poisson spacing factor; keep-off-the-edge (world units) |
| `blob`, `smoke` | true, `auto` | as `sticker` (factories get their smoke wisps from the pop on) |
Sound: one POP per class. Example: `{"t":24.45,"device":"icon_noun_stagger","icon":"factory","region":"PRK","count":5,"sweep":"W-E","size":70}`

## icon_red_x (65)
Two red #F0362A round-capped strokes (TL->BR then TR->BL, `stroke_dur` 0.08 s, `gap` 0.02) or `mode:"fat"` (stamped
1.4 -> 1 in 0.1 s). `on:"<sticker id>"` sizes it to 1.1x the icon (`scale`), else `at` + `size` 48. `stroke` 8 px.
Sound THUD -16 dB. Example: `{"t":28.15,"device":"icon_red_x","on":"ghost_factory"}`

## ghost_family (122)
| field | default | meaning |
|---|---|---|
| `kind` | `ghost` | `ghost` white glass copy (α `alpha` .72) · `slot` art α .55 in a white dashed circle (copy placeholder) · `never` white ghosts that flash RED-ORANGE #E0573A + #FF8A4A halo at `flash` and drift outward 4 %W while fading on the exit · `mountain` beige copy -> glowing #D85B42 + white dashed ellipse at its base at `flash` · `worker` orange-red glowing silhouette flickering α 1/.5/1 for 0.6 s |
| `items` | — | `[{icon, at, size?, id?, x?}]` (or `icon` + `at` for one) |
| `stagger` | 0.06 | between items |
| `x` | — | time of a red X over every ghost (per item `x` overrides) |
| `swap` | — | `{t, icon, entry:'pop'}` hard swap to the right icon after the strike |
| `flash` | t+0.4 | never/mountain: flash time (on the key word) |
Sounds: AIR on ghosts, SHIMMER on the never flash, THUD on the X. Example (sample 27.95):
`{"t":27.95,"device":"ghost_family","kind":"ghost","items":[{"icon":"factory","at":{"lon":127.3,"lat":36.9},"x":28.15},{"icon":"power_pylon","at":{"lon":128.6,"lat":36.2},"x":28.35}],"size":80}`

## rings_bursts (70)
`preset` (one or a list, all centred on `at`; `ats` = several points staggered by `stagger` 0.12 s):
shockwave (white 23 px ring 1->10 %W in 2 f + 9 rays) · highlight (yellow #FFC93C 20 px + glow, pops .6->1, breaks into
8 dashes, 2nd ring +0.2 s; `r` 90) · port (#F9C23C r 90->155) · landing (white r 130->230) · alert (red r 200) ·
ripple (dark r 0->300) · conflict (orange disc hollowing into a ring) · impact (spiky orange) · dashes (12 capsules
radiating; `color`, `n`) · flare (gold starburst) · spotlight (rotating yellow rays until the exit; `n`, `r`, `speed`) ·
shock_red (screen-wide red #FF4B2A ring: LINEAR `speed` 1000 px/s from the hit, full strength until it leaves the frame -
ref 130.70-131.65; ends by itself) · glow (winner, soft yellow, `flat`) · heavy · ground · glint ·
stamp_ring (red r 110->70). `scale` 1, `law` 0.3 (zoom^0.3), `layer` `top`|`under` (shock rings default top),
`color`, `delay`. Aliases accepted: `red_shock`, `winner`, `shock`, `stamp`. Sounds: SHIMMER (white/gold), THUD
(heavy/stamp/shock_red), BOOM (conflict).
Example: `{"t":16.45,"device":"rings_bursts","preset":"shock_red","at":{"lon":127.0,"lat":38.0}}`

## pawn_people (115)
Flat person pawns (peach head #F2D2A8 + bell body, 2 px dark outline, gloss arc, soft shadow; no sticker rim).
| field | default | meaning |
|---|---|---|
| `color` | `blue` | `red #C84629` `green` `blue #2759A2` `ochre` `brown` `purple` `teal` `grey` `yellow` or hex; a list cycles |
| `mode` | `pop` | `pop` (sparse busts, ghost-pop 3 f, `stagger` 0.1) · `rain` (drop from -10 px + small bounce, 0.04 s) · `crowd` (by distance from `from`, `per_step` 3 every 2 frames) |
| `count` | 3 | pawns; `at` + `radius_km` 40 scatter, or `region`, or `points` |
| `size` | 55 (33 rain/crowd) | pawn height px (busts 28x55, crowd 15x33) |
| `faded` | false | grey #757683 α .6 ("absent person") |
Exit = shrink 0.15 s. Sound POP (1-3) / TICKS (crowds). Example (sample 1.10):
`{"t":1.10,"device":"pawn_people","color":"blue","at":{"lon":127.8,"lat":36.4},"count":1}`

## amb_clouds (98)
Procedural cumulus billboards (seeded union of lit spheres + cauliflower knobs, top-left light, blue-grey underside),
lon/lat-anchored, screen size ∝ zoom^0.1, own drift, separate blurred shadow on the map at (+70, +90) px.
| field | default | meaning |
|---|---|---|
| `clouds` | — | `[{at, size:200 (cloud width px), seed, speed (%W/s 0.3-1), drift:[vx,vy] px/s, flip, alpha}]` |
| `count` + `area` | 2 | auto: `area` `[lon0,lat0,lon1,lat1]` (or around `at`) |
| `fade` | 0.35 | in/out (s) |
| `storm` | false | charcoal cloud; its shadow arrives first |
| `shadow` | `{dx:70, dy:90, blur:22, alpha:0.2}` | map x0.80 under the cloud |
| `law` | 0.1 | zoom exponent of the screen size |
Silent. Example: `{"t":0,"device":"amb_clouds","clouds":[{"at":{"lon":124.9,"lat":37.0},"size":220,"seed":3}],"exit":false}`

## amb_sparkles (99)
4-point white stars (concave ✦, 14-22 px + soft glow) twinkling 0 -> 1 -> 0 over 0.6-0.8 s, rest 0.3-1.2 s, then at a
new spot. `mode:"ocean"`: near-coast sea only (`area` `[lon0,lat0,lon1,lat1]`, `coast_km` 60, `count` 8; land is
rejected on the pack elevation). `mode:"value"`: around `at` or `on:"<id>"` within `radius` 90 px (sound TICKS).
`size` [14,22], `twinkle` [0.6,0.8], `rest` [0.3,1.2], `color`, `alpha` .95.
Example: `{"t":0,"device":"amb_sparkles","mode":"ocean","area":[124,33.5,131.5,41],"count":10,"exit":false}`

## char_flag (46-53) — the googly-eye boxing flag character
Any country: the flag SVG (`terra/assets/flags/<iso2>.svg`, flag-icons MIT; `su` = USSR drawn for TERRA) stretched to
a 1.53:1 card (r 0.08 H, white border, lip, gloss, shadow), googly eyes ON TOP of the art, black brows/lids carry the
emotion, NO mouth (except `mouth` gags), floating red gloves that translate with the card but never rotate/squash.
| field | default | meaning |
|---|---|---|
| `iso2` | — | flag code (`kr`, `kp`, `us`, `su`, `bo`, `mx`, ...) — copy new SVGs into terra/assets/flags |
| `at` | — | card CENTRE (stand it on its country / on an extrusion top with `dy`, or `{"id":"x","part":"top"}`) |
| `size` | 150 | card width px (≈7.8 %W); clamped `min` 96 / `max` 269 (5-14 %W) while the map zooms |
| `enter` | `drop` | `drop` (Spain 82.62: ghost fades in 4 f while sinking 60 px, lands f5, squash (1.11,.84) f6 -> 1 f9) · `drop_fast` (Bolivia 3-frame drop) · `pop` · `none` (already there) |
| `tilt` | 0 | cocky tilt (deg, e.g. -16) after landing; a jab un-tilts to 0 |
| `guard` | `rest` | glove personality: `rest` · `top` (confident) · `bottom` (underdog) |
| `gloves` | true | false = data-head variant (use `size` 60) |
| `mood`, `gaze`, `target` | neutral | starting state (see acts) |
| `darts` | true | pupil darts every 0.15-0.3 s in the first second after landing (seeded) |
| `blinks` | true | rare seeded blinks (one per 4-6 s, 4 frames) |
| `acts` | [] | timed changes, below |
`acts[]` entries `{"t": s, ...}` (land the reaction +0.1..0.25 s after the key word):
- `mood`: `neutral` · `curious` · `happy` (gloves up, pupils up) · `idea` (gloves up + yellow "!") · `hmm` (R glove on the
  top-right corner) · `confused` (wide eyes up-right, head-scratch + wiggle, sweat on the glove, "?" "?" clustered AT THE
  HEAD's top-right corner (#1 right of the scratching glove, #2 .8x right-below it), yellow + thin white edge + hard shadow —
  `sym_delay` 0.1, `sym_gap` 0.14; NO drops on the bottom edge by default (they read as tears), act `beads:true` adds them) · `angry` (lids 1/3 + V brows, side-eye) · `annoyed` (V brows, light lids, side-eye, sweat) ·
  `worried` (inverted-V brows, pupils down, sweat) · `sad` (inverted-V, pupils down) · `envy` (pupils rolled UP toward
  `target`). Brows/lids grow in 3-4 frames; pupils snap in 2 frames.
- `gaze`: `center` `up` `down` `L` `R` `UR` `UL` `DR` `DL` · angle deg (0 right, 90 down) · `[x,y]` · `{"lookAt": <anchor>}`.
  `target` = anchor used by `side`/`envy` gazes and `punch`.
- `do`: `cheer` (gloves to the top corners in 3 f, `n` 2 sine hops 0.37 s, 25 px) · `hop` · `jab` (un-tilt + stretch 1.17,
  R glove out 6 f, hold 9 f, back into the face; `hold` s) · `punch` (glove flies to `target` in 3 f, hangs `hang` 0.4 s) ·
  `shake` (fist in front of the face ±9 px at 5 Hz, `n` cycles) · `scratch` (`dur`) · `cry`/`rub` (glove rubs the eye in
  circles `dur` 0.75 s, then 2 tears stay) · `rock` (0 -> `deg` -10 -> 0 over `dur` 1.5 s) · `bounce` (boxer bounce 9.5 px
  @0.23 s, `dur`, sideways `dx`) · `tilt` (`deg`) · `guardup` (flinch: both gloves in front of the face, rise 60 px) ·
  `uppercut` · `launch` (knocked off: parabola `dx` 280 / peak 180 px in 19 f, full spin, lands worried) · `blink` · `wiggle`.
- `symbols`: `["?","?"]` / `["!"]` · `sweat`: true | `corner` | `glove` · `tears`: true · `mouth`: `smile` | `frown` | null.
Sounds: POP on landing, COMEDY on hops / ON the first "?" of a burst (its pop frame +0.04 s; confused at 6.74 -> 6.88) /
launch, WHOOSH+THUD on jab/punch. Example (sample 4.96-7.7):
```json
{"t":4.96,"device":"char_flag","id":"north","iso2":"kp","at":{"lon":126.9,"lat":39.8},"size":150,
 "acts":[{"t":5.05,"mood":"envy","target":{"lon":127.9,"lat":36.4}},{"t":5.25,"sweat":true},
         {"t":6.84,"mood":"confused"}],"exit":7.7}
```

## Aliases (DEVICE_LIBRARY ids the director may write)
`icon_sticker_finish`, `icon_ghost_pop` (entry pop), `icon_rise_from_map` (rise), `icon_drop_squash` (drop),
`icon_slam` (slam) = `sticker` with that entry; `"ring":"winner"` -> winner glow, `"ring":"red_shock"` -> shock_red
(+ dashes on a slam). `char_drop_in`, `char_moods`, `char_cheer`, `char_confused`, `char_jab_punch`, `char_cry` =
`char_flag` (same fields; the act list does the cheer / confused / jab / cry).
