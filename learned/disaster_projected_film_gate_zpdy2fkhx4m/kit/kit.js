/* gen_the_vajont_dam_dis_f644 — PROJECTED FILM GATE: "The Vajont Dam Disaster: The Wave That Erased a Town"

   Learned technique (no reference branding): the whole edit is a warm 16mm projection. Every picture sits in a rounded
   film gate that weaves by a fraction of a pixel, with per-frame dust, hairs, a passing scratch, projector flicker and
   red-orange halation bleeding off the highlights. Graphics are documents: a typed dateline, a keyline under a name,
   a paper map with a dashed route drawn by hand, a year card opened by a light leak. A per-scene "warmth" (1 → 0)
   carries the film's grade from golden sepia toward cold grey, chapter by chapter, into the grief of 9 October 1963.

   Types: gate_title · dateline_type · name_keyline · archive_drift · valley_trace · leak_chapter · grade_darken
   Fonts: VJ Serif (DM Serif Display), VJ Name (Lora), VJ Label (Barlow Condensed SemiBold), VJ Type (Courier Prime).
   Everything on screen is a function of t; all text comes from S fields. */

const C = {
  ground: P.ground || '#0F0B08', ink: P.ink || '#F3E7CF', accent: P.accent || '#D9A441',
  ember: P.accent2 || '#B5472E', muted: P.muted || '#8C7B65', paper: P.paper || '#E8D9B5',
  river: P.river || '#5E6E76', cold: P.cold || '#5D6B78',
};
const FH = "'VJ Serif','DM Serif Display',Georgia,serif";
const FN = "'VJ Name','Lora',Georgia,serif";
const FL = "'VJ Label','Barlow Condensed','Arial Narrow',sans-serif";
const FT = "'VJ Type','Courier Prime','Courier New',monospace";
const NOM = { gate_title: 7.5, dateline_type: 6.0, name_keyline: 6.0, archive_drift: 8.0, valley_trace: 9.0,
              leak_chapter: 4.0, grade_darken: 10.0 };
const TYPE = NOM[S.type] ? S.type : 'archive_drift';
const K = Math.max(0.2, Math.min(1, D / (NOM[TYPE] || D)));   // a scene cut short plays its beats faster
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };   // smoothstep: every move of the frame
const SS = (t, a, b) => SM(seg(t, a, b));
const str = s => String(s == null ? '' : s).trim();
const num = (v, d) => { if (v === null || v === undefined || v === '') return d; const n = Number(v); return isFinite(n) ? n : d; };
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const LANG = str(S.lang) || 'en';
const up = s => { s = str(s); try { return s.toLocaleUpperCase(LANG); } catch (_) { return s.toUpperCase(); } };
const WARM = clamp(num(S.warmth, 1));
const DUST = clamp(num(S.dust, 1), 0, 2) * 0.8;
const DIR = S.drift === 'left' ? -1 : S.drift === 'right' ? 1 : null;
const GX = 192, GY = 108, GW = 1536, GH = 864;                 // the film gate
const HAL = '0 0 1px rgba(243,231,207,.55), 0 0 9px rgba(255,186,120,.36), 0 0 28px rgba(217,110,60,.22)';
const HAL_A = '0 0 8px rgba(217,164,65,.38), 0 0 22px rgba(181,71,46,.22)';
const INK = '0 0 1px rgba(243,231,207,.9), .6px .6px 2px rgba(243,231,207,.32), 0 0 12px rgba(255,180,110,.18)';
const Q = parts;
const IMGS = [];
let G = null;

function hsh(n, m = 0) {
  let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((num(S.seed, 7)) | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296;
}
function el(tag, css, parent, html) {
  const e = document.createElement(tag); if (css) e.style.cssText = css; if (html != null) e.innerHTML = html;
  (parent || scene).appendChild(e); return e;
}
function hex(h) {
  h = String(h || '#000').replace('#', ''); if (h.length === 3) h = h.split('').map(c => c + c).join('');
  const n = parseInt(h.slice(0, 6), 16) || 0; return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function mix(a, b, p) { const x = hex(a), y = hex(b); return `rgb(${x.map((v, i) => Math.round(lerp(v, y[i], clamp(p)))).join(',')})`; }
function rgba(h, a) { const c = hex(h); return `rgba(${c[0]},${c[1]},${c[2]},${clamp(a).toFixed(3)})`; }
function useImg(src) {
  if (!src) return;
  try { const im = new Image(); im.src = src; IMGS.push(im.decode ? im.decode().catch(() => {}) : Promise.resolve()); } catch (_) {}
}
function fitBox(e, maxW, big, small) {
  e.style.fontSize = big + 'px';
  if (typeof fit === 'function') { try { fit(e, maxW, big, small); } catch (_) {} }
  let s = parseFloat(e.style.fontSize) || big, guard = 0;
  while (e.scrollWidth > maxW && s > small && guard++ < 90) { s -= 2; e.style.fontSize = s + 'px'; }
  return s;
}
function svgDiv(w, h, inner, css, parent) {
  return el('div', `position:absolute;width:${w}px;height:${h}px;${css || ''}`, parent,
    `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="overflow:visible">${inner}</svg>`);
}

// ── the projected gate ───────────────────────────────────────────────────────────────────────────────────────────────
function gate(o = {}) {
  ground.style.display = 'none';
  document.body.style.background = '#000';
  scene.style.background = '#000';
  vig.style.background = 'none';
  const spill = el('div', `position:absolute;left:${GX - 60}px;top:${GY - 60}px;width:${GW + 120}px;height:${GH + 120}px;
    background:radial-gradient(ellipse 60% 60% at 50% 50%, rgba(217,164,65,.05) 0%, rgba(0,0,0,0) 70%)`);
  const g = el('div', `position:absolute;left:${GX}px;top:${GY}px;width:${GW}px;height:${GH}px;overflow:hidden;
    border-radius:22px/26px;background:${o.bg || C.ground};box-shadow:0 0 70px rgba(217,164,65,.07)`);
  const cam = el('div', 'position:absolute;inset:0;transform-origin:50% 50%', g);
  const pic = el('div', 'position:absolute;inset:0;overflow:hidden', cam);
  const ui = el('div', 'position:absolute;inset:0', cam);
  G = { g, cam, pic, ui, spill, photos: [] };
  return G;
}
function seal() {                 // grade, vignette, dust, flicker and the warm gate edge over the content
  G.lift = el('div', 'position:absolute;inset:0;mix-blend-mode:lighten;opacity:.55', G.pic);
  G.warm = el('div', 'position:absolute;inset:0;background:#E2A35A;mix-blend-mode:soft-light', G.pic);
  G.cool = el('div', `position:absolute;inset:0;background:${C.cold};mix-blend-mode:color;opacity:0`, G.pic);
  G.dim = el('div', 'position:absolute;inset:0;background:#000;opacity:0', G.pic);
  G.vig = el('div', 'position:absolute;inset:0', G.g);
  G.dustC = document.createElement('canvas'); G.dustC.width = GW; G.dustC.height = GH;
  G.dustC.style.cssText = 'position:absolute;inset:0;width:100%;height:100%'; G.g.appendChild(G.dustC);
  G.dustX = G.dustC.getContext('2d');
  G.flick = el('div', 'position:absolute;inset:0;background:#000;opacity:0', G.g);
  G.edge = el('div', `position:absolute;inset:0;border-radius:22px/26px;box-shadow:inset 0 0 0 2px rgba(0,0,0,.85),
    inset 0 0 10px 6px rgba(217,164,65,.16), inset 0 0 120px rgba(0,0,0,.5)`, G.g);
}
function gradeCss(w) {
  w = clamp(w);
  return `sepia(${(0.16 + 0.36 * w).toFixed(3)}) saturate(${(0.42 + 0.62 * w).toFixed(3)}) ` +
         `contrast(${(1.06 + 0.06 * (1 - w)).toFixed(3)}) brightness(${(0.9 + 0.08 * w).toFixed(3)})`;
}
function grade(w) {
  if (!G || !G.warm) return; w = clamp(w);
  G.photos.forEach(p => { p.base.style.filter = gradeCss(w); p.hal.style.opacity = (0.16 + 0.22 * w).toFixed(3); });
  G.warm.style.opacity = (0.05 + 0.2 * w).toFixed(3);
  G.cool.style.opacity = (0.34 * (1 - w)).toFixed(3);
  G.lift.style.background = mix('#1B1E22', '#2E1E12', w);
}
function photoLayer(parent, src, o = {}) {
  const pos = str(o.pos) || 'center 42%';
  const wrap = el('div', 'position:absolute;left:-3%;top:-3%;width:106%;height:106%;transform-origin:50% 50%', parent);
  const base = el('div', `position:absolute;inset:0;background:url("${src}") ${pos}/cover no-repeat`, wrap);
  const hal = el('div', `position:absolute;inset:0;background:url("${src}") ${pos}/cover no-repeat;mix-blend-mode:screen;
    opacity:.34;filter:brightness(.6) contrast(3) blur(18px) sepia(1) saturate(4) hue-rotate(-18deg)`, wrap);
  useImg(src);
  const p = { wrap, base, hal };
  if (G) G.photos.push(p);
  return p;
}
function drift(p, t, s0, s1, dx) {
  if (!p) return;
  const q = SM(t / Math.max(0.01, D));
  const s = lerp(s0, s1, q), x = (dx || 0) * (q - 0.5) * 2;
  p.wrap.style.transform = `translate(${x.toFixed(2)}px,0) scale(${s.toFixed(4)})`;
}
function dust(t, amt) {
  const x = G.dustX; if (!x) return; x.clearRect(0, 0, GW, GH); if (amt <= 0) return;
  const f = Math.round(t * 30);
  const n = 4 + Math.floor(hsh(f, 1) * 10);
  for (let i = 0; i < n; i++) {
    const px = hsh(f, 10 + i) * GW, py = hsh(f, 40 + i) * GH, r = 0.6 + Math.pow(hsh(f, 70 + i), 3) * 4.5;
    const light = hsh(f, 100 + i) < 0.28, a = (0.3 + 0.45 * hsh(f, 130 + i)) * amt;
    x.fillStyle = light ? `rgba(255,240,215,${clamp(a * 0.8).toFixed(3)})` : `rgba(12,8,5,${clamp(a).toFixed(3)})`;
    x.beginPath(); x.ellipse(px, py, r, r * (0.6 + hsh(f, 160 + i) * 0.8), hsh(f, 190 + i) * 3, 0, Math.PI * 2); x.fill();
  }
  if (hsh(f, 7) < 0.1) {                                  // a hair caught in the gate for one frame
    const hx = hsh(f, 8) * GW, hy = hsh(f, 9) * GH, l = 40 + hsh(f, 12) * 90;
    x.strokeStyle = `rgba(14,9,6,${clamp(0.55 * amt).toFixed(3)})`; x.lineWidth = 1.2;
    x.beginPath(); x.moveTo(hx, hy);
    x.bezierCurveTo(hx + l * 0.4, hy - l * 0.5 * hsh(f, 13), hx + l * 0.7, hy + l * 0.4, hx + l, hy + l * 0.2 * hsh(f, 14)); x.stroke();
  }
  const sb = Math.floor(f / 9);
  if (hsh(sb, 8) < 0.4) {                                  // a scratch that lives for a few frames
    const sx = hsh(sb, 9) * GW + Math.sin(f * 0.7) * 2, y0 = hsh(sb, 15) * GH * 0.4, y1 = GH * (0.6 + hsh(sb, 16) * 0.4);
    x.strokeStyle = `rgba(255,236,206,${clamp((0.08 + 0.12 * hsh(f, 17)) * amt).toFixed(3)})`; x.lineWidth = 1;
    x.beginPath(); x.moveTo(sx, y0); x.lineTo(sx + 1.5, y1); x.stroke();
  }
}
function surface(t, o = {}) {
  if (!G) return;
  const wx = 0.5 * Math.sin(t * 1.3) + 0.3 * Math.sin(t * 2.9 + 1.7), wy = 0.55 * Math.sin(t * 1.1 + 0.4);
  G.g.style.transform = `translate(${wx.toFixed(2)}px,${wy.toFixed(2)}px)`;
  const f = Math.round(t * 30);
  if (G.flick) G.flick.style.opacity = clamp(0.015 + 0.04 * hsh(f, 3) + (o.flick || 0)).toFixed(3);
  const vr = o.vr != null ? o.vr : 82, va = o.va != null ? o.va : 0.5;
  if (G.vig) G.vig.style.background = `radial-gradient(ellipse ${vr.toFixed(1)}% ${vr.toFixed(1)}% at 50% 48%, rgba(0,0,0,0) 45%, rgba(8,5,3,${clamp(va).toFixed(3)}) 100%)`;
  dust(t, o.dust != null ? o.dust : DUST);
  if (G.spill) G.spill.style.opacity = G.g.style.opacity || 1;
}
function heroDiv(parent, text, size, top, css) {
  const e = el('div', `position:absolute;left:50%;top:${top}px;transform:translate(-50%,-50%);white-space:nowrap;
    font-family:${FH};font-weight:400;line-height:1.05;letter-spacing:.04em;color:${C.ink};text-shadow:${HAL};${css || ''}`, parent);
  e.textContent = up(text);
  return e;
}
function labelDiv(parent, text, size, css) {
  const e = el('div', `position:absolute;white-space:nowrap;font-family:${FL};font-weight:600;font-size:${size}px;
    line-height:1.1;letter-spacing:.12em;color:${C.accent};text-shadow:${HAL_A};${css || ''}`, parent);
  e.textContent = up(text);
  return e;
}

// ═══ builders ══════════════════════════════════════════════════════════════════════════════════════════════════════
const BUILD = {
  gate_title() {
    gate();
    const src = S.photo || S.ground;
    if (src) Q.ph = photoLayer(G.pic, src, { pos: S.pos });
    seal();
    G.dim.style.opacity = src ? 0.52 : 0;
    Q.hero = heroDiv(G.ui, S.title || S.name || S.place || '', 140, 460 - GY);
    fitBox(Q.hero, 1320, 140, 64);
    Q.rule = el('div', `position:absolute;left:50%;top:${532 - GY}px;height:2px;width:0;transform:translateX(-50%);
      background:${C.accent};box-shadow:0 0 10px rgba(217,164,65,.5)`, G.ui);
    const sp = str(S.span || S.years || S.date);
    if (sp) {
      Q.span = labelDiv(G.ui, sp, 38, `left:50%;top:${600 - GY}px;transform:translate(-50%,-50%);opacity:0`);
      fitBox(Q.span, 1100, 38, 24);
    }
  },

  dateline_type() {
    gate();
    const src = S.photo || S.ground;
    if (src) Q.ph = photoLayer(G.pic, src, { pos: S.pos });
    seal();
    G.dim.style.opacity = src ? 0.6 : 0;
    let L = arr(S.lines).map(str).filter(Boolean);
    if (!L.length) L = [S.place, S.date, S.time].map(str).filter(Boolean);
    L = L.slice(0, 4).map(up);
    Q.lines = []; Q.chars = [];
    const total = L.reduce((a, s) => a + Array.from(s).length, 0) || 1;
    const t0 = B(0.4), pause = L.length > 1 ? B(clamp(num(S.pause, 0.6), 0, 1.2)) : 0;
    const budget = Math.max(0.5, D * 0.6 - t0 - pause);
    const dt = Math.min(B(0.045), budget / total);
    let at = t0, top = 74, lastSize = 34;
    Q.bar = el('div', `position:absolute;left:66px;top:74px;width:2px;height:0;background:${C.accent};
      box-shadow:0 0 8px rgba(217,164,65,.5)`, G.ui);
    L.forEach((s, i) => {
      const chars = Array.from(s);
      const size = Math.max(18, Math.min(34, Math.floor((GW - 280) / (Math.max(1, chars.length) * 0.62))));
      const line = el('div', `position:absolute;left:96px;top:${top}px;white-space:pre;font-family:${FT};font-size:${size}px;
        line-height:1.2;color:${C.ink};text-shadow:${INK}`, G.ui);
      if (i === L.length - 1 && i > 0) at += pause;
      chars.forEach((ch, k) => {
        const sp = el('span', `display:inline-block;white-space:pre;visibility:hidden;
          transform:translateY(${((rnd() - 0.5) * 1.6).toFixed(2)}px);opacity:${(0.82 + rnd() * 0.18).toFixed(2)}`, line);
        sp.textContent = ch;
        Q.chars.push({ e: sp, at, line });
        at += dt;
      });
      Q.lines.push({ line, top, size });
      lastSize = size; top += Math.round(size * 1.2 + 18);
    });
    Q.typedEnd = at;
    Q.cur = el('span', `display:inline-block;width:.55em;height:.95em;vertical-align:-0.12em;margin-left:1px;
      background:${C.ink};opacity:0;box-shadow:0 0 6px rgba(243,231,207,.4)`, Q.lines.length ? Q.lines[0].line : G.ui);
    Q.curAt = -1;
    const lastTop = Q.lines.length ? Q.lines[Q.lines.length - 1].top : 74;
    Q.ul = el('div', `position:absolute;left:96px;top:${lastTop + Math.round(lastSize * 1.25) + 6}px;height:1px;width:0;
      background:${C.ink};box-shadow:0 0 4px rgba(243,231,207,.5)`, G.ui);
    Q.barH = Math.max(40, top - 74 - 10);
    Q.dir = DIR != null ? DIR : (hsh(11, 5) < 0.5 ? -1 : 1);
  },

  name_keyline() {
    gate();
    const src = S.photo || S.frame || S.ground;
    if (src) Q.ph = photoLayer(G.pic, src, { pos: S.pos || 'center 32%' });
    seal();
    const name = str(S.name), role = str(S.role);
    if (!src) {                                   // no picture: the person's name laid out in type
      Q.solo = true;
      Q.name = heroDiv(G.ui, name, 104, 400 - GY + 50, 'opacity:0');
      fitBox(Q.name, 1300, 104, 48);
      Q.rule = el('div', `position:absolute;left:50%;top:${500 - GY + 40}px;height:2px;width:0;transform:translateX(-50%);
        background:${C.accent}`, G.ui);
      if (role) { Q.role = labelDiv(G.ui, role, 34, `left:50%;top:${560 - GY + 40}px;transform:translate(-50%,-50%);opacity:0`); fitBox(Q.role, 1100, 34, 22); }
      return;
    }
    Q.plate = el('div', `position:absolute;left:48px;top:${740 - GY}px;width:560px;height:112px;
      background:rgba(15,11,8,.72);opacity:0`, G.ui);
    Q.rule = el('div', `position:absolute;left:0;top:0;height:2px;width:0;background:${C.accent};
      box-shadow:0 0 8px rgba(217,164,65,.55)`, Q.plate);
    Q.name = el('div', `position:absolute;left:20px;top:14px;white-space:nowrap;font-family:${FN};font-weight:700;
      font-size:44px;line-height:1.15;color:${C.ink};text-shadow:${HAL}`, Q.plate);
    Q.name.textContent = name;
    fitBox(Q.name, 780, 44, 26);
    if (role) {
      Q.role = el('div', `position:absolute;left:21px;top:72px;white-space:nowrap;font-family:${FL};font-weight:600;
        font-size:26px;line-height:1.1;letter-spacing:.12em;color:${C.accent};text-shadow:${HAL_A}`, Q.plate);
      Q.role.textContent = up(role);
      fitBox(Q.role, 780, 26, 18);
    }
    const wN = Q.name.scrollWidth, wR = Q.role ? Q.role.scrollWidth : 0;
    Q.plate.style.width = Math.round(clamp(Math.max(wN, wR) + 64, 560, 860)) + 'px';
    Q.dir = DIR != null ? DIR : (hsh(13, 5) < 0.5 ? -1 : 1);
  },

  archive_drift() {
    gate();
    const src = S.photo || S.ground;
    if (src) Q.ph = photoLayer(G.pic, src, { pos: S.pos });
    seal();
    const cap = str(S.caption || S.place || S.name);
    if (!src) {                                   // no print: an empty mount with the caption set in type
      Q.solo = true;
      Q.mount = el('div', `position:absolute;left:70px;top:70px;right:70px;bottom:70px;border:1px solid ${rgba(C.muted, 0.45)};
        box-shadow:inset 0 0 0 8px rgba(15,11,8,1), inset 0 0 0 9px ${rgba(C.muted, 0.25)}`, G.ui);
      if (cap) { Q.cap = heroDiv(G.ui, cap, 110, GH / 2 - 20, 'opacity:0'); fitBox(Q.cap, 1240, 110, 48); }
      return;
    }
    if (cap) {
      Q.capW = el('div', `position:absolute;right:28px;top:${880 - GY - 18}px;display:flex;align-items:center;gap:14px;opacity:0`, G.ui);
      el('div', `width:34px;height:2px;background:${C.accent};box-shadow:0 0 8px rgba(217,164,65,.5)`, Q.capW);
      const c = el('div', `white-space:nowrap;font-family:${FL};font-weight:600;font-size:30px;line-height:1.1;
        letter-spacing:.12em;color:${C.accent};text-shadow:0 1px 3px rgba(0,0,0,.8), ${HAL_A}`, Q.capW);
      c.textContent = up(cap);
      fitBox(c, 900, 30, 20);
    }
    Q.dir = DIR != null ? DIR : (hsh(17, 5) < 0.5 ? -1 : 1);
  },

  valley_trace() {
    gate({ bg: C.paper });
    const mx = x => 110 + clamp(num(x, 0.5)) * (GW - 220), my = y => 90 + clamp(num(y, 0.5)) * (GH - 250);
    // the paper
    const pc = document.createElement('canvas'); pc.width = GW; pc.height = GH;
    pc.style.cssText = 'position:absolute;inset:0;width:100%;height:100%'; G.pic.appendChild(pc);
    const x = pc.getContext('2d');
    x.fillStyle = C.paper; x.fillRect(0, 0, GW, GH);
    for (let i = 0; i < 60; i++) {
      const px = rnd() * GW, py = rnd() * GH, r = 60 + rnd() * 260, d = rnd() < 0.55;
      const g = x.createRadialGradient(px, py, 0, px, py, r);
      g.addColorStop(0, d ? 'rgba(120,84,40,0.075)' : 'rgba(255,248,230,0.09)'); g.addColorStop(1, 'rgba(0,0,0,0)');
      x.fillStyle = g; x.fillRect(px - r, py - r, 2 * r, 2 * r);
    }
    x.lineWidth = 1;
    for (let i = 0; i < 1100; i++) {
      const px = rnd() * GW, py = rnd() * GH, a = rnd() * Math.PI, l = 4 + rnd() * 14;
      x.strokeStyle = `rgba(90,64,34,${(0.03 + rnd() * 0.06).toFixed(3)})`;
      x.beginPath(); x.moveTo(px, py); x.lineTo(px + Math.cos(a) * l, py + Math.sin(a) * l); x.stroke();
    }
    for (let h = 0; h < 7; h++) {                  // contour hills
      const cx = rnd() * GW, cy = rnd() * GH, base = 50 + rnd() * 120, rings = 4 + Math.floor(rnd() * 5);
      const p1 = rnd() * 6, p2 = rnd() * 6, st = 0.7 + rnd() * 0.5;
      for (let k = 0; k < rings; k++) {
        const r = base * (1 + k * 0.48);
        x.strokeStyle = `rgba(110,86,52,${Math.max(0.05, 0.24 - k * 0.025).toFixed(3)})`; x.lineWidth = k % 4 === 0 ? 1.4 : 0.9;
        x.beginPath();
        for (let s = 0; s <= 96; s++) {
          const a = s / 96 * Math.PI * 2, rr = r * (1 + 0.13 * Math.sin(a * 3 + p1 + k * 0.2) + 0.07 * Math.sin(a * 5 + p2));
          const qx = cx + Math.cos(a) * rr * st, qy = cy + Math.sin(a) * rr;
          s ? x.lineTo(qx, qy) : x.moveTo(qx, qy);
        }
        x.closePath(); x.stroke();
      }
    }
    x.strokeStyle = 'rgba(110,86,52,.08)'; x.lineWidth = 1;
    for (let gx = 192; gx < GW; gx += 192) { x.beginPath(); x.moveTo(gx, 0); x.lineTo(gx, GH); x.stroke(); }
    for (let gy = 144; gy < GH; gy += 144) { x.beginPath(); x.moveTo(0, gy); x.lineTo(GW, gy); x.stroke(); }
    // the river
    const rv = S.river && typeof S.river === 'object' ? S.river : null;
    if (rv) {
      const rx = mx(rv.x), ph = rnd() * 6, pts = [];
      for (let y = -10; y <= GH + 10; y += 6) pts.push([rx + 14 * Math.sin(y * 0.008 + ph) + 6 * Math.sin(y * 0.021), y]);
      [[11, rgba(C.river, 0.32)], [2, rgba(C.river, 0.7)]].forEach(([w, c]) => {
        x.strokeStyle = c; x.lineWidth = w; x.lineCap = 'round'; x.beginPath();
        pts.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); x.stroke();
      });
      if (str(rv.label)) {
        Q.rlab = el('div', `position:absolute;left:${rx + 16}px;top:${GH * 0.16}px;white-space:nowrap;font-family:${FL};
          font-weight:600;font-size:26px;letter-spacing:.32em;color:${rgba(C.river, 0.95)};transform-origin:0 0;
          transform:rotate(90deg);opacity:0`, G.pic);
        Q.rlab.textContent = up(rv.label);
      }
    }
    // the reservoir
    const lk = S.lake && typeof S.lake === 'object' ? S.lake : null;
    if (lk && Array.isArray(lk.from) && Array.isArray(lk.to)) {
      const a = { x: mx(lk.from[0]), y: my(lk.from[1]) }, b = { x: mx(lk.to[0]), y: my(lk.to[1]) };
      const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1, nx = -dy / len, ny = dx / len;
      const Lp = [], Rp = [], ph = rnd() * 6;
      for (let k = 0; k <= 48; k++) {
        const u = k / 48, bow = 16 * Math.sin(Math.PI * u);
        const w = (6 + 22 * Math.pow(Math.sin(Math.PI * Math.min(1, u * 1.08)), 0.7)) * (1 + 0.15 * Math.sin(u * 17 + ph));
        const cx = a.x + dx * u + nx * bow, cy = a.y + dy * u + ny * bow;
        Lp.push([cx + nx * w, cy + ny * w]); Rp.push([cx - nx * w, cy - ny * w]);
      }
      const poly = Lp.concat(Rp.reverse());
      x.save(); x.beginPath(); poly.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); x.closePath();
      x.fillStyle = rgba(C.river, 0.3); x.fill(); x.strokeStyle = rgba(C.river, 0.65); x.lineWidth = 1.5; x.stroke();
      x.clip(); x.strokeStyle = rgba(C.river, 0.28); x.lineWidth = 1;
      for (let y = 0; y < GH; y += 7) { x.beginPath(); x.moveTo(0, y); x.lineTo(GW, y); x.stroke(); }
      x.restore();
    }
    // map border and folds
    x.strokeStyle = 'rgba(40,28,16,.38)'; x.lineWidth = 1.5; x.strokeRect(44, 40, GW - 88, GH - 80);
    x.lineWidth = 0.8; x.strokeRect(52, 48, GW - 104, GH - 96);
    [[GW / 2, 0, GW / 2, GH], [0, GH / 2, GW, GH / 2]].forEach(([a, b, c, d]) => {
      x.strokeStyle = 'rgba(70,48,24,.16)'; x.lineWidth = 3; x.beginPath(); x.moveTo(a, b); x.lineTo(c, d); x.stroke();
      x.strokeStyle = 'rgba(255,250,236,.3)'; x.lineWidth = 1.5; x.beginPath(); x.moveTo(a + 2, b + 2); x.lineTo(c + 2, d + 2); x.stroke();
    });
    svgDiv(60, 96, `<path d="M30 6 L44 46 L30 38 L16 46 Z" fill="rgba(40,28,16,.55)"/><path d="M30 38 V90" stroke="rgba(40,28,16,.45)" stroke-width="2"/>`,
      `left:${GW - 130}px;top:${GH - 210}px`, G.pic);
    // the route
    const stops = arr(S.stops).filter(s => s && typeof s === 'object');
    const SP = stops.map(s => ({ x: mx(s.x), y: my(s.y), label: str(s.label) }));
    const sp = SP.length >= 2 ? spline(SP, 4) : { pts: SP.map(p => ({ x: p.x, y: p.y })), idx: SP.map((_, i) => i) };
    Q.pts = sp.pts; Q.cum = [0];
    for (let i = 1; i < Q.pts.length; i++) Q.cum.push(Q.cum[i - 1] + Math.hypot(Q.pts[i].x - Q.pts[i - 1].x, Q.pts[i].y - Q.pts[i - 1].y));
    Q.total = Q.cum[Q.cum.length - 1] || 0;
    Q.d0 = B(0.6); Q.d1 = Math.max(Q.d0 + 0.6, B(4.6));
    Q.rc = document.createElement('canvas'); Q.rc.width = GW; Q.rc.height = GH;
    Q.rc.style.cssText = 'position:absolute;inset:0;width:100%;height:100%'; G.pic.appendChild(Q.rc);
    Q.rx = Q.rc.getContext('2d');
    const reach = frac => {
      if (frac <= 0.0001 || !Q.total) return Q.d0;
      let a = 0, b = D; for (let k = 0; k < 32; k++) { const m = (a + b) / 2; if (SS(m, Q.d0, Q.d1) >= frac) b = m; else a = m; }
      return b;
    };
    const marker = (p, last, parent) => svgDiv(40, 40, `<circle cx="20" cy="20" r="9" fill="none" stroke="${C.ground}" stroke-width="2.5"/>
      <circle cx="20" cy="20" r="${last ? 5 : 3.5}" fill="${last ? C.ember : C.ground}"/>`, `left:${p.x - 20}px;top:${p.y - 20}px;opacity:0`, parent);
    const label = (p, text, size, color) => {
      const right = p.x > GW * 0.72;
      const e = el('div', `position:absolute;top:${p.y - 50}px;${right ? `right:${GW - p.x + 16}px` : `left:${p.x + 16}px`};
        white-space:nowrap;font-family:${FL};font-weight:600;font-size:${size}px;letter-spacing:.1em;color:${color};
        text-shadow:0 0 1px rgba(15,11,8,.35);opacity:0`, G.pic);
      e.textContent = up(text); fitBox(e, 440, size, 20); return e;
    };
    Q.stops = SP.map((p, i) => {
      const ci = sp.idx[i] != null ? sp.idx[i] : 0;
      const at = reach(Q.total ? (Q.cum[Math.min(ci, Q.cum.length - 1)] || 0) / Q.total : 0);
      return { at, m: marker(p, i === SP.length - 1 && SP.length > 1, G.pic), l: p.label ? label(p, p.label, 34, C.ground) : null };
    });
    Q.marks = arr(S.marks).filter(s => s && typeof s === 'object' && str(s.label)).slice(0, 4).map(s => {
      const p = { x: mx(s.x), y: my(s.y) };
      return { m: svgDiv(20, 20, `<circle cx="10" cy="10" r="4" fill="${rgba(C.ground, 0.7)}"/>`, `left:${p.x - 10}px;top:${p.y - 10}px;opacity:0`, G.pic),
               l: label(p, s.label, 28, rgba(C.ground, 0.72)) };
    });
    let cx = GW / 2, cy = GH / 2;
    if (SP.length) { cx = SP.reduce((a, p) => a + p.x, 0) / SP.length; cy = SP.reduce((a, p) => a + p.y, 0) / SP.length; }
    G.cam.style.transformOrigin = `${(cx / GW * 100).toFixed(1)}% ${(cy / GH * 100).toFixed(1)}%`;
    seal();
  },

  leak_chapter() {
    gate({ bg: '#0B0806' });
    seal();
    Q.strip = el('div', 'position:absolute;left:10px;top:-160px;width:46px;height:1200px;opacity:.32', G.pic);
    for (let i = 0; i < 17; i++) el('div', `position:absolute;left:8px;top:${i * 72}px;width:30px;height:40px;border-radius:6px;
      border:1.5px solid rgba(243,231,207,.5);background:rgba(243,231,207,.05)`, Q.strip);
    Q.lc = document.createElement('canvas'); Q.lc.width = GW; Q.lc.height = GH;
    Q.lc.style.cssText = 'position:absolute;inset:0;width:100%;height:100%';
    G.cam.insertBefore(Q.lc, G.ui); Q.lx = Q.lc.getContext('2d');
    Q.year = heroDiv(G.ui, S.year || S.value || '', 180, 500 - GY, 'opacity:0');
    fitBox(Q.year, 1300, 180, 72);
    const pl = str(S.place || S.label);
    if (pl) { Q.place = labelDiv(G.ui, pl, 38, `left:50%;top:${600 - GY}px;transform:translate(-50%,-50%);opacity:0`); fitBox(Q.place, 1200, 38, 22); }
  },

  grade_darken() {
    gate();
    const src = S.photo || S.ground;
    if (src) Q.ph = photoLayer(G.pic, src, { pos: S.pos });
    seal();
    const L = arr(S.lines).map(str).filter(Boolean).slice(0, 3).map(up);
    Q.lines = L.map((s, i) => {
      const n = Math.max(1, Array.from(s).length), size = Math.max(18, Math.min(30, Math.floor((GW - 280) / (n * 0.62))));
      const e = el('div', `position:absolute;left:96px;top:${74 + i * 48}px;white-space:pre;font-family:${FT};font-size:${size}px;
        line-height:1.2;color:${C.ink};text-shadow:${INK};opacity:0`, G.ui);
      e.textContent = s; return e;
    });
    if (!src && !L.length) {
      const cap = str(S.caption || S.place || S.name);
      if (cap) { Q.cap = heroDiv(G.ui, cap, 96, GH / 2, 'opacity:0'); fitBox(Q.cap, 1240, 96, 44); }
    }
    Q.w0 = clamp(num(S.warmth, 0.5)); Q.w1 = clamp(num(S.to_warmth, 0));
    Q.dir = DIR != null ? DIR : (hsh(19, 5) < 0.5 ? -1 : 1);
  },
};

function spline(pp, step) {             // Catmull-Rom through the stops; idx = sample index of each stop
  const out = [], idx = [0];
  for (let i = 0; i < pp.length - 1; i++) {
    const p0 = pp[i - 1] || pp[i], p1 = pp[i], p2 = pp[i + 1], p3 = pp[i + 2] || pp[i + 1];
    const n = Math.max(2, Math.ceil(Math.hypot(p2.x - p1.x, p2.y - p1.y) / step));
    for (let k = i ? 1 : 0; k <= n; k++) {
      const u = k / n, u2 = u * u, u3 = u2 * u;
      const f = (a, b, c, d) => 0.5 * (2 * b + (-a + c) * u + (2 * a - 5 * b + 4 * c - d) * u2 + (-a + 3 * b - 3 * c + d) * u3);
      out.push({ x: f(p0.x, p1.x, p2.x, p3.x), y: f(p0.y, p1.y, p2.y, p3.y) });
    }
    idx.push(out.length - 1);
  }
  return { pts: out, idx };
}
function blob(x, cx, cy, r, sy, stops) {
  x.save(); x.translate(cx, cy); x.scale(1, sy);
  const g = x.createRadialGradient(0, 0, 0, 0, 0, r);
  stops.forEach(s => g.addColorStop(s[0], s[1]));
  x.fillStyle = g; x.fillRect(-r, -r, 2 * r, 2 * r); x.restore();
}

// ═══ frames ════════════════════════════════════════════════════════════════════════════════════════════════════════
const FRAME = {
  gate_title(t) {
    const inP = SS(t, 0, B(1.5));
    let fl = 1;
    const f0 = B(1.5), f1 = B(2.5);
    if (t >= f0 && t < f1) { const k = Math.floor((t - f0) / ((f1 - f0) / 6)); fl = [0.5, 1, 0.68, 1, 0.84, 1][Math.min(5, Math.max(0, k))]; }
    const ex = SS(t, Math.max(B(2.7), D - B(1.5)), D);
    G.g.style.opacity = clamp(inP * (1 - ex) * fl).toFixed(3);
    G.cam.style.transform = `scale(${(1 + 0.012 * SM(t / D) + 0.03 * ex).toFixed(4)})`;
    drift(Q.ph, t, 1.02, 1.05, 10);
    const tp = SM(seg(t, B(0.2), B(1.9)));
    Q.hero.style.letterSpacing = lerp(0.1, 0.04, tp).toFixed(4) + 'em';
    Q.hero.style.filter = tp < 1 ? `blur(${((1 - tp) * 5).toFixed(2)}px)` : 'none';
    Q.rule.style.width = (160 * SS(t, B(0.8), B(1.6))).toFixed(1) + 'px';
    if (Q.span) Q.span.style.opacity = SS(t, B(1.0), B(1.8)).toFixed(3);
    grade(WARM);
    surface(t, { flick: fl < 1 ? 0.04 : 0 });
  },

  dateline_type(t) {
    drift(Q.ph, t, 1.0, 1.03, 14 * (Q.dir || 1));
    let n = 0;
    for (const c of Q.chars) { const on = t >= c.at; c.e.style.visibility = on ? 'visible' : 'hidden'; if (on) n++; }
    const typing = Q.chars.length && n < Q.chars.length;
    if (Q.curAt !== n && Q.chars.length) {
      const nx = Q.chars[n];
      if (nx) nx.line.insertBefore(Q.cur, nx.e); else Q.chars[Q.chars.length - 1].line.appendChild(Q.cur);
      Q.curAt = n;
    }
    const exT = SS(t, D - B(0.6), D);
    const blink = Math.floor(t * 2.4) % 2 ? 0 : 0.85;
    const started = Q.chars.length && t >= Q.chars[0].at;
    Q.cur.style.opacity = ((typing && started ? 0.85 : blink) * (1 - exT)).toFixed(3);
    const u0 = (Q.typedEnd || 0) + B(0.05);
    const lastLine = Q.lines.length ? Q.lines[Q.lines.length - 1].line : null;
    const lw = lastLine ? Math.min(480, Math.max(160, lastLine.scrollWidth)) : 480;
    Q.ul.style.width = (lw * SS(t, u0, u0 + B(0.6))).toFixed(1) + 'px';
    Q.bar.style.height = (Q.barH * SS(t, B(0.1), B(0.6))).toFixed(1) + 'px';
    G.ui.style.opacity = (1 - exT).toFixed(3);
    G.dim.style.opacity = (Q.ph ? 0.6 + 0.2 * exT : 0).toFixed(3);
    grade(WARM);
    surface(t, { va: 0.6 });
  },

  name_keyline(t) {
    drift(Q.ph, t, 1.0, 1.03, 12 * (Q.dir || 1));
    const p = SM(seg(t, B(0.3), B(0.9)));
    const ex = SS(t, D - B(0.5), D);
    if (Q.solo) {
      Q.name.style.opacity = (p * (1 - ex)).toFixed(3);
      Q.name.style.filter = p < 1 ? `blur(${((1 - p) * 12).toFixed(2)}px)` : 'none';
      Q.rule.style.width = (220 * SS(t, B(0.5), B(1.1))).toFixed(1) + 'px';
      Q.rule.style.opacity = (1 - ex).toFixed(3);
      if (Q.role) Q.role.style.opacity = (SS(t, B(0.7), B(1.3)) * (1 - ex)).toFixed(3);
    } else {
      Q.plate.style.opacity = (p * (1 - ex)).toFixed(3);
      Q.plate.style.filter = p < 1 ? `blur(${((1 - p) * 12).toFixed(2)}px)` : 'none';
      Q.rule.style.width = (240 * SS(t, B(0.25), B(0.85))).toFixed(1) + 'px';
    }
    grade(WARM);
    surface(t);
  },

  archive_drift(t) {
    drift(Q.ph, t, 1.0, 1.06, 22 * (Q.dir || 1));
    const ex = SS(t, D - B(0.8), D);
    if (Q.capW) Q.capW.style.opacity = (SS(t, B(1.0), B(1.6)) * (1 - ex)).toFixed(3);
    if (Q.cap) {
      const p = SS(t, B(0.3), B(1.2));
      Q.cap.style.opacity = (p * (1 - ex)).toFixed(3);
      Q.cap.style.letterSpacing = lerp(0.09, 0.04, p).toFixed(4) + 'em';
    }
    if (Q.solo) G.cam.style.transform = `scale(${(1 + 0.03 * SM(t / D)).toFixed(4)})`;
    grade(WARM);
    surface(t);
  },

  valley_trace(t) {
    const ex = SS(t, D - B(0.8), D);
    G.g.style.opacity = (1 - ex).toFixed(3);
    G.cam.style.transform = `scale(${(1 + 0.04 * SM(t / D)).toFixed(4)})`;
    const L = Q.total * SS(t, Q.d0, Q.d1);
    const x = Q.rx; x.clearRect(0, 0, GW, GH);
    if (Q.pts.length > 1 && L > 0) {
      let hx = Q.pts[0].x, hy = Q.pts[0].y;
      const path = () => {
        x.beginPath(); x.moveTo(Q.pts[0].x, Q.pts[0].y);
        for (let i = 1; i < Q.pts.length; i++) {
          if (Q.cum[i] <= L) { x.lineTo(Q.pts[i].x, Q.pts[i].y); hx = Q.pts[i].x; hy = Q.pts[i].y; continue; }
          const s = (L - Q.cum[i - 1]) / Math.max(0.001, Q.cum[i] - Q.cum[i - 1]);
          hx = lerp(Q.pts[i - 1].x, Q.pts[i].x, s); hy = lerp(Q.pts[i - 1].y, Q.pts[i].y, s); x.lineTo(hx, hy); break;
        }
      };
      x.setLineDash([18, 12]); x.lineCap = 'round'; x.lineJoin = 'round';
      x.strokeStyle = rgba(C.ember, 0.22); x.lineWidth = 7; path(); x.stroke();
      x.strokeStyle = C.ember; x.lineWidth = 4; path(); x.stroke();
      x.setLineDash([]);
      if (L < Q.total - 0.5) {
        x.fillStyle = C.ember; x.beginPath(); x.arc(hx, hy, 5.5, 0, Math.PI * 2); x.fill();
        x.strokeStyle = rgba(C.ember, 0.4); x.lineWidth = 2; x.beginPath(); x.arc(hx, hy, 11, 0, Math.PI * 2); x.stroke();
      }
    }
    Q.stops.forEach(s => {
      const o = eo3(seg(t, s.at, s.at + B(0.3))).toFixed(3);
      s.m.style.opacity = o; if (s.l) s.l.style.opacity = o;
    });
    const mo = SS(t, B(0.3), B(0.9)).toFixed(3);
    Q.marks.forEach(m => { m.m.style.opacity = mo; m.l.style.opacity = mo; });
    if (Q.rlab) Q.rlab.style.opacity = mo;
    grade(WARM);
    surface(t, { va: 0.42 });
  },

  leak_chapter(t) {
    const x = Q.lx; x.clearRect(0, 0, GW, GH);
    const a = Math.max(0.04, B(0.12)), pk = B(0.5), dec = B(1.3);
    let env = t < a ? eo3(t / a) : t < pk ? 1 : lerp(1, 0.14, SS(t, pk, dec));
    if (t > dec) env = lerp(0.14, 0.06, SS(t, dec, D));
    const sw = SS(t, 0, B(0.9));
    x.globalCompositeOperation = 'lighter';
    blob(x, lerp(-0.25, 1.15, sw) * GW, GH * (0.42 + 0.1 * Math.sin(sw * 2)), 760, 1.25,
      [[0, `rgba(255,236,204,${(0.85 * env).toFixed(3)})`], [0.25, `rgba(240,178,84,${(0.7 * env).toFixed(3)})`],
       [0.6, `rgba(181,71,46,${(0.45 * env).toFixed(3)})`], [1, 'rgba(181,71,46,0)']]);
    blob(x, lerp(1.1, 0.7, sw) * GW, GH * 0.12, 620, 0.8,
      [[0, `rgba(217,120,52,${(0.6 * env).toFixed(3)})`], [0.55, `rgba(181,71,46,${(0.35 * env).toFixed(3)})`], [1, 'rgba(120,30,20,0)']]);
    blob(x, GW * 0.04, GH * lerp(1.0, 0.6, sw), 520, 1.6,
      [[0, `rgba(255,200,120,${(0.5 * env).toFixed(3)})`], [1, 'rgba(181,71,46,0)']]);
    blob(x, GW / 2, GH * 0.46, 520, 0.55, [[0, `rgba(217,164,65,${(0.16 * SS(t, B(0.3), B(1.2))).toFixed(3)})`], [1, 'rgba(0,0,0,0)']]);
    const fl = t < B(0.4) ? Math.sin(Math.PI * clamp(t / B(0.4))) : 0;
    if (fl > 0) { x.fillStyle = `rgba(255,214,150,${(0.42 * fl).toFixed(3)})`; x.fillRect(0, 0, GW, GH); }
    x.globalCompositeOperation = 'source-over';
    Q.strip.style.transform = `translateY(${(-144 * SS(t, 0, B(0.7))).toFixed(2)}px)`;
    const yp = SM(seg(t, B(0.4), B(1.2)));
    Q.year.style.opacity = yp.toFixed(3);
    Q.year.style.filter = yp < 1 ? `blur(${((1 - yp) * 10).toFixed(2)}px)` : 'none';
    Q.year.style.letterSpacing = lerp(0.1, 0.03, yp).toFixed(4) + 'em';
    if (Q.place) Q.place.style.opacity = SS(t, B(0.7), B(1.4)).toFixed(3);
    const ex = SS(t, D - B(0.8), D);
    G.g.style.opacity = (1 - ex).toFixed(3);
    G.cam.style.transform = `scale(${(1 + 0.02 * SM(t / D)).toFixed(4)})`;
    grade(WARM);
    surface(t, { flick: -0.02 * env, va: 0.45 });
  },

  grade_darken(t) {
    const q = SS(t, 0, D);
    drift(Q.ph, t, 1.0, 1.04, 16 * (Q.dir || 1));
    grade(lerp(Q.w0, Q.w1, q));
    G.dim.style.opacity = (0.9 * SS(t, D * 0.25, D)).toFixed(3);
    const lo = SS(t, B(0.3), B(1.0)) * (1 - 0.6 * SS(t, D * 0.6, D));
    Q.lines.forEach(e => { e.style.opacity = lo.toFixed(3); });
    if (Q.cap) Q.cap.style.opacity = (SS(t, B(0.4), B(1.4)) * (1 - 0.8 * SS(t, D * 0.5, D))).toFixed(3);
    surface(t, { vr: lerp(72, 38, q), va: lerp(0.55, 0.96, q), dust: DUST * (1 - 0.5 * q) });
  },
};

function build() {
  try { document.documentElement.lang = LANG; } catch (_) {}
  (BUILD[TYPE] || BUILD.archive_drift)();
  let g = null;
  try { g = typeof grain === 'function' ? grain(0.05) : null; } catch (_) { g = null; }
  if (g && g.nodeType && !g.parentNode) scene.appendChild(g);
  window.__wait = Promise.all(IMGS);
}
function frame(t) {
  t = clamp(Number(t) || 0, 0, D);
  (FRAME[TYPE] || FRAME.archive_drift)(t);
}
