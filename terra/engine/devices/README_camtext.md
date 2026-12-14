# README_camtext — camera moves, transitions, text + widgets (builder: camtext)

Everything here is a **beat** `{ "t": <s>, "device": "<id>", ... }` in `timeline.beats` (camera moves may also go in
`tracks.camera` as `{t, move:'<id>', ...}`, moods in `tracks.mood` as `{t, mood}`). Times are absolute seconds. Screen
positions are logical 1920x1080 px (y down). `at` = `{lon, lat}` (the item follows the map, never rolls). Every device
takes `sfx: false` (mute) or `sfx: '<kit name>'` + `db`. Sound names = assets/sfx kit: ding shimmer air whoosh thud riser
comedy pop ticks chime pencil paper stamp rip. Exits: `until` = start of the exit (default: the item stays).

## How the camera works (engine/camera.js)
- ONE camera entry is active at a time; each starts from the exact state the previous one had at its `t` (no jumps).
  Target = `to: {lon, lat, span_km, roll, pitch}` (absolute; `span_km` = frame width at the target; `roll` deg, + = map
  turns counter-clockwise) and/or relative helpers `zoom` (2 = twice as close, 0.3 = pull back), `roll_by` (deg),
  `pan: [fx, fy]` (frame widths, screen axes, +y = up). Omitted fields keep the current value.
- The FIRST camera beat should be `cut` or `tr_cloud_opener` with a full `to`.
- Idle drift (#01) is always on under every hold (zoom 0.8-1.4 %/s, roll 1.1-1.7 deg/s + a small 0.25-0.45 deg wobble,
  faint pan; ramps in with a 0.4 s time constant after every move). Roll keeps its direction from entry to entry and
  turns back toward north only past +-9 deg; zoom alternates per entry except where the roll turns (they never reverse
  together = never a visible stop). Measured on the ref's quietest holds (roll 1.1-1.8 deg/s); the frame-diff floor in a
  hold is ~0.8 (ref 0.8-1.0). Land moves 0-0.5 s BEFORE the place name; roll every reposition 5-25 deg, alternating sign.
- Velocity continuity: every entry inherits the previous entry's velocity (carry v*tau*exp(-tau/0.18 s), back to 0 by
  ~1 s, so targets are still met exactly) - no velocity steps between moves. Off for `cut`, the opener, legacy shots and
  any entry with `carry: false`.
- Motion blur is automatic: the map gets velocity blur in the post pass (flat map); stickers / characters / arcs that move
  ON THEIR OWN get extra temporal samples (engine/shutter.js) = one smooth smear, never strobe copies. Screen-space
  devices (this file's HUD/cards/headlines/counters/time-travel kit/flash) are drawn ONCE at the frame time = always crisp
  (ref hourglass flip, WHY exit). Any beat may force it with `"space": "screen"` or `"space": "map"`.
  3D moves use radial blur from their own device.

| id | what | fields (defaults) | sound |
|---|---|---|---|
| `cut` / `hold` | jump / hold (new drift seed) | `to` | - |
| `cam_idle_drift` (#01) | change drift from t | `zoom:[.008,.014]` (fraction/s range), `roll:[1.1,1.7]` (deg/s), `wobble:[.25,.45]` (deg), `period:[4,6]`, `pan:[.002,.005]` (frame widths/s), `home:6` (+3 hysteresis), `off:true`; per entry: `drift:{zoom, roll}` / `drift:false`, `drift_delay` | - |
| `cam_reposition` (#02) | workhorse move, zoom x0.5-2.5 + roll 5-25 | `dur:1.0` (0.6-1.5), `ease:'reposition'` (softOutQuad, 50 % at 0.33), `ease_pan:'settle'`, `tail:0.8*dur` (pan/roll settle) | whoosh -10 dB at t-0.15 if zoom > x1.5 or pan > 0.4 fw |
| `cam_big_pullback` (#03) | context reveal | `zoom:0.3`, `dur:3.0` (2.5-3.7), `ease:'pullback'` (outQuart, 50 % at 0.16; `'inOutSine'` for the finale) | whoosh t-0.15 |
| `cam_slow_push` (#04) | creep | `zoom:1.3`, `dur:2.0`, `ease:'linear'` (= linear with soft velocity ramps), `ramp:[0.35, 0.25]` (s in / out; `false` = hard linear), `windup:true` (creep +11 %, back -12 %, push) | - |
| `cam_whip` (#05) | whip in/out + map defocus | `zoom:2.5` (in 1.8-5 / out 0.15-0.55), `roll_by`, `dur:1.0`, `anticipation:0.12`, `split:0.3`, `defocus:14` (sigma px), `sfx_anchor:0.22` | whoosh peak on the rush (logged at t + anticipation + split*(dur-anticipation) - 0.22) |
| `cam_hop` (#06) | far fly-to: out then in, one pan | `to`, `dur:2.2`, `split:0.3`, `out:0.8` (min zoom-out) | whoosh t-0.15 |
| `cam_punch_kick` (#07) | additive kick | `amount:0.07`, `in:0.1`, `hold:0.6`, `out:0.35`, `roll:0` (4.5 = shudder), `at` (zoom toward) | rides the impact's sound |
| `cam_counter_lock` (#09) | freeze the drift | `dur:3`, `ramp:0.2` (also for 0.1-0.3 s "breaths") | - |
| `cam_dutch_roll` (#161) | dramatic roll, once per film | `roll_by:-14.4`, `zoom:1.12`, `dur:2.4` | - |

```json
{"t": 8.07, "device": "cam_reposition", "dur": 1.0, "zoom": 1.6, "roll_by": -14, "to": {"lon": 127.4, "lat": 38.1}}
{"t": 16.45, "device": "cam_punch_kick", "amount": 0.07, "at": {"lon": 127.5, "lat": 38.0}}
{"t": 27.12, "device": "cam_whip", "zoom": 1.6, "roll_by": -12, "dur": 0.65, "to": {"lon": 127.8, "lat": 35.9}}
{"t": 30.24, "device": "cam_big_pullback", "zoom": 0.4, "dur": 2.6}
```

## Transitions (§T) and mood
| id | what | fields (defaults) | sound |
|---|---|---|---|
| `tr_cloud_opener` (#10) | frame 0: descend through a cumulus bank onto the finished map (clouds x1.2 opaque 0-0.33 s, translucent + blur to 0.57, haze 0.42 -> 0 by 0.9; idle drift ramps in under the haze so the map is already moving when it comes clean - no freeze) | `to` (the opening framing), `dur:0.93` (0.5 = "cloud wipe"), `drift_delay:0.5`, `clouds:7`, `haze:0.42` | air -2 dB at t |
| `tr_crash_zoom_skin` (#11) | crash zoom x5.5 / 1.15 s, peaky velocity (48 %), fills fade out inside the blur (40-65 %); SOFT map-only blur at the peak (defocus bell + velocity blur x0.55) - characters / stickers on the map stay readable (rack focus) | `to` (lon/lat), `zoom:5.5`, `dur:1.15`, `roll_by:2`, `fade:[0.4,0.65]`, `defocus:2.2` (sigma px), `motion_blur:0.55`, `map_only:true`, `sfx_anchor:0.22` | whoosh logged so its PEAK lands on the velocity peak (t + 0.48 dur - 0.22) |
| `tr_terrain_plunge` (#12) | 2D -> 3D dive (pitch 0->54, x22, yaw -14, exag 0->3; log zoom ramps, plateaus and BRAKES over the last 38 %), live hold (orbit + creep ramp in over the braking and out over the rise start - never stops dead), RISE back to the exact 2D framing | `target:{lon,lat}`, `exag:3`, `pitch:54`, `yaw:-14`, `zoom:22` or `span_km:120`, `dive:1.2`, `hold:1.2`, `orbit:-8` (deg/s, ref ~-10), `creep:1.14` (zoom per 1.2 s of hold, ref +13 %/s), `hold_in:0.42`, `hold_out:0.3`, `rise:0.85`, `freeze:0.2`, `blur:1` | air at t-0.15 and at the rise |
| `tr_timetravel_ring` (#13) | FULL backward kit: hourglass top-left (pop, flip, wobble), single scanlines every 69.7 px, counter 0->N + YEARS AGO pill + orange comet, camera pull-out x0.30, orange ring #E69443 from the subject's screen point, grey then sepia inside the ring | `at` (ring centre), `to:'sepia'`, `zoom:0.3` / `pull:false`, `pull_delay:0.23`, `ring_delay:0.33`, `ring_dur:0.67`, `counter:{from:0,to:N,land:<abs t>,until}`, `pill:'YEARS AGO'`, `hourglass:true`, `scanlines:true`, `scanlines_until:t+2.2`, `warm:null` (1 = the '1700' parchment grade), `until` (hourglass leaves) | whoosh t+0.1, riser t, ding on the pill |
| `tr_flash_wash` (#14) | back to the present: 1-2 frames of 45 % white over EVERYTHING, sat halves, then sepia -> colour in 0.33 s through grey, +8 L overshoot frame | `to:'colour'`, `from:'sepia'`, `frames:1`, `white:0.45`, `cross:0.33`, `overshoot:true`; optional camera: `zoom`/`to` + `dur:2.6` (rides a pull-back) | shimmer t+0.02 |
| `amb_vignette_mood` (#101) | mood track: corners first 0.4 s, centre follows 0.2-0.8 s; holds until `until` or the next mood beat | `mood:'tense'` (or grim, dark, spotlight, normal), `in:0.4`, `out:0.4`, spotlight: `at`/`x,y`, `r:260`, `amt:0.35` | - |

Timing rules: the time-travel beat `t` = the hourglass pop ≈ 0.25 s before the "years ago" phrase starts; set
`counter.land` on the spoken number (±0.1 s). Give every historic HUD item (`ledger_quill`, pills, hourglass `until`)
`until` = the flash-wash `t` and `out: 0.03` so it vanishes on the flash frame. Fill beats that the crash zoom must
remove need `until <= t + 0.65*dur` (the crash fades all region fills over 40-65 % of its time, then lets go).

```json
{"t": 0.0, "device": "tr_cloud_opener", "to": {"lon": 127.7, "lat": 38.0, "span_km": 850, "roll": -6}}
{"t": 5.3, "device": "tr_crash_zoom_skin", "to": {"lon": 127.3, "lat": 38.2}, "zoom": 2.7}
{"t": 20.3, "device": "tr_terrain_plunge", "target": {"lon": 127.0, "lat": 40.6}, "exag": 3, "hold": 1.2}
{"t": 7.62, "device": "tr_timetravel_ring", "at": {"lon": 127.6, "lat": 38.0}, "zoom": 0.3,
 "counter": {"from": 0, "to": 80, "land": 8.45, "until": 11.5}, "pill": "YEARS AGO", "until": 11.5}
{"t": 30.24, "device": "tr_flash_wash", "zoom": 0.4, "dur": 2.6}
{"t": 14.2, "device": "amb_vignette_mood", "mood": "tense"}   {"t": 17.4, "device": "amb_vignette_mood", "mood": "normal"}
```

## Text + widgets (overlay canvas, screen space, never rolled; §X §W)
| id | what | fields (defaults) | sound |
|---|---|---|---|
| `text_slam_headline` (#72) | white Montserrat Black caps, 6 px grey bevel, drop shadow, mood halo; slam-drop -200/-90/-30/+16/+36/+40/+32/+20/+8/0 px per frame; grows 5.5 %/s; flick-up exit | `text`, `until`, `cap:100` (9.3 % H), `x:960`, `y:166`, `halo:'amber'` (orange, purple, red, none, rgba), `variant:'drop'` / `'blur_in'` (lightning slam), `grow:0.055`, `rise:15`, `rot:0` | thud t+0.1 |
| `text_why_card` (#73) | black card, 6 px white border + lip, "WHY" + red-orange "?", -3 deg; slam-drop (rot -7 -> -3); exit (ref 41.10-41.27) = ONE clean card sliding right +40/+115/+210/+320 px, scale -> 0.73, alpha -> 0.55 over 4 f, gone on the 5th | `text:'WHY'`, `mark:'?'`, `cap:104`, `x:962`, `y:150`, `rot:-3`, `entry:'drop'` / `'stamp'`, `until`, `exit:'slide'` / `'fade'` | thud t+0.08, whoosh at exit |
| `text_label_typeon` (#74) | map label, ExtraBold white (yellow hot spot / cream peoples), 2 px bevel, letters 15/s each blurred 6 px -> sharp in 3 f; optional flag chip pops 0.15 s earlier | `text`, `at`, `caps:false` (true -> +0.05 em), `cap:38`, `color:'white'` (yellow, cream, #hex), `rate:15` (25 route labels), `flag:'kr'` (assets/flags), `chip:'hero'` / `'small'`, `chip_lead:0.15`, `dx`, `dy`, `until`, `out:0.2` | silent |
| `text_numeral_3d` (#76) | flat #FDD040 face + 6 px stacked extrusion, soft shadow, no outline, cap 96 px; slam 2.0x -> 1.0 in 4 f; count-ups swap every 2 f | `text:'×30'` or `count:{from,to,prefix:'×',suffix,dur:0.6,delay,decimals}`, `at` (+`dx`,`dy`) or `x:1450`,`y:300`, `cap:96`, `variant:'yellow'` (red, white, ice), `unit`, `kicker`, `entry:'slam'` (slide, spin), `until`, `out:0.2`, `rot` | ding t+0.05 |
| `text_pill` (#77) | navy pill, 4 px team rim, white ExtraBold caps, `[keyword]` yellow 1.35x; ghost entry 1.15x α.35 -> 1 in 2 f | `text:'ALMOST [×5]'`, `rim:'gold'` (red, grey, #hex; A=gold, B=red), `cap:29` (22 small tags), default slot = verdict bottom-centre (960, 972), or `at` (+`dx`, `dy:-40`) or `x`,`y`, `rot:0` (-2..-4 ok), `entry:'ghost'` (pop, slide), `swap:[{t,text}]` (0.2 s cross-fade), `until`, `out:0.2` | ding t+0.05 (and per swap) |
| `counter_jitter_year` (#80) | big white bevelled number, value per frame v=1-(1-x)^2.5, seeded ±0.55 cap jitter + vertical blur + trailing ghost while counting, snaps sharp; orange comet streak; optional pill under it | `from:0`, `to`, `dur:1.0`, `x:960`, `y:285`, `cap:80`, `prefix`, `suffix`, `pill:'YEARS AGO'`, `pill_t` (land-0.33), `pill_rim`, `streak:true`, `until`, `out:0.2` | ticks at t, ding on the pill |
| `text_handwriting` (#78) | Caveat Bold written L->R 0.17 s/char with a white quill on the tip; strike / grey / underline | `text`, `x`,`y` or `at`, `px:66`, `color:'#2A1F18'` (answer: '#F6CD2E'), `per:0.17`, `quill:true`, `strike:t`, `grey_t:t`, `underline:{t,color}`, `rot`, `until` | pencil t-0.05 |
| `ledger_quill` (#84) | open leather book top-left (330x210 at 80,70), ghost entry 1.1x -5 deg in 0.25 s, previous date grey on the left page, quill writes the new one on the right; switches the parchment overlay on (map.setPaper) | `write:'1945'`, `write_t:t+0.35`, `left:'1700'`, `lines:[{text,t,page:'left'/'right',underline,strike,grey_t}]`, `underline:{t,color:'#F4DE6B'}` (team B '#F94727'), `x:80`,`y:70`,`w:330`,`h:210`, `paper:true`, `until`, `out:0.2` | pencil per written line |
| `hud_inventory` (#79) | two slate discs top-right (1722/1832, 80), subject token (silver ball or library icon) + yellow "?"; drop/squash, pulses, red slash, exit up | `q:t` ("?" ghost-pops; default = beat t), `subject_t`, `subject:'silver'` or icon slug (`coal_pile`), `pulses:[t]`, `slash_subject:t`, `slash_q:t`, `exit:t`; dims with the mood (post hud_dim) | pop on q/subject, chime on slashes, whoosh on exit |

```json
{"t": 6.78, "device": "text_slam_headline", "text": "STRANGE", "halo": "amber", "until": 7.62}
{"t": 33.40, "device": "text_why_card", "until": 34.2}
{"t": 34.45, "device": "hud_inventory", "q": 34.45, "subject_t": 35.2, "subject": "coal_pile"}
{"t": 0.6, "device": "text_label_typeon", "text": "South Korea", "caps": true, "at": {"lon": 127.9, "lat": 36.4}, "flag": "kr", "until": 5.3}
{"t": 3.05, "device": "text_numeral_3d", "text": "×30", "x": 1470, "y": 610, "until": 5.3}
{"t": 23.95, "device": "text_pill", "text": "[ALMOST ALL]", "rim": "gold", "until": 27.1}
{"t": 7.75, "device": "counter_jitter_year", "from": 0, "to": 80, "dur": 0.7, "pill": "YEARS AGO", "until": 11.5}
{"t": 11.6, "device": "ledger_quill", "write": "1945", "write_t": 11.75, "until": 30.24, "out": 0.03}
```
Shared code for other builders: `engine/lib/textkit.js` (glyphSprite bevel/extrusion/halo text, pillSprite, flagChipSprite,
blurY, opaqueBox/drawBoxed) and `engine/lib/handwriting.js` (drawHand, quillSprite).
