// #14 tr_flash_wash (camtext) — return to the present (T6; ref 31.57-31.87, 176.13, 473.93 (2-frame), 520.5, 558.67).
// Frame 0 (and 1 for frames:2): ~45 % white over the WHOLE frame (map + HUD; luminance +16..+37, saturation halves);
// the historic HUD is removed on that frame (give those beats until = this t). Then the skin cross-fades pale sepia ->
// colour over 0.27-0.45 s ease-out through the grey midpoint (measured sat 45 -> 37 -> 49 -> 77 -> 95 -> 108 over 8 f,
// ocean blue at ~60 %), optional +8 L overshoot on the frame after the flash. The camera keeps moving through it
// (pass zoom / to / pan to ride a pull-back: camera.js MOVES.tr_flash_wash, default outQuart 2.6 s).
// beat: {t, device:'tr_flash_wash', to:'colour', from:'sepia', frames:1, white:0.45, cross:0.33, overshoot:true,
//        zoom:0.4 (optional camera pull-back), dur:2.6, sfx:'shimmer'}
import { seg } from '../lib/textkit.js';

export function create(beat, ctx) {
  const sk = v => (v === 'sepia' ? 1 : v === 'colour' || v === 'color' ? 0 : +v || 0);
  const T = beat.t, nF = beat.frames ?? 1, fEnd = T + nF / 30, cross = beat.cross ?? 0.33, W = beat.white ?? 0.45;
  const to = sk(beat.to ?? 'colour'), from = sk(beat.from ?? 'sepia');
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'shimmer', T + 0.02, beat.db ?? -6);
  const flashA = t => (t >= T && t < fEnd ? W : 0);
  return {
    update(t) {
      if (t < T) return;
      const u = seg(t, fEnd, fEnd + cross), e = 1 - Math.pow(1 - u, 3);
      ctx.map.setSkin(from + (to - from) * e);
      ctx.map.setSkinGrey(0.85 * Math.sin(Math.PI * Math.min(1, e * 1.15)) * (1 - e * 0.3));
      const U = ctx.map.uniforms; if (U.uSWarm) ctx.map.setLook({ uSWarm: U.uSWarm.value * (1 - e) });
      const p = ctx.post.p;
      if (t < fEnd) p.sat = (p.sat ?? 1) * 0.5;               // the white itself is drawn over everything in late()
      else if (beat.overshoot !== false && t < fEnd + 1 / 30) p.bright = (p.bright || 0) + 8 / 255;
      else p.sat = (p.sat ?? 1) * (0.5 + 0.5 * e);
    },
    // the white also covers the overlay (HUD, cards) on the flash frame(s)
    late(t) {
      const a = flashA(t); if (a <= 0) return;
      const g = ctx.overlay2d; g.save(); g.fillStyle = `rgba(255,255,255,${a})`; g.fillRect(0, 0, 1920, 1080); g.restore();
    },
    dispose() {},
  };
}
