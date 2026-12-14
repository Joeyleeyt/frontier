// intros/kit/intros.js — engine v6 intro presets, Chromium canvas scenes (kits.py page contract: build() + frame(t)).
// Registered at runtime by intros/render.py through kits.register_gen_kit(intros/kit/kit.json) — no kits.py edit.
// Every scene draws from t alone (deterministic), on ONE full canvas; images arrive as data URIs in S.images.
// Scene types: rollcall (P6 S0) · strips (P6 S4) · kinetic (P6 S5, alpha) · still (doc/photo push, highlight,
// colour-kill, typed line, annotation flip; P6 S3 / P1 S2) · signpost (P6 S10 + 30-fps exit) · route_badge (P1 exit)
// · dossier (P8 whole module).
let C, X, IM = {};
const TAU = Math.PI * 2;
const eoExpo = x => x >= 1 ? 1 : 1 - Math.pow(2, -10 * x), eiExpo = x => x <= 0 ? 0 : Math.pow(2, 10 * x - 10);
const sCurve = x => x * x * (3 - 2 * x);
const col = (h, a = 1) => { const n = parseInt(h.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
const F = (w, px, fam) => `${w} ${px}px "${fam}"`;

function build() {
  C = document.createElement('canvas'); C.width = W; C.height = H; C.className = 'full';
  scene.appendChild(C); X = C.getContext('2d');
  const bg = S.alpha ? 'transparent' : (S.plate || '#000');        // an overlay scene must clear html's #000 too
  document.documentElement.style.background = bg; document.body.style.background = bg;
  if (S.alpha) for (const id of ['ground', 'vig', 'grain']) { const e = document.getElementById(id); if (e) e.style.display = 'none'; }
  const imgs = S.images || {};
  window.__wait = Promise.all(Object.keys(imgs).map(k => new Promise(res => {
    const im = new Image(); im.onload = () => { IM[k] = im; res(); }; im.onerror = () => res(); im.src = imgs[k];
  })));
  // a seeded grain tile drawn once (texture is a property of the source: archive grain, plate fibre)
  const g = document.createElement('canvas'); g.width = g.height = 256; const gx = g.getContext('2d');
  const id = gx.createImageData(256, 256); let s = (S.seed || 7) * 7919;
  for (let i = 0; i < id.data.length; i += 4) { s = (s * 16807) % 2147483647; const v = s & 255; id.data[i] = id.data[i + 1] = id.data[i + 2] = v; id.data[i + 3] = 255; }
  gx.putImageData(id, 0, 0); IM.__grain = g;
}

function grainPass(op, t) {
  if (!op) return; X.save(); X.globalAlpha = op; X.globalCompositeOperation = 'overlay';
  const ox = Math.floor((t * 97) % 256), oy = Math.floor((t * 61) % 256);
  X.fillStyle = X.createPattern(IM.__grain, 'repeat'); X.translate(-ox, -oy); X.fillRect(0, 0, W + 256, H + 256); X.restore();
}
function vignette(strength = 0.55, inner = 0.35) {
  const g = X.createRadialGradient(W / 2, H / 2, H * inner, W / 2, H / 2, H * 1.05);
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(0,0,0,${strength})`); X.fillStyle = g; X.fillRect(0, 0, W, H);
}
function halftone(op, cell = 3.4, ang = 35) {   // a printed dot screen on the mid-tones (P8 finish)
  if (!op) return; X.save(); X.globalAlpha = op; X.globalCompositeOperation = 'multiply';
  if (!IM.__dots) { const d = document.createElement('canvas'), n = Math.ceil(cell * 4); d.width = d.height = n;
    const dx = d.getContext('2d'); dx.fillStyle = '#fff'; dx.fillRect(0, 0, n, n); dx.fillStyle = '#9a9a9a';
    for (let y = cell / 2; y < n; y += cell) for (let x = cell / 2; x < n; x += cell) { dx.beginPath(); dx.arc(x, y, cell * 0.28, 0, TAU); dx.fill(); }
    IM.__dots = d; }
  X.translate(W / 2, H / 2); X.rotate(ang * Math.PI / 180); X.fillStyle = X.createPattern(IM.__dots, 'repeat');
  X.fillRect(-W, -W, 2 * W, 2 * W); X.restore();
}
// draw an image to cover a box, with zoom z around a focus (fx, fy in 0..1 of the image) — sub-pixel, no judder
function cover(im, x, y, w, h, z = 1, fx = 0.5, fy = 0.5, filter = '') {
  if (!im) return; const s = Math.max(w / im.width, h / im.height) * z;
  const dw = im.width * s, dh = im.height * s;
  let dx = x + w / 2 - fx * dw, dy = y + h / 2 - fy * dh;
  dx = Math.min(x, Math.max(x + w - dw, dx)); dy = Math.min(y, Math.max(y + h - dh, dy));
  X.save(); X.beginPath(); X.rect(x, y, w, h); X.clip(); if (filter) X.filter = filter; X.drawImage(im, dx, dy, dw, dh); X.restore();
  return { s, dx, dy, dw, dh };
}
function typedText(str, t0, cps, t) { const n = Math.max(0, Math.floor((t - t0) * cps + 1e-6)); return String(str).slice(0, n); }

function frame(t) {
  const f = SCENES[S.type]; if (!f) throw new Error('intros kit: unknown scene ' + S.type);
  X.setTransform(1, 0, 0, 1, 0, 0); X.globalAlpha = 1; X.filter = 'none'; X.globalCompositeOperation = 'source-over';
  if (S.alpha) X.clearRect(0, 0, W, H); else { X.fillStyle = S.plate || '#000'; X.fillRect(0, 0, W, H); }
  f(t);
}
const SCENES = {};

// ── P6 S0: ROLL-CALL on one flat dark map plane (y05_intro_30fps 00:00-00:04) ─────────────────────────────────────
// S.land = [[x,y,...], ...] context rings (map units, y down); S.items = [{name, sub, rings, cx, cy, span, t_in,
// t_name, t_out}] — enter bottom-right overscaled, settle expo-out, slow push, whip exit up-left (5-10 f).
function ringPath(rings, cam) {
  X.beginPath();
  for (const r of rings) { for (let i = 0; i < r.length; i += 2) { const x = (r[i] - cam.cx) * cam.k + cam.ox, y = (r[i + 1] - cam.cy) * cam.k + cam.oy;
    if (i === 0) X.moveTo(x, y); else X.lineTo(x, y); } X.closePath(); }
}
SCENES.rollcall = function (t) {
  const items = S.items || [];
  let it = items[0];
  for (const c of items) if (t >= c.t_in) it = c;
  const u = t - it.t_in, last = it === items[items.length - 1];
  const settle = eoExpo(clamp(u / 0.55)), whip = it.t_out ? ei3(seg(t, it.t_out - 0.24, it.t_out)) : 0;
  const push = 1 + 0.035 * Math.max(0, u) * (last ? 1.6 : 1);
  const k0 = (W * 0.42) / it.span;
  const cam = { cx: it.cx, cy: it.cy, k: k0 * lerp(1.45, 1, settle) * push * (1 + 0.6 * whip),
                ox: W * 0.5 + lerp(W * 0.38, 0, settle) - W * 0.9 * whip, oy: H * 0.47 + lerp(H * 0.3, 0, settle) - H * 0.7 * whip };
  // plane: plate, land a hair lighter, coast lines faint (generalised water lines), grain
  X.fillStyle = S.sea || S.plate; X.fillRect(0, 0, W, H);
  ringPath(S.land || [], cam); X.fillStyle = S.landc || col(S.ink, 0.07); X.fill('evenodd');
  X.lineWidth = 1.2; X.strokeStyle = col(S.ink, 0.13); X.stroke();
  ringPath(it.rings, cam); X.fillStyle = S.accent; X.fill('evenodd');
  X.lineWidth = 2.6; X.strokeStyle = col(S.ink, 0.9); X.stroke();
  // 2-line label beside the place: bold grotesk name / serif sub-line, rising per letter (~45 chars/s)
  const lx = cam.ox + Math.min(it.span * cam.k * 0.42, W * 0.3) + 30, ly = cam.oy - 70;
  const tn = it.t_name - 0.05;
  X.save(); X.textBaseline = 'alphabetic';
  const nm = typedText(it.name, tn, 45, t), sb = typedText(it.sub || '', tn + 0.12, 45, t);
  X.font = F(700, 66, S.display || 'Inter'); X.fillStyle = S.ink;
  let x = lx; for (let i = 0; i < nm.length; i++) { const age = t - (tn + i / 45); const rise = 18 * (1 - eo3(clamp(age / 0.12)));
    X.globalAlpha = clamp(age / 0.06); X.fillText(nm[i], x, ly + rise); x += X.measureText(nm[i]).width; }
  X.font = F(400, 34, S.serif || 'Gelasio Italic'); x = lx;
  for (let i = 0; i < sb.length; i++) { const age = t - (tn + 0.12 + i / 45); X.globalAlpha = 0.86 * clamp(age / 0.06);
    X.fillText(sb[i], x, ly + 46 + 12 * (1 - eo3(clamp(age / 0.12)))); x += X.measureText(sb[i]).width; }
  X.restore();
  grainPass(0.16, t); vignette(0.5, 0.45);
};

// ── P6 S4: 3-STRIP card + the stake number typed per character (y05_intro_30fps 00:05) ───────────────────────────
SCENES.strips = function (t) {
  const keys = S.strips || [], n = keys.length || 3, bh = H / n;
  const t_num = S.t_num0 != null ? S.t_num0 : 1.0;
  const hit = eo3(seg(t, t_num, t_num + 0.27));
  for (let i = 0; i < n; i++) {
    const k = keys[i] || {}; const z = (1 + 0.012 * t) * (1 + 0.09 * hit);
    cover(IM[k.img], 0, i * bh, W, bh + 1, z, k.fx || 0.5, k.fy || 0.5, `grayscale(1) contrast(1.08) brightness(0.82) blur(${(2.6 * hit).toFixed(2)}px)`);
    X.fillStyle = col('#000000', 0.22); X.fillRect(0, i * bh, W, bh);
  }
  LBL.reset();                                    // moments/motion 10-14: number first, then the strip labels via LBL
  X.fillStyle = col('#000000', 0.9); for (let i = 1; i < n; i++) X.fillRect(0, i * bh - 2, W, 4);
  // the number: one glyph per 1.8 f, each rising 40 px, from t_num0 to t_num1 (the unit word)
  const s = S.number || '', per = Math.max(1.8 / 30, ((S.t_num1 || t_num + 0.8) - t_num) / Math.max(1, s.length));
  X.save(); X.font = F(900, 190, S.display || 'Archivo Black'); X.textBaseline = 'alphabetic';
  const total = X.measureText(s).width; let x = W / 2 - total / 2; const y = H * 0.56;
  if (t >= t_num) LBL.boxes.push(LBL.box(s, W / 2 - total / 2, y, 'left'));
  for (let i = 0; i < s.length; i++) { const a = t - (t_num + i * per); if (a < 0) break;
    X.globalAlpha = 1; X.fillStyle = S.accent; X.shadowColor = 'rgba(0,0,0,0.55)'; X.shadowBlur = 24;
    X.fillText(s[i], x, y + 40 * (1 - eo3(clamp(a / 0.15)))); x += X.measureText(s[i]).width; }
  X.shadowBlur = 0;
  const ua = clamp((t - (S.t_num1 || t_num + 0.8)) / 0.2);
  X.globalAlpha = ua; X.font = F(700, 40, S.label_face || 'Inter'); X.fillStyle = S.ink; X.textAlign = 'center';
  if (t >= t_num) { const ub = LBL.box(S.unit || ' ', W / 2, y + 66, 'center'); if (LBL.free(ub)) LBL.boxes.push(ub); if (ua > 0) X.fillText(S.unit || '', W / 2, y + 66); }
  X.font = F(400, 22, S.data || 'Courier Prime'); X.globalAlpha = 0.7 * ua; if (ua > 0) LBL.text(S.source || '', W / 2, y + 106, [[0, 34]]);
  X.restore();
  // strip labels bottom-left of their band; one meeting the number / unit tries higher in its band, then the right edge
  X.save(); X.font = F(400, 30, S.data || 'Courier Prime'); X.textBaseline = 'alphabetic'; X.textAlign = 'left';
  for (let i = 0; i < n; i++) { const k = keys[i] || {}, lab = k.label || ''; if (!lab) continue;
    const lw = X.measureText(lab).width, y0 = i * bh + bh - 32;
    for (const [lx, ly] of [[46, y0], [46, y0 - 52], [W - 58 - lw, y0], [W - 58 - lw, y0 - 52]]) {
      const b = LBL.box(lab, lx, ly, 'left', 14); if (!LBL.free(b)) continue; LBL.boxes.push(b);
      X.fillStyle = col('#000000', 0.55 * (1 - 0.5 * hit)); X.fillRect(lx - 12, ly - 30, lw + 24, 42);
      X.fillStyle = col(S.ink, 0.92 * (1 - 0.5 * hit)); X.fillText(lab, lx, ly); break; } }
  X.restore();
  grainPass(0.14, t); vignette(0.45, 0.4);
};

// ── P6 S5: KINETIC LINE (alpha overlay over a moving shot, y05_intro_30fps 00:09) ─────────────────────────────────
// S.lines = [[{w, t}], ...] — each word hard-on at its onset; the line drifts left; the next clause REPLACES it;
// fill neutral -> accent over 0.6 s ending with the voice (S.t_end).
SCENES.kinetic = function (t) {
  const lines = S.lines || [];
  let li = 0; for (let i = 0; i < lines.length; i++) if (lines[i].length && t >= lines[i][0].t - 0.02) li = i;
  const L = lines[li] || []; if (!L.length) return;
  const t0 = L[0].t, span = Math.max(0.5, ((lines[li + 1] && lines[li + 1][0]) ? lines[li + 1][0].t : D) - t0);
  const words = L.map(o => o.w.toUpperCase());
  // measured fit: the whole clause stays inside 86 % of the width for its whole drift (100-220 px/s, §10 P6)
  let size = S.size || 104; X.font = F(900, size, S.display || 'Archivo Black');
  const widthOf = () => words.reduce((a, w) => a + X.measureText(w).width, 0) + X.measureText(' ').width * (words.length - 1);
  const v = S.drift || 140; while (size > 56 && widthOf() + v * span > W * 0.86) { size -= 4; X.font = F(900, size, S.display || 'Archivo Black'); }
  const full = widthOf(), sp = X.measureText(' ').width, drift = -v * Math.max(0, t - t0);
  const mix = clamp((t - ((S.t_end || D) - 0.6)) / 0.6);
  X.save(); X.textBaseline = 'middle';
  let x = W / 2 - full / 2 + v * span / 2 + drift; const y = H * (S.y || 0.46);
  const a = parseInt(S.accent.slice(1), 16), n = parseInt((S.neutral || '#EDEDED').slice(1), 16);
  const c = [0, 1, 2].map(i => Math.round(lerp((n >> (16 - 8 * i)) & 255, (a >> (16 - 8 * i)) & 255, mix)));
  X.shadowColor = 'rgba(0,0,0,0.6)'; X.shadowBlur = 30; X.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
  for (let i = 0; i < words.length; i++) { if (t >= L[i].t - 2 / 30) X.fillText(words[i], x, y); x += X.measureText(words[i]).width + sp; }
  X.restore();
};

// ── a still (document page or photo) moved as a print: push, highlighter sweep, colour-kill + defocus, a sentence
// typed AHEAD of the voice with an accent underline, a world-tracked annotation that flips, a provenance credit ──
SCENES.still = function (t) {
  const im = IM[S.img]; let z = lerp(S.z0 || 1.0, S.z1 || 1.06, eio3(clamp(t / D)));
  let pfx = S.fx || 0.5, pfy = S.fy || 0.5;
  if (S.punch && t >= S.punch.t) { z *= S.punch.z || 1.3; pfx = S.punch.fx == null ? pfx : S.punch.fx; pfy = S.punch.fy == null ? pfy : S.punch.fy; }  // a hard punch-in ON its noun
  const kill = S.kill ? eo3(seg(t, S.kill.t0, S.kill.t0 + 0.67)) : 0;
  const filt = `${S.grey ? 'grayscale(1) ' : ''}saturate(${(1 - kill).toFixed(3)}) blur(${(3.2 * kill).toFixed(2)}px) brightness(${(1 - 0.35 * kill).toFixed(3)})`;
  if (S.bg) { X.fillStyle = S.bg; X.fillRect(0, 0, W, H); }
  const box = S.fit === 'contain' ? (() => { const s = Math.min(W * 0.9 / im.width, H * 0.92 / im.height) * z; const w = im.width * s, h = im.height * s;
      X.save(); X.filter = filt; X.shadowColor = 'rgba(0,0,0,0.6)'; X.shadowBlur = 50; X.drawImage(im, W / 2 - w / 2 + (S.dx || 0), H / 2 - h / 2, w, h); X.restore();
      return { s, dx: W / 2 - w / 2 + (S.dx || 0), dy: H / 2 - h / 2, dw: w, dh: h }; })()
    : cover(im, 0, 0, W, H, z, pfx, pfy, filt);
  if (S.highlight && box) {                     // highlighter sweep over a line of the real page (image fractions)
    const h = S.highlight, p = eo3(seg(t, h.t0, h.t0 + (h.dur || 0.5)));
    X.save(); X.globalCompositeOperation = 'multiply'; X.fillStyle = col(h.color || S.accent, 0.75);
    X.fillRect(box.dx + h.box[0] * box.dw, box.dy + h.box[1] * box.dh, h.box[2] * box.dw * p, h.box[3] * box.dh); X.restore();
  }
  if (S.annot && box) {                          // world-tracked verdict annotation, flips with 0.25 s swap + pop
    const a = S.annot, ax = box.dx + a.x * box.dw, ay = box.dy + a.y * box.dh;
    const flips = (a.flips || (a.flip ? [a.flip] : [])).filter(f => t >= f.t);       // each flip: 0.25 s swap + 0.2 s pop
    const cur = flips.length ? flips[flips.length - 1] : null, prev = flips.length > 1 ? flips[flips.length - 2].lines : a.lines;
    const on = eback(clamp((t - a.t_on) / 0.3)), fl = cur ? clamp((t - cur.t) / 0.25) : 1;
    const lines = cur ? (fl < 0.5 ? prev : cur.lines) : a.lines, sc = (cur && fl < 1) ? Math.abs(Math.cos(fl * Math.PI)) : 1;
    const pop = cur && t > cur.t + 0.25 ? 1 + 0.12 * Math.sin(Math.PI * clamp((t - cur.t - 0.25) / 0.2)) : 1;
    const last = flips.length && flips.length === (a.flips || [a.flip]).length;
    if (t >= a.t_on) { X.save(); X.translate(ax, ay); X.scale(on * pop, on * sc * pop); X.rotate(-0.04);
      X.scale(1.45, 1.45); X.font = F(700, 50, S.display || 'Barlow Condensed'); const w = Math.max(...lines.map(l => X.measureText(l).width)) + 56;
      X.strokeStyle = last && fl >= 0.5 ? S.accent : col(S.ink, 0.95); X.lineWidth = 5; X.fillStyle = 'rgba(8,10,12,0.62)';
      X.beginPath(); X.rect(-w / 2, -66, w, 132); X.fill(); X.stroke(); X.fillStyle = last && fl >= 0.5 ? S.accent : S.ink; X.textAlign = 'center';
      X.font = F(700, 30, S.data || 'Courier Prime'); X.fillText(lines[0], 0, -18); X.font = F(700, 54, S.display || 'Barlow Condensed'); X.fillText(lines[1], 0, 40);
      X.restore(); }
  }
  if (S.typed) {                                 // the sentence typed ahead of the voice, keyword underlined after its noun
    const ty = S.typed, ws = ty.words || [];
    X.save(); X.font = F(600, 50, S.body || 'Inter SemiBold'); X.textAlign = 'left'; X.textBaseline = 'alphabetic';
    const full = ws.map(o => o.w).join(' '), tw = X.measureText(full).width; let x = W / 2 - tw / 2; const y = H * 0.5;
    const dim = S.dim_at ? 1 - clamp((t - S.dim_at) / (2 / 30)) * 0.6 : 1;
    X.shadowColor = 'rgba(0,0,0,0.7)'; X.shadowBlur = 18;
    for (const o of ws) { const lead = ty.lead || 0.35; const n = Math.max(0, Math.min(o.w.length, Math.floor((t - (o.t - lead)) * 30)));
      X.fillStyle = col(S.ink, dim); X.fillText(o.w.slice(0, n), x, y);
      const ww = X.measureText(o.w + ' ').width;
      if (o.key && ty.t_key != null) { const p = eo3(seg(t, ty.t_key + 5 / 30, ty.t_key + 5 / 30 + 0.3));
        X.fillStyle = S.accent; const th = lerp(5, 14, p); X.fillRect(x, y + 16, (ww - 12) * p, th); }
      x += ww; }
    X.restore();
  }
  if (S.credit) { const ct = S.credit_t == null ? 0 : S.credit_t; if (t >= ct) { X.save(); X.font = F(400, 24, S.data || 'Courier Prime');
    X.fillStyle = col('#FFFFFF', 0.78); X.textAlign = 'right'; X.shadowColor = 'rgba(0,0,0,0.85)'; X.shadowBlur = 8;
    X.fillText(typedText(S.credit, ct, 60, t), W - 34, H - 30); X.restore(); } }
  grainPass(S.grain == null ? 0.12 : S.grain, t); vignette(S.vig == null ? 0.45 : S.vig, 0.42);
};

// ── P6 S10 + exit: BLACK CARD typed word by word 2-9 f early, ONE italic keyword in the card's accent; then the next
// shot fades up UNDER the text over 0.73 s (the first smooth 30-fps frames — the stepped span ends at S.t_exit) ──
SCENES.signpost = function (t) {
  X.fillStyle = '#060708'; X.fillRect(0, 0, W, H);
  if (S.exit_img && t >= S.t_exit) { X.save(); X.globalAlpha = eio3(clamp((t - S.t_exit) / 0.73));
    cover(IM[S.exit_img], 0, 0, W, H, 1.02 + 0.02 * (t - S.t_exit), S.fx || 0.5, S.fy || 0.35, 'brightness(0.8)'); X.restore(); vignette(0.5, 0.4); }
  if (S.exit_img && t >= S.t_exit) { const a = 0.55 * clamp((t - S.t_exit) / 0.73); const yy = H * (S.y || 0.7);   // keep the line legible
    const g = X.createLinearGradient(0, yy - 140, 0, yy + 120); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(0.5, `rgba(0,0,0,${a})`); g.addColorStop(1, 'rgba(0,0,0,0)');
    X.fillStyle = g; X.fillRect(0, yy - 140, W, 260); }
  const ws = S.words || []; X.save(); X.textBaseline = 'alphabetic';
  const fontOf = o => o.key ? F(400, 54, S.serif || 'Gelasio Italic') : F(300, 50, S.light || 'Montserrat Light');
  let tw = 0; for (const o of ws) { X.font = fontOf(o); tw += X.measureText(o.w + ' ').width; }
  let x = W / 2 - tw / 2; const y = H * (S.y || 0.7);
  for (const o of ws) { X.font = fontOf(o); const lead = o.lead == null ? 5 / 30 : o.lead;
    if (t >= o.t - lead) { X.fillStyle = o.key ? S.accent : col(S.ink, 0.92); X.shadowColor = 'rgba(0,0,0,0.75)'; X.shadowBlur = 14; X.fillText(o.w, x, y); }
    x += X.measureText(o.w + ' ').width; }
  X.restore(); grainPass(0.1, t);
};

// ── P1 exit: ROUTE ON A PLATE (dashed light racing along the path, pin +0.26 s after the destination word) and the
// CHAPTER CLOCK BADGE (enters 1 f after its cut at 2.0x, settles 1.0x by +0.55 s, tilt -6.5 deg, page flip 0.20 s) ──
function routePoint(p, q) {   // free-return figure: Earth (bottom-left) -> behind the Moon (top-right) -> Earth
  const E = [W * 0.2, H * 0.72], M = [W * 0.78, H * 0.3];
  const a = [E[0] + 40, E[1] - 60], b = [M[0] - 420, M[1] + 260], c = [M[0] + 150, M[1] - 220], d = [M[0] + 190, M[1] + 80];
  const e = [M[0] - 300, M[1] + 420], f = [E[0] + 60, E[1] + 30];
  const bz = (p0, p1, p2, p3, u) => [0, 1].map(i => (1 - u) ** 3 * p0[i] + 3 * (1 - u) ** 2 * u * p1[i] + 3 * (1 - u) * u * u * p2[i] + u ** 3 * p3[i]);
  return q < 0.5 ? bz(a, b, c, d, q * 2) : bz(d, [d[0] + 20, d[1] + 200], e, f, (q - 0.5) * 2);
}
function disc(im, x, y, r, tint) {
  X.save(); X.beginPath(); X.arc(x, y, r, 0, TAU); X.clip();
  if (im) cover(im, x - r, y - r, 2 * r, 2 * r, 1.0, S.disc_fx || 0.5, 0.5); else { X.fillStyle = tint; X.fillRect(x - r, y - r, 2 * r, 2 * r); }
  X.restore(); X.strokeStyle = col(S.ink, 0.5); X.lineWidth = 2; X.beginPath(); X.arc(x, y, r, 0, TAU); X.stroke();
}
SCENES.route_badge = function (t) {
  const pb = eio3(seg(t, S.t_pull || D, (S.t_pull || D) + 1.4)), z = (1 + 0.025 * t) * lerp(1, 0.82, pb);
  X.fillStyle = S.plate; X.fillRect(0, 0, W, H);
  X.save(); X.translate(W / 2, H / 2); X.scale(z, z); X.translate(-W / 2, -H / 2);
  // the plate: a receding grid moving forward
  X.strokeStyle = col(S.ink, 0.06); X.lineWidth = 1;
  for (let i = 0; i < 26; i++) { const yy = H * 0.55 + Math.pow(((i + (t * 0.8) % 1) / 26), 2) * H * 0.6; X.beginPath(); X.moveTo(0, yy); X.lineTo(W, yy); X.stroke(); }
  for (let i = -14; i <= 14; i++) { X.beginPath(); X.moveTo(W / 2 + i * 40, H * 0.55); X.lineTo(W / 2 + i * 260, H * 1.2); X.stroke(); }
  const E = [W * 0.2, H * 0.72], M = [W * 0.78, H * 0.3];
  disc(IM[S.earth_img], E[0], E[1], 92, '#2b5d8a'); disc(IM[S.moon_img], M[0], M[1], 58, '#888');
  const p = eio3(seg(t, S.t_route0 || 0.2, S.t_route1 || 2.2)), N = 220;
  X.save(); X.setLineDash([22, 16]); X.lineDashOffset = -t * 120; X.strokeStyle = S.accent; X.lineWidth = 4; X.shadowColor = S.accent; X.shadowBlur = 14;
  X.beginPath(); for (let i = 0; i <= N * p; i++) { const q = routePoint(0, i / N); if (i === 0) X.moveTo(q[0], q[1]); else X.lineTo(q[0], q[1]); } X.stroke(); X.restore();
  if (p > 0 && p < 1) { const h = routePoint(0, p); X.fillStyle = '#fff'; X.shadowColor = S.accent; X.shadowBlur = 30; X.beginPath(); X.arc(h[0], h[1], 7, 0, TAU); X.fill(); X.shadowBlur = 0; }
  X.font = F(400, 24, S.data || 'Courier Prime'); X.fillStyle = col(S.ink, 0.8);
  X.fillText(S.l_earth || 'EARTH', E[0] - 40, E[1] + 130); X.fillText(S.l_moon || 'MOON', M[0] - 30, M[1] - 84);
  X.fillStyle = col(S.ink, 0.6 * clamp((t - (S.t_route0 || 0)) / 0.4)); X.fillText(S.l_path || 'FREE-RETURN PATH', W * 0.43, H * 0.2);
  if (S.t_pin != null && t >= S.t_pin) { const k = eback(clamp((t - S.t_pin) / 0.3)); X.save(); X.translate(E[0], E[1] - 100); X.scale(k, k);
    X.fillStyle = S.accent; X.beginPath(); X.arc(0, -18, 18, 0, TAU); X.fill(); X.beginPath(); X.moveTo(-12, -8); X.lineTo(0, 16); X.lineTo(12, -8); X.fill(); X.restore(); }
  X.restore();
  if (S.t_badge != null && t >= S.t_badge) {
    const u = t - S.t_badge, k = lerp(2.0, 1.0, eo3(clamp(u / 0.55))), bw = 660, bh = 300;
    X.fillStyle = col('#000000', 0.35 * clamp(u / 0.3)); X.fillRect(0, 0, W, H);
    X.save(); X.translate(W / 2, H * 0.47); X.rotate(-6.5 * Math.PI / 180); X.scale(k, k);
    X.shadowColor = 'rgba(0,0,0,0.55)'; X.shadowBlur = 40; X.fillStyle = S.paper || '#EEE8DC'; X.beginPath(); X.roundRect(-bw / 2, -bh / 2, bw, bh, 18); X.fill(); X.shadowBlur = 0;
    X.fillStyle = S.accent; X.fillRect(-bw / 2, -bh / 2, bw, 62);
    X.fillStyle = '#111'; X.textAlign = 'center'; X.font = F(700, 34, S.display || 'Barlow Condensed'); X.fillText(S.badge_top || '', 0, -bh / 2 + 44);
    const fl = clamp((u - 0.12) / 0.2); X.save(); X.scale(1, fl < 1 ? Math.max(0.02, Math.abs(Math.cos(fl * Math.PI))) : 1);
    X.font = F(700, 162, S.display || 'Barlow Condensed'); X.fillText(fl < 0.5 ? (S.badge_from || S.badge_value) : S.badge_value, 0, 66); X.restore();
    X.font = F(400, 24, S.data || 'Courier Prime'); X.fillStyle = '#333'; X.fillText(S.badge_label || '', 0, bh / 2 - 22);
    X.restore();
  }
  grainPass(0.12, t); vignette(0.55, 0.4);
};

// ── P8 DOSSIER REVEAL, long variant — ONE continuous 2.5D composition, 0 cuts (t3 00:00-00:06 + t4/t5 devices) ────
// print rises on a half-disc stage + prop fans in -> fly-out (prop up, stage right, S-curve push) -> typewriter name +
// 4-line bio finishing on one frame -> pan + lights-off -> scrubbing year ruler -> ribbon-unroll page with the line
// highlighted -> streak-scramble number BEHIND the print, locking 0.08 s before its word -> stat hold.
function print_(im, cx, cy, h, rot, glow, alpha = 1) {   // a B&W archive print: moved whole, never cut out
  if (!im) return; const w = h * im.width / im.height, b = h * 0.022;
  X.save(); X.globalAlpha = alpha; X.translate(cx, cy); X.rotate(rot);
  if (glow) { X.shadowColor = col(S.accent, 0.55 * glow); X.shadowBlur = 140; X.fillStyle = col(S.accent, 0.25 * glow); X.fillRect(-w / 2, -h / 2, w, h); }
  X.shadowColor = 'rgba(0,0,0,0.55)'; X.shadowBlur = 38; X.shadowOffsetX = 10; X.shadowOffsetY = 16;
  X.fillStyle = '#F4F1EA'; X.fillRect(-w / 2 - b, -h / 2 - b, w + 2 * b, h + 2 * b);
  X.shadowColor = 'transparent'; X.filter = 'grayscale(1) contrast(1.05)'; X.drawImage(im, -w / 2, -h / 2, w, h); X.restore();
}
SCENES.dossier = function (t) {
  const T = S.t || {}, dark = eio3(seg(t, (T.flip || 99) + 0.39, (T.flip || 99) + 0.61));
  const pan = sCurve(seg(t, T.flip || 99, (T.flip || 99) + 1.0)) * W * 0.32;
  // the camera never rests (law 6): a slow push + drift over the whole module, on top of every layer move
  const cz = 1 + 0.1 * (t / D), cdx = 26 * Math.sin(t * 0.45);
  X.fillStyle = S.plate; X.fillRect(0, 0, W, H);
  X.save(); X.translate(W / 2 + cdx, H / 2); X.scale(cz, cz); X.translate(-W / 2, -H / 2);
  const g = X.createRadialGradient(W * 0.55, H * 0.45, 80, W * 0.55, H * 0.45, W * 0.75);
  g.addColorStop(0, 'rgba(255,255,255,0.18)'); g.addColorStop(1, 'rgba(0,0,0,0.38)'); X.fillStyle = g; X.fillRect(-60, -40, W + 120, H + 80);
  if (dark > 0) { X.save(); X.globalAlpha = dark; X.fillStyle = '#07080A'; X.fillRect(-60, -40, W + 120, H + 80);
    const lift = T.steel != null ? 0.32 * eo3(clamp((t - T.steel) / 0.6)) * (1 - clamp((t - (T.doc || 99)) / 0.6)) : 0;   // the steel works come up on 'steel'
    if (IM[S.img_room]) { X.globalAlpha = dark * (0.2 + lift); cover(IM[S.img_room], -pan * 0.3 - 60, -40, W * 1.4, H + 80, 1.0 + 0.04 * lift, 0.5, 0.5, `grayscale(1) blur(${(2 - 3 * lift).toFixed(2)}px)`); } X.restore();
    if (lift > 0.02 && S.room_credit) { X.font = F(400, 21, S.data || 'Courier Prime'); X.fillStyle = col('#EDEAE3', 2.2 * lift); X.textAlign = 'right'; X.fillText(S.room_credit, W - 40, H - 34); X.textAlign = 'left'; } }
  const drift = 30 * (1 - eo3(clamp((t - (T.rise || 0)) / 1.2)));
  const stageX = W * 0.66 + eiExpo(clamp((t - (T.fly || 99) - 0.1) / 0.5)) * W * 0.8;
  X.fillStyle = col('#0A0B0D', 0.9 * (1 - dark)); X.beginPath(); X.arc(stageX - pan * 0.2, H + 60 + drift, 470, Math.PI, 0); X.fill();
  if (IM[S.img_prop]) { const a = eo5(clamp((t - (T.rise || 0)) / 1.0)), up = eiExpo(clamp((t - (T.fly || 99)) / 0.45));
    const px = lerp(-W * 0.35, W * 0.28, a), py = H * 0.47 - up * H * 1.4, rot = lerp(-0.42, -0.1, a);
    print_(IM[S.img_prop], px - pan, py, H * 0.5, rot, 0, 1);
    if (S.prop_credit && up < 0.05) { X.font = F(400, 20, S.data || 'Courier Prime'); X.fillStyle = col(S.ink, 0.75 * a); X.fillText(S.prop_credit, px - W * 0.17, py + H * 0.29); } }
  // the subject print: rises, S-curve push through the pause, steps left for the page, comes back SMALL for the number
  const rise = eo5(clamp((t - (T.rise || 0)) / 1.2)), push = 1 + 0.12 * sCurve(seg(t, T.fly || 99, (T.fly || 99) + 2.5));
  const toDoc = eio3(seg(t, T.doc || 99, (T.doc || 99) + 0.8)), toNum = eio3(seg(t, (T.num || 99) - 0.9, (T.num || 99) - 0.2));
  const nx = S.num_x == null ? 0.5 : S.num_x, px_ = S.num_print_x == null ? 0.5 : S.num_print_x;   // a whole print sits beside its number
  let cx = lerp(W * 0.7 - pan * 0.25, W * 0.27, toDoc); cx = lerp(cx, W * px_, toNum);
  const cy = H * 0.5 + (1 - rise) * H * 0.9 + drift + toNum * H * 0.02;
  const hh = H * 0.74 * push * lerp(1, 0.84, toDoc) * lerp(1, (S.num_print_h || 0.66) / 0.84, toNum);
  // the NUMBER behind the print: streak-scramble, locks 0.08 s before its word, light falls off from the head
  if (t >= (T.num || 99) - 0.6) {
    const lock = t >= T.num, s = S.number || '', u = t - (T.num - 0.6);
    X.save(); X.font = F(800, S.num_size || 330, S.display || 'Montserrat'); X.textAlign = 'center'; X.textBaseline = 'middle';
    const glow = 1 + 0.1 * clamp((t - T.num) / 1.0);
    const lg = X.createRadialGradient(cx, cy - hh * 0.22, 60, cx, cy - hh * 0.22, W * 0.55);
    lg.addColorStop(0, col(S.accent, 1)); lg.addColorStop(1, col(S.accent, 0.45));
    X.fillStyle = lg; X.shadowColor = col(S.accent, 0.85); X.shadowBlur = 70 * glow;
    if (lock) X.fillText(s, W * nx, H * 0.42);
    else { const r = (k) => { let i = 0; return s.replace(/\d/g, () => String(Math.floor(((k * 9301 + (i++) * 7919 + Math.floor(u * 30) * 4919) % 233280) / 23328) % 10)); };
      for (let k = 0; k < 4; k++) { X.globalAlpha = 0.22 + 0.15 * k; X.fillText(r(Math.floor(u * 30) + k), W * nx + (1 - u / 0.6) * (220 - 70 * k), H * 0.42); } }
    X.restore();
    if (lock) { const la = clamp((t - T.num - 0.3) / 0.3); X.save(); X.globalAlpha = la; X.textAlign = 'center'; X.fillStyle = S.ink_dark || '#EDEAE3';
      X.font = F(400, 40, S.body || 'Montserrat Book'); X.fillText(S.num_label || '', W * nx, H * (S.num_label_y || 0.62));
      X.font = F(400, 22, S.data || 'Courier Prime'); X.globalAlpha = 0.7 * la; X.fillText(S.num_source || '', W * nx, H * (S.num_label_y || 0.62) + 40); X.restore(); }
  }
  print_(IM[S.img_print], cx, cy, hh, 0, 0.6 + 0.4 * dark, 1);
  // typewriter name + 4-line bio (finish on the same frame), the block slides 90 px left, runs off with the pan (1.3x)
  if (T.name != null && t >= T.name) {
    const nm = S.name || '', cps = 13, tEnd = T.name + nm.length / cps, slide = 90 * eo3(clamp((t - T.name) / (tEnd - T.name)));
    const bx = 110 - slide - pan * 1.3, by = H * 0.36;
    X.save(); X.fillStyle = S.ink_text || '#16181A'; X.font = F(800, 96, S.display || 'Montserrat');
    X.fillText(typedText(nm, T.name, cps, t), bx, by);
    X.font = F(400, 29, S.body || 'Montserrat Book'); const bio = S.bio || [];
    for (let i = 0; i < bio.length; i++) { const b0 = tEnd - 0.22 - (bio.length - 1 - i) * 0.23;
      X.globalAlpha = clamp((t - b0) / 0.22); X.fillText(bio[i], bx + 6, by + 62 + i * 42); }
    X.restore();
  }
  // scrubbing year ruler in the dark room: the scroll distance IS the years travelled; the year tag rises through its mask
  if (T.ruler0 != null && t >= T.ruler0 - 0.3 && t < (T.doc || 99) + 0.4) {
    const a = clamp((t - T.ruler0 + 0.3) / 0.3) * (1 - clamp((t - T.doc) / 0.4)), y0 = S.year0, y1 = S.year1, px = Math.max(62, 100 / Math.max(1, Math.abs(y1 - y0)));   // moments/motion: key years never touch
    const yr = lerp(y0, y1, eio3(seg(t, T.scroll0 != null ? T.scroll0 : T.ruler0, T.ruler1))), ry = H * 0.8;
    X.save(); X.globalAlpha = a; X.strokeStyle = col('#EDEAE3', 0.75); X.fillStyle = col('#EDEAE3', 0.85); X.lineWidth = 2;
    X.beginPath(); X.moveTo(-60, ry); X.lineTo(W + 60, ry); X.stroke(); X.font = F(400, 26, S.data || 'Courier Prime'); X.textAlign = 'center';
    for (let k = Math.floor(yr - 20); k <= yr + 20; k++) { const x = W / 2 + (k - yr) * px, big = k % 10 === 0;
      X.beginPath(); X.moveTo(x, ry); X.lineTo(x, ry - (big ? 34 : 14)); X.stroke(); const key = k === y0 || k === y1; if (key || (big && Math.abs(k - y0) > 3 && Math.abs(k - y1) > 3)) X.fillText(String(k), x, ry + 36); }
    X.fillStyle = S.accent; X.beginPath(); X.moveTo(W / 2, ry - 40); X.lineTo(W / 2 - 12, ry - 62); X.lineTo(W / 2 + 12, ry - 62); X.fill();
    if (S.ruler_tag && t >= S.ruler_tag.t) { const k = eback(clamp((t - S.ruler_tag.t) / 0.3)), tx = W / 2 + (y0 - yr) * px;   // world-locked on its year
      X.save(); X.translate(tx, ry - 118); X.scale(k, k); X.font = F(700, 40, S.label || 'Barlow Condensed'); const tw = X.measureText(S.ruler_tag.text).width + 36;
      X.fillStyle = 'rgba(10,11,13,0.82)'; X.fillRect(-tw / 2, -30, tw, 60); X.strokeStyle = S.accent; X.lineWidth = 3; X.strokeRect(-tw / 2, -30, tw, 60);
      X.fillStyle = '#EDEAE3'; X.textAlign = 'center'; X.fillText(S.ruler_tag.text, 0, 14); X.restore(); }
    const tag = eo3(clamp((t - T.ruler1 + 0.15) / 0.3)); if (tag > 0) { X.save(); X.beginPath(); X.rect(W / 2 - 120, ry - 170, 240, 102); X.clip();
      X.fillStyle = S.accent; X.fillRect(W / 2 - 100, ry - 70 - 92 * tag, 200, 80); X.fillStyle = '#fff'; X.font = F(800, 54, S.display || 'Montserrat');
      X.fillText(String(y1), W / 2, ry - 70 - 92 * tag + 58); X.restore(); }
    X.restore();
  }
  // ribbon-unroll page: a REAL page capture in a card window framed on the quoted line; it unrolls left -> right in
  // 1.6 s (a rolled edge travels across), the line is highlighted with the voice, then the card is carried off right
  const tOut = T.prop2 != null ? T.prop2 : (T.num || 99) - 0.75;
  if (T.doc != null && IM[S.img_doc] && t >= T.doc && t < tOut + 0.6) {
    const im = IM[S.img_doc], b = S.doc_box || [0.1, 0.4, 0.8, 0.03], ph = H * (S.doc_zoom || 1.75), pw = ph * im.width / im.height;
    const out = eiExpo(clamp((t - tOut) / 0.5)), wx0 = W * 0.43 + out * W * 0.62, wx1 = W * 0.97 + out * W * 0.62, wy0 = H * 0.12, wy1 = H * 0.88;
    const ux = (wx0 + wx1) / 2 - (b[0] + b[2] / 2) * pw, uy = H * 0.5 - (b[1] + b[3] / 2) * ph;
    const un = eo3(clamp((t - T.doc) / 1.6)), edge = wx0 + (wx1 - wx0) * un;
    X.save(); X.shadowColor = 'rgba(0,0,0,0.6)'; X.shadowBlur = 40; X.fillStyle = '#EFEBE2'; X.fillRect(wx0, wy0, edge - wx0, wy1 - wy0); X.restore();
    X.save(); X.beginPath(); X.rect(wx0, wy0, Math.max(0, edge - wx0), wy1 - wy0); X.clip(); X.filter = 'grayscale(0.2) contrast(1.1)';
    X.drawImage(im, ux, uy, pw, ph); X.filter = 'none';
    if (t >= T.hl0) { const p = eo3(seg(t, T.hl0, T.hl1)); X.globalCompositeOperation = 'multiply'; X.fillStyle = col(S.highlight || '#F2D027', 0.85);
      X.fillRect(ux + b[0] * pw - 6, uy + b[1] * ph - 4, (b[2] * pw + 12) * p, b[3] * ph + 8); }
    X.restore();
    if (un < 1) { const gr = X.createLinearGradient(edge - 34, 0, edge + 10, 0); gr.addColorStop(0, 'rgba(0,0,0,0.0)'); gr.addColorStop(0.55, 'rgba(255,255,255,0.85)');
      gr.addColorStop(1, 'rgba(0,0,0,0.55)'); X.fillStyle = gr; X.fillRect(edge - 34, wy0 - 6, 44, wy1 - wy0 + 12); }
    if (S.doc_credit) { X.font = F(400, 22, S.data || 'Courier Prime'); X.fillStyle = col('#EDEAE3', 0.8 * un); X.textAlign = 'right'; X.fillText(S.doc_credit, wx1, wy1 + 34); X.textAlign = 'left'; }
  }
  // a named person ON his name (law 8): a print slides in, carried off when the page arrives
  if (T.prop3 != null && IM[S.img_prop3] && t >= T.prop3 && t < (T.doc || 99) + 0.6) {
    const a = eo5(clamp((t - T.prop3) / 0.8)), off = eiExpo(clamp((t - (T.doc || 99)) / 0.45));
    const px = lerp(-W * 0.2, W * 0.24, a) - off * W * 0.6;
    print_(IM[S.img_prop3], px, H * 0.44, H * 0.56, lerp(-0.2, -0.05, a), 0.25, 1);
    if (S.prop3_credit) { X.font = F(400, 21, S.data || 'Courier Prime'); X.fillStyle = col('#EDEAE3', 0.85 * a * (1 - off)); X.textAlign = 'center';
      X.fillText(S.prop3_credit, px, H * 0.44 + H * 0.33); X.textAlign = 'left'; }
  }
  // the second real picture on its noun (what the money became), carried off before the number
  if (T.prop2 != null && IM[S.img_prop2] && t >= T.prop2 && t < (T.num || 99)) {
    const a = eo5(clamp((t - T.prop2) / 0.9)), off = eiExpo(clamp((t - (T.num - 0.75)) / 0.45));
    const px = lerp(W * 1.25, W * 0.72, a) + off * W * 0.7;
    print_(IM[S.img_prop2], px, H * 0.47, H * 0.52, lerp(0.25, 0.05, a), 0.3, 1);
    if (S.prop2_credit) { X.font = F(400, 21, S.data || 'Courier Prime'); X.fillStyle = col('#EDEAE3', 0.8 * a * (1 - off)); X.textAlign = 'center';
      X.fillText(S.prop2_credit, px, H * 0.47 + H * 0.31); X.textAlign = 'left'; }
  }
  X.restore();
  halftone(0.07 * (1 - dark)); grainPass(0.14, t); vignette(0.45 + 0.2 * dark, 0.38);
};

// ── moments/motion 10-14: LABEL LAYOUT with a real collision check ────────────────────────────────────────────────
// Every label of a frame goes through LBL: its box is measured in SCREEN space (the current transform applied), a
// label meeting an earlier one tries its alternates in order and is DROPPED when none is free — two labels never print
// over each other (s4_intro_a: the ruler's key years printed "19411942"). Earlier = higher priority.
const LBL = {
  boxes: [],
  reset() { this.boxes = []; },
  box(txt, x, y, align, pad = 6) {
    const m = X.measureText(txt), w = m.width, fs = parseFloat((X.font.match(/(\d+(?:\.\d+)?)px/) || [0, 30])[1]);
    const asc = m.actualBoundingBoxAscent || 0.75 * fs, dsc = m.actualBoundingBoxDescent || 0.2 * fs;
    let top = y - asc, bot = y + dsc;
    if (X.textBaseline === 'middle') { top = y - (asc + dsc) / 2; bot = y + (asc + dsc) / 2; }
    else if (X.textBaseline === 'top') { top = y; bot = y + asc + dsc; }
    const x0 = align === 'center' ? x - w / 2 : (align === 'right' || align === 'end') ? x - w : x;
    return this.screen(x0, top, w, bot - top, pad);
  },
  screen(x, y, w, h, pad = 0) {             // a rect in the current transform -> its screen-space bounds
    const M = X.getTransform(), P = [[x, y], [x + w, y], [x, y + h], [x + w, y + h]].map(([a, b]) => [M.a * a + M.c * b + M.e, M.b * a + M.d * b + M.f]);
    const xs = P.map(p => p[0]), ys = P.map(p => p[1]);
    return [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) + pad, Math.max(...ys) + pad];
  },
  free(b) { return !this.boxes.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]); },
  reserve(x, y, w, h) { this.boxes.push(this.screen(x, y, w, h)); },
  text(txt, x, y, alts) {                   // draws at (x, y) or the first free alternate offset; null = dropped
    if (!txt) return null;
    for (const [dx, dy] of [[0, 0]].concat(alts || [])) {
      const b = this.box(txt, x + dx, y + dy, X.textAlign);
      if (this.free(b)) { this.boxes.push(b); X.fillText(txt, x + dx, y + dy); return [x + dx, y + dy]; }
    }
    return null;
  },
};
const trEase = p => 1 - Math.pow(1 - sCurve(clamp(p)), 1.8);      // camera travel: velocity peak ~40 %, long tail
const float_ = (t, t0, k) => ({ dx: 16 * Math.sin((t - t0) * 0.9 + k), dy: 10 * Math.cos((t - t0) * 0.7 + 1.7 * k),
                                r: 0.014 * Math.sin((t - t0) * 0.6 + k) });   // a card on screen is never still

// ── P8 DOSSIER, always-moving (moments/motion 10-14, intros/dossier6.py): the print leaves with the lights-off pan,
// the camera TRAVELS room/ruler -> page -> second picture (world-locked layers, trEase, shutter blur), cards float and
// fly out, 3-6 image BURSTS on key words (flick through the travel, full-frame strobe under the scrambling number),
// a hard cut to the lock + flash, then an accelerating push + slow turn through the hold. Labels go through LBL.
SCENES.dossier6 = function (t) {
  LBL.reset();
  const T = S.t || {}, flip = T.flip != null ? T.flip : 99, tN = T.num != null ? T.num : 99, TR = S.trav || [];
  const dark = eio3(seg(t, flip + 0.39, flip + 0.61)), pan = sCurve(seg(t, flip, flip + 1.0)) * W * 0.32;
  let camX = 0; for (const tr of TR) camX += tr.dx * trEase(seg(t, tr.t0, tr.t0 + tr.dur));
  const lock = t >= tN, hold = seg(t, tN, Math.max(tN + 0.5, D));
  // the room phase never rests (render d6a froze 10.3-12.6 s after the year landed): the camera pushes 12 % and drifts
  // left across the whole dark-room phase at a near-constant speed, and gives it back while it travels to the page
  const rp = seg(t, flip + 0.6, TR[0] ? TR[0].t0 : tN), rk = 0.7 * rp + 0.3 * sCurve(rp), back = TR[0] ? trEase(seg(t, TR[0].t0, TR[0].t0 + TR[0].dur)) : 0;
  const cz = (1 + 0.07 * (t / D)) * (1 + 0.12 * Math.pow(hold, 1.35)) * (1 + 0.12 * rk * (1 - back)), crot = -0.014 * hold;
  const cdx = 26 * Math.sin(t * 0.45) - 140 * rk * (1 - back);
  X.fillStyle = S.plate; X.fillRect(0, 0, W, H);
  X.save(); X.translate(W / 2 + cdx, H / 2); X.rotate(crot); X.scale(cz, cz); X.translate(-W / 2, -H / 2);
  const g = X.createRadialGradient(W * 0.55, H * 0.45, 80, W * 0.55, H * 0.45, W * 0.75);
  g.addColorStop(0, 'rgba(255,255,255,0.18)'); g.addColorStop(1, 'rgba(0,0,0,0.38)'); X.fillStyle = g; X.fillRect(-240, -160, W + 480, H + 320);
  let lift = 0;
  if (dark > 0) { X.save(); X.globalAlpha = dark; X.fillStyle = '#07080A'; X.fillRect(-240, -160, W + 480, H + 320);
    lift = T.steel != null ? 0.32 * eo3(clamp((t - T.steel) / 0.6)) * (1 - clamp((t - (TR[0] ? TR[0].t0 : 99)) / 0.6)) : 0;
    const liftN = 0.16 * eo3(clamp((t - tN) / 1.2));
    if (IM[S.img_room]) { X.globalAlpha = dark * (0.2 + lift + liftN);     // far layer: 0.12 of the travels + its own drift
      cover(IM[S.img_room], -pan * 0.3 - 60 - camX * 0.12 + 40 * Math.sin(t * 0.21), -40, W * 1.4, H + 80, 1.0 + 0.04 * lift + 0.05 * hold,
            0.5, 0.5, `grayscale(1) blur(${(2 - 3 * lift).toFixed(2)}px)`); }
    X.restore(); }
  const drift = 30 * (1 - eo3(clamp((t - (T.rise || 0)) / 1.2)));
  const stageX = W * 0.66 + eiExpo(clamp((t - (T.fly || 99) - 0.1) / 0.5)) * W * 0.8;
  if (t < flip + 1.2) { X.fillStyle = col('#0A0B0D', 0.9 * (1 - dark)); X.beginPath(); X.arc(stageX - pan * 0.2, H + 60 + drift, 470, Math.PI, 0); X.fill(); }
  let propCredit = null;
  if (IM[S.img_prop]) { const a = eo5(clamp((t - (T.rise || 0)) / 1.0)), up = eiExpo(clamp((t - (T.fly || 99)) / 0.45));
    if (up < 1) { const px = lerp(-W * 0.35, W * 0.28, a), py = H * 0.47 - up * H * 1.4, rot = lerp(-0.42, -0.1, a);
      print_(IM[S.img_prop], px - pan, py, H * 0.5, rot, 0, 1);
      if (S.prop_credit && up < 0.05) propCredit = [px - W * 0.17, py + H * 0.29, a]; } }
  // the subject print: rises, S-curve push through the pause, then LEAVES with the pan (it parked 30 s in dossier)
  const rise = eo5(clamp((t - (T.rise || 0)) / 1.2)), push = 1 + 0.12 * sCurve(seg(t, T.fly || 99, (T.fly || 99) + 2.5));
  const pout = eiExpo(clamp((t - (T.print_out != null ? T.print_out : 99)) / 0.55));
  if (pout < 1) print_(IM[S.img_print], W * 0.7 - pan * 0.25 - pout * W * 1.05, H * 0.5 + (1 - rise) * H * 0.9 + drift - pout * H * 0.06,
                       H * 0.74 * push, -0.09 * pout, 0.6 + 0.4 * dark, 1);
  // prop3: a named person ON his name, floats, flies out up-left (<= 3 s on screen)
  let p3Credit = null;
  if (T.prop3 != null && IM[S.img_prop3] && t >= T.prop3) {
    const a = eo5(clamp((t - T.prop3) / 0.8)), off = eiExpo(clamp((t - (T.prop3_out != null ? T.prop3_out : 99)) / 0.45)), fl = float_(t, T.prop3, 1);
    if (off < 1) { const px = lerp(-W * 0.2, W * 0.24, a) - off * W * 0.7 - camX + fl.dx, py = H * 0.44 - off * H * 0.25 + fl.dy;
      print_(IM[S.img_prop3], px, py, H * 0.56, lerp(-0.2, -0.05, a) + fl.r - 0.3 * off, 0.25, 1);
      if (S.prop3_credit) p3Credit = [px, py + H * 0.33, a * (1 - off)]; } }
  // the page: world-locked one frame to the right; the camera travels onto it (blank card first, the capture unrolls)
  const T1 = TR[0], T2 = TR[1];
  let docCredit = null;
  if (T.doc != null && IM[S.img_doc] && T1 && t >= T1.t0 && t < (T2 ? T2.t0 + T2.dur : tN)) {
    const im = IM[S.img_doc], b = S.doc_box || [0.1, 0.4, 0.8, 0.03], fl = float_(t, T1.t0, 2), ox = W - camX;
    const wx0 = ox + W * 0.2 + fl.dx, wx1 = ox + W * 0.8 + fl.dx, wy0 = H * 0.11 + fl.dy, wy1 = H * 0.89 + fl.dy, mx = (wx0 + wx1) / 2, my = (wy0 + wy1) / 2;
    let ph = Math.max(H * (S.doc_zoom || 1.75), (wy1 - wy0) * 1.02, (wx1 - wx0) * 1.02 * im.height / im.width);
    ph *= 1 + 0.05 * seg(t, T.doc, T.doc + 6); const pw = ph * im.width / im.height;
    const ux = mx - (b[0] + b[2] / 2) * pw, uy = my - (b[1] + b[3] / 2) * ph;
    const un = eo3(clamp((t - T.doc) / 1.2)), edge = wx0 + (wx1 - wx0) * un;
    X.save(); X.translate(mx, my); X.rotate(fl.r * 0.6); X.translate(-mx, -my);
    X.save(); X.shadowColor = 'rgba(0,0,0,0.6)'; X.shadowBlur = 40; X.fillStyle = '#EFEBE2'; X.fillRect(wx0, wy0, wx1 - wx0, wy1 - wy0); X.restore();
    if (un > 0) { X.save(); X.beginPath(); X.rect(wx0, wy0, edge - wx0, wy1 - wy0); X.clip(); X.filter = 'grayscale(0.2) contrast(1.1)';
      X.drawImage(im, ux, uy, pw, ph); X.filter = 'none';
      if (t >= T.hl0) { const p = eo3(seg(t, T.hl0, T.hl1)); X.globalCompositeOperation = 'multiply'; X.fillStyle = col(S.highlight || '#F2D027', 0.85);
        X.fillRect(ux + b[0] * pw - 6, uy + b[1] * ph - 4, (b[2] * pw + 12) * p, b[3] * ph + 8); }
      X.restore(); }
    if (un > 0 && un < 1) { const gr = X.createLinearGradient(edge - 34, 0, edge + 10, 0); gr.addColorStop(0, 'rgba(0,0,0,0.0)');
      gr.addColorStop(0.55, 'rgba(255,255,255,0.85)'); gr.addColorStop(1, 'rgba(0,0,0,0.55)'); X.fillStyle = gr; X.fillRect(edge - 34, wy0 - 6, 44, wy1 - wy0 + 12); }
    X.restore();
    if (S.doc_credit) docCredit = [wx1, wy1 + 34, un];
  }
  // the second picture: world-locked two frames right; the camera travels on to it, it floats until the burst
  let p2Credit = null;
  if (T.prop2 != null && IM[S.img_prop2] && T2 && t >= T2.t0 && t < tN) {
    const fl = float_(t, T2.t0, 3), px = 2 * W - camX + W * 0.5 + fl.dx, py = H * 0.48 + fl.dy;
    print_(IM[S.img_prop2], px, py, H * 0.62 * (1 + 0.05 * seg(t, T2.t0, tN)), fl.r, 0.3, 1);
    if (S.prop2_credit) p2Credit = [px, py + H * 0.36, 1];
  }
  // the year ruler, world-locked in the room; spacing grows until the key years' labels clear each other
  if (T.ruler0 != null && t >= T.ruler0 - 0.3 && t < (T1 ? T1.t0 + T1.dur : (T.doc || 99) + 0.4)) {
    const y0 = S.year0, y1 = S.year1, ry = H * 0.8;
    X.save(); X.translate(-camX, 0); X.globalAlpha = clamp((t - T.ruler0 + 0.3) / 0.3) * (1 - (T1 ? seg(t, T1.t0 + 0.2, T1.t0 + 0.7) : 0));
    X.font = F(400, 26, S.data || 'Courier Prime'); X.textAlign = 'center'; X.textBaseline = 'alphabetic';
    const px = Math.max(62, (X.measureText('8888').width + 34) / Math.max(1, Math.abs(y1 - y0)));
    // it ARRIVES spinning back 30 years to the first one (expo-out 0.9 s, the shutter smears it), rests, then scrubs
    const sc0 = T.scroll0 != null ? T.scroll0 : T.ruler0;
    const yr = t < sc0 ? lerp(y0 + 30, y0, eoExpo(seg(t, T.ruler0 - 0.3, T.ruler0 + 0.6))) : lerp(y0, y1, eio3(seg(t, sc0, T.ruler1)));
    X.strokeStyle = col('#EDEAE3', 0.75); X.fillStyle = col('#EDEAE3', 0.85); X.lineWidth = 2;
    X.beginPath(); X.moveTo(-60, ry); X.lineTo(W + 60, ry); X.stroke();
    const k0 = Math.floor(yr - W / 2 / px) - 1, k1 = Math.ceil(yr + W / 2 / px) + 1, dec = [];
    for (let k = k0; k <= k1; k++) { const x = W / 2 + (k - yr) * px, big = k % 10 === 0;
      X.beginPath(); X.moveTo(x, ry); X.lineTo(x, ry - (big ? 34 : 14)); X.stroke(); if (big && k !== y0 && k !== y1) dec.push(k); }
    X.fillStyle = S.accent; X.beginPath(); X.moveTo(W / 2, ry - 40); X.lineTo(W / 2 - 12, ry - 62); X.lineTo(W / 2 + 12, ry - 62); X.fill();
    const tag = eo3(clamp((t - T.ruler1 + 0.15) / 0.3));
    if (tag > 0) { LBL.reserve(W / 2 - 100, ry - 162, 200, 92); X.save(); X.beginPath(); X.rect(W / 2 - 120, ry - 170, 240, 102); X.clip();
      X.fillStyle = S.accent; X.fillRect(W / 2 - 100, ry - 70 - 92 * tag, 200, 80); X.fillStyle = '#fff'; X.font = F(800, 54, S.display || 'Montserrat');
      X.fillText(String(y1), W / 2, ry - 70 - 92 * tag + 58); X.restore(); }
    if (S.ruler_tag && t >= S.ruler_tag.t) { const k = eback(clamp((t - S.ruler_tag.t) / 0.3)), tx = W / 2 + (y0 - yr) * px;
      X.save(); X.translate(tx, ry - 118); X.scale(k, k); X.font = F(700, 40, S.label || 'Barlow Condensed'); const tw = X.measureText(S.ruler_tag.text).width + 36;
      const ty = LBL.free(LBL.screen(-tw / 2, -30, tw, 60)) ? 0 : -72; LBL.reserve(-tw / 2, -30 + ty, tw, 60);
      X.fillStyle = 'rgba(10,11,13,0.82)'; X.fillRect(-tw / 2, -30 + ty, tw, 60); X.strokeStyle = S.accent; X.lineWidth = 3; X.strokeRect(-tw / 2, -30 + ty, tw, 60);
      X.fillStyle = '#EDEAE3'; X.textAlign = 'center'; X.fillText(S.ruler_tag.text, 0, 14 + ty); X.restore(); }
    X.fillStyle = col('#EDEAE3', 0.85); X.font = F(400, 26, S.data || 'Courier Prime'); X.textAlign = 'center';
    for (const k of [y0, y1].concat(dec)) { const x = W / 2 + (k - yr) * px; if (x > camX - 120 && x < camX + W + 120)
      LBL.text(String(k), x, ry + 36, (k === y0 || k === y1) ? [[0, 30]] : null); }
    X.restore();
  }
  // BURSTS on key words: 'flick' = 3 cards thrown through the travel onto the page; 'full' = 4-6 full-frame images,
  // 4 f each, strobing grade, each punching in, under the scrambling number (y08/t1 burst devices)
  for (const b of (S.bursts || [])) { if (t < b.t0 || t >= b.t1 || !b.imgs.length) continue;
    const n = b.imgs.length, q = (t - b.t0) / ((b.t1 - b.t0) / n), k = Math.min(n - 1, Math.floor(q)), u = q - Math.floor(q), im = IM[b.imgs[k]];
    if (!im) continue;
    if (b.mode === 'flick') print_(im, W * (0.36 + 0.14 * k) - 300 * u, H * 0.5 + [-34, 26, -12][k % 3], H * 0.6, [-0.08, 0.06, -0.03][k % 3], 0.2, 1);
    else cover(im, -60, -34, W + 120, H + 68, 1.12 - 0.1 * u, 0.5, 0.45, `grayscale(1) ${k % 2 ? 'brightness(0.7) contrast(1.4)' : 'contrast(1.18)'}`);
  }
  // the NUMBER: streak-scramble, locks 0.08 s before its word with a punch; it stands alone (no parked print)
  if (t >= tN - 0.6) {
    const s = S.number || '', u = t - (tN - 0.6), nx = W * 0.5, ny = H * 0.42, punch = lock ? 1 + 0.18 * (1 - eo3(clamp((t - tN) / 0.18))) : 1;
    X.save(); X.translate(nx, ny); X.scale(punch, punch); X.translate(-nx, -ny);
    X.font = F(800, S.num_size || 330, S.display || 'Montserrat'); X.textAlign = 'center'; X.textBaseline = 'middle';
    const lg = X.createRadialGradient(nx, ny - 60, 60, nx, ny - 60, W * 0.55); lg.addColorStop(0, col(S.accent, 1)); lg.addColorStop(1, col(S.accent, 0.45));
    X.fillStyle = lg; X.shadowColor = col(S.accent, 0.85); X.shadowBlur = 70 * (1 + 0.1 * clamp((t - tN) / 1.0));
    if (lock) { LBL.boxes.push(LBL.box(s, nx, ny, 'center')); X.fillText(s, nx, ny); }
    else { const r = (k) => { let i = 0; return s.replace(/\d/g, () => String(Math.floor(((k * 9301 + (i++) * 7919 + Math.floor(u * 30) * 4919) % 233280) / 23328) % 10)); };
      for (let k = 0; k < 4; k++) { X.globalAlpha = 0.22 + 0.15 * k; X.fillText(r(Math.floor(u * 30) + k), nx + (1 - u / 0.6) * (220 - 70 * k), ny); } }
    X.restore();
    if (lock) { const la = clamp((t - tN - 0.3) / 0.3), ly = H * Math.max(S.num_label_y || 0.62, 0.6);
      X.save(); X.globalAlpha = la; X.textAlign = 'center'; X.textBaseline = 'alphabetic'; X.fillStyle = S.ink_dark || '#EDEAE3';
      X.font = F(400, 40, S.body || 'Montserrat Book'); const at = LBL.text(S.num_label || '', nx, ly, [[0, 40], [0, 80]]);
      X.font = F(400, 22, S.data || 'Courier Prime'); X.globalAlpha = 0.7 * la; LBL.text(S.num_source || '', nx, (at ? at[1] : ly) + 40, [[0, 34]]); X.restore(); }
  }
  // a people count gets its FIGURES (Robin 10-14): red 2D figures land 2-3 per 12-fps step under the number, each
  // popping 1.35 -> 1; 'None of them existed' drains them to hollow outlines, stepped, last-in first-out
  const TL = S.tally;
  if (TL && lock && t >= TL.t_in) {
    const n = TL.n, per = TL.per_step || 2, step = 1 / (TL.fps || 12), cols = Math.min(14, Math.ceil(n / Math.ceil(n / 14)));
    const rows = Math.ceil(n / cols), fs = rows > 3 ? 46 : rows > 2 ? 58 : 72, gx = fs * 0.82, gy = fs * 1.18, y0 = H * 0.7 + fs, tc = TL.color || S.accent;
    const k_in = Math.floor((t - TL.t_in) / step), k_out = TL.t_out != null && t >= TL.t_out ? Math.floor((t - TL.t_out) / step) : -1;
    LBL.reserve(W / 2 - cols * gx / 2 - 10, y0 - fs - 6, cols * gx + 20, (rows - 1) * gy + fs + 12);
    X.save();
    for (let i = 0; i < n; i++) {
      const st = Math.floor(i / per); if (st > k_in) break;
      const r = Math.floor(i / cols), c = i % cols, inRow = Math.min(cols, n - r * cols);
      const x = W / 2 + (c - (inRow - 1) / 2) * gx, y = y0 + r * gy;
      const pop = 1 + 0.35 * (1 - clamp((k_in - st) / 2)), gone = k_out >= 0 && (n - 1 - i) / (per + 1) <= k_out;
      X.save(); X.translate(x, y); X.scale(pop, pop); X.beginPath(); X.arc(0, -fs * 0.8, fs * 0.17, 0, TAU);
      X.moveTo(-fs * 0.26, 0); X.lineTo(-fs * 0.26, -fs * 0.36); X.quadraticCurveTo(-fs * 0.26, -fs * 0.56, 0, -fs * 0.56);
      X.quadraticCurveTo(fs * 0.26, -fs * 0.56, fs * 0.26, -fs * 0.36); X.lineTo(fs * 0.26, 0); X.closePath();
      if (gone) { X.globalAlpha = 0.6; X.strokeStyle = col(tc, 0.9); X.lineWidth = 2.5; X.stroke(); }
      else { X.fillStyle = col(tc, 0.95); X.shadowColor = col(tc, 0.6); X.shadowBlur = 18; X.fill(); }
      X.restore();
    }
    X.restore();
  }
  // the typed name + bio (same timing as dossier), then every credit — all through LBL, in priority order
  if (T.name != null && t >= T.name && t < flip + 1.4) {
    const nm = S.name || '', tEnd = T.name + nm.length / 13, slide = 90 * eo3(clamp((t - T.name) / (tEnd - T.name)));
    const bx = 110 - slide - pan * 1.3, by = H * 0.36;
    X.save(); X.fillStyle = S.ink_text || '#16181A'; X.textAlign = 'left'; X.textBaseline = 'alphabetic'; X.font = F(800, 96, S.display || 'Montserrat');
    LBL.text(typedText(nm, T.name, 13, t), bx, by); X.font = F(400, 29, S.body || 'Montserrat Book');
    const bio = S.bio || []; for (let i = 0; i < bio.length; i++) { const b0 = tEnd - 0.22 - (bio.length - 1 - i) * 0.23;
      X.globalAlpha = clamp((t - b0) / 0.22); LBL.text(bio[i], bx + 6, by + 62 + i * 42); }
    X.restore();
  }
  const credit = (c, txt, align, ink) => { if (!c || !txt || c[2] <= 0.01) return; X.save(); X.font = F(400, 21, S.data || 'Courier Prime');
    X.textAlign = align; X.textBaseline = 'alphabetic'; X.fillStyle = col(ink, Math.min(1, 0.85 * c[2])); LBL.text(txt, c[0], c[1], [[0, 30], [0, -30], [0, 60]]); X.restore(); };
  credit(propCredit, S.prop_credit, 'left', S.ink); credit(p3Credit, S.prop3_credit, 'center', '#EDEAE3');
  credit(docCredit, S.doc_credit, 'right', '#EDEAE3'); credit(p2Credit, S.prop2_credit, 'center', '#EDEAE3');
  if (lift > 0.02) credit([W - 40, H - 34, Math.min(1, 2.2 * lift)], S.room_credit, 'right', '#EDEAE3');
  X.restore();
  halftone(0.07 * (1 - dark)); grainPass(0.14, t); vignette(0.45 + 0.2 * dark, 0.38);
  if (lock) { const fa = 0.36 * (1 - clamp((t - tN) / 0.2)); if (fa > 0) { X.fillStyle = col('#F4F1EA', fa); X.fillRect(0, 0, W, H); } }
};
