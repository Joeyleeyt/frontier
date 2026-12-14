// label — the style's big chunky map words: straight, rotated or curved along an arc / a geographic path.
// beat: {t, device:'label', text, at:[lon,lat] (+ rot deg, bend: sagitta/width, + = rainbow, - = smile) |
//        around:{at:[lon,lat], r:px|km, side:'top'|'bottom'} | path:[[lon,lat],...] (rides a river/coast),
//        size:64, color:'#fff', stroke:null, shadow:{color,blur,dx,dy}, rot:0, tracking:2, anim:'pop'|'type'|'rise'|'fade',
//        in:0.35, until, out:0.25, upper:true, font:'heavy', map:true (moves with the map) }
export const z = 55;
export function create(b, ctx) {
  if (String(b.text || '').includes('\n') && !b._line) {
    // several lines: each one its own label, stacked, revealed one after the other (glyph k on frame k)
    const ls = String(b.text).split('\n'), kids = [];
    let off = 0;
    ls.forEach((ln, i) => {
      kids.push(create({ ...b, _line: true, text: ln, t: b.t + off / 30, dy: (b.dy || 0) + (i - (ls.length - 1) / 2) * (b.size ?? 64) * 1.12 }, ctx));
      off += [...ln].length;
    });
    return { draw(g, t, P) { for (const k of kids) if (k) { g.save(); k.draw(g, t, P); g.restore(); } } };
  }
  const text = b.upper === false ? b.text : String(b.text || '').toUpperCase();
  const fnt = ctx.fonts[b.font || 'heavy'] || { family: 'sans-serif', weight: '900' };
  const size0 = b.size ?? 64;
  const tin = b.in ?? 0.35, tout = b.out ?? 0.25, until = b.until ?? null;
  const anim = b.anim || 'write';
  // measured (seg2 shot 2a): dark soft drop shadow ~8 px blur, offset (3,4), ~55 %
  const shadow = b.shadow === null ? null : { color: 'rgba(0,0,0,0.45)', blur: 16, dx: 0, dy: 4, ...(b.shadow || {}) };
  if (b.sfx !== false) ctx.sfx(b.sfx || (anim === 'type' ? 'type' : 'pop'), b.t, b.db ?? -16);
  // baseline: a geographic path, text around a point (above = rainbow, below = smile), or a centred straight/curved line
  function screenPath(g, P, size) {
    if (b.path) return ctx.D.polyline(P, b.path);
    const tw = ctx.D.textWidth(g, text, fnt, size, b.tracking ?? 1);
    const len = tw * 1.25 + 40;
    if (b.around) {
      const [cx, cy] = P(b.around.at[0], b.around.at[1]);
      const r = b.around.km ? b.around.km * P.pxPerKm(b.around.at[1]) : (b.around.r ?? 120);
      const below = b.around.side === 'bottom';
      const rr = r + (below ? size * 0.75 : size * 0.1);
      return ctx.D.baseline([cx, cy + (below ? rr : -rr)], len, b.rot || 0, below ? -rr : rr);
    }
    const C = b.at ? P(b.at[0], b.at[1]) : [b.x ?? 960, b.y ?? 540];
    let R = null;
    if (b.bend) {                                         // sagitta as a fraction of the text width
      const sg = Math.abs(b.bend) * tw, c = tw;
      R = Math.sign(b.bend) * (c * c / 4 + sg * sg) / (2 * sg);
    } else if (b.radius) R = b.radius;
    const k = size / size0;
    // the label lies on the map: it turns with the camera's roll (seg0 B2.1: "slope = exactly the map roll")
    let rot = (b.rot || 0) + (b.at || b.around ? (anim === 'ocean' ? 0 : P.s.rot) : 0);
    let rise = 0;
    if (anim === 'ocean') {                                  // the label settles: -10 deg -> +1 deg, rises ~20 px
      const u = ctx.E.outCubic(ctx.clamp((ctx.t - b.t) / 0.9));
      rot += -11 * (1 - u); rise = 20 * (1 - u);
    }
    return ctx.D.baseline([C[0] + (b.dx || 0) * k, C[1] + (b.dy || 0) * k + rise], len, rot, R);
  }
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const out = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (out <= 0.001) return;
      const ms = (b.at || b.around || b.path) ? ctx.mapScale(b, P) : 1;
      const size = size0 * ms;
      const pl = screenPath(g, P, size);
      const n = [...text].length;
      const perGlyph = (i) => {
        let a = 1, s = 1, dy = 0;
        const k = (t - b.t) / tin;
        if (anim === 'pop') {                                   // whole word pops with overshoot
          const p = ctx.clamp(k); s = p <= 0 ? 0 : ctx.E.outBack(p, 2.2); a = ctx.clamp(p * 3);
        } else if (anim === 'type') {                           // letters appear one by one
          const p = ctx.clamp(k * n - i); a = p > 0 ? 1 : 0; s = p > 0 ? 1 : 0;
        } else if (anim === 'cascade') {                        // letters pop in a quick wave
          const p = ctx.clamp((k * (n + 4) - i) / 4); s = ctx.E.outBack(p, 2.6); a = ctx.clamp(p * 3);
        } else if (anim === 'fade') {                           // measured: per-letter fade, a soft front ~6 letters wide
          const front = k * (n + 6);
          a = ctx.clamp((front - i) / 6);
        } else if (anim === 'ocean') {                          // seg0 B3.1: one glyph a frame, grey -> white in ~10 frames
          const lt = t - b.t - i / 30;
          a = lt < 0 ? 0 : 0.08 + 0.92 * ctx.clamp(lt / 0.36);
        } else if (anim === 'write') {                          // seg0 B2.1: glyph i appears at i/39 s, grey->white in 0.4 s
          const lt = t - b.t - i / 39;
          a = lt < 0 ? 0 : 0.25 + 0.75 * ctx.clamp(lt / 0.4);
        } else if (anim === 'rise') {
          const p = ctx.E.outCubic(k); a = p; dy = (1 - p) * size * 0.5;
        } else { a = ctx.clamp(k); }
        return { a: a * out, s, dy, grey: anim === 'write' || anim === 'ocean' ? a : 1 };
      };
      const fillc = b.color || '#ffffff';
      ctx.D.textOnPath(g, pl, text, { size, fnt, fill: fillc, stroke: b.stroke || fillc, strokeW: b.strokeW ?? Math.max(1.5, size * 0.035),
        shadow, tracking: b.tracking ?? 1, perGlyph, baseline: 0.36 });
    },
  };
}
