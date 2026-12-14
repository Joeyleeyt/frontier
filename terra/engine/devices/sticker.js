// device 'sticker' (DEVICE_LIBRARY 58 finish, 59 ghost-pop, 60 rise-from-map, 61 drop-squash, 62 slam): one upright
// billboard sticker from the icon library (or any image: the white die-cut rim + paper lip are added in code), anchored
// to lon/lat, separate soft shadow (+3,+5 px, blur 7, black .45), renderOrder by spawn time. Fields: README_chars.md.
import { Sticker, RingFx, Shape, anchor, sizeAt, exitTime, exitKind, exitAt, entryAt, orderAt, REG, seg, ringName, ground3d } from '../lib/sticker.js';

export const TINTS = {      // STYLE_BIBLE 11d colour variants: [colour, amount, glass, alpha, halo colour]
  none: null, glass: [null, 0, 1, .5], ghost: [null, 0, 1, .5], red: ['#e0573a', 1, 0, 1, '#ff8a4a'],
  charcoal: ['#3b3a38', .85, 0, 1], burnt: ['#4a3a30', .8, 0, 1], cold: ['#9aa6b4', .65, 0, 1], silver: ['#c9c3cc', .8, 0, 1],
  orange: ['#e85a2a', .95, 0, 1, '#ff8a4a'],
};
const DEF_RING = { rise: ['ground', 'glint'], drop: ['heavy'], slam: ['stamp_ring', 'dashes'] };

export async function create(beat, ctx) {
  const src = beat.icon || beat.img, base = beat.size ?? 110, entry = beat.entry || 'pop';
  const order = beat.order ?? orderAt(beat.t, beat._i);
  const tint = TINTS[beat.tint || 'none'];
  const st = await Sticker.create(ctx, src, base, order, { halo: tint && tint[4] ? tint[4] : (beat.halo || null), rim: beat.rim ?? 'auto',
    blob: beat.blob !== false, smoke: beat.smoke ?? 'auto', seed: beat._i || 0 });
  // ring names: presets or aliases (ENGINE_REQUIREMENTS §8: 'red_shock' -> shock_red (+ dashes on a slam), 'winner' -> glow)
  let rings = beat.ring === false ? [] : beat.ring ? [].concat(beat.ring) : (DEF_RING[entry] || []).slice();
  const winner = !!beat.winner || rings.includes('winner');
  rings = rings.flatMap(r => (r === 'red_shock' || r === 'shock_red') && entry === 'slam' ? ['shock_red', 'dashes'] : [ringName(r)]);
  if (entry === 'drop' && winner) rings = ['glow'];
  const fx = rings.map(r => new RingFx(ctx, /shock|top/.test(r) ? 5500 : order - 0.0006, 3));
  const landT = beat.t + ({ drop: 5, slam: 2, rise: 3, pop: 4, ghost: 3, grow: 6 }[entry] ?? 0) / 30;   // smoke starts on landing
  const rays = beat.rays ? new Shape(ctx, order - 0.0007) : null;
  const tx = exitTime(ctx, beat), xk = exitKind(beat);
  const contactT = beat.t + ({ drop: 3, slam: 1, rise: 0, pop: 0 }[entry] ?? 0) / 30;   // drop squash = f3
  // sound (kit names, STYLE_BIBLE 15): pops +0..0.2 s after the visual frame
  if (beat.sfx !== false) {
    const name = typeof beat.sfx === 'string' ? beat.sfx : { drop: 'THUD', slam: 'THUD', rise: 'SHIMMER' }[entry] || (base >= 150 ? 'POP' : null);
    if (name) ctx.sfx(name, contactT + 0.03, beat.db ?? (name === 'POP' ? -12 : -9));
    if (entry === 'drop' && winner) ctx.sfx('SHIMMER', contactT + 0.05, -10);
  }
  let last = null;
  const dev = {
    state(t, f) {
      const u = t - beat.t; if (u < 0 || t > tx + 0.5) return null;
      const p = anchor(ctx, beat.at, t, f);
      const size = sizeAt(ctx, beat, base, f, beat.law ?? 1, beat.min ?? 18, beat.max ?? 700);
      return { p, size, e: entryAt(entry, u, beat), x: exitAt(xk, t, tx, beat.out_dur) };
    },
    pre() {},
    update(t, f) {
      const s = dev.state(t, f); last = s;
      if (!s || !s.p.ok) { st.hide(); fx.forEach(r => r.hide()); if (rays) rays.hide(); return; }
      const { p, size, e, x } = s, u = t - beat.t;
      let rot = (e.rot || 0), sx = (e.sx ?? 1) * x.s, sy = (e.sy ?? 1) * x.s * x.sy, dy = (e.dy || 0) + x.dy;
      const idle = beat.idle || 'none';
      if (e.done && idle === 'bob') dy += 3 * Math.sin(2 * Math.PI * u / 1.1);
      if (e.done && idle === 'rock') rot += 3 * Math.sin(2 * Math.PI * u / 1.6);
      if (idle === 'spin') rot += u * (beat.spin ?? 90);
      // tint (optionally switching at tint_at: {t, tint, dur})
      let T = tint, tw = 1;
      if (beat.tint_at && t >= beat.tint_at.t) { const k = seg(t, beat.tint_at.t, beat.tint_at.t + (beat.tint_at.dur ?? 0.07)); T = TINTS[beat.tint_at.tint] || null; tw = k; }
      const glass = Math.max(e.glass || 0, T ? (T[2] || 0) * tw : 0);
      const alpha = (e.a ?? 1) * x.a * (T && T[3] != null ? 1 + (T[3] - 1) * tw : 1) * (beat.alpha ?? 1);
      const pivot = e.pivot || (beat.pivot === 'bottom' ? 'bottom' : 'center');
      st.draw({ x: p.x, y: p.y, size, pivot, sx, sy, rot: rot + (beat.rot || 0), alpha, dy, lift: e.lift || 0, glass, ground: ground3d(f), smokeT: t - landT,
                bias: e.bias || 0, color: T && T[0], colorAmt: T ? (T[1] || 0) * tw : 0, halo: T && T[4] ? tw * .9 : (beat.halo ? 1 : 0), haloColor: T && T[4] });
      const k = Math.pow(size / 100, 0.7), box = st.box(size);
      const yb = pivot === 'bottom' ? p.y : p.y + box.h / 2;                       // the sticker's base on screen
      fx.forEach((r, i) => {
        const name = rings[i], v = t - (name === 'glint' ? beat.t + 0.07 : contactT);
        if (name === 'glint') r.draw('glint', v, p.x + box.w * .3, yb - box.h * .82, k);
        else r.draw(name, v, p.x, /ground|heavy/.test(name) ? yb - box.h * .04 : yb - box.h / 2, k, { color: beat.ring_color, base: box.w });
      });
      if (rays) {
        const R = typeof beat.rays === 'object' ? beat.rays : {};
        rays.place({ kind: 'rays', x: p.x, y: yb - box.h / 2, r: size * (R.r ?? 1.25), n: R.n ?? 10, duty: .32, soft: .07, color: R.color || '#ffe093',
                     alpha: (R.alpha ?? .85) * x.a * Math.min(1, u / 0.25), spin: u * (R.speed ?? 14) });
      }
    },
    dispose() { st.dispose(); fx.forEach(r => r.dispose()); if (rays) rays.dispose(); },
  };
  if (beat.id) REG.set(beat.id, {
    pos: (t, f) => { const s = dev.state(t, f); return s ? { x: s.p.x, y: s.p.y, ok: s.p.ok } : { x: 960, y: 540, ok: false }; },
    size: (t, f) => { const s = dev.state(t, f); return s ? s.size : 0; },
    box: (t, f) => { const s = dev.state(t, f); return s ? Object.assign(st.box(s.size), { x: s.p.x, y: s.p.y, pivot: beat.entry === 'rise' || beat.entry === 'drop' ? 'bottom' : 'center' }) : null; },
  });
  return dev;
}
