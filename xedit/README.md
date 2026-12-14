# XCOMP — the 2.5D documentary compositor (Frontier `xedit/`)

One Canvas2D engine that rebuilds the X-reference edits (r06 first: a 26.8 s photo-diorama biography with zero cuts)
and that a director / the AI style generator drives with compact JSON **skills**. Spec: `~/frontier_refs/xedit/ENGINE.md`.
Every frame is a pure function of `t` (kits.py renders 3 sub-frames per output frame for motion blur).

```
js/core.js          the engine (camera, layers, textures + blur levels, text, shapes, particles, masks, post)
js/skills_r06.js    the 20 r06 skills (+ camera_drift)       — one skills_<ref>.js per reference family
kit.json            kit manifest template (fonts, palette)   — bundled to build/kit.json
xcomp.py            bundle · register · scene · validate · stills · compare · render · registry (+ CLI)
registry.json       GENERATED: what the director / autostyle read (do not edit — `python3 -m xedit.xcomp registry`)
test/               test_xcomp.py, r06_demo.json (27 s, placeholder assets in test/assets/)
build/              generated bundle + caches (data URIs, face boxes)
```

## Run (from `~/Desktop/Frontier`)
```
python3 -m xedit.xcomp validate xedit/test/r06_demo.json
python3 -m xedit.xcomp stills   xedit/test/r06_demo.json OUT.jpg [t …]      # ≤ 24 times, ONE browser, prints ms/frame
python3 -m xedit.xcomp compare  xedit/test/r06_demo.json REF.mp4 OUT.jpg [t …]   # reference | XCOMP side by side
/usr/bin/python3 ~/pharos3d/gpurun.py xedit-build nice -n 10 python3 -m xedit.xcomp render SPEC OUT.mp4   # full renders: lock!
python3 -m xedit.xcomp registry
python3 -m unittest xedit.test.test_xcomp -v
```
`render` writes `<out>.sfx.json` (the skills' sound cues) and keeps its frames in `~/frontier_refs/xedit/work/engine/tmp`
(`XEDIT_WORK`), never /tmp. From Python: `from xedit import xcomp; xcomp.render(spec, out)`; the kit is registered
with `kits.register_gen_kit` (no edit of kits.py), so `kits.render("xedit", [(xcomp.scene(spec), out)])` works too.

## Spec (what an author / the director writes)
```json
{"duration": 27.0, "seed": 7,
 "images": {"subj_a": {"src": "assets/a_cut.png", "person": true}, "mansion": "~/pics/mansion.jpg",
            "poster": {"src": "poster.jpg", "max": 1200}},
 "camera": [{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1}],
 "camera_drift": {"d": 0, "x": 0, "y": 0},
 "dof": {"focus_z": 1, "strength": 10, "max": 32},
 "timeline": [{"skill": "diorama_scene", "t": 0, "dur": 2, "plate": "prison", "subject": "subj_a", "grade": "red_alert"},
              {"skill": "glow_serif_title", "t": 0.05, "text": "After 6 Months"}],
 "layers": [ /* raw layers beside the skills (hand-built moments) */ ],
 "post": {"grade": [{"t": 0, "preset": "none"}], "vignette": 0.32, "grain": 0.045, "bloom": 0.22, "letterbox": 0}}
```
* `images`: a path (relative to the spec, `~` ok) or `{src, max (px, long side), person (detect the face), face: {box, lm}}`.
  xcomp.scene() embeds them as data URIs at that size (JPEG; WebP with alpha for cut-outs), adds `image_info`
  `{w, h, alpha, bbox}` and `faces` (YuNet box + 5 landmarks, in image fractions). Cut-outs = PNG with alpha
  (`photofx.cutout`).
* `timeline`: `{skill, t, dur?, …params}` — anything a skill's `params` names (registry.json lists them with defaults).
  Nodes expand in time order; a node may take over the world the earlier ones built (it ends their layers).
* Keys: `[[t, v, ease?], …]` (the ease shapes the segment that ENDS on the key). Eases: smooth (smoothstep: the default,
  use it for whole-frame moves), smoother, linear, inOut/out/in Quad/Cubic/Quart, outQuint, outExpo, inExpo, outBack,
  inOutSine, outSine, hold, step:N (held frames at N fps). inOutCubic peaks at 3x the average speed: never for camera moves.

## World and camera
World units = px on the focal plane. A layer at depth `z` projects with `scale = zoom·F/(F·z − d)`, F = 1000:
`screen = (W/2 + sx, H/2 + sy) + R(rot)·(P − cam.xy)·scale`. Camera fields: `x, y` (truck, real parallax), `d` (dolly,
+ = forward), `zoom`, `rot` (roll), `sx, sy` (pan/tilt in screen px: every depth moves together — a tilt has no parallax).
Skills return camera MOVES `{t, dur, ease, dx|dy|dd|drot|dsx|dsy (relative), x|y|d|… (absolute), zmul}`; a move is
spliced per field (later skills win).
* `at: [u, v]` + `at_t`: the layer's anchor lands on that screen fraction at `at_t`; it then lives in the world. Its `z`
  is relative to the camera dolly at `at_t` ("scale 1/z on arrival"), so a late layer is never huge because the camera
  pushed in for 20 s. DOF uses the distance from the camera: blur = strength·|z − d/F − focus| (× `dof_k`), max 32 px.
* `fit: "cover"` sizes a plate so it covers the frame for its whole camera path (`cover_from` … out, +4 %).
* `same_pos: id` (same place and depth as another layer), `align_to: {layer, mode: "face"}` (eyes onto its eyes, same
  face width; a bust cut off at the bottom grows until it leaves the frame), `depth_of: id, dz` (sort right in front of
  / behind it; `depth_out` = end with it), `order` (draw bucket: 0 world, 0.5 incoming world, 1 entrances, 2 text).

## Layers
Shared: `id, kind, z, in, out, fade_in, fade_out, x, y | at, at_t, anchor, scale, rot, op, blend, keys{}, mask, blur,
dof, dof_k, shadow, glow, border, filter{bright, sat, contrast, hue, sepia, gray}, grade (static preset or {b,c,s,…}
baked into the texture), shift [sx, sy], wobble {x, y, rot, hz}, flip, tags[], space ("screen"), order, keep`.
Keyable: `x y dx dy z scale rot op blur shx shy glow_a shadow_a bright sat contrast hue sepia gray progress`.

| kind | own fields |
|---|---|
| image | `src, w | h | fit (cover/contain), crop [x0,y0,x1,y1], focus, border {px, color, radius}`, `shadow {type: contact|drop, dx, dy, blur, alpha}`, `glow {color, px, alpha, spread, mode}` |
| procedural | `gen` + its fields — bars, strip, document, globe_icon, paper (map:true), tree (style tree|trunk, leaves 0..1), stamp, tape, gradient, silhouette |
| text | `text | lines[], font, weight, size, color, align, tracking, leading, indent[], caps, glow, shadow, stroke, reveal {mode: word_blur|word_fade|word_rise|letter_fade|letter_cascade|typewriter|slam|stamp|count, t0, per, dur, blur, rise, dx, scale, streak, line_per, from/to/prefix/suffix (count)}, exit {mode: fade|blur|up|down|letters, t0, dur}, highlight {color, t0, dur, from, to}, glint {pos, alpha}` |
| rect line circle path arrow zigzag route redact | `w, h, pts, d, fill, stroke, lw, radius, dash, rough, marker, draw {t0, dur, ease}, head` |
| group | `children[]` — shares op and MASK (`isolate` for a blend) |
| particles | `type: leaves|dust|embers|snow|ash|sparks|paper|bokeh, n, depth [z0,z1], speed, dir, sway, size, colors, alpha_range, area (all|edges|top|bottom)` — split into depth bands so they fall in front of and behind the subject |
| dots | `follow: id, pts [[fx, fy]] (image fractions), color, size, t0, per, life` (tracking dots on a face) |
| leak / streak / fill | soft additive light · anamorphic flare · full-frame colour (dims: black fill `depth_of` a plate) |
| video | `src` (S.videos id), `vt0, rate` — seeked per frame (frame() returns a promise) |

Masks: `wipe {dir: up|down|left|right|angle, t0, dur, ease, feather, from, to, edge {px, color, alpha, glow}, hard}`
(feather ≤ 12 px or `hard` = a clip path: free), `iris {cx, cy, r (keys), feather}`, `rect {x, y, w, h}`, `alpha {src, luma}`,
`invert`. Post: `grade` keys `{t, preset, amt, dur}` crossfade presets (none, red_alert, dusk_gold, teal_past, dim, cold_blue,
green_money, sepia_archive, bw_contrast, night_blue, warm_film — a preset is a small JSON: `PRESET.x = {b, c, s, sep, gray,
hue, wash: [[colour, alpha, blend]]}`), `bloom` (1/8 canvas), `vignette`, `grain`, `letterbox`, `black`, `white` (numbers or keys).

## Writing a skill
```js
SK.my_skill = {
  family: 'transition', dur: 0.6, inputs: ['backplate:B'], doc: 'one line: what it looks like',
  params: {plate_b: 'plate_b', dir: 'up'},                // every knob with its default (→ registry.json)
  example: {skill: 'my_skill', t: 3.0, plate_b: 'palace'},
  expand(n, E) {                                          // n = params ⊕ node (t, dur, id …)
    const A = E.find('plate', n.t).pop();                 // read the world the earlier nodes built
    const B = E.plate(n.plate_b, {z: A ? A.z : 2.5});     // helpers: E.plate, E.person(id, {face_y, face_h | h_frac}), E.img
    B.mask = {type: 'wipe', dir: n.dir, t0: n.t, dur: n.dur};
    if (A) E.end(A, n.t + n.dur);                         // E.end, E.endAll(t), E.ramp(L, field, t0, t1, v, ease), E.keys
    return {layers: [B], camera: [], post: {}, sfx: [{t: n.t, sound: 'whoosh', db: -14}]};
  }};
```
No frame state in a skill. Tags in use: plate, subject, occluder, text, title, name, doc, strip, card, prop, fx, grade.
Add the file as `js/skills_<ref>.js`, run `python3 -m xedit.xcomp registry`, add looks_like/use_when to the study's
`skills.json`, and the tests pick it up (every skill must expand with its defaults).

## Performance (this Mac, CPU Chromium, 1920x1080, r06 demo, 24 times)
avg ≈ 33 ms, max ≈ 52 ms per renderFrame (+ flush); post ≈ 16 ms of it (bloom 6.6, grain 6, vignette 3.7).
Adaptive motion blur: kits.render averages 3 sub-frames 1/180 s apart, which shows 3 sharp copies of anything moving
> ~3 px per sub-frame (pans, slide-ins, wipe edges). `render(t)` then draws the frame k ≤ 6 times across its 1/180 s and
averages them (`motion_blur: false` turns it off, `motion_blur_max`, `motion_blur_px` tune it). In the r06 demo 21 % of
sub-frames (the 10 transitions) take 2-6 samples (100-270 ms); the 27 s render takes ≈ 3.6 min (≈ 270 ms per output
frame including kits' screenshots).
Rules that keep it there: never blur at frame time (cached levels; a constant blur = one exact level, one draw), never
ctx.filter a big layer to dim it (use a `fill` with `depth_of`), wipes with a small feather are clips, every cached
canvas is rasterised at build (Chromium records 2D calls and would pay at the first frame), nothing behind an opaque
cover plate is drawn. `XC.profile(t)` in the page lists ms per layer and per post stage.
