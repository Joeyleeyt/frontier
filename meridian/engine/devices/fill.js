// fill — tint a country/region over the satellite, the style's main ink (measured: learned/segments/seg0.md B1).
//   red (the story's country): every satellite pixel goes through R' = .60R+70, G' = .43G+21, B' = .59B+4 (texture and
//     luminance stay), drawn as a 'multiply' by (.60,.43,.59) + an additive (70,21,4); outline #FF0000, 4 px core with
//     ~2 px soft halo, constant screen width, drawn on from several points round the coast (~0.6 s), the fill fades in
//     ~0.8 s (from +0.17 s);
//   teal / blue / green / purple / yellow / orange: a plain normal blend of a pure colour at alpha .2-.3 with an outline of
//     the same hue (4 px), outline ramps in 0.53 s ease-out, fill 0.33 s in-out.
//   sweep: a white light runs round the border (head + long tail), the whole outline glows white-pink, then decays.
// beat: {t, device:'fill', target, look:'red'|'teal'|..., color (override), alpha, outline:{color,width,draw,halo},
//        sweep: s (start offset) | false, in, until, out, outline_only}
export const z = 20;
const LOOKS = {
  red: { mode: 'affine', mul: [0.60, 0.43, 0.59], add: [70, 21, 4], outline: '#ff0000', draw: 0.45, fillDelay: 0.3, fillIn: 0.95, halo: 2 },
  teal: { mode: 'normal', color: '#03f0dd', alpha: 0.28, outline: '#14fce2', fillIn: 0.33, olIn: 0.53, halo: 1 },
  blue: { mode: 'normal', color: '#0000ff', alpha: 0.24, outline: '#2b2bff', fillIn: 1.2, olDelay: 0.6, olIn: 0.8, halo: 1 },
  green: { mode: 'normal', color: '#09c030', alpha: 0.25, outline: '#09c030', fillIn: 0.5, olIn: 0.35, halo: 1, ow: 3 },
  navy: { mode: 'normal', color: '#0b64ed', alpha: 0.07, outline: '#0b64ed', fillIn: 0.5, olIn: 0.35, halo: 1, ow: 3 },
  // continent-scale tints: normal blend .26, thin outline, slow linear ramp ~1.7 s
  teal2: { mode: 'normal', color: '#00d7c5', alpha: 0.26, outline: '#0ecdbb', fillIn: 1.7, olIn: 1.7, halo: 0.5, ow: 2.5 },
  amber: { mode: 'normal', color: '#cf7600', alpha: 0.28, outline: '#d97c0d', fillIn: 1.9, olIn: 1.9, halo: 0.5, ow: 4, linear: true },
  lime: { mode: 'normal', color: '#cce412', alpha: 0.5, outline: '#cce412', fillIn: 0.37, olIn: 0.33, olDelay: 0.27, halo: 1, ow: 8.5 },
  purple: { mode: 'normal', color: '#7a1fff', alpha: 0.42, outline: '#9b4dff', fillIn: 0.4, olIn: 0.5, halo: 1.5 },
  yellow: { mode: 'normal', color: '#ffd400', alpha: 0.38, outline: '#ffe13a', fillIn: 0.35, olIn: 0.5, halo: 1.5 },
  orange: { mode: 'normal', color: '#ff8a00', alpha: 0.38, outline: '#ffa030', fillIn: 0.35, olIn: 0.5, halo: 1.5 },
  white: { mode: 'normal', color: '#ffffff', alpha: 0.22, outline: '#ffffff', fillIn: 0.35, olIn: 0.5, halo: 1 },
  // inner glow (seg1 B1.4 / B1.8): a dark wash inside and a bright rim glowing inward from the border
  heat: { mode: 'inner', color: '#5a0a10', alpha: 0.55, outline: '#b40408', glowPx: 40, fillIn: 1.8, olIn: 1.8, halo: 0, ow: 2 },
  ice: { mode: 'inner', color: '#0b2a3a', alpha: 0.35, outline: '#37b6e9', glowPx: 90, fillIn: 2.2, olIn: 2.2, halo: 0, ow: 2, grow: true },
};
const rgb = (h) => { const n = parseInt(h.replace('#', ''), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
export function create(b, ctx) {
  const ids = Array.isArray(b.target) ? b.target : [b.target];
  const rings = [];
  for (const id of ids) {
    const f = ctx.feats[id];
    if (!f) { console.warn('fill: no feature', id); continue; }
    for (const r of f.rings) rings.push(r);
  }
  if (!rings.length) return null;
  const L = { ...(LOOKS[b.look] || (b.color ? { mode: 'normal', color: b.color, alpha: 0.3, outline: b.color, fillIn: 0.35, olIn: 0.5, halo: 1.5 } : LOOKS.red)) };
  if (b.color && b.look) L.color = b.color;
  if (b.alpha != null) L.alpha = b.alpha;
  const ol = { color: b.outline?.color || L.outline, width: b.outline?.width ?? (L.ow ?? 4), draw: b.outline?.draw ?? L.draw ?? 0,
               halo: b.outline?.halo ?? L.halo ?? 1.5 };
  const until = b.until ?? null, tout = b.out ?? 0.55;
  if (b.sfx !== false) ctx.sfx(b.sfx || 'fill', b.t, b.db ?? -14);
  if (b.sweep != null && b.sweep !== false) ctx.sfx('shimmer', b.t + (b.sweep || 0), -16);
  // ring lengths in degrees (static) for the draw-on: several starting points = every ring starts at its own vertex 0
  return {
    z: b.outline_only ? 30 : z,
    draw(g, t, P) {
      if (t < b.t) return;
      const ex = until != null ? ctx.env(t, b.t, 0, until, tout, 'linear', 'inOutQuad') : 1;
      if (ex <= 0.001) return;
      const lt = t - b.t;
      const { path } = ctx.D.ringsPath(P, rings, true);
      // --- fill
      if (!b.outline_only) {
        const fa = ex * ctx.ease(L.linear ? 'linear' : L.mode === 'affine' ? 'easy' : 'inOutQuad', (lt - (L.fillDelay || 0)) / (L.fillIn || 0.4));
        if (fa > 0.001) {
          g.save();
          g.clip(path, 'nonzero');
          if (L.mode === 'affine') {
            g.globalCompositeOperation = 'multiply'; g.globalAlpha = fa;
            g.fillStyle = `rgb(${Math.round(L.mul[0] * 255)},${Math.round(L.mul[1] * 255)},${Math.round(L.mul[2] * 255)})`;
            g.fillRect(0, 0, 1920, 1080);
            g.globalCompositeOperation = 'lighter'; g.globalAlpha = fa;
            g.fillStyle = `rgb(${L.add[0]},${L.add[1]},${L.add[2]})`;
            g.fillRect(0, 0, 1920, 1080);
          } else if (L.mode === 'inner') {
            g.globalAlpha = fa * L.alpha; g.fillStyle = L.color; g.fillRect(0, 0, 1920, 1080);
            // the rim glow: a wide blurred stroke of the bright colour, kept inside by the clip; 'grow' spreads it inward
            const gp = L.glowPx * (L.grow ? 0.35 + 0.65 * ctx.clamp(lt / (L.fillIn * 1.4)) : 1);
            g.globalAlpha = fa; g.globalCompositeOperation = 'screen';
            g.filter = `blur(${Math.round(gp * 0.45)}px)`;
            g.strokeStyle = L.outline; g.lineWidth = gp * 2; g.lineJoin = 'round';
            g.stroke(path);
            g.filter = 'none';
          } else {
            g.globalAlpha = fa * L.alpha; g.fillStyle = L.color; g.fillRect(0, 0, 1920, 1080);
          }
          g.restore();
        }
      }
      // --- outline (constant screen width)
      if (ol.width > 0) {
        const glow = [{ blur: ol.halo * 3, alpha: 0.7, width: ol.width + ol.halo }];
        if (ol.draw > 0) {
          const d = ctx.ease('easyOut', lt / ol.draw);
          if (d >= 0.999) ctx.D.glowStroke(g, path, { color: ol.color, width: ol.width, glow, alpha: ex });
          else if (d > 0) {
            for (const r of rings) {
              const one = ctx.D.ringsPath(P, [r], true);
              const Lr = one.total;
              if (Lr < 2) continue;
              ctx.D.glowStroke(g, one.path, { color: ol.color, width: ol.width, glow, alpha: ex, dash: [Lr * d, Lr + 10], dashOffset: 0, cap: 'butt' });
            }
          }
        } else {
          const oa = ex * ctx.ease('easyOut', (lt - (L.olDelay || 0)) / (L.olIn || 0.5));
          if (oa > 0.001) ctx.D.glowStroke(g, path, { color: ol.color, width: ol.width, glow, alpha: oa });
        }
      }
      // --- the white light running round the border
      if (b.sweep != null && b.sweep !== false) {
        // seg0 B2.2: drawn on from the start point at a constant pace (1.4 s), then un-drawn from the same point (1.4 s)
        const s0 = b.t + (b.sweep || 0), half = (b.sweep_dur ?? 2.8) / 2;
        const lt2 = t - s0;
        if (lt2 > 0 && lt2 < half * 2) {
          const head = Math.min(1, lt2 / half), tail = Math.max(0, (lt2 - half) / half);
          for (const r of rings) {
            const one = ctx.D.ringsPath(P, [r], true);
            const Lr = one.total;
            if (Lr < 4) continue;
            const a0 = Lr * tail, a1 = Lr * head;
            if (a1 - a0 < 0.5) continue;
            ctx.D.glowStroke(g, one.path, { color: '#ffffff', width: 3, alpha: ex,
              glow: [{ color: '#ffd6e6', blur: 12, alpha: 0.9, width: 5 }], dash: [0, a0, a1 - a0, Lr + 10], cap: 'round' });
          }
        }
      }
    },
  };
}
