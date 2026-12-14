# mapdepth devices — fills, lines, 2.5D depth (builder label: mapdepth)

Owner of `map.js`, `mapshader.js`, `data.py` and these device files. Every device = one beat
`{"t": <s>, "device": "<name>", ...fields}`; times are absolute seconds. Region keys (`target`, `focus`) are a
pack region id / a3 / name (`KOR`, `PRK`), a GROUP (`KOREA` = KOR + PRK, see packs) or any country a3 (`CHN`, `JPN`).
Colours: `role` (`a`/`winner`/`yellow`, `b`/`loser`/`red`, `gold`, `empire`, `disputed`, `mint`, `salmon`, `olive`,
`ruined`, `coffee`, `farmland`, `paddy`, `copper`, `oil`) picks the STYLE_BIBLE 4a colour for the current skin
(colour / sepia); or `color: "#hex"`. Fields marked (opt) can be left out. Everything is deterministic in t.

## Layers (what draws where)
- Map shader (region fills, glows, outlines, reveals, zone mask, border hide) = the map itself.
- `mapLayer` canvases INSIDE the WebGL scene (above the map, UNDER every sticker/character sprite at renderOrder
  >= 100 - the sticker lib uses 300+, cloud shadows 60 - graded by the post pass): 30 extrusions + sinks (painter's order: the block whose footprint is lower on
  screen is drawn last = in front), 42 drawn borders, 44 rifts, 45 country-intro outline, 50 coin stacks, 70 arcs (+ the sticker
  they carry). Override with `layer`.
- Parchment (`fx_paper`): multiply over the whole scene (map + sprites) at renderOrder 1e6, UNDER the 2D overlay
  canvas (HUD, ledger book, pills stay clean).

## Packs for the Korea sample (data.py)
- `~/frontier_mapmotion/dev/packs/korea_region` — bbox 116,30 -> 136,45, 4096x3897, DEM z9, regions KOR (1),
  PRK (2), group KOREA. Use as the shot `stage` for everything from the 2400 km opener to ~300 km.
- `~/frontier_mapmotion/dev/packs/korea_north` — bbox 124,37 -> 131,43, 3657x4096, DEM z10 (0.16 km/px), same
  regions/group. Use as the shot `detail` for the 3D plunge over the northern ranges (target ~127.0, 40.6;
  pitch 54, span 120-260 km, `terrain.exag` 3-3.5).
- Build more: `python3 terra/data.py pack "w,s,e,n" OUT --region KOR --region PRK --group "KOREA=KOR+PRK:Korea"`.
  regions.json outlines now come from the final (coast-snapped) raster, so outlines/extrusions sit on the drawn coast.

## Map API for other builders (ctx.map.raw.*)
`setReveal(key, cfg)` (radial flood / tile wave, max 4 per frame), `setZone(pts, {side, feather, amount, sat, lum,
water})`, `setBorderHide(key, a)`, `setFlat(key, a)`, `setGlow(key, colour, a, px)`, `setPaper(alpha, seed)`,
`shapeOf(key)` -> {polys} (world units). Anchors published every frame by the depth devices:
`ctx.scene.userData.anchors[id] = {top:{x,y}, right:{x,y}, left:{x,y}, topEdge|ghostTop:{x,y}, depth, t}`
(screen px 1920x1080; id defaults `extrude:<target>` / `sink:<target>`) - a numeral (#76) or a character can sit
on / beside a block by reading it in its update() (beats later in time update later in the frame).

## Sounds (ctx.sfx names; the mixer maps them to the kit)
SHIMMER (flash 22, flood 23 if asked), TICKS (tile wave 28), PENCIL (drawn border 37), RUMBLE (rift 35),
WHOOSH + THUD (extrude 39; sink 40 on the rise at `rise_t` AND on the drop at `t`), WHOOSH + DING (arc 41). Silent: intro 24 (the chip/label carry the DING),
focus 25, zone 135, paper. Every device takes `sfx: false` or another name + `db`.

## Fills
### 22 `fill_flash_tint` — flash-then-tint region select (on the country's name +0.0-0.15 s)
f0-f2 white "glass" .3 -> .92 + a white bloom spilling past the coast (40 px), hold to f4, f5 pastel, f5-f9 ease-out to
the role colour; white outline stays.
Fields: `target` (key or list), `role`|`color`, `alpha` .85, `stagger` 0 (s between listed targets), `outline` true |
'#hex', `outline_px` 2.5, `bloom_px` 40, `flat` false, `second` {dt .4, role|color} (deeper second step),
`hide_borders` false, `until` (opt), `out` .5 (linear fade, use with the next camera move), `sfx` 'SHIMMER', `db` -10.
```json
{"t": 1.48, "device": "fill_flash_tint", "target": "KOR", "role": "a", "until": 5.3, "out": 0.4}
```
### 23 `fill_flood_point` — a disc of the new colour grows from a seed (outQuad 0.4 s; 2 seeds 0.9 s)
Clipped to the region, soft white 12 px rim at the front, old fill shown under it until covered.
Fields: `target`, `role`|`color`, `alpha` .88, `seed` {lon,lat} | `seeds` [2 max] (default the region centroid),
`dur` .4, `ease` (opt, Penner name), `rim_px` 12, `rim` '#ffffff', `rim_amt` .65, `under` {color, alpha} (opt),
`hide_borders` false (true for a group in a past era: no modern border), `glow` '#hex' (opt), `until`, `out` .5,
`sfx` false | 'SHIMMER'.
```json
{"t": 9.75, "device": "fill_flood_point", "target": "KOREA", "color": "#e2ad35", "hide_borders": true, "until": 13.3}
```
### 24 `fill_country_intro` — ripple ring + yellow outline traced clockwise from 9 o'clock + darken
Rel. to t: ripple 0-0.6 (10 px dark ring to 25 %W), trace 0.2-0.6 (#FFD93D 5.5 px + 15 px glow), darken
(sat .25, lum .81) 0.4-1.0, outline out 1.2-1.4. Fire camtext's flag chip at t+0.1 and the label (#74) at t+0.2.
Fields: `target`, `at` {lon,lat} (ripple centre, default centroid), `ripple` true, `ripple_px` 10, `ripple_r_pct` 25,
`trace_t` .2, `trace_dur` .4, `color` '#ffd93d', `width_px` 5.5, `glow_px` 15, `start` 'west'|'north'|'east'|'south',
`darken` true | false | {sat, lum, t, dur}, `outline_out` [1.2, 1.4] | null (keep), `hide_borders` false,
`islands` false, `until`, `out` .4, `layer` 45, `sfx` false.
```json
{"t": 9.7, "device": "fill_country_intro", "target": "KOREA", "darken": false, "hide_borders": true, "until": 11.5}
```
### 25 `fill_focus_desat` — non-subject land sat x.4 / value x.9 in 0.6 s, subjects keep full colour
Fields: `focus` key | [keys], `sat` .4, `bright` .9, `dur` .6, `ease` 'outCubic', `until`, `out` .6.
```json
{"t": 0.0, "device": "fill_focus_desat", "focus": ["KOR", "PRK"], "until": 5.3}
```
### 28 `fill_tile_wave` — square cells flood a region (white front 2-3 cells deep, then the colour)
Cells are map-anchored, sized in screen px at the beat start; ~600 cells in 0.8-1.2 s.
Fields: `target`, `role`|`color` (default '#dcbb44'; 'paddy' = #86b84a), `alpha` .82, `cell_px` 18, `seeds`
[{lon,lat}] (radial) | `from` 'north'|'south'|'east'|'west' (straight front, default north), `dur` 1.0 (front reaches
the far edge), `stagger` .04 (per-cell random delay), `front_cells` 2.5, `front_color` '#ffffff', `rot` 0 (deg),
`gap_px` 2, `grid` {alpha .45, px 1, color '#6b5a2a', lead .25} | false, `bare` 0 (.25 = "3 in 4"), `under`
{color, alpha} (opt: the old fill under bare cells/gaps), `until`, `out` .5, `sfx` 'TICKS'.
```json
{"t": 28.88, "device": "fill_tile_wave", "target": "KOR", "color": "#7fae3e", "from": "north", "dur": 0.9,
 "under": {"color": "#907d56", "alpha": 0.85}, "until": 30.24}
```
### 135 `fill_inside_zone_dim` — one side of a line goes dull (sat x.3, lum x.75, 2 %W feather, 0.2 s)
Fields: `path` ('parallel:38' | {parallel, from, to} | [[lon,lat],...] | {border:[A,B]}), `side` 'north'|'south'|'east'|
'west'|'left'|'right', `sat` .3, `lum` .75, `water` .5 (share on sea), `feather_pct` 2, `dur` .2, `until`, `out` .2.
```json
{"t": 16.6, "device": "fill_inside_zone_dim", "path": "parallel:38", "side": "north", "until": 17.4}
```
### `fx_paper` — the static parchment overlay of the ledger stretches (STYLE_BIBLE 5d)
Look (map.js paperCanvas): blotchy mottling 10-160 px (+-3 % centre, +-7 % edges) with darker stain patches, ragged
darker L/R edge bands, a few SHORT faint branching cracks near the L/R edges (40-180 px, never full height), foxing
specks, oval ink dots. Fields: `until`, `alpha` 1, `ramp` .067 (2 frames, both ends), `pre` {t, alpha .3} (opt weak pre-phase), `seed`.
```json
{"t": 11.6, "device": "fx_paper", "until": 30.24, "pre": {"t": 9.6, "alpha": 0.3}}
```

## Lines (map-anchored polylines; `path` as in 135; a parallel without from/to spans the camera view at t)
### 37 `line_drawn_border` — a red line drawn by a tool sticker riding its tip
Red #E5322B 6 px, round caps, map-anchored wobble, soft dark shadow; the hand_pencil sticker (tip at (0.175, 0.845)
of the sprite) rides the tip with a +-2 px writing jitter, pops in over 0.18 s, lifts off + fades 0.15 s after the
end; on `until` the line LIFTS (shadow separates ~15 px) and fades.
Fields: `path`, `dur` 1.05, `ease` 'linear', `color`, `width_px` 6, `wobble_px` 1.2, `shadow` true, `tool`
'hand_pencil' | slug | png path | null, `tool_px` 150, `tool_tip` [.175, .845], `tool_in` 'pop' | 'none' (an arc
handed it over), `tool_out` .15, `until`, `lift_dur` .35, `out` .3, `layer` 42, `sfx` 'PENCIL'.
```json
{"t": 14.05, "device": "line_drawn_border", "path": {"parallel": 38, "from": 124.6, "to": 129.5}, "dur": 1.05,
 "tool_in": "none", "until": 16.55}
```
### 35 `line_rift` — the line tears into a jagged black band with a red-orange glowing rim
Phase 1 (`draw`): thin glowing red line W->E over `draw_dur`; phase 2: the tear front runs along the line over
`tear_dur`, each point opens in 0.12 s with an overshoot to the 24 px band (core #1F1209, rim #FF4A1A + glow).
Fields: `path`, `draw` true | false (the line already exists), `draw_dur` .8, `tear_dur` .15, `width_px` 24, `jag_px` 4,
`core`, `rim`, `glow_px` 10, `thin_px` 3, `until`, `out` .3, `layer` 44, `sfx` 'RUMBLE'.
```json
{"t": 16.55, "device": "line_rift", "path": {"parallel": 38, "from": 124.6, "to": 129.5}, "draw": false, "tear_dur": 0.6, "until": 20.3}
```

## Depth (2.5D, oblique screen-space shear: the block's top moves straight UP on screen under any roll)
### 39 `depth_extrude` — country becomes a block (+ attach point for a numeral)
Rise outExpo-like (50 % at 1/6 of `dur`) to +2 %, settle back 0.2 s; walls = stacked copies every 2 px, SMOOTH
gradient from the wall colour (#E0B400 yellow, #8B1A0A red, else fill x.92) at the top to x.42 at the base (no
banding unless `banding` > 0); flat top + white 2.5 px rim (fades in over the first 10 px of rise); white member
borders on a group's top. The block's FOOTPRINT is the region smoothed at the scale it is seen (fitted at
`scale_t`): bays narrower than ~2x`close_px` fill in, coastal islets merge into the mainland, blobs below
`min_island_pct` % of the area (or `min_island_px` px^2) are dropped and stay as flat map fill (like Alaska beside
the ref x8 block). The region's map-level white outline fades out over the first 20 px of rise (no white scribbles
on islands at the wall base). Retract at `until` (ease-in, no bounce), then the flat map fill fades.
Heights symbolic: x8 19 %H, +1/4 9 %H, trio 4-5 %H, loser slab 1-3 %H.
Fields: `target`, `role`|`color`, `height_pct` 19 | `height_px`, `dur` .9, `settle` .02, `ease` (opt), `rim_px` 2.5,
`wall` / `wall_base` (opt hex), `flat_fill` true, `fill_alpha` 1, `inner` true, `until`, `retract` .3, `fill_out` .3,
`id` (anchor id), `layer` 30, `sfx` 'WHOOSH' (+ THUD at 45 %), outline: `close_px` 5, `smooth_px` 1.5,
`simplify_px` .8, `min_island_pct` 1.5, `min_island_px` 0, `scale_t` t+dur, `banding` 0, `outline_keep` false.
```json
{"t": 2.5, "device": "depth_extrude", "target": "KOR", "role": "a", "height_pct": 19, "until": 5.3, "id": "south"}
```
Numeral beside it: read `ctx.scene.userData.anchors.south.right` (x, y of the top face's right side).
### 40 `depth_sink_fraction` — block drops to a fraction, leaving a translucent GHOST of its old top
`rise_t` (opt) raises the block 0 -> `from` first (same curve as #39); at `t` it drops to `to` (inOutCubic `dur`,
3 % settle). Negative `to_px` = SINK below the map (pit walls #3E0A05 -> #5A120A, rim at map level).
GHOST (ref HALF 360.0): the old top face stays at the old height as a translucent cream SHEET (`ghost_alpha` .25, over
the sunk block and the map behind it) + white dashed outline (2 px, 10/8) + dashed vertical edges at the silhouette's
left/right extremes down to the new top; grows in over 60 % of `dur`. Same smoothed footprint as #39.
Fields: `target`, `role`|`color`, `from_pct` 6 | `from_px`, `to_pct` 1 | `fraction` | `to_px`, `rise_t`, `dur` .35,
`ease`, `settle` .03, `ghost` true, `ghost_color` '#fff3d6', `ghost_alpha` .25, `dash` [10, 8], `rim_px`,
`flat_fill` true, `until`, `retract` .3, `id`, `layer` 30, outline fields as #39 (`scale_t` default t),
`sfx` 'WHOOSH' (+ THUD) - logged at the rise (rise_t - .1 / + .4) and at the drop (t - .1 / t + dur).
```json
{"t": 33.04, "device": "depth_sink_fraction", "target": "PRK", "role": "b", "rise_t": 31.68, "from_pct": 6, "to_pct": 1, "until": 36.0}
```
### 41 `depth_arc_shadow` — something flies on a 3D arc with a separate straight ground shadow
Arc lifted on screen (apex 25 % of the chord, cap 12 %H; N-S chords bow sideways). Ground shadow = soft thin line
(black 25 %, 6 px, blur 3) that leaves the chord toward the lower right in proportion to the lift, so it MEETS the arc
at both ends (ref 21.8) and never runs as a parallel 'second border'; drawn up to the head; it DIES with the landing
(`shadow_out` .12 s). Trail white tube 5 px + glow (or 'cream' 3.5 px); head = dot | sticker (with its own shadow);
landing ring; the tail chases the head after landing (hand-over: at once, 0.2 s, trail fading out over 0.2 s).
Fields: `from` {lon,lat} | {screen:[x,y]} | 'edge:north'|'edge:east'|'edge:south'|'edge:west', `to` {lon,lat},
`dur` .7, `ease` 'inOutSine', `apex` .25, `max_lift_pct` 12, `line` 'tube'|'cream'|false, `tube_px` 5,
`head` 'dot' | {icon, px 110, anchor [.5,.6], spin 0} | null, `shadow_alpha` .25, `shadow_px` 6, `shadow_blur` 3,
`shadow_lift` .35, `shadow_out` .12, `ring` '#hex'|false, `hand_over` true (sticker vanishes at landing: the receiving
device takes over) | false + `hold` s, `tail` .35 (hand-over .2), `tail_delay` .15 (hand-over 0), `trail_out` (s;
hand-over .2), `layer` 70, `sfx` 'WHOOSH' (t-0.15), `land_sfx` 'DING'.
```json
{"t": 13.36, "device": "depth_arc_shadow", "from": "edge:east", "to": {"lon": 124.9, "lat": 38.0}, "dur": 0.6,
 "head": {"icon": "hand_pencil", "px": 150, "anchor": [0.175, 0.845]}, "ring": false}
```
(Hand-over to line_drawn_border: same icon, px and anchor, `tool_in: "none"`, its t = the arc's landing.)

## 3D terrain look (map.js LOOK; override per film in `world.look`, keys with or without the u prefix)
The plunge (#12, camtext's camera) now reads as real 3D: zoom-aware exaggeration `exag x clamp((span_km / exagRefKm)^
exagSpanK, 1, exagGainMax)` tapered back to 1 over `exagFadeKm` [250, 700] (defaults 80 / 0.8 / 2.5: a 200 km hold
gets exag 3 -> ~6.2; heightAt() follows, so stickers stay on the surface), massif shading (`uRelief3DCoarseKm` 2.4 +
`uFine3D` .2 of the fine erosion), heightfield cast shadows (`uCast3D` .85, `uCastDark` .62, `uCastTanK` .75,
`uCast3DSoft` .45, `uCastStepKm` 1.2), haze `uHazeAmt` .5 from `hazeStartK` .85 x the camera distance (`hazeRangeK`
.9; sepia haze `uSHaze` #eadcbf), borders fade in 3D (`uBorder3D` 0). Timeline `terrain.exag` stays the physical
number (3 = reference); a Potosi-like 120 km plunge gets x1.4.

## Tests / proof
dev/mapdepth: tests.py (test timelines), mh.py (one-Chromium strip renderer), compare.py -> out/cmp_<device>.jpg
(reference 5 frames on top, TERRA below), demo.mp4 + demo_sheet.jpg (6 s, only these devices, Korea pack).
