// TERRA text kit (owner: camtext) — overlay-canvas primitives shared by the text / widget devices (STYLE_BIBLE §12-13).
// Everything is drawn into cached sprites (offscreen canvases) at 1x of the final size, then blitted, so a frame
// costs a few drawImage calls. Fonts: Montserrat 900/800, Caveat 400-700, Oswald 700, Cinzel (core loads them).
const CACHE = new Map();
let SEQ = 0;
const sid = c => c._id || (c._id = 's' + (++SEQ));
export function canvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; }
export function cached(key, build) {
  if (CACHE.has(key)) { const v = CACHE.get(key); CACHE.delete(key); CACHE.set(key, v); return v; }
  const v = build(); CACHE.set(key, v);
  if (CACHE.size > 600) CACHE.delete(CACHE.keys().next().value);
  return v;
}
export const font = (weight, px, family = 'Montserrat') => `${weight} ${px}px ${family}, "Arial Black", Arial, sans-serif`;
const CAPS = {};
// cap height / font size of a family+weight (measured once on 'H')
export function capRatio(weight = 900, family = 'Montserrat', probe = 'H') {
  const k = `${weight}|${family}|${probe}`;
  if (CAPS[k]) return CAPS[k];
  const g = canvas(8, 8).getContext('2d'); g.font = font(weight, 200, family);
  const m = g.measureText(probe); return (CAPS[k] = (m.actualBoundingBoxAscent || 140) / 200);
}
export const hex = (c, a = 1) => { const n = parseInt(c.slice(1), 16); return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };
export function mixHex(a, b, p) {
  const A = parseInt(a.slice(1), 16), B = parseInt(b.slice(1), 16), f = s => [s >> 16 & 255, s >> 8 & 255, s & 255];
  const x = f(A), y = f(B); return '#' + x.map((v, i) => Math.round(v + (y[i] - v) * p).toString(16).padStart(2, '0')).join('');
}
// colour ramp along k = 0..1 through the listed stops
export function ramp(stops, k) {
  if (stops.length === 1) return stops[0];
  const x = Math.max(0, Math.min(1, k)) * (stops.length - 1), i = Math.min(stops.length - 2, Math.floor(x));
  return mixHex(stops[i], stops[i + 1], x - i);
}

// ---- glyph sprite: halo + drop shadow + bevel/extrusion copies (down-right) + flat face (+ optional stroke) ----
// o: {text, px, weight, family, spacing (em), face, depth (px), depthColors [near..far], shadow {color, blur, dx, dy},
//     halo {color, blur, passes}, stroke {color, width}, pad}
// returns {c (canvas), ox, oy (where the text's left/baseline origin sits in c), w (advance), asc, desc}
export function glyphSprite(o) {
  const key = 'G' + JSON.stringify(o);
  return cached(key, () => {
    const px = o.px, wgt = o.weight ?? 900, fam = o.family || 'Montserrat';
    const g0 = canvas(8, 8).getContext('2d'); g0.font = font(wgt, px, fam); g0.letterSpacing = `${(o.spacing ?? 0) * px}px`;
    const m = g0.measureText(o.text), w = m.width, asc = m.actualBoundingBoxAscent, desc = m.actualBoundingBoxDescent;
    const lft = Math.max(0, m.actualBoundingBoxLeft || 0), rgt = Math.max(w, m.actualBoundingBoxRight || w);
    const hb = o.halo ? o.halo.blur * 1.6 : 0, sb = o.shadow ? o.shadow.blur * 1.5 + Math.max(Math.abs(o.shadow.dx || 0), Math.abs(o.shadow.dy || 0)) : 0;
    const pad = Math.ceil((o.pad ?? 0) + Math.max(hb, sb, (o.depth || 0) + 2, (o.stroke ? o.stroke.width : 0) + 2));
    const c = canvas(lft + rgt + 2 * pad, asc + desc + 2 * pad), g = c.getContext('2d');
    const ox = pad + lft, oy = pad + asc;
    g.font = font(wgt, px, fam); g.letterSpacing = `${(o.spacing ?? 0) * px}px`; g.textBaseline = 'alphabetic';
    const shadowOnly = (col, blur, dx, dy, passes = 1) => {
      g.save(); g.shadowColor = col; g.shadowBlur = blur; g.shadowOffsetX = dx + 10000; g.shadowOffsetY = dy; g.fillStyle = '#000';
      for (let i = 0; i < passes; i++) g.fillText(o.text, ox - 10000, oy); g.restore();
    };
    if (o.halo) shadowOnly(o.halo.color, o.halo.blur, 0, 0, o.halo.passes || 1);
    if (o.shadow) shadowOnly(o.shadow.color, o.shadow.blur, (o.shadow.dx || 0) + (o.depth || 0) * 0.5, (o.shadow.dy || 0) + (o.depth || 0) * 0.5);
    const d = o.depth || 0;
    for (let k = d; k >= 1; k--) {            // far copy first, nearest last (stacked-copy extrusion, 1 px steps)
      g.fillStyle = o.depthColors ? ramp(o.depthColors, d > 1 ? (k - 1) / (d - 1) : 0) : '#9397A2';
      const dir = o.dir || [1, 1]; g.fillText(o.text, ox + k * dir[0], oy + k * dir[1]);
    }
    if (o.stroke) { g.lineJoin = 'round'; g.lineWidth = o.stroke.width * 2; g.strokeStyle = o.stroke.color; g.strokeText(o.text, ox, oy); }
    g.fillStyle = o.face || '#ffffff'; g.fillText(o.text, ox, oy);
    return { c, ox, oy, w, asc, desc, lft, rgt };
  });
}
// vertically motion-blurred copy of a sprite (box filter over `len` px, additive average of n copies)
export function blurY(spr, len, keyExtra = '') {
  len = Math.round(len); if (len < 2) return spr;
  return cached('BY' + len + keyExtra + sid(spr.c), () => {
    const n = Math.min(24, Math.max(4, Math.round(len / 2))), c = canvas(spr.c.width, spr.c.height + len), g = c.getContext('2d');
    g.globalCompositeOperation = 'lighter'; g.globalAlpha = 1 / n;
    for (let i = 0; i < n; i++) g.drawImage(spr.c, 0, (i / (n - 1)) * len);
    return Object.assign({}, spr, { c, oy: spr.oy + len / 2 });
  });
}
// isotropic blur copy (canvas filter), cached by radius
export function blurred(spr, r) {
  r = Math.round(r * 2) / 2; if (r < 0.5) return spr;
  return cached('BL' + r + sid(spr.c), () => {
    const p = Math.ceil(r * 3), c = canvas(spr.c.width + 2 * p, spr.c.height + 2 * p), g = c.getContext('2d');
    g.filter = `blur(${r}px)`; g.drawImage(spr.c, p, p);
    return Object.assign({}, spr, { c, ox: spr.ox + p, oy: spr.oy + p });
  });
}
// blit a sprite with its text box centred at (cx, cy) (cy = middle of the cap height), scale s, rotation rot (deg)
export function blitCentered(g, spr, cx, cy, s = 1, rot = 0, alpha = 1, capH = null) {
  if (alpha <= 0.002 || s <= 0.001) return;
  const ch = capH ?? spr.asc;
  g.save(); g.globalAlpha *= Math.min(1, alpha); g.translate(cx, cy); if (rot) g.rotate(rot * Math.PI / 180); g.scale(s, s);
  g.drawImage(spr.c, -spr.ox - spr.w / 2, -spr.oy + ch / 2); g.restore();
}

export function rrect(g, x, y, w, h, r) { g.beginPath(); g.roundRect(x, y, w, h, Math.min(r, h / 2, w / 2)); }

// ---- PILL (STYLE_BIBLE 13a): navy gradient body, team rim, white ExtraBold caps, keyword yellow up to 1.6x ----
// text markup: 'ALMOST [×5]' -> '×5' is the keyword. o: {text, cap (px, 29 default), rim 'gold'|'red'|'grey'|'#hex',
//   key_scale 1.35, spacing 0.01}. returns sprite {c, w, h, cx, cy (pill centre inside c)}
export const RIMS = { gold: '#FFD958', A: '#FFD958', good: '#FFD958', red: '#F0523A', B: '#F0523A', bad: '#F0523A', grey: '#5A6478', neutral: '#FFD958' };
export function pillSprite(o) {
  return cached('P' + JSON.stringify(o), () => {
    const cap = o.cap ?? 29, cr = capRatio(800), px = cap / cr, ks = o.key_scale ?? 1.35, sp = o.spacing ?? 0.01;
    const parts = []; String(o.text).replace(/\[([^\]]*)\]|([^[]+)/g, (m, k, t) => { parts.push(k != null ? { t: k, k: true } : { t, k: false }); return m; });
    const g0 = canvas(8, 8).getContext('2d');
    let tw = 0; for (const p of parts) { g0.font = font(p.k ? 900 : 800, px * (p.k ? ks : 1)); g0.letterSpacing = `${sp * px}px`; p.w = g0.measureText(p.t).width; tw += p.w; }
    const h = Math.round(cap * (o.height ?? 2.3)), padX = cap * (o.pad ?? 1.05), w = Math.round(tw + 2 * padX), rim = o.rim_px ?? 4, r = o.radius ?? Math.max(8, h * 0.17);
    const m = 18, c = canvas(w + 2 * m, h + 2 * m), g = c.getContext('2d'), x = m, y = m;
    const rc = RIMS[o.rim] || o.rim || RIMS.gold;
    g.save(); g.shadowColor = 'rgba(0,0,0,0.62)'; g.shadowBlur = 6; g.shadowOffsetY = 5; g.shadowOffsetX = 1;
    g.fillStyle = '#05080b'; rrect(g, x - 1.5, y - 1.5, w + 3, h + 3, r + 1.5); g.fill(); g.restore();        // 1-2 px black outer line + shadow
    g.fillStyle = rc; rrect(g, x, y, w, h, r); g.fill();                                                          // team rim
    const gr = g.createLinearGradient(0, y + rim, 0, y + h - rim); gr.addColorStop(0, '#233341'); gr.addColorStop(1, '#101922');
    g.fillStyle = gr; rrect(g, x + rim, y + rim, w - 2 * rim, h - 2 * rim, Math.max(2, r - rim)); g.fill();       // navy body
    g.strokeStyle = 'rgba(255,255,255,0.16)'; g.lineWidth = 1; g.beginPath();                                     // 1 px light bevel inside the top
    g.moveTo(x + rim + r * 0.6, y + rim + 1.5); g.lineTo(x + w - rim - r * 0.6, y + rim + 1.5); g.stroke();
    let tx = x + padX; const by = y + h / 2 + cap / 2;
    for (const p of parts) {
      g.font = font(p.k ? 900 : 800, px * (p.k ? ks : 1)); g.letterSpacing = `${sp * px}px`; g.textBaseline = 'alphabetic';
      g.fillStyle = 'rgba(0,0,0,0.35)'; g.fillText(p.t, tx + 1, by + 2);
      g.fillStyle = p.k ? '#F2C230' : '#ffffff'; g.fillText(p.t, tx, by + (p.k ? cap * (ks - 1) * 0.5 : 0)); tx += p.w;
    }
    return { c, w, h, cx: m + w / 2, cy: m + h / 2 };
  });
}
export function blitPill(g, spr, cx, cy, s = 1, rot = 0, alpha = 1) {
  if (alpha <= 0.002 || s <= 0.001) return;
  g.save(); g.globalAlpha *= Math.min(1, alpha); g.translate(cx, cy); if (rot) g.rotate(rot * Math.PI / 180); g.scale(s, s);
  g.drawImage(spr.c, -spr.cx, -spr.cy); g.restore();
}

// ---- FLAG CHIP (STYLE_BIBLE 3d): flag in a 4-5 px white rounded border (r~6), grey lip bottom-right, soft shadow ----
export function flagChipSprite(img, w = 70, h = 44, key = '') {
  return cached(`F${key}|${w}|${h}|${img && img.src}`, () => {
    const b = Math.max(3, Math.round(h * 0.1)), m = 14, c = canvas(w + 2 * m, h + 2 * m), g = c.getContext('2d');
    g.save(); g.shadowColor = 'rgba(0,0,0,0.38)'; g.shadowBlur = 8; g.shadowOffsetX = 2; g.shadowOffsetY = 4;
    g.fillStyle = '#c9c9c9'; rrect(g, m + 1.5, m + 2, w, h, 7); g.fill(); g.restore();                         // lip (card thickness)
    g.fillStyle = '#ffffff'; rrect(g, m, m, w, h, 7); g.fill();
    g.save(); rrect(g, m + b, m + b, w - 2 * b, h - 2 * b, 3); g.clip();
    if (img) g.drawImage(img, m + b, m + b, w - 2 * b, h - 2 * b); else { g.fillStyle = '#888'; g.fillRect(m + b, m + b, w - 2 * b, h - 2 * b); }
    const gl = g.createLinearGradient(0, m, 0, m + h); gl.addColorStop(0, 'rgba(255,255,255,0.10)'); gl.addColorStop(0.45, 'rgba(255,255,255,0)');
    g.fillStyle = gl; g.fillRect(m, m, w, h); g.restore();
    return { c, w, h, cx: m + w / 2, cy: m + h / 2 };
  });
}
// flag image (terra/assets/flags/<iso2>.svg, copied from flag-icons MIT)
export function flagImage(ctx, iso2) { return ctx.assets.image(`~/Desktop/Frontier/terra/assets/flags/${String(iso2).toLowerCase()}.svg`); }
// spring with damping ratio z and angular frequency w (rad/s) from 0 -> 1 (overshoots when z < 1)
export function spring(t, z = 0.6, w = 25) {
  if (t <= 0) return 0; const wd = w * Math.sqrt(Math.max(1e-6, 1 - z * z));
  return 1 - Math.exp(-z * w * t) * (Math.cos(wd * t) + z * w / wd * Math.sin(wd * t));
}
export const clamp01 = x => Math.max(0, Math.min(1, x));
export const seg = (t, a, b) => clamp01((t - a) / Math.max(1e-6, b - a));
// opaque bounding box of an image (alpha > 20), cached — sticker PNGs carry transparent padding around the object
export function opaqueBox(img) {
  return cached('OB' + img.src, () => {
    const c = canvas(img.width, img.height), g = c.getContext('2d'); g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, c.width, c.height).data; let x0 = c.width, y0 = c.height, x1 = 0, y1 = 0;
    for (let y = 0; y < c.height; y += 2) for (let x = 0; x < c.width; x += 2) if (d[(y * c.width + x) * 4 + 3] > 20) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    return { x0, y0, x1, y1, w: Math.max(1, x1 - x0), h: Math.max(1, y1 - y0), cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 };
  });
}
// draw an image so that its opaque box has height h (or width w) centred at (0, 0) of the current transform
export function drawBoxed(g, img, h, w = null) {
  const b = opaqueBox(img), k = w != null ? w / b.w : h / b.h;
  g.drawImage(img, -b.cx * k, -b.cy * k, img.width * k, img.height * k);
}
