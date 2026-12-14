// device 'ghost_family' (DEVICE_LIBRARY 122): ghosts, placeholders and "never" flashes, all from library stickers.
//   ghost    (a) white glass copy α .5 (rim α .6), ghost-pops; optional red X (`x`: time) and hard `swap` to the real icon
//   slot     (b) the art α .5 desaturated inside a WHITE DASHED circle (4 px, dash 10 / gap 6) = room for a copy
//   never    (c) white ghosts that flash-fill RED-ORANGE #E0573A + #FF8A4A halo (~1 %W) in 2 f at `flash`, hold, then
//                drift outward 3-5 %W while fading on the exit
//   mountain (d) beige α .5 copy that turns glowing #D85B42 at `flash` with a white dashed ellipse at its base
//   worker   (e) orange-red #E85A2A glowing silhouette (art visible) flickering α 1/.5/1 for 0.6 s, then fades
// items: [{icon, at, size}] (or icon + at for one), stagger between items. Fields: README_chars.md.
import { Sticker, Shape, anchor, sizeAt, exitTime, exitAt, entryAt, orderAt, REG, seg } from '../lib/sticker.js';

export async function create(beat, ctx) {
  const kind = beat.kind || 'ghost', items = beat.items || [{ icon: beat.icon, at: beat.at, size: beat.size, id: beat.id }];
  const stag = beat.stagger ?? 0.06, tx = exitTime(ctx, beat), flash = beat.flash ?? (beat.t + 0.4);
  const order = beat.order ?? orderAt(beat.t, beat._i);
  const halo = { never: '#ff8a4a', mountain: '#ff7a3a', worker: '#ff7a3a' }[kind] || null;
  const st = await Promise.all(items.map((it, i) => Sticker.create(ctx, it.icon, it.size ?? beat.size ?? 100, order + i * 0.001, { halo })));
  const swaps = beat.swap ? await Promise.all(items.map((it, i) => Sticker.create(ctx, beat.swap.icon || it.swap, it.size ?? beat.size ?? 100, order + i * 0.001 + 0.0005))) : null;
  const xs = items.map((_, i) => [new Shape(ctx, order + 0.4 + i * 0.001), new Shape(ctx, order + 0.4 + i * 0.001 + 0.0001)]);
  const dash = items.map((_, i) => new Shape(ctx, order + i * 0.001 - 0.0008));
  if (beat.sfx !== false) {
    ctx.sfx(kind === 'never' ? 'SHIMMER' : 'AIR', kind === 'never' ? flash : beat.t, beat.db ?? -16);
    if (beat.x != null) ctx.sfx('THUD', beat.x, -16);
  }
  const cen = { x: 0, y: 0 };
  const geo = (it, t, f) => ({ p: anchor(ctx, it.at ?? beat.at, t, f), size: sizeAt(ctx, beat, it.size ?? beat.size ?? 100, f, beat.law ?? 1, 16, 600) });
  const dev = {
    update(t, f) {
      const X = exitAt(beat.out || 'fade', t, tx, beat.out_dur ?? (kind === 'never' ? 0.4 : 0.2));
      // centroid of the set (never-built icons drift away from it)
      cen.x = cen.y = 0; const G = items.map(it => geo(it, t, f)); G.forEach(g => { cen.x += g.p.x / G.length; cen.y += g.p.y / G.length; });
      items.forEach((it, i) => {
        const t0 = beat.t + i * stag, u = t - t0, g = G[i], S = st[i];
        if (u < 0 || t > tx + 0.6 || !g.p.ok) { S.hide(); xs[i].forEach(q => q.hide()); dash[i].hide(); if (swaps) swaps[i].hide(); return; }
        const e = entryAt(beat.entry || 'pop', u, beat);
        let x = g.p.x, y = g.p.y, glass = 1, alpha = beat.alpha ?? .72, colorAmt = 0, color = null, haloA = 0;
        if (kind === 'slot') { glass = .55; alpha = .55; }
        if (kind === 'never') {
          const fl = seg(t, flash, flash + 2 / 30); glass = 1 - fl; alpha = .5 + .5 * fl; colorAmt = fl; color = '#e0573a'; haloA = fl * .95;
          const d = seg(t, tx, tx + 0.4) * (beat.drift ?? 0.04) * 1920, dx = x - cen.x, dy = y - cen.y, n = Math.hypot(dx, dy) || 1;
          x += dx / n * d; y += dy / n * d;
        }
        if (kind === 'mountain') { const fl = seg(t, flash, flash + 2 / 30); glass = .35 * (1 - fl); alpha = .5 + .4 * fl; colorAmt = .25 + .75 * fl; color = fl > 0 ? '#d85b42' : '#e9dcc0'; haloA = fl; }
        if (kind === 'worker') { glass = 0; colorAmt = .85; color = '#e85a2a'; haloA = 1; const k = Math.floor(u * 30 / 3) % 3; alpha = u < .6 ? [1, .5, 1][k] : 1 - seg(u, .6, .8); }
        const swapped = swaps && t >= beat.swap.t;
        S.draw({ x, y, size: g.size, pivot: e.pivot || 'center', sx: e.sx, sy: e.sy, rot: e.rot, alpha: (swapped ? 0 : 1) * (e.a ?? 1) * alpha * X.a,
                 glass: Math.max(glass, e.glass || 0), colorAmt, color, halo: haloA, haloColor: halo, shadowA: kind === 'ghost' || kind === 'slot' ? .15 : .35 });
        if (swapped) { const e2 = entryAt(beat.swap.entry || 'pop', t - beat.swap.t, {}); swaps[i].draw({ x, y, size: g.size, sx: e2.sx, sy: e2.sy, alpha: (e2.a ?? 1) * X.a, glass: e2.glass }); }
        else if (swaps) swaps[i].hide();
        // dashed white outline: slot = circle around the art, mountain = ellipse at its base
        const b = S.box(g.size);
        if (kind === 'slot') dash[i].place({ x, y, r: Math.max(b.w, b.h) * .56, w: 4, n: Math.round(Math.PI * Math.max(b.w, b.h) * 1.12 / 16), duty: .62, color: '#ffffff', alpha: Math.min(1, u * 8) * X.a });
        else if (kind === 'mountain' && t >= flash) dash[i].place({ x, y: y + b.h * .42, r: b.w * .5, w: 4, flat: .32, n: Math.round(Math.PI * b.w / 16), duty: .62, color: '#ffffff', alpha: seg(t, flash, flash + .1) * X.a });
        else dash[i].hide();
        // red X over a ghost (two strokes 0.08 s each)
        const tX = it.x ?? beat.x;
        if (tX != null && t >= tX && !swapped) {
          const L = 1.1 * Math.max(b.w, b.h) / 2, w = 8 * Math.max(.6, L / 24) ** .5;
          [45, 135].forEach((ang, j) => { const pr = seg(t, tX + j * .1, tX + j * .1 + .08); if (pr <= 0) { xs[i][j].hide(); return; }
            xs[i][j].place({ kind: 'seg', x, y, r: L, w, len: pr, spin: ang, color: '#f0362a', alpha: X.a }); });
        } else xs[i].forEach(q => q.hide());
      });
    },
    dispose() { st.forEach(s => s.dispose()); if (swaps) swaps.forEach(s => s.dispose()); xs.flat().forEach(q => q.dispose()); dash.forEach(q => q.dispose()); },
  };
  items.forEach((it, i) => { if (it.id) REG.set(it.id, { pos: (t, f) => anchor(ctx, it.at ?? beat.at, t, f), box: (t, f) => { const g = geo(it, t, f); return Object.assign(st[i].box(g.size), { x: g.p.x, y: g.p.y, pivot: 'center' }); } }); });
  return dev;
}
