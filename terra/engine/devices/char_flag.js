// device 'char_flag' (DEVICE_LIBRARY 46 char_flag, 47 drop-in, 48 moods, 49 cheer, 50 confused, 51 jab/punch/shake,
// 52 launch, 53 cry): the googly-eye boxing flag character for any country (lib/flagchar.js). World-anchored on its
// lon/lat (card centre), card width `size` px at the beat's camera, scales with the map, clamped 5-14 % W.
// Acts change mood / gaze / gloves / symbols at their times; everything is a pure function of t. Fields:
// devices/README_chars.md.
import { anchor, sizeAt, exitTime, orderAt, REG } from '../lib/sticker.js';
import { FlagChar, buildTimeline, evalTimeline, RATIO, GEOM } from '../lib/flagchar.js';

const F = 1 / 30;
export async function create(beat, ctx) {
  const size = beat.size ?? 150, lo = beat.min ?? 96, hi = beat.max ?? 269;
  const order = beat.order ?? orderAt(beat.t, beat._i);
  const ch = await FlagChar.create(ctx, beat.iso2 || beat.flag || 'un', Math.min(hi, size * 1.8) / RATIO, order, { gloves: beat.gloves !== false });
  const tx = exitTime(ctx, beat);
  const T = buildTimeline(Object.assign({ _end: ctx.timeline.duration ?? 3600 }, beat), ctx.rnd, tx);
  // sound cues (STYLE_BIBLE 15 + DEVICE_LIBRARY appendix): soft pop on entry, COMEDY on hop / '?' / launch, WHOOSH+THUD on jab
  if (beat.sfx !== false) {
    if ((beat.enter || 'drop') !== 'none') ctx.sfx('POP', beat.t + 5 * F, -14);
    for (const a of beat.acts || []) {
      if (a.do === 'cheer' || a.do === 'hop') ctx.sfx('COMEDY', a.t + 3 * F, -18);
      if (a.do === 'jab' || a.do === 'punch') { ctx.sfx('WHOOSH', a.t, -16); ctx.sfx('THUD', a.t + 6 * F, -14); }
      if (a.do === 'launch') { ctx.sfx('COMEDY', a.t, -14); ctx.sfx('THUD', a.t + 19 * F, -12); }
    }
    // COMEDY warble ON the first '?' of each confused burst (appendix: blip on sweat/'?' only; pops +0..0.2 s after
    // the frame): the mark's first frame is s.t + 1 f, full size at + 2 f -> cue at s.t + 0.04
    for (const s of T.sym) if (s.ch === '?' && s.i === 0) ctx.sfx('COMEDY', s.t + 0.04, -16);
  }
  const geo = (t, f) => {
    const p = anchor(ctx, beat.at, t, f), W = sizeAt(ctx, beat, size, f, beat.law ?? 1, lo, hi);
    return { p, Hpx: W / RATIO };
  };
  const envFor = (g, t, f) => ({
    k: g.Hpx / 98, H: g.Hpx, enter: beat.enter || 'drop',
    dirTo(target, side) {
      const q = anchor(ctx, target, t, f); if (!q || !isFinite(q.x)) return null;
      const ex = g.p.x + side * GEOM.eyeX * g.Hpx, ey = g.p.y + GEOM.eyeY * g.Hpx, dx = q.x - ex, dy = q.y - ey, n = Math.hypot(dx, dy);
      return n > 1e-3 ? [dx / n, dy / n] : [0, 0];
    },
    toLocal(target) { const q = anchor(ctx, target, t, f); return q ? [(q.x - g.p.x) / g.Hpx, (q.y - g.p.y) / g.Hpx] : null; },
  });
  const dev = {
    update(t, f) {
      if (t < beat.t || t > tx + 0.3) { ch.hide(); return; }
      const g = geo(t, f);
      if (!g.p.ok) { ch.hide(); return; }
      ch.draw(g.p.x, g.p.y, g.Hpx, evalTimeline(T, t, envFor(g, t, f)));
    },
    dispose() { ch.dispose(); },
  };
  if (beat.id) REG.set(beat.id, {
    pos: (t, f) => { const g = geo(t, f); return { x: g.p.x, y: g.p.y, ok: g.p.ok }; },
    top: (t, f) => { const g = geo(t, f); return { x: g.p.x, y: g.p.y - g.Hpx / 2, ok: g.p.ok }; },
    size: (t, f) => geo(t, f).Hpx * RATIO,
  });
  return dev;
}
