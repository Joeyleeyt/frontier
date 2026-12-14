// device 'fill': animates a region's fill alpha 0 -> alpha over dur (relief keeps showing through the fill).
// beat: {t, device:'fill', target:'BOL' | {a3:'BOL'} | ['BOL','PER'], color:'#f3290a', alpha:1, dur:0.4, ease:'eo3',
//        until:null, out:0.4, glow:null (colour), outline:null (colour), outline_px:3}
export function create(beat, ctx) {
  const tg = beat.target, keys = (Array.isArray(tg) ? tg : [tg]).map(k => (k && typeof k === 'object') ? (k.a3 ?? k.key ?? k.id ?? k.name) : k).filter(k => k != null);
  const color = beat.color || '#f3290a', alpha = beat.alpha ?? 1, dur = beat.dur ?? 0.4, out = beat.out ?? 0.4;
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'fill', beat.t, beat.db ?? -12);
  return {
    update(t) {
      if (t < beat.t) return;
      let a = alpha * ctx.ease(beat.ease || 'eo3', ctx.util.seg(t, beat.t, beat.t + dur));
      if (beat.until != null) a *= 1 - ctx.ease('eio3', ctx.util.seg(t, beat.until, beat.until + out));
      if (a <= 0) return;
      for (const k of keys) {
        ctx.map.setFill(k, color, a);
        if (beat.glow) ctx.map.setGlow(k, beat.glow, a / Math.max(alpha, 1e-6));
        if (beat.outline) ctx.map.setOutline(k, beat.outline, a / Math.max(alpha, 1e-6), beat.outline_px ?? 3);
      }
    },
    dispose() {},
  };
}
