// #13 tr_timetravel_ring (camtext) — the FULL time-travel-backward kit (T4, ref 13.20-15.5; stills camera_timetravel_ring
// _t14.10, synth_ring_grey_then_sepia_inside, icons_anim_counter_jitter_blur_0to300). Times relative to the beat t (= ref
// 13.27, the hourglass pop):
//   -0.07 hourglass ghost (glass, .6x, -15 deg) -> +0.0 sticker -> 1.12x overshoot -> 1.0 by +0.2; FLIP 180 deg
//        (inOut) +0.43 .. +0.76 then a damped +-6 deg wobble; sticker 121 x 185 px centred (143, 158) top-left
//   +0.13 .. +2.2  scanlines: SINGLE 4 px white lines every 69.7 px (first at y 22), +18..20 L (white alpha .16)
//   +0.20  counter_jitter_year 0 -> N (lands `counter.land` or +1.2), YEARS AGO pill, orange comet streak
//   +0.23  camera pull-out x0.30 (fastest at 42 % of 0.8 s, then settles) — camera.js MOVES.tr_timetravel_ring
//   +0.33  orange ring #E69443 (20 px + glow) from the subject's SCREEN point (fixed there while the map shrinks),
//          r ~ t^1.62 to off-frame in 0.67 s; skin: global grey midpoint first, sepia arrives inside the ring first
//          (devices/skinwipe.js, measured by integrate)
// beat: {t, device:'tr_timetravel_ring', at:{lon,lat} (ring centre), to:'sepia', zoom:0.3 | pull:false, ring_dur:0.67,
//        counter:{from:0, to:80, land:abs t, dur, prefix, suffix} | null, pill:'YEARS AGO', hourglass:true, scanlines:true,
//        until (hourglass + scanlines leave; default t + 2.2 for the scanlines, hourglass stays until `until`), warm:null}
import { create as skinwipe } from './skinwipe.js';
import { create as counter } from './counter_jitter_year.js';
import { seg, drawBoxed } from '../lib/textkit.js';

export async function create(beat, ctx) {
  const T = beat.t, ringT = T + (beat.ring_delay ?? 0.33), until = beat.until ?? null;
  // ring centre = the subject's screen point at ring start (stays fixed while the camera pulls out)
  const c = beat.at ? ctx.rig.project(beat.at.lon, beat.at.lat, ringT) : { x: (beat.center || [998, 670])[0], y: (beat.center || [998, 670])[1] };
  const wipe = skinwipe({ t: ringT, to: beat.to ?? 'sepia', center: [c.x, c.y], dur: beat.ring_dur ?? 0.67, scanlines: false, sfx: false, warm: beat.warm ?? null, from: beat.from }, ctx);
  const ctr = beat.counter ? counter(Object.assign({ t: T + 0.2, from: 0, to: 80, pill: beat.pill ?? 'YEARS AGO', sfx: false },
    beat.counter, { dur: beat.counter.dur ?? ((beat.counter.land ?? T + 1.2) - (T + 0.2)), until: beat.counter.until ?? until }), ctx) : null;
  const hg = beat.hourglass === false ? null : await ctx.assets.image('~/Desktop/Frontier/terra/assets/icons/hourglass_outline.png').catch(() => null);
  const slEnd = beat.scanlines_until ?? T + 2.2;
  if (beat.sfx !== false) { ctx.sfx('whoosh', T + 0.1, -6); ctx.sfx('riser', T, -12); if (ctr && (beat.pill ?? 'YEARS AGO')) ctx.sfx('ding', beat.counter.pill_t != null ? beat.counter.pill_t + 0.05 : (beat.counter.land ?? T + 1.2) - 0.28, -6); }
  return {
    update(t, f) {
      wipe.update(t, f);
      if (ctr) ctr.update(t, f);
      const g = ctx.overlay2d, tau = t - T;
      if (hg && tau >= -0.07) {
        let A = until != null ? 1 - seg(t, until, until + 0.2) : 1;
        if (A > 0) {
          const fr = tau * 30; let s = 1, rot = 0, a = 1, glass = 0;
          if (fr < 0) { s = 0.6; rot = -15; a = 0.4; glass = 1; }
          else if (fr < 6) { const P = [[0.88, -6], [1.05, -2], [1.12, 1], [1.08, 0.5], [1.03, 0], [1.0, 0]]; const i = Math.floor(fr), u = fr - i, A0 = P[i], B0 = P[Math.min(5, i + 1)]; s = A0[0] + (B0[0] - A0[0]) * u; rot = A0[1] + (B0[1] - A0[1]) * u; }
          const fu = seg(tau, 0.43, 0.76); if (fu > 0) rot += 180 * (fu < .5 ? 4 * fu ** 3 : 1 - Math.pow(-2 * fu + 2, 3) / 2);
          if (tau > 0.76) rot += 6 * Math.exp(-(tau - 0.76) * 6) * Math.sin((tau - 0.76) * 22);
          const h = 188 * s, cx = beat.hg_x ?? 140, cy = beat.hg_y ?? 158;
          g.save(); g.globalAlpha *= a * A; g.translate(cx, cy); g.rotate(rot * Math.PI / 180);
          if (glass) g.filter = 'saturate(0.2) brightness(1.3)';
          // shadow stays bottom-right in screen space while the sticker flips (canvas shadows ignore the transform)
          g.shadowColor = 'rgba(0,0,0,0.42)'; g.shadowBlur = 8 * ctx.pxScale; g.shadowOffsetX = 3 * ctx.pxScale; g.shadowOffsetY = 5 * ctx.pxScale;
          drawBoxed(g, hg, h); g.restore();
        }
      }
    },
    late(t) {
      const tau = t - T; if (beat.scanlines === false || tau < 0.13 || t > slEnd + 0.15) return;
      const a = 0.16 * seg(tau, 0.13, 0.2) * (1 - seg(t, slEnd, slEnd + 0.15)); if (a <= 0) return;
      const g = ctx.overlay2d; g.save(); g.fillStyle = `rgba(255,255,255,${a.toFixed(4)})`;
      for (let y = 22; y < 1080; y += 69.7) g.fillRect(0, y - 2, 1920, 4);
      g.restore();
    },
    dispose() {},
  };
}
