// overlay.js — the FIRE look (see overlay.html for the page and its helpers; shorts_fire.py writes the scene).
// A block = one split stretch of the short: white paper in the bottom half, a wine seam line with a sparkle,
// the spoken caption inside a hand-drawn ellipse, one panel graphic below it. Between blocks the picture is full
// frame and the captions are white. Every element is set from the master clock in renderFrame(t).
"use strict";
(function () {
const BLOCKS = S.blocks || [];
const CAPS = S.captions || [];
const L = S.labels || {};
const blocks = [];
const fullCaps = [];

// ── paper grain, drawn once ──────────────────────────────────────────────────
const grainURL = (() => {
  const c = document.createElement('canvas'); c.width = 360; c.height = 320;
  const g = c.getContext('2d'), im = g.createImageData(360, 320), r = rng(7);
  for (let i = 0; i < im.data.length; i += 4) {
    const v = 150 + r() * 105; im.data[i] = v; im.data[i + 1] = v * 0.985; im.data[i + 2] = v * 0.96; im.data[i + 3] = 255;
  }
  g.putImageData(im, 0, 0); return c.toDataURL('image/png');
})();

// ── captions ─────────────────────────────────────────────────────────────────
function capCard(parent, cap, split) {
  const dark = split || cap.ink === 'dark';           // a full-frame card over a bright picture is drawn dark
  const div = el('div', 'cap ' + (dark ? 'capS' : 'capF'), parent);
  const base = split ? 74 : 84, maxW = split ? 840 : 900;
  if (dark && !split) div.style.fontSize = base + 'px';
  const text = cap.words.map(w => w.w).join(' ');
  const font = (it, px) => `${it ? 'italic ' : ''}400 ${px}px 'Instrument Serif'`;
  let wsum = 0; cap.words.forEach((w, k) => { wsum += textWidth(w.w + (k ? ' ' : ''), font(w.em, base)); });
  const size = wsum > maxW ? Math.max(46, Math.floor(base * maxW / wsum)) : base;
  div.style.fontSize = size + 'px';
  const words = cap.words.map((w, k) => {
    const s = el('span', 'w' + (w.em ? ' em' : ''), div); s.textContent = w.w;
    if (k < cap.words.length - 1) div.appendChild(document.createTextNode(' '));
    return {s, t0: w.t0};
  });
  const cy = split ? CAP_S_Y : CAP_F_Y;
  div.style.top = (cy - size * 0.56) + 'px';
  return {div, cap, width: Math.min(maxW, wsum * size / base), text,
    frame(t) {
      const on = t >= cap.t0 - 0.02 && t < cap.t1;
      div.style.display = on ? 'block' : 'none';
      if (!on) return;
      // the card arrives as one phrase, each word a breath after the one before (30 ms), rising 10 px
      words.forEach((w, k) => {
        const p = eoc(P(t, cap.t0 + k * 0.03, 0.14));
        w.s.style.opacity = p.toFixed(3);
        w.s.style.transform = `translateY(${(10 * (1 - p)).toFixed(2)}px)`;
      });
    }};
}

// ── shared pieces of the panel ───────────────────────────────────────────────
const STAGE_TOP = 268, STAGE_BOT = 800;    // the graphics' band in panel px
const GROUND = 662;                         // where objects stand

function makeObj(parent, item, box, seed, mode) {
  // a real object (a cut-out photo): drops in on its cue, lands with a squash, a contact shadow grows under it,
  // then it breathes. mode: 'drop' (default) | 'rise' | 'pop'
  const ar = item.ar || 1;
  let h = box.maxH, w = h * ar;
  if (w > box.maxW) { w = box.maxW; h = w / ar; }
  const shH = Math.max(16, w * 0.13);
  const sh = el('div', 'shadow', parent, {width: (w * 0.86) + 'px', height: shH + 'px',
    left: (box.cx - w * 0.43) + 'px', top: (box.bottom - shH * 0.5) + 'px'});
  const wrap = el('div', 'obj', parent, {width: w + 'px', height: h + 'px', left: (box.cx - w / 2) + 'px',
    top: (box.bottom - h) + 'px', transformOrigin: '50% 100%'});
  const img = el('img', '', wrap); img.src = item.src;
  const r = rng(seed || 1), rot0 = (r() - 0.5) * 16, ph = r() * 6.28;
  const TF = 0.22, DROP = 120;
  const land = item.cue + (mode === 'rise' || mode === 'pop' ? 0.12 : TF);
  if (!item.silent) sfx(land, mode === 'rise' ? 'fire/pop2' : 'fire/pop', mode === 'rise' ? -1 : 0);
  return {w, h, cx: box.cx, bottom: box.bottom, land,
    frame(t) {
      const dt = t - item.cue;
      if (dt < 0) { wrap.style.opacity = 0; sh.style.opacity = 0; return; }
      let y = 0, sx = 1, sy = 1, rot = 0, op = 1, blur = 0;
      if (mode === 'rise' || mode === 'pop') {
        const s = spring(dt, mode === 'pop' ? 2.6 : 1.9, 0.42);
        y = mode === 'rise' ? 140 * (1 - s) : 0;
        sx = sy = mode === 'pop' ? Math.max(0, s) : 0.9 + 0.1 * s;
        op = clamp(dt / 0.12, 0, 1);
        rot = rot0 * 0.25 * (1 - s);
      } else if (dt < TF) {                            // the fall: accelerating, turning a little
        const u = dt / TF;
        y = -DROP * (1 - u * u); rot = rot0 * (1 - 0.6 * u); op = clamp(dt / 0.12, 0, 1);
        blur = Math.min(7, 2 * DROP * u / TF / 30 / 6);
      } else {                                          // the landing: squash, a small bounce, rotation settles
        const u = dt - TF;
        const k = Math.exp(-7.5 * u);
        sy = 1 - 0.11 * k * Math.cos(16 * u); sx = 1 + 0.07 * k * Math.cos(16 * u);
        y = -16 * Math.exp(-8 * u) * Math.abs(Math.sin(11 * u));
        rot = rot0 * 0.4 * Math.exp(-5 * u) * Math.cos(9 * u);
      }
      const idle = clamp((dt - 0.9) / 0.8, 0, 1);       // then it breathes: 3 px and half a degree
      y += idle * 3 * Math.sin(6.283 * dt / 2.9 + ph); rot += idle * 0.6 * Math.sin(6.283 * dt / 3.7 + ph);
      wrap.style.opacity = op.toFixed(3);
      wrap.style.transform = `translateY(${y.toFixed(2)}px) rotate(${rot.toFixed(2)}deg) scale(${sx.toFixed(4)},${sy.toFixed(4)})`;
      wrap.style.filter = blur > 0.3 ? `blur(${blur.toFixed(2)}px)` : 'none';
      const near = clamp(1 - Math.abs(Math.min(0, y)) / DROP, 0, 1);
      sh.style.opacity = (op * near * near * (mode === 'rise' ? clamp(1 - y / 140, 0, 1) : 1)).toFixed(3);
      sh.style.transform = `scaleX(${(0.55 + 0.45 * near).toFixed(3)})`;
    }};
}

function makeLabel(parent, text, cx, top, cue, cls, size) {
  const d = el('div', cls || 'lbl', parent); d.textContent = text;
  if (size) d.style.fontSize = size + 'px';
  const font = (cls === 'mono') ? `400 ${size || 26}px 'Courier Prime'` : `italic 400 ${size || 46}px 'Instrument Serif'`;
  const w = textWidth(text, font) + (cls === 'mono' ? text.length * 2.5 : 0);
  d.style.left = (cx - w / 2) + 'px'; d.style.top = top + 'px';
  return {d, frame(t) {
    const p = eoc(P(t, cue, 0.3));
    d.style.opacity = p.toFixed(3); d.style.transform = `translateY(${(12 * (1 - p)).toFixed(2)}px)`;
  }};
}

function makeInk(svg, d, cue, dur, color, width, sound) {
  const s = ink(svg, d, color, width);
  if (sound) sfx(cue, sound, -3);
  return {frame(t) { s.set(eio(P(t, cue, dur))); }};
}

function plusPath(cx, cy, r) { return `M${cx - r},${cy + 2} Q${cx},${cy - 1} ${cx + r},${cy - 1} M${cx + 1},${cy - r} Q${cx - 2},${cy} ${cx},${cy + r}`; }
function eqPath(cx, cy, r) { return `M${cx - r},${cy - 9} Q${cx},${cy - 11} ${cx + r},${cy - 8} M${cx - r},${cy + 10} Q${cx},${cy + 8} ${cx + r},${cy + 9}`; }
function tickPath(x, y, s) { return `M${x},${y} Q${x + s * 0.22},${y + s * 0.18} ${x + s * 0.36},${y + s * 0.42} Q${x + s * 0.6},${y - s * 0.2} ${x + s},${y - s * 0.62}`; }
function crossPath(cx, cy, r) { return `M${cx - r},${cy - r * 0.9} Q${cx},${cy + 2} ${cx + r},${cy + r} M${cx + r * 0.95},${cy - r} Q${cx + 3},${cy} ${cx - r},${cy + r * 0.92}`; }
function arrowPath(x0, y0, x1, y1, bend) {
  const mx = (x0 + x1) / 2, my = (y0 + y1) / 2 - (bend || 60);
  const ang = Math.atan2(y1 - my, x1 - mx), a = 0.5, len = 26;
  const h1 = [x1 - len * Math.cos(ang - a), y1 - len * Math.sin(ang - a)], h2 = [x1 - len * Math.cos(ang + a), y1 - len * Math.sin(ang + a)];
  return `M${x0},${y0} Q${mx},${my} ${x1},${y1} M${h1[0].toFixed(1)},${h1[1].toFixed(1)} L${x1},${y1} L${h2[0].toFixed(1)},${h2[1].toFixed(1)}`;
}
function swooshPath(x0, x1, y) { return `M${x0},${y + 6} Q${(x0 + x1) / 2},${y - 10} ${x1},${y - 2} Q${x1 + 18},${y - 1} ${x1 - 6},${y + 10}`; }

// ── templates: each returns [{frame(t)}] built inside the block's panel group g (panel px, seam = 0) ──
const T = {};

T.objects = (g, svg, pn, seed) => {
  const items = (pn.items || []).filter(x => x.src).slice(0, 4), n = items.length, out = [];
  if (!n) return out;
  const slotW = 960 / n, maxH = [0, 430, 400, 320, 260][n], bottom = GROUND;
  items.forEach((it, i) => {
    const cx = 60 + slotW * (i + 0.5);
    const o = makeObj(g, it, {cx, bottom, maxW: slotW * 0.86, maxH}, seed + i);
    out.push(o);
    if (it.label) out.push(makeLabel(g, it.label, cx, bottom + 20, o.land + 0.06, 'lbl', n > 2 ? 46 : 54));
    if (it.note) out.push(makeLabel(g, it.note, cx, bottom + (it.label ? 86 : 26), o.land + 0.14, 'mono', 25));
  });
  const hi = pn.highlight;
  if (hi != null && out.length) {
    const o = out.filter(x => x.w)[hi];
    if (o) out.push(makeInk(svg, roughLoop(o.cx, o.bottom - o.h / 2 + 4, o.w / 2 + 44, o.h / 2 + 34, -0.05, seed + 9),
      pn.highlight_cue != null ? pn.highlight_cue : o.land + 0.35, 0.5, C.wine, 3.2, 'fire/scribble'));
  }
  return out;
};

T.list = (g, svg, pn, seed) => {
  const items = (pn.items || []).slice(0, 4), n = items.length, out = [];
  if (!n) return out;
  const rowH = Math.min(176, (STAGE_BOT - STAGE_TOP) / n);
  const top = STAGE_TOP + ((STAGE_BOT - STAGE_TOP) - rowH * n) / 2;
  const rows = [];
  items.forEach((it, i) => {
    const cy = top + rowH * (i + 0.5), cue = it.cue;
    const mark = pn.mark || 'number';
    sfx(cue, 'fire/swish', -4);
    if (mark === 'check') {
      out.push(makeInk(svg, roughLoop(120, cy, 44, 42, 0.1, seed + i * 3, 0.08), cue, 0.3, C.ink, 2.8));
      out.push(makeInk(svg, tickPath(96, cy - 2, 62), cue + 0.32, 0.22, C.green, 6, 'fire/tick'));
    } else {
      out.push(makeInk(svg, roughLoop(120, cy, 48, 46, 0.15, seed + i * 3), cue, 0.36, C.wine, 3.2, 'fire/scribble2'));
      const num = el('div', 'num', g, {fontSize: '72px', fontStyle: 'italic', width: '100px', textAlign: 'center',
        left: '70px', top: (cy - 43) + 'px'});
      num.textContent = String(i + 1);
      out.push({frame(t) { const p = eoc(P(t, cue + 0.08, 0.22)); num.style.opacity = p; num.style.transform = `scale(${0.7 + 0.3 * p})`; }});
    }
    const hasObj = !!it.src;
    const mk = el('div', 'abs', g, {background: C.marker, borderRadius: '6px'});
    const tx = el('div', 'rowtxt', g);
    tx.textContent = it.text || '';
    const room = hasObj ? 600 : 800;
    const w0 = textWidth(it.text || '', `400 74px 'Instrument Serif'`);
    const fs = w0 > room ? Math.max(44, Math.floor(74 * room / w0)) : 74;
    tx.style.fontSize = fs + 'px';
    tx.style.left = '200px'; tx.style.top = (cy - fs * 0.6) + 'px';
    const tw = Math.min(room, w0 * fs / 74);
    Object.assign(mk.style, {left: '192px', top: (cy - fs * 0.02) + 'px', height: (fs * 0.42) + 'px', width: (tw + 16) + 'px',
      transformOrigin: '0 50%'});
    let strike = null;
    if (mark === 'cross') {
      const ww = Math.min(room, w0);
      strike = makeInk(svg, `M194,${cy + 2} Q${200 + ww / 2},${cy - 7} ${210 + ww},${cy}`, cue + 0.7, 0.25, C.red, 5, 'fire/stamp');
      out.push(strike);
    }
    let o = null;
    if (hasObj) o = makeObj(g, Object.assign({}, it, {cue: cue + 0.12}), {cx: 915, bottom: cy + rowH * 0.44, maxW: 230, maxH: rowH * 0.88}, seed + i, 'pop');
    if (o) out.push(o);
    rows.push({tx, mk, cue, o});
  });
  out.push({frame(t) {
    rows.forEach((r, i) => {
      const p = eoc(P(t, r.cue + 0.04, 0.36));
      const next = rows[i + 1];
      const dim = next ? 1 - 0.42 * eoc(P(t, next.cue, 0.3)) : 1;   // the row being spoken stays darkest
      r.tx.style.opacity = (p * dim).toFixed(3);
      r.tx.style.transform = `translateX(${(36 * (1 - p)).toFixed(2)}px)`;
      const sw = eio(P(t, r.cue + 0.32, 0.38));
      r.mk.style.transform = `scaleX(${sw.toFixed(3)})`;
      r.mk.style.opacity = (sw > 0 ? (next ? 1 - eoc(P(t, next.cue, 0.3)) : 1) : 0).toFixed(3);
    });
  }});
  return out;
};

T.recipe = (g, svg, pn, seed) => {
  const items = (pn.items || []).filter(x => x.src).slice(0, 3), out = [];
  const res = pn.result && pn.result.src ? pn.result : null;
  const n = items.length;
  if (!n) return out;
  const xs = n === 1 ? [300] : n === 2 ? [180, 450] : [140, 330, 520];
  const eqX = n === 1 ? 520 : n === 2 ? 640 : 680, rx = res ? (n === 3 ? 875 : 850) : 0;
  const bottom = GROUND - 10, maxH = n === 3 ? 270 : 310;
  items.forEach((it, i) => {
    const o = makeObj(g, it, {cx: xs[i], bottom, maxW: n === 3 ? 205 : 260, maxH}, seed + i);
    out.push(o);
    if (it.note) out.push(makeLabel(g, it.note, xs[i], bottom + 20, o.land + 0.05, 'mono', 25));
    if (it.label) out.push(makeLabel(g, it.label, xs[i], bottom + (it.note ? 56 : 22), o.land + 0.1, 'lbl', 44));
    if (i > 0) out.push(makeInk(svg, plusPath((xs[i - 1] + xs[i]) / 2, bottom - maxH * 0.45, 20), it.cue - 0.12, 0.2, C.wine, 4, 'fire/scribble2'));
  });
  if (res) {
    out.push(makeInk(svg, eqPath(eqX, bottom - maxH * 0.45, 22), res.cue - 0.16, 0.22, C.wine, 4));
    const glow = el('div', 'abs', g, {left: (rx - 190) + 'px', top: (bottom - 330) + 'px', width: '380px', height: '380px',
      borderRadius: '50%', background: 'radial-gradient(closest-side, rgba(255,214,140,.55), rgba(255,214,140,0))'});
    out.push({frame(t) { const p = eoc(P(t, res.cue + 0.1, 0.5)); glow.style.opacity = p; glow.style.transform = `scale(${0.6 + 0.4 * p})`; }});
    const o = makeObj(g, res, {cx: rx, bottom, maxW: 300, maxH: maxH + 70}, seed + 7, 'rise');
    out.push(o);
    if (res.label) out.push(makeLabel(g, res.label, rx, bottom + 22, o.land + 0.1, 'lbl', 46));
    if (pn.timer && pn.timer.text) {
      const tm = pn.timer, cx = rx + 100, cy = bottom - (maxH + 60) - 4;
      const b = el('div', 'abs', g, {left: (cx - 70) + 'px', top: (cy - 70) + 'px', width: '140px', height: '140px',
        borderRadius: '50%', background: '#fff', boxShadow: '0 10px 24px rgba(35,20,10,.18)'});
      const face = layer(b, 140, 140);
      const ring = ink(face, `M70,22 A48,48 0 1 1 69.9,22`, C.wine, 5);
      const hand = svgEl('line', {x1: 70, y1: 70, x2: 70, y2: 36, stroke: C.ink, 'stroke-width': 4, 'stroke-linecap': 'round'}, face);
      svgEl('rect', {x: 63, y: 6, width: 14, height: 10, rx: 3, fill: C.ink}, face);
      const txt = el('div', 'num', b, {fontSize: '40px', fontStyle: 'italic', width: '140px', textAlign: 'center', left: '0', top: '78px'});
      txt.textContent = tm.text;
      sfx(tm.cue, 'fire/pop2', -2); sfx(tm.cue + 0.75, 'fire/ping', -3);
      out.push({frame(t) {
        const s = spring(t - tm.cue, 2.4, 0.45);
        b.style.opacity = t < tm.cue ? 0 : clamp((t - tm.cue) / 0.1, 0, 1);
        b.style.transform = `scale(${Math.max(0, s).toFixed(3)})`;
        ring.set(eio(P(t, tm.cue + 0.05, 0.7)));
        const a = 360 * eio(P(t, tm.cue + 0.05, 0.7));
        hand.setAttribute('transform', `rotate(${a.toFixed(1)} 70 70)`);
      }});
    }
  }
  return out;
};

T.number = (g, svg, pn, seed) => {
  const out = [], cue = pn.cue || 0, val = +pn.value || 0, dec = pn.decimals || 0;
  const big = el('div', 'num', g, {fontSize: '300px', lineHeight: '1', top: '250px', width: '1080px', textAlign: 'center', left: '0'});
  const pre = pn.prefix || '', suf = pn.suffix || '';
  const fmt = v => pre + v.toFixed(dec).replace('.', (S.decimal || '.')) ;
  const sufSpan = suf ? `<span style="font-style:italic;font-size:130px;letter-spacing:-1px"> ${suf}</span>` : '';
  sfx(cue + 0.72, 'fire/ping', -2);
  out.push({frame(t) {
    const p = eoc(P(t, cue, 0.72));
    big.innerHTML = fmt(val * p) + sufSpan;
    big.style.opacity = clamp((t - cue) / 0.12, 0, 1); big.style.transform = `translateY(${(26 * (1 - p)).toFixed(1)}px)`;
  }});
  const ww = textWidth(fmt(val), `400 300px 'Instrument Serif'`) + (suf ? textWidth(' ' + suf, `italic 400 130px 'Instrument Serif'`) : 0);
  out.push(makeInk(svg, swooshPath(540 - ww / 2 - 10, 540 + ww / 2 + 10, 586), cue + 0.55, 0.4, C.wine, 6, 'fire/scribble'));
  if (pn.label) out.push(makeLabel(g, pn.label, 540, 640, cue + 0.8, 'mono', 30));
  return out;
};

T.swap = (g, svg, pn, seed) => {
  const out = [], a = pn.from || {}, b = pn.to || {};
  if (!a.src || !b.src) return out;
  const bottom = GROUND - 10;
  if (a.tag) out.push(makeLabel(g, a.tag, 290, STAGE_TOP - 6, a.cue, 'mono', 28));
  const oa = makeObj(g, a, {cx: 290, bottom, maxW: 340, maxH: 300}, seed);
  out.push(oa);
  if (a.label) out.push(makeLabel(g, a.label, 290, bottom + 22, oa.land + 0.06, 'lbl', 50));
  const xAt = a.cross_cue != null ? a.cross_cue : Math.max(oa.land + 0.3, b.cue - 0.35);
  out.push(makeInk(svg, crossPath(290, bottom - 150, 112), xAt, 0.26, C.red, 8, 'fire/stamp'));
  out.push(makeInk(svg, arrowPath(450, bottom - 220, 640, bottom - 200, 80), b.cue - 0.22, 0.3, C.ink, 3.8, 'fire/scribble2'));
  if (b.tag) out.push(makeLabel(g, b.tag, 790, STAGE_TOP - 6, b.cue, 'mono', 28));
  const ob = makeObj(g, b, {cx: 790, bottom, maxW: 340, maxH: 300}, seed + 3);
  out.push(ob);
  if (b.label) out.push(makeLabel(g, b.label, 790, bottom + 22, ob.land + 0.06, 'lbl', 50));
  out.push(makeInk(svg, tickPath(890, bottom - 290, 84), ob.land + 0.3, 0.24, C.green, 8, 'fire/tick'));
  return out;
};

T.product = (g, svg, pn, seed) => {
  const out = [], it = Object.assign({cue: pn.cue || 0}, pn);
  if (!it.src) return out;
  const o = makeObj(g, it, {cx: 540, bottom: GROUND, maxW: 520, maxH: 370}, seed, 'rise');
  out.push(o);
  // a sheen across the product only (masked by the cut-out itself)
  const sheen = el('div', 'abs', g, {left: (540 - o.w / 2) + 'px', top: (GROUND - o.h) + 'px', width: o.w + 'px', height: o.h + 'px',
    WebkitMaskImage: `url("${it.src}")`, WebkitMaskSize: 'contain', WebkitMaskRepeat: 'no-repeat', WebkitMaskPosition: 'center',
    background: 'linear-gradient(105deg, rgba(255,255,255,0) 35%, rgba(255,255,255,.55) 50%, rgba(255,255,255,0) 65%)',
    backgroundSize: '300% 100%'});
  out.push({frame(t) { const p = P(t, o.land + 0.25, 0.9); sheen.style.opacity = p > 0 && p < 1 ? 1 : 0; sheen.style.backgroundPosition = `${(100 - 100 * eio(p)).toFixed(1)}% 0`; }});
  const st = svgEl('path', {d: star(540 + o.w / 2 + 10, GROUND - o.h + 14, 26), fill: C.wine}, svg);
  sfx(o.land + 0.35, 'fire/pop', -6);
  st.style.transformBox = 'fill-box'; st.style.transformOrigin = 'center';
  out.push({frame(t) { const s = spring(t - o.land - 0.35, 2.6, 0.4); st.style.opacity = t > o.land + 0.35 ? 1 : 0;
    st.style.transform = `scale(${Math.max(0, s).toFixed(3)}) rotate(${(20 * (1 - Math.min(1, s))).toFixed(1)}deg)`; }});
  // facts the voice says about it: hand-drawn leaders from the product to a short note on either side
  (pn.facts || []).slice(0, 3).forEach((f, k) => {
    const left = k % 2 === 0, y0 = GROUND - o.h * (k === 2 ? 0.22 : k === 1 ? 0.5 : 0.8);
    const px = 540 + (left ? -1 : 1) * (o.w / 2 + 10);
    const tw = textWidth(f.text, `italic 400 54px 'Instrument Serif'`);
    const edge = left ? Math.min(px - 70, 400) : Math.max(px + 70, 680);        // the label's inner edge
    const ly = y0 - 46 - (k === 2 ? -30 : 0);
    const lx = left ? Math.max(30 + tw / 2, edge - 14 - tw / 2) : Math.min(1050 - tw / 2, edge + 14 + tw / 2);
    out.push(makeInk(svg, `M${px},${y0} Q${(px + edge) / 2},${y0 - 26} ${edge},${ly + 30}`, f.cue, 0.32, C.wine, 3, 'fire/scribble2'));
    const dot = svgEl('circle', {cx: px, cy: y0, r: 6, fill: C.wine}, svg);
    out.push({frame(t) { const q = eob(P(t, f.cue, 0.22)); dot.style.opacity = t >= f.cue ? 1 : 0; dot.setAttribute('r', (6 * q).toFixed(2)); }});
    out.push(makeLabel(g, f.text, lx, ly, f.cue + 0.2, 'lbl', 54));
  });
  if (pn.name) out.push(makeLabel(g, pn.name, 540, GROUND + 18, o.land + 0.12, 'lbl', 58));
  if (pn.tag) out.push(makeLabel(g, pn.tag, 540, GROUND + 92, o.land + 0.3, 'mono', 28));
  return out;
};

T.comment = (g, svg, pn, seed) => {
  const out = [], cue = pn.cue || 0, kw = String(pn.keyword || '').slice(0, 24);
  const cw = 920, ch = 196, cx = 540, top = 336;
  const card = el('div', 'card', g, {left: (cx - cw / 2) + 'px', top: top + 'px', width: cw + 'px', height: ch + 'px'});
  const av = el('div', 'abs', card, {left: '34px', top: '40px', width: '88px', height: '88px', borderRadius: '50%',
    background: 'linear-gradient(135deg,#F4CBA3,#C9876A)'});
  const nm = el('div', 'ui', card, {left: '146px', top: '36px', fontSize: '33px', fontWeight: '650', color: '#1b1b1b'});
  nm.innerHTML = `${pn.user || 'you'} <span style="font-weight:400;color:#9a948f;margin-left:10px">${pn.when || 'now'}</span>`;
  const tx = el('div', 'ui', card, {left: '146px', top: '84px', fontSize: '66px', fontWeight: '700', color: '#111'});
  const caret = document.createElement('span'); caret.textContent = '|'; caret.style.fontWeight = '300'; caret.style.color = C.wine;
  const heart = layer(card, 80, 80); heart.style.left = (cw - 118) + 'px'; heart.style.top = '58px'; heart.style.transform = 'scale(1.25)';
  const hp = svgEl('path', {d: 'M40,66 C14,48 8,34 14,24 C20,13 34,13 40,25 C46,13 60,13 66,24 C72,34 66,48 40,66Z',
    fill: 'none', stroke: '#8d8781', 'stroke-width': 4, 'stroke-linejoin': 'round'}, heart);
  const typeAt = cue + 0.45, step = 0.11;
  for (let k = 0; k < kw.length; k++) sfx(typeAt + k * step, 'fire/type' + (1 + (k % 4)), -4);
  const done = typeAt + kw.length * step, likeAt = done + 0.45;
  sfx(cue, 'fire/land', -3); sfx(likeAt, 'fire/pop2', -1);
  out.push(makeInk(svg, arrowPath(cx + 360, 200, cx + 200, top - 18, -50), cue + 0.25, 0.4, C.wine, 4, 'fire/scribble2'));
  let dm = null;
  if (pn.dm) {
    dm = el('div', 'card', g, {left: (cx - 380) + 'px', top: (top + ch + 40) + 'px', width: '760px', height: '118px', borderRadius: '59px'});
    const ic = layer(dm, 60, 60); ic.style.left = '34px'; ic.style.top = '29px';
    svgEl('path', {d: 'M8,30 L52,10 L40,52 L30,36 Z M30,36 L52,10', fill: 'none', stroke: C.wine, 'stroke-width': 3.5, 'stroke-linejoin': 'round'}, ic);
    const dt = el('div', 'ui', dm, {left: '112px', top: '34px', fontSize: '42px', fontWeight: '500', color: '#222'});
    dt.textContent = pn.dm;
    sfx(likeAt + 0.6, 'fire/ping', -4);
  }
  out.push({frame(t) {
    const s = spring(t - cue, 2.0, 0.5);
    card.style.opacity = clamp((t - cue) / 0.12, 0, 1);
    card.style.transform = `translateY(${(60 * (1 - s)).toFixed(1)}px) scale(${(0.94 + 0.06 * s).toFixed(4)})`;
    const nch = clamp(Math.floor((t - typeAt) / step) + 1, 0, kw.length);
    tx.textContent = t < typeAt ? '' : kw.slice(0, nch);
    if (t >= typeAt && t < done + 0.5 && Math.floor(t * 2.5) % 2 === 0) tx.appendChild(caret);
    const lp = t - likeAt;
    if (lp >= 0) {
      hp.setAttribute('fill', C.red); hp.setAttribute('stroke', C.red);
      const k = 1 + 0.35 * Math.exp(-6 * lp) * Math.sin(14 * lp);
      hp.setAttribute('transform', `translate(40 40) scale(${k.toFixed(3)}) translate(-40 -40)`);
    } else { hp.setAttribute('fill', 'none'); hp.setAttribute('stroke', '#8d8781'); hp.removeAttribute('transform'); }
    if (dm) { const q = spring(t - likeAt - 0.6, 2.0, 0.55); dm.style.opacity = t > likeAt + 0.6 ? clamp((t - likeAt - 0.6) / 0.12, 0, 1) : 0;
      dm.style.transform = `translateY(${(40 * (1 - q)).toFixed(1)}px)`; }
  }});
  return out;
};

// ── blocks (built once the fonts are in: every width is measured with the real faces) ───────────────
function build() {
BLOCKS.forEach((bk, bi) => {
  const wrap = el('div', 'abs', stage, {width: W + 'px', height: '960px', top: SEAM + 'px'});
  const lift = el('div', 'lift', wrap, {top: '-34px'});
  const paper = el('div', 'paper', wrap, {top: '0px'});
  const grain = el('div', 'grain', paper, {backgroundImage: `url(${grainURL})`});
  const capL = el('div', 'abs', wrap, {width: W + 'px', height: '960px'});
  const g = el('div', 'abs', wrap, {width: W + 'px', height: '960px', transformOrigin: '540px 520px'});
  const gsvg = layer(g);                   // the graphic's own ink drifts with it
  const svg = layer(wrap);
  const slide = bk.enter !== 'stay';
  // the seam: a wine line drawn left to right, the sparkle where it meets the caption's loop
  const line = ink(svg, `M-4,1.5 L${W + 4},1.5`, C.wine, 3.4);
  const starX = 150, st = svgEl('path', {d: star(starX, 2, 32), fill: C.wine}, svg);
  st.style.transformBox = 'fill-box'; st.style.transformOrigin = 'center';
  const t0 = bk.t0, t1 = bk.t1;
  const lineAt = slide ? t0 + 0.16 : t0 - 1, loopAt = slide ? t0 + 0.3 : t0 + 0.02;
  if (slide) { sfx(t0 - 0.03, 'fire/whoosh', -2); sfx(t0 + 0.06, 'fire/slide', -6); }
  // the caption loop, sized to the widest caption of the block
  const caps = CAPS.filter(c => c.block === bi).map(c => capCard(capL, c, true));
  const widest = Math.max(300, ...caps.map(c => c.width));
  const rx = clamp(widest / 2 + 78, 300, 505), ry = 76;
  const loop = ink(svg, roughLoop(540, CAP_S_Y + 2, rx, ry, -0.055, 11 + bi * 7), C.wine, 2.6);
  if (bk.loop !== false) sfx(loopAt + 0.05, 'fire/scribble', -7);
  const parts = (T[(bk.panel || {}).template] || (() => []))(g, gsvg, bk.panel || {}, 31 + bi * 13);
  blocks.push({bk, wrap, frame(t) {
    const on = t >= t0 - 0.001 && t < t1;
    wrap.style.display = on ? 'block' : 'none';
    if (!on) return;
    const e = slide ? eoc(P(t, t0, ENTER)) : 1;
    wrap.style.transform = `translateY(${((H - SEAM) * (1 - e)).toFixed(2)}px)`;
    lift.style.opacity = e.toFixed(3);
    line.set(slide ? eoc(P(t, lineAt, 0.42)) : 1);
    const ss = slide ? spring(t - (lineAt + 0.36), 2.4, 0.38) : 1;
    st.style.opacity = ss > 0 ? 1 : 0;
    st.style.transform = `scale(${Math.max(0, ss).toFixed(3)}) rotate(${(30 * (1 - Math.min(1, ss))).toFixed(1)}deg)`;
    loop.set(bk.loop === false ? 0 : (slide ? eio(P(t, loopAt, 0.46)) : 1));
    // a graphic leaving for the next block's graphic: fades and sinks over the last 0.16 s
    const out = bk.exit === 'stay' ? eoc(P(t, t1 - 0.16, 0.16)) : 0;
    const drift = 1 + 0.022 * eio(P(t, t0, Math.max(1, t1 - t0)));
    g.style.opacity = (1 - out).toFixed(3);
    g.style.transform = `translateY(${(18 * out).toFixed(1)}px) scale(${drift.toFixed(4)})`;
    caps.forEach(c => c.frame(t));
    parts.forEach(p => p.frame(t));
  }});
});

CAPS.filter(c => c.block == null).forEach(c => fullCaps.push(capCard(stage, c, false)));
}

window.renderFrame = function (t) {
  blocks.forEach(b => b.frame(t));
  fullCaps.forEach(c => c.frame(t));
};
window.sfxEvents = () => EVENTS.slice().sort((a, b) => a[0] - b[0]);

// ready when the fonts are loaded, the scene is built and every picture is decoded
const SAMPLE = 'AaBbÄäÖöÜüßĚěŠšČčŘřŽžÝýÁáÍíÉéŮůÚúŇňŤťĎďĄąĆćĘęŁłŃńÓóŚśŹźŻż0123456789€%';
Promise.all([`400 74px 'Instrument Serif'`, `italic 400 74px 'Instrument Serif'`, `600 30px 'Instrument Sans'`,
             `400 26px 'Courier Prime'`].map(f => document.fonts.load(f, SAMPLE).catch(() => null)))
  .then(() => document.fonts.ready)
  .then(() => { build(); return Promise.all(Array.from(document.images).map(i => i.decode().catch(() => null))); })
  .then(() => { window.renderFrame(0); window.__ready = true; })
  .catch(e => { window.__error = String(e && e.stack || e); window.__ready = true; });
})();
