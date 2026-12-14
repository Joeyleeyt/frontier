// device 'icon_red_x' (DEVICE_LIBRARY 65): strike-out. Two red #F0362A round-capped strokes drawn one after the other
// (top-left -> bottom-right, then top-right -> bottom-left, 0.05-0.1 s each), or a 'fat' X stamped (scale 1.4 -> 1 in
// 0.1 s). Over a sticker beat (`on: '<id>'`, size = 1.1 x its art box) or at a lon/lat. Fields: README_chars.md.
import { Shape, anchor, REG, sizeAt, exitTime, exitAt, orderAt, seg } from '../lib/sticker.js';

export function create(beat, ctx) {
  const order = beat.order ?? orderAt(beat.t, beat._i) + 0.5;      // above the struck icon
  const q = [new Shape(ctx, order), new Shape(ctx, order + 0.0001)];
  const sd = beat.stroke_dur ?? 0.08, gap = beat.gap ?? 0.02, tx = exitTime(ctx, beat), color = beat.color || '#f0362a';
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'THUD', beat.t + 0.03, beat.db ?? -16);
  return {
    update(t, f) {
      if (t < beat.t || t > tx + 0.3) { q.forEach(s => s.hide()); return; }
      let p, L;
      const tg = beat.on ? REG.get(beat.on) : null;
      if (tg && tg.box) {
        const b = tg.box(t, f); if (!b) { q.forEach(s => s.hide()); return; }
        p = { x: b.x, y: b.pivot === 'bottom' ? b.y - b.h / 2 : b.y, ok: true };
        L = (beat.scale ?? 1.1) * Math.max(b.w, b.h);
      } else { p = anchor(ctx, beat.at, t, f); L = sizeAt(ctx, beat, beat.size ?? 48, f, beat.law ?? 1, 16, 400); }
      if (!p.ok) { q.forEach(s => s.hide()); return; }
      const x = exitAt(beat.out || 'fade', t, tx, beat.out_dur), w = (beat.stroke ?? 8) * Math.max(.6, L / 48) ** .5;
      const u = t - beat.t, fat = beat.mode === 'fat', s = fat ? 1 + .4 * (1 - seg(u, 0, .1)) ** 2 : 1;
      [45, 135].forEach((ang, i) => {
        const prog = fat ? 1 : seg(u, i * (sd + gap), i * (sd + gap) + sd);
        if (prog <= 0) { q[i].hide(); return; }
        q[i].place({ kind: 'seg', x: p.x, y: p.y + (beat.dy || 0), r: L * s / 2 / 1.0, w: w * s, len: prog, spin: ang, color, alpha: x.a * (fat ? Math.min(1, u / .05) : 1), soft: .9 });
      });
    },
    dispose() { q.forEach(s => s.dispose()); },
  };
}
