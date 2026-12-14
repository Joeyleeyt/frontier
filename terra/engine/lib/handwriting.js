// TERRA handwriting (owner: camtext): Caveat Bold written left -> right by a clip reveal, ~0.17 s per character, with a
// white QUILL sprite riding the pen tip (appears 0.17 s before the first stroke, leaves 0.13 s after the last); European
// crossed 7; strike-through (red, 4 frames) and grey-out of an old value; underline swoosh (yellow #F4DE6B / red #F94727).
// Measured on ref 24.7-25.4 ("1700") and 248.23-249.17 ("1792", stills/icons_anim_quill_handwrite_1792_30fps.jpg).
import { canvas, cached, font, seg } from './textkit.js';

export function handSprite(text, px, color) {
  return cached(`H|${text}|${px}|${color}`, () => {
    const g0 = canvas(8, 8).getContext('2d'); g0.font = font(700, px, 'Caveat');
    const m = g0.measureText(text), w = m.width, asc = m.actualBoundingBoxAscent, desc = m.actualBoundingBoxDescent, pad = 10;
    const c = canvas(w + 2 * pad, asc + desc + 2 * pad), g = c.getContext('2d');
    g.font = font(700, px, 'Caveat'); g.fillStyle = color; g.textBaseline = 'alphabetic';
    g.fillText(text, pad, pad + asc);
    // European crossed sevens (STYLE_BIBLE 12: "European crossed 7")
    let x = pad;
    for (const ch of text) {
      const cw = g.measureText(ch).width;
      if (ch === '7') { g.strokeStyle = color; g.lineWidth = Math.max(2, px * 0.07); g.lineCap = 'round'; g.beginPath();
        g.moveTo(x + cw * 0.22, pad + asc * 0.55); g.lineTo(x + cw * 0.78, pad + asc * 0.49); g.stroke(); }
      x += cw;
    }
    const xs = []; let acc = 0; for (const ch of text) { xs.push(acc); acc += g.measureText(ch).width; } xs.push(acc);
    return { c, w, asc, desc, pad, xs };
  });
}
// white quill (procedural): feather vane + shaft, nib at (0,0), pointing down-left
export function quillSprite(len = 120) {
  return cached('Q' + len, () => {
    const c = canvas(len * 1.1, len * 1.1), g = c.getContext('2d'), L = len;
    g.translate(8, c.height - 8); g.rotate(-52 * Math.PI / 180);           // shaft direction up-right from the nib
    g.lineJoin = 'round';
    const vane = () => { g.beginPath(); g.moveTo(L * 0.16, 0); g.bezierCurveTo(L * 0.45, -L * 0.20, L * 0.85, -L * 0.17, L, 0);
      g.bezierCurveTo(L * 0.80, L * 0.10, L * 0.45, L * 0.11, L * 0.16, 0); g.closePath(); };
    g.shadowColor = 'rgba(0,0,0,0.35)'; g.shadowBlur = 6; g.shadowOffsetY = 3; g.fillStyle = '#ffffff'; vane(); g.fill();
    g.shadowColor = 'transparent'; g.strokeStyle = '#6b6258'; g.lineWidth = 1.6; vane(); g.stroke();
    g.strokeStyle = '#8a8178'; g.lineWidth = 1.2; g.beginPath(); g.moveTo(L * 0.05, 0); g.lineTo(L * 0.97, 0); g.stroke();
    for (let i = 1; i < 6; i++) { const x = L * (0.3 + i * 0.11); g.beginPath(); g.moveTo(x, 0); g.lineTo(x + L * 0.06, -L * 0.07 * (1 - i / 8)); g.stroke(); }
    g.fillStyle = '#3a3028'; g.beginPath(); g.moveTo(0, 0); g.lineTo(L * 0.17, -L * 0.025); g.lineTo(L * 0.17, L * 0.025); g.closePath(); g.fill();
    return { c, nx: 8, ny: c.height - 8 };
  });
}
// draw text written from t0 (per = s per character); returns the pen tip position or null
export function drawHand(g, o, t) {
  const per = o.per ?? 0.17, spr = handSprite(o.text, o.px, o.color || '#2A1F18'), n = o.text.length;
  const k = (t - o.t0) / per; if (k <= 0 && !(o.quill && t >= o.t0 - 0.17)) return null;
  const x = o.x - spr.w / 2 - spr.pad, y = o.y - spr.asc / 2 - spr.pad;                 // (x, y) = centre of the digits
  const kk = Math.max(0, Math.min(n, k)), i = Math.min(n - 1, Math.floor(kk)), f = kk - i;
  const rx = spr.pad + spr.xs[i] + (spr.xs[i + 1] - spr.xs[i]) * (kk >= n ? 1 : f);
  g.save(); g.globalAlpha *= o.alpha ?? 1;
  if (o.grey) g.filter = `grayscale(${o.grey}) opacity(${1 - 0.45 * o.grey})`;
  g.beginPath(); g.rect(x, y - 4, rx + 1, spr.c.height + 8); g.clip(); g.drawImage(spr.c, x, y); g.restore();
  if (o.strike != null && t >= o.strike) {                                               // red strike-through in 4 frames
    const u = seg(t, o.strike, o.strike + 4 / 30); g.save(); g.strokeStyle = '#E03A2A'; g.lineWidth = Math.max(3, o.px * 0.07); g.lineCap = 'round';
    g.beginPath(); g.moveTo(o.x - spr.w * 0.55, o.y + spr.asc * 0.08); g.lineTo(o.x - spr.w * 0.55 + spr.w * 1.1 * u, o.y - spr.asc * 0.08); g.stroke(); g.restore();
  }
  if (o.underline && t >= o.underline.t) {
    const u = seg(t, o.underline.t, o.underline.t + 0.25); g.save(); g.strokeStyle = o.underline.color || '#F4DE6B'; g.lineWidth = Math.max(4, o.px * 0.09); g.lineCap = 'round';
    g.beginPath(); const x0 = o.x - spr.w * 0.5, y0 = o.y + spr.asc * 0.75; g.moveTo(x0, y0);
    for (let j = 1; j <= 12; j++) { const v = j / 12 * u; g.lineTo(x0 + spr.w * 1.05 * v, y0 - Math.sin(v * Math.PI) * 4 + v * -3); } g.stroke(); g.restore();
  }
  // quill: appears 0.17 s before, rides the tip with a small up/down stroke wobble, leaves 0.13 s after the last char
  if (o.quill) {
    const tEnd = o.t0 + n * per, qa = Math.min(seg(t, o.t0 - 0.17, o.t0 - 0.07), 1 - seg(t, tEnd, tEnd + 0.13));
    if (qa > 0.01) {
      const q = quillSprite(o.quill_len ?? Math.round(o.px * 1.7)), wob = kk < n ? Math.sin(f * Math.PI * 2) : 0;
      const tx = x + Math.min(rx, spr.pad + spr.w) + 2, ty = y + spr.pad + spr.asc * (0.45 - 0.35 * wob) + (kk >= n ? -spr.asc * 0.2 * seg(t, tEnd, tEnd + 0.13) : 0);
      g.save(); g.globalAlpha *= qa; g.drawImage(q.c, tx - q.nx, ty - q.ny); g.restore();
      return { x: tx, y: ty };
    }
  }
  return null;
}
