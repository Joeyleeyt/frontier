// device 'rings_bursts' (DEVICE_LIBRARY 70): the ring + dash family centred on a map point (or screen point / beat id).
// presets (lib/sticker.js RINGS, colours + sizes from the reference): shockwave · highlight (two rings that break into
// dashes) · port · landing · alert · ripple · conflict · impact · dashes · flare (gold starburst) · spotlight (rotating
// rays, lasts to the exit) · shock_red (red ring to off-frame, 0.85 s) · glow (winner) · heavy · ground · glint ·
// stamp_ring. Sizes are px @1080 scaled by zoom^0.3 x `scale`. README_chars.md.
import { RingFx, RINGS, ringName, anchor, zoomK, exitTime, exitAt, orderAt } from '../lib/sticker.js';

const SFX = { shockwave: 'SHIMMER', highlight: 'SHIMMER', flare: 'SHIMMER', glow: 'SHIMMER', landing: 'SHIMMER', port: 'SHIMMER',
  shock_red: 'THUD', heavy: 'THUD', stamp_ring: 'THUD', impact: 'THUD', conflict: 'BOOM', alert: 'DING' };
export function create(beat, ctx) {
  const presets = [].concat(beat.preset || 'highlight').map(ringName);       // aliases: red_shock, winner, shock, stamp
  const top = beat.layer === 'top' || (beat.layer == null && /shock/.test(presets.join()));
  const order = beat.order ?? (top ? 5500 + beat.t * 0.01 : orderAt(beat.t, beat._i) - 0.01);
  const fx = presets.map(() => new RingFx(ctx, order, 4));
  const tx = beat.preset === 'spotlight' ? exitTime(ctx, beat) : Infinity;
  if (beat.sfx !== false && SFX[presets[0]]) ctx.sfx(beat.sfx || SFX[presets[0]], beat.t + 0.03, beat.db ?? -12);
  const ats = beat.ats || [beat.at];                        // several points (conflict pings across countries)
  const stag = beat.stagger ?? 0.12;
  const extra = ats.slice(1).map(() => new RingFx(ctx, order, 4));
  return {
    update(t, f) {
      const X = exitAt('fade', t, tx, 0.3);
      fx.forEach((r, i) => {
        const P = RINGS[presets[i]];
        const k = (beat.scale ?? 1) * Math.pow(zoomK(ctx, beat.t, f), beat.law ?? 0.3);
        const u = t - beat.t - (beat.delay || 0), p = anchor(ctx, ats[0], t, f);   // extra points: pools below
        if (!p.ok || u < 0 || !P || u > P.dur || t > tx + 0.3) { r.hide(); return; }
        r.draw(presets[i], u, p.x + (beat.dx || 0), p.y + (beat.dy || 0), k, Object.assign({}, beat, { alpha: X.a }));
      });
      extra.forEach((r, j) => {
        const P = RINGS[presets[0]], u = t - beat.t - (j + 1) * stag, p = anchor(ctx, ats[j + 1], t, f);
        const k = (beat.scale ?? 1) * Math.pow(zoomK(ctx, beat.t, f), beat.law ?? 0.3);
        if (!p.ok || u < 0 || !P || u > P.dur) { r.hide(); return; }
        r.draw(presets[0], u, p.x, p.y, k, Object.assign({}, beat, { alpha: X.a }));
      });
    },
    dispose() { fx.forEach(r => r.dispose()); extra.forEach(r => r.dispose()); },
  };
}
