// chapter — the full-frame chapter card (measured on the reference, learned/segments/seg2.md "CHAPTER CARD"):
//   sepia old-map ground with a slow push, a compass rose bottom-left that pops in (0.5 -> 1 in 0.27 s) then spins in eased
//   turns, a dashed glowing flight arc travelling behind, and the title plate: a 1680 x 320 rounded plate (r 95) in
//   #c4b9ae (alpha .9) with a 5 px #978c86 border, a 5 px #d0c8be inner highlight and a "/" hatch (2 px #857d75,
//   12.7 px pitch) over the plate AND the letters. The plate arrives on frame 2 at 35 % opacity, -12 deg, 62 % wide,
//   87 % tall and settles with a strong ease-out over ~0.9 s; the white letters fade in one by one with a soft ramp
//   ~6 letters wide (line 2 starts ~0.27 s after line 1). 4.2 s, hard cut in and out.
// beat: {t, device:'chapter', text, dur:4.2, size:100, lines:[...]}
export const z = 200;
export function create(b, ctx) {
  const bg = ctx.images[b.bg || 'chapter_bg'];
  const ground = ctx.images.chapter_ground, coast = ctx.images.chapter_coast;
  const compass = ctx.images[b.compass || 'compass'];
  const fnt = ctx.fonts.heavy || { family: 'sans-serif', weight: '900' };
  const dur = b.dur ?? 4.2;
  const text = String(b.text || '').toUpperCase();
  let size = b.size ?? 144;
  if (b.sfx !== false) { ctx.sfx('whoosh', b.t, -11); ctx.sfx('chapter', b.t + 0.07, -9); }
  // the hatch, drawn once into a pattern tile
  const pc = new OffscreenCanvas(127, 127), pg = pc.getContext('2d');
  pg.strokeStyle = 'rgba(133,125,117,0.85)'; pg.lineWidth = 2;
  for (let i = -127; i <= 254; i += 12.7) { pg.beginPath(); pg.moveTo(i, 127); pg.lineTo(i + 127, 0); pg.stroke(); }
  let pattern = null;
  const lineRamp = 6;                                     // letters in the soft fade front
  return {
    draw(g, t) {
      if (t < b.t || t >= b.t + dur) return;
      const lt = t - b.t;
      g.save();
      // ground: still sepia band + graticule; the coastlines pan right at 40.6 px/s (measured, seg1 B0)
      if (ground && coast) {
        g.drawImage(ground, 0, 0, 1920, 1080);
        g.globalAlpha = 0.85; g.drawImage(coast, -300 + 40.6 * lt, 0, coast.width, 1080); g.globalAlpha = 1;
      } else if (bg) {
        const s = 1.03 + 0.04 * (lt / dur);
        const w = 1920 * s, h = 1080 * s;
        g.drawImage(bg, (1920 - w) / 2, (1080 - h) / 2, w, h);
      } else { g.fillStyle = '#4a3b2a'; g.fillRect(0, 0, 1920, 1080); }
      // the travelling dashed flight arc behind the plate
      {
        const p = ctx.clamp(lt / (dur * 0.95));
        const A = [1500, -40], C = [180, 1010], K = [1250, 820];
        const pts = [];
        for (let i = 0; i <= 60; i++) { const u = i / 60 * p; pts.push([(1 - u) * (1 - u) * A[0] + 2 * (1 - u) * u * K[0] + u * u * C[0], (1 - u) * (1 - u) * A[1] + 2 * (1 - u) * u * K[1] + u * u * C[1]]); }
        g.save(); g.strokeStyle = 'rgba(217,163,92,0.85)'; g.lineWidth = 3; g.setLineDash([10, 8]); g.shadowColor = '#d9a35c'; g.shadowBlur = 10;
        g.beginPath(); pts.forEach((q, i) => (i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1]))); g.stroke();
        const hd = pts[pts.length - 1]; g.setLineDash([]); g.fillStyle = '#fff6c8'; g.shadowColor = '#ffe9a0'; g.shadowBlur = 18;
        g.beginPath(); g.arc(hd[0], hd[1], 4.5, 0, Math.PI * 2); g.fill();
        g.restore();
      }
      // compass rose: pops in, then eased spins of its ring
      if (compass) {
        const pk = ctx.E.outBack(ctx.clamp(lt / 0.27), 1.7);
        const spin = ctx.E.inOutCubic(ctx.clamp((lt - 0.65) / 0.7)) * Math.PI + ctx.E.inOutCubic(ctx.clamp((lt - 1.9) / 1.0)) * Math.PI;
        const cs = 150 * (0.5 + 0.5 * pk);
        g.save(); g.globalAlpha = 0.9; g.translate(170, 905); g.rotate(spin); g.drawImage(compass, -cs / 2, -cs / 2, cs, cs); g.restore();
      }
      // the plate
      g.font = ctx.D.font(fnt, size); ctx.D.setTracking(g, 0);
      let lines = b.lines || splitLines(g, text, 1500);
      // auto-fit: the plate is always 1678 px wide; the letters shrink until the widest line leaves ~70 px a side
      for (let k = 0; k < 12; k++) {
        const widest = Math.max(...lines.map((l) => g.measureText(l).width));
        if (widest <= 1540 || size < 70) break;
        size *= 1540 / widest * 0.995; g.font = ctx.D.font(fnt, size);
        lines = b.lines || splitLines(g, text, 1500);
      }
      const pitch = size * 0.79;
      const tw = Math.max(...lines.map((l) => g.measureText(l).width));
      const PW = 1678, PH = lines.length > 1 ? 319 : 210;     // measured: 1678 x 319 on every card, text auto-fits
      if (lt >= 2 / 30) {
        const k = ctx.clamp((lt - 2 / 30) / 0.92);
        const e = 1 - Math.pow(1 - k, 4);                 // strong ease-out (measured per-frame deltas fall ~25 % a frame)
        const op = ctx.clamp(0.35 + (lt - 2 / 30) / 0.1 * 0.65);
        const rot = -12 * (1 - e) * Math.PI / 180;
        const sw = 0.62 + 0.38 * e, sh = 0.87 + 0.13 * e;
        g.save();
        g.translate(960, 540); g.rotate(rot); g.scale(sw, sh);
        g.globalAlpha = op;
        const R = Math.min(95, PH / 2);
        ctx.D.rrect(g, -PW / 2, -PH / 2, PW, PH, R);
        g.fillStyle = 'rgba(196,185,174,0.9)'; g.fill();
        g.lineWidth = 10; g.strokeStyle = '#978c86'; g.stroke();
        ctx.D.rrect(g, -PW / 2 + 7.5, -PH / 2 + 7.5, PW - 15, PH - 15, R - 7.5); g.lineWidth = 5; g.strokeStyle = 'rgba(208,200,190,0.95)'; g.stroke();
        // letters: soft per-letter fade front, left to right, line by line
        g.textAlign = 'left'; g.textBaseline = 'alphabetic';
        lines.forEach((l, li) => {
          const t0 = 0.5 + li * 0.27, per = 0.032;
          const lw = g.measureText(l).width;
          let x = -lw / 2;
          const y = (li - (lines.length - 1) / 2) * pitch + size * 0.35;
          [...l].forEach((c, ci) => {
            const a = ctx.clamp(((lt - t0) / per - ci) / lineRamp + 1 / lineRamp);
            const cw = g.measureText(c).width;
            if (a > 0 && c !== ' ') {
              g.globalAlpha = op * a;
              g.fillStyle = '#fefefe';
              g.shadowColor = 'rgba(80,60,40,0.35)'; g.shadowBlur = 4; g.shadowOffsetY = 2;
              g.fillText(c, x, y);
              g.shadowColor = 'transparent';
            }
            x += cw;
          });
        });
        // the hatch over plate and letters
        g.globalAlpha = op;
        if (!pattern) pattern = g.createPattern(pc, 'repeat');
        ctx.D.rrect(g, -PW / 2, -PH / 2, PW, PH, R); g.save(); g.clip(); g.fillStyle = pattern; g.fillRect(-PW / 2, -PH / 2, PW, PH); g.restore();
        g.restore();
      }
      g.restore();
    },
  };
}
function splitLines(g, text, maxw) {
  // one line when it is short (the reference keeps ~18-20 characters on one line), otherwise two balanced lines
  const words = text.split(/\s+/);
  if (text.length <= 20 || words.length < 2) return [text];
  let best = null;
  for (let k = 1; k < words.length; k++) {
    const a = words.slice(0, k).join(' '), b = words.slice(k).join(' ');
    const d = Math.max(g.measureText(a).width, g.measureText(b).width);
    if (!best || d < best[0]) best = [d, [a, b]];
  }
  return best[1];
}
