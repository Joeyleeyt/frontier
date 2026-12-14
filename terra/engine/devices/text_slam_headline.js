// #72 text_slam_headline (camtext) — the shouted concept word ("STRANGE", "EXCEPTION", "9 DAYS").
// Measured on ref 12.00-13.27 (STRANGE): white Montserrat Black caps, face cap 100 px (9.3 % H, ~105 px with the bevel),
// centred x 50 %, cap centre y 166 px; bottom+right bevel #DDE1E9 -> #B7BDC9 -> #9397A2 (6 px); drop shadow black 45 % +6 px
// blur 12; dark-amber mood halo (sampled: #8C6A0A-ish, ~25 px wide). SLAM-DROP per frame (top edge vs rest, + = below):
// -200 (vertical streak), -90, -30, +16, +36, +40, +32, +20, +8, 0; while held it keeps growing (~5.5 %/s measured)
// and drifts up ~15 px/s; EXIT flick-up -6/-16/-30 px with alpha -> 0 in 3 frames.
// beat: {t, device:'text_slam_headline', text, until (exit start) | exit, cap:100, x:960, y:166, halo:'amber'|'orange'|
//        'purple'|'none'|'#rrggbb', variant:'drop'|'blur_in', grow:0.055, rise:15, rot:0, sfx:'thud', db:-4}
import { glyphSprite, blurY, blurred, blitCentered, capRatio, seg } from '../lib/textkit.js';

const HALOS = { amber: 'rgba(150,108,12,0.85)', orange: 'rgba(200,95,10,0.75)', purple: 'rgba(122,63,160,0.8)', red: 'rgba(160,30,20,0.75)' };
// frame table: [top offset px, vertical blur px, alpha]
const DROP = [[-200, 40, 0.6], [-90, 20, 0.85], [-30, 8, 1], [16, 2, 1], [36, 0, 1], [40, 0, 1], [32, 0, 1], [20, 0, 1], [8, 0, 1], [0, 0, 1]];
const FLICK = [[0, 1], [-6, 0.66], [-16, 0.33], [-30, 0]];

export function create(beat, ctx) {
  const cap = beat.cap ?? 100, x = beat.x ?? 960, y0 = beat.y ?? 166, end = beat.until ?? beat.exit ?? null;
  const haloC = beat.halo === 'none' ? null : (HALOS[beat.halo || 'amber'] || beat.halo);
  const base = { text: String(beat.text || 'STRANGE').toUpperCase(), px: cap / capRatio(900), weight: 900, spacing: -0.02,
    face: '#ffffff', depth: 6, depthColors: ['#DDE1E9', '#B7BDC9', '#9397A2'], shadow: { color: 'rgba(0,0,0,0.45)', blur: 12, dx: 0, dy: 6 } };
  const withHalo = haloC ? Object.assign({}, base, { halo: { color: haloC, blur: 34, passes: 2 } }) : null;
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'thud', beat.t + 0.1, beat.db ?? -4);
  return {
    update(t) {
      const tau = t - beat.t; if (tau < 0) return;
      const g = ctx.overlay2d, f = tau * 30;
      let off = 0, bl = 0, a = 1, s = 1 + (beat.grow ?? 0.055) * Math.max(0, tau - 0.1), haloA = 1;
      if ((beat.variant || 'drop') === 'drop') {
        if (f < DROP.length - 1) { const i = Math.floor(f), u = f - i, A = DROP[i], B = DROP[i + 1]; off = A[0] + (B[0] - A[0]) * u; bl = A[1] + (B[1] - A[1]) * u; a = A[2] + (B[2] - A[2]) * u; }
        haloA = seg(f, 1, 5);
      } else {                                            // blur-to-sharp in place (lightning slam, HIGH INCOME)
        const u = seg(tau, 0, beat.in ?? 0.2); bl = 8 * (1 - u); s *= 1.05 - 0.05 * u; a = Math.min(1, u * 3); haloA = u;
      }
      let yy = y0 - (beat.rise ?? 15) * Math.max(0, tau - 0.3);
      if (end != null && t >= end) { const ff = (t - end) * 30; if (ff >= 3) return; const i = Math.floor(ff), u = ff - i, A = FLICK[i], B = FLICK[i + 1]; off += A[0] + (B[0] - A[0]) * u; a *= A[1] + (B[1] - A[1]) * u; }
      // the halo is a separate layer so it can fade in while the face is already opaque
      const capCentre = yy + off;
      if (withHalo && haloA > 0.01) {
        const hs = glyphSprite(Object.assign({}, withHalo, { face: 'rgba(0,0,0,0)', depth: 0, shadow: null }));
        blitCentered(g, bl > 1 ? blurY(hs, bl) : hs, x, capCentre, s, beat.rot || 0, a * haloA, cap);
      }
      let spr = glyphSprite(base);
      if (beat.variant === 'blur_in' && bl > 0.5) spr = blurred(spr, bl); else if (bl > 1) spr = blurY(spr, bl);
      blitCentered(g, spr, x, capCentre, s, beat.rot || 0, a, cap);
    },
    dispose() {},
  };
}
