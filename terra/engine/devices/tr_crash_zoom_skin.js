// #11 tr_crash_zoom_skin (camtext) — crash zoom + political -> physical swap (T2, ref 2.80-3.95).
// Camera (engine/camera.js MOVES.tr_crash_zoom_skin): x5.5 (measured: hemisphere -> Bolivia region; the old "x2.7" note is
// a blur-truncated SIFT chain), 1.15 s, peaky log-zoom velocity (per-frame 1.009 -> 1.11 -> peak ~1.13 at 48 % -> 1.004),
// +2 deg roll, pan to `to`. This module: the political fills (all region fill/glow/outline/tint rows) cross-fade OUT over
// 40-65 % of the move inside the blur (ref 3.30-3.60) and stay out until the move ends (give the fill beats an
// `until` <= t + 0.65 dur so they do not return); a SOFT blur at the velocity peak that keeps the map legible (ref 3.20-3.37:
// coasts, borders and the coin stack stay readable, lapvar never below ~390 / ~0.55 of the pre-crash frame): a small
// defocus bell (sigma 2.2 px @1080 at the peak) and the camera velocity blur scaled to `motion_blur` (0.55) while the move
// is fast - the old sigma-7 defocus on top of the full 180-degree streaks turned 8 frames into mush (fix-camtext). Both
// hit the MAP only (post map_blur_only; the ref keeps its hero overlay sharp through the crash): characters / stickers
// on the map get just their own velocity blur from the shutter samples. map_only:false = blur everything.
// WHOOSH: logged so the kit file's PEAK (anchor ~0.22 s after its start) lands on the move's velocity peak (48 % of dur),
// not 0.15 s before the move (that peaked ~0.5 s before the rush).
// beat: {t, device:'tr_crash_zoom_skin', to:{lon,lat,span_km?}, zoom:5.5, dur:1.15, roll_by:2, fade:[0.40, 0.65],
//        defocus:2.2 (sigma px at the peak), motion_blur:0.55 (velocity-blur scale while fast), map_only:true, sfx:'whoosh',
//        sfx_anchor:0.22 (s from the whoosh start to its peak)}
import { ROW } from '../map.js';

export function create(beat, ctx) {
  const dur = beat.dur ?? 1.15, [f0, f1] = beat.fade || [0.40, 0.65], peak = beat.defocus ?? 2.2, mb = beat.motion_blur ?? 0.55;
  const ez = x => ctx.ease(beat.ease || 'crash', x);
  let xp = 0.5, vp = -1;                                      // velocity peak of the move's ease (crash: 0.48)
  for (let i = 1; i < 200; i++) { const x = i / 200, v = ez(x + 0.0025) - ez(x - 0.0025); if (v > vp) { vp = v; xp = x; } }
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'whoosh', +(beat.t + xp * dur - (beat.sfx_anchor ?? 0.22)).toFixed(3), beat.db ?? -6);
  const kAt = t => { const x = (t - beat.t) / dur; if (x < f0 || x > 1.0) return 1; if (x >= f1) return 0; const u = (x - f0) / (f1 - f0); return 1 - u * u * (3 - 2 * u); };
  return {
    update(t) {
      const x = (t - beat.t) / dur; if (x < 0 || x > 1) return;
      const p = ctx.post.p, bell = Math.exp(-Math.pow((x - xp) / 0.13, 2));
      p.defocus = Math.max(p.defocus || 0, peak * bell);
      p.motion_blur = Math.min(p.motion_blur ?? 1, 1 - (1 - mb) * Math.min(1, bell * 1.6));
      if (beat.map_only !== false) p.map_blur_only = true;     // rack focus: the character / stickers stay readable
    },
    late(t) {
      const k = kAt(t); if (k >= 1) return;
      const m = ctx.map.raw;
      if (typeof m.setFillMul === 'function') { m.setFillMul(k); return; }
      for (const pk of m.active || []) {                         // workaround until map.setFillMul exists (REQUESTS.md)
        const T = pk.fill; if (!T || !T.data) continue; const W = T.W, D = T.data;
        for (const row of [ROW.fill, ROW.glow, ROW.outline, ROW.tint]) for (let c = 0; c < W; c++) { const o = (row * W + c) * 4 + 3; if (D[o]) D[o] = Math.round(D[o] * k); }
        for (let c = 0; c < W; c++) { const o = (ROW.dark * W + c) * 4; if (D[o + 3]) { D[o] = Math.round(D[o] * k); D[o + 1] = Math.round(D[o + 1] * k); } }
        T.dirty = true;
      }
    },
    dispose() {},
  };
}
