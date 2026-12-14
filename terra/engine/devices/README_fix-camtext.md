# README_fix-camtext — engine-level fields added by the fix-camtext pass (2026-10-10)

No new devices. The camtext devices and their fields are documented in README_camtext.md (updated). This file lists the
fields every beat / device can now use and what changed under the hood, so the director and other builders know them.

## Beat fields usable on ANY device
| field | default | effect |
|---|---|---|
| `space` | by device: `'screen'` for text_why_card, text_slam_headline, counter_jitter_year, hud_inventory, ledger_quill, tr_timetravel_ring, tr_flash_wash, skinwipe, and text_pill / text_numeral_3d / text_handwriting without a map `at`; `'map'` for everything else | `'screen'`: the device is evaluated at the FRAME time in every shutter sub-frame -> drawn once, crisp, never motion-blurred (HUD, cards, headlines, counters). `'map'`: evaluated at the sub-frame time (gets motion blur). |
| `carry` (camera beats) | true (false for `cut`, `tr_cloud_opener`, legacy shots) | the move inherits the previous camera velocity (C1 continuity); `false` = start from rest |
| `drift` / `drift_delay` (camera beats) | idle drift on | `drift:false` = no idle drift for this entry; `drift:{zoom:0.01, roll:-1.2}` = fixed rates |

## Device API additions (engine/core.js, engine/shutter.js, engine/post.js)
- `update(t, f)`: `f.tf` = the video frame's centre time (sub-frames of one frame share it). Screen devices already get
  `t = tf`. A device object may return `space: 'screen' | 'map'` to classify itself.
- update(t) is called SEVERAL times per frame at slightly different t (motion probe at shutter open/close, temporal layer
  samples, the final pass) - it must stay a pure function of t (contract unchanged; anything cached by t is fine).
- Motion blur of things that move on their own: automatic. The probe measures GL sticker quads (uniforms uPos/uSize/
  uPivot/uRot), sprites/meshes (projected origin) and drawImage calls on full-frame map-layer canvases; if the fastest
  moves > 2 px per sample after removing the camera's rigid map motion, the non-map layers get K = ceil(px / 2 / shutter)
  (<= 12) temporal samples per sub-frame, averaged in half float and composited over the camera-blurred map.
- post params: `map_blur_only:true` = camera velocity blur + `defocus` hit the MAP only; stickers / characters on it keep
  only their own motion (rack-focus variant, STYLE_BIBLE 5g). Used by tr_crash_zoom_skin. `motion_blur` (0..1) scales
  the velocity blur (and, with map_blur_only, the sample span of the layers).
- Layer classes for the separated path: renderOrder <= -10 = map; renderOrder >= 1e5 or multiply-type blending
  (DstColor / Multiply) = 'top' (composited after the samples, e.g. the parchment); everything else = layers.
- Diagnostics: `window.__lastSamples` (K of the last renderFrame), `window.__probe.last` ({res px, who, sep, mb}).
- renderFrame(t, opts): opts `{jitter, shutter, angle, frame_t, samples}`; render.py today passes only `jitter` and core
  infers shutter 3 + frame_t = round(t*fps)/fps (exactly what render.py does).

## Sounds
- tr_crash_zoom_skin: whoosh start = t + (velocity-peak fraction of its ease, 0.48 for 'crash') * dur - `sfx_anchor`
  (0.22 s = the kit whoosh's start-to-peak), so the mix peak lands on the rush.

## Example beats
```json
{"t": 5.3, "device": "tr_crash_zoom_skin", "to": {"lon": 127.3, "lat": 39.5}, "zoom": 2.5, "dur": 1.15, "roll_by": 2}
{"t": 20.3, "device": "tr_terrain_plunge", "target": {"lon": 127.1, "lat": 40.6}, "span_km": 200, "hold": 1.4, "orbit": -8, "creep": 1.14}
{"t": 1.0, "device": "cam_slow_push", "zoom": 1.12, "dur": 4.3, "ease": "linear", "ramp": [0.35, 0.25]}
{"t": 12.0, "device": "text_pill", "text": "[92 %] OF THE POWER", "space": "screen"}
```
