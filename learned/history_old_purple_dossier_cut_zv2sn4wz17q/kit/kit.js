/* gen_why_paris_almost_t_b8fb — PURPLE DOSSIER CUT: "Why Paris Almost Tore Down the Eiffel Tower"

   LEARNED, not invented: rebuilt from the edit grammar of a viral French-dossier documentary. Technique only.

   The grammar: archive, documents and an isometric CAD city map cut on a 3-10 s pulse, stitched by ONE recurring
   graphic family — dark panels with a single violet bar — that fix WHO speaks (speaker_badge), WHEN we are
   (date_badge) and WHERE the iron rises (map_rise). Documents get a slow vignetted push (document_push), the 1887
   protest gets a drifting signature ledger (petition_ledge), hard figures get a riveted steel plate (number_callout),
   heights get a silhouette scale bar (structure_comp), and the film opens on a blueprint dossier cover whose tower
   draws itself stroke by stroke (title).

   Types: title · speaker_badge · date_badge · map_rise · document_push · number_callout · petition_ledge ·
          structure_comp
   Fonts: PD Hero (Oswald Bold), PD Sans (Inter SemiBold/Bold), PD Mono (Courier Prime), PD Paper (Playfair).
   Everything on screen is computed from t alone. */

const PAL = (typeof P === 'object' && P) ? P : {};
const C = {
  ground: PAL.ground || '#1E1E24', ink: PAL.ink || '#FFFFFF', accent: PAL.accent || '#5C32A8',
  accent2: PAL.accent2 || '#4B2896', muted: PAL.muted || '#A56B42', paper: PAL.paper || '#F4EDE1',
  terrain: PAL.terrain || '#EFEFEF', park: PAL.park || '#3B7A57', water: PAL.water || '#8EA6B8',
  street: PAL.street || '#D3D4D8',
};
const FH = "'PD Hero','Oswald','Arial Narrow',sans-serif";
const FS = "'PD Sans','Inter','Helvetica Neue',Arial,sans-serif";
const FM = "'PD Mono','Courier Prime','Courier New',monospace";
const FP = "'PD Paper','Playfair Display',Georgia,serif";
const NOM = { title: 5.0, speaker_badge: 4.0, date_badge: 3.0, map_rise: 6.0, document_push: 7.0,
              number_callout: 3.0, petition_ledge: 6.0, structure_comp: 5.0 };
const BUILD = {}, FRAME = {};
const TYPE = (S && NOM[S.type]) ? S.type : 'title';
const K = Math.min(1, D / (NOM[TYPE] || D));        // a scene cut short plays its beats faster, never skips them
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };      // smoothstep: peak speed 1.5x average
const SS = (t, a, b) => SM(seg(t, a, b));
const str = s => String(s == null ? '' : s).trim();
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const num = (v, d) => { const n = parseFloat(String(v == null ? '' : v).replace(/[^0-9.\-]/g, '')); return isFinite(n) ? n : d; };
const up = s => str(s).toLocaleUpperCase(S.lang || undefined);

function hex(c) { c = String(c || '#000').replace('#', ''); if (c.length === 3) c = c.split('').map(x => x + x).join('');
  const n = parseInt(c, 16) || 0; return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function mix(a, b, p, al) { const A = hex(a), Bb = hex(b); const r = A.map((v, i) => Math.round(lerp(v, Bb[i], p)));
  return al == null ? `rgb(${r.join(',')})` : `rgba(${r.join(',')},${al})`; }

function el(tag, css, parent, html) {
  const e = document.createElement(tag); if (css) e.style.cssText = css; if (html != null) e.innerHTML = html;
  (parent || scene).appendChild(e); return e;
}
function svgBox(w, h, inner, css, parent, vb, par) {
  const d = el('div', `position:absolute;width:${w}px;height:${h}px;${css || ''}`, parent);
  d.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="${vb || `0 0 ${w} ${h}`}" preserveAspectRatio="${par || 'none'}" style="overflow:visible;display:block">${inner}</svg>`;
  return d;
}
const WAIT = [], POST = [];
function need(src) {
  if (!src) return;
  WAIT.push(new Promise(res => { const i = new Image(); let done = false; const f = () => { if (!done) { done = true; res(); } };
    i.onload = f; i.onerror = f; i.src = src; if (i.decode) i.decode().then(f, f); }));
}
function fontsReady() {
  try {
    if (document.fonts && document.fonts.load) {
      ['700 120px "PD Hero"', '600 38px "PD Sans"', '700 38px "PD Sans"', '400 22px "PD Mono"', '700 32px "PD Mono"',
       '700 64px "PD Paper"', 'italic 400 26px "PD Paper"'].forEach(f => WAIT.push(document.fonts.load(f).catch(() => 0)));
      if (document.fonts.ready) WAIT.push(document.fonts.ready.catch(() => 0));
    }
  } catch (e) { /* fonts optional */ }
}
const MC = document.createElement('canvas').getContext('2d');
function tw(s, font) { MC.font = font; return MC.measureText(s).width; }
function wrapFit(text, fam, wt, big, small, maxW, maxL) {
  const words = str(text).split(/\s+/).filter(Boolean);
  let size = big, out = [];
  for (;;) {
    const font = `${wt} ${size}px ${fam}`; out = []; let cur = '';
    for (const w of words) { const ts = cur ? cur + ' ' + w : w; if (cur && tw(ts, font) > maxW) { out.push(cur); cur = w; } else cur = ts; }
    if (cur) out.push(cur);
    const widest = out.reduce((m, l) => Math.max(m, tw(l, font)), 0);
    if ((out.length <= maxL && widest <= maxW) || size <= small) break;
    size -= 4;
  }
  return { size, lines: out };
}
function fitW(e, maxW, big, small) {
  let s = big; e.style.fontSize = s + 'px';
  while (e.scrollWidth > maxW && s > small) { s -= 2; e.style.fontSize = s + 'px'; }
  return s;
}
function footLayer(src, css) {
  if (src) { need(src); return el('div', `position:absolute;left:0;top:0;width:1920px;height:1080px;background:#111 url(${src}) center/cover no-repeat;transform-origin:50% 50%;${css || ''}`); }
  ground.style.backgroundColor = C.ground; ground.style.transformOrigin = '50% 50%'; return ground;
}
function push(e, t, amt, dx) { if (!e) return; const m = SM(t / D); e.style.transform = `translateX(${((dx || 0) * m).toFixed(2)}px) scale(${(1 + amt * m).toFixed(4)})`; }
function setVig(a, inner) { vig.style.background = `radial-gradient(ellipse 78% 78% at 50% 50%, rgba(0,0,0,0) ${inner || 55}%, rgba(0,0,0,${a}) 100%)`; }
function darkGround() { ground.style.background = `radial-gradient(ellipse 75% 85% at 35% 45%, #2B2B34 0%, ${C.ground} 55%, #121216 100%)`; }
function reveal(e, t, a, b) { if (!e) return; const p = eo3(seg(t, a, b));
  e.style.clipPath = `inset(-12% ${((1 - p) * 100).toFixed(2)}% -12% 0)`; e.style.transform = `translateX(${(-14 * (1 - p)).toFixed(1)}px)`; }
function drawPath(e, t, a, dur) { e.setAttribute('stroke-dashoffset', (1 - eo3(seg(t, a, a + dur))).toFixed(4)); }

// ═══ title — the dossier cover: blueprint grid, a tower that draws itself, condensed type rising from masks ═════
function towerPaths() {
  const cx = 300, LV = [[930, 270], [820, 205], [700, 150], [520, 95], [330, 55], [140, 22], [40, 4]];
  const half = y => { for (let i = 0; i < LV.length - 1; i++) { const [ya, ha] = LV[i], [yb, hb] = LV[i + 1];
    if (y <= ya && y >= yb) return lerp(ha, hb, (ya - y) / (ya - yb)); } return 4; };
  const legW = y => lerp(110, 62, (930 - y) / 230);
  const P_ = [], DL = [];
  const add = (d, dl, w, o) => { P_.push(`<path d="${d}" pathLength="1" fill="none" stroke="${o != null && o < 1 ? `rgba(255,255,255,${o})` : C.ink}" stroke-width="${w || 2}" stroke-dasharray="1 1" stroke-dashoffset="1" stroke-linecap="round" stroke-linejoin="round"/>`); DL.push(dl); };
  const f = v => v.toFixed(1);
  add(`M20 930 H580`, 0, 1.2, 0.4);
  [-1, 1].forEach(s => add(LV.map(([y, h], i) => `${i ? 'L' : 'M'}${f(cx + s * h)} ${y}`).join(' '), 0.02, 2.4));
  [-1, 1].forEach(s => { let d = ''; for (let y = 930; y >= 700; y -= 23) d += (d ? 'L' : 'M') + f(cx + s * (half(y) - legW(y))) + ' ' + y; add(d, 0.12, 1.6, 0.85); });
  add(`M${cx - 160} 930 Q${cx} 690 ${cx + 160} 930`, 0.18, 2);
  add(`M${cx - 160} 700 H${cx + 160} M${cx - 166} 686 H${cx + 166}`, 0.3, 2.2);
  add(`M${cx - 102} 520 H${cx + 102} M${cx - 106} 508 H${cx + 106}`, 0.45, 2);
  add(`M${cx - 28} 140 H${cx + 28} M${cx - 30} 128 H${cx + 30}`, 0.75, 2);
  for (let k = 0; k < 4; k++) { const ya = 930 - k * 57.5, yb = ya - 57.5;
    [-1, 1].forEach(s => { const oa = cx + s * half(ya), ob = cx + s * half(yb), ia = cx + s * (half(ya) - legW(ya)), ib = cx + s * (half(yb) - legW(yb));
      add(`M${f(oa)} ${ya} L${f(ib)} ${yb} M${f(ia)} ${ya} L${f(ob)} ${yb}`, 0.2 + k * 0.04, 1.1, 0.6); }); }
  for (let k = 0; k < 3; k++) { const ya = 700 - k * 60, yb = ya - 60, a = half(ya), b = half(yb);
    add(`M${f(cx - a)} ${ya} L${f(cx + b)} ${yb} M${f(cx + a)} ${ya} L${f(cx - b)} ${yb}`, 0.38 + k * 0.04, 1.1, 0.6); }
  for (let k = 0; k < 8; k++) { const ya = 520 - k * 47.5, yb = ya - 47.5, a = half(ya), b = half(yb);
    add(`M${f(cx - a)} ${f(ya)} L${f(cx + b)} ${f(yb)} M${f(cx + a)} ${f(ya)} L${f(cx - b)} ${f(yb)}`, 0.5 + k * 0.035, 1, 0.55); }
  add(`M${cx} 128 V8`, 0.85, 2);
  add(`M598 930 V8 M584 930 H612 M584 8 H612`, 0.9, 1, 0.35);
  return { svg: P_.join(''), delay: DL };
}
BUILD.title = function () {
  darkGround(); setVig(0.5, 50);
  parts.root = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px');
  const g = 'rgba(255,255,255,.045)', v = mix(C.accent, '#000', 0, 0.22);
  parts.grid = el('div', `position:absolute;left:-200px;top:-200px;width:2320px;height:1480px;background:
    repeating-linear-gradient(0deg, ${v} 0 1px, transparent 1px 200px), repeating-linear-gradient(90deg, ${v} 0 1px, transparent 1px 200px),
    repeating-linear-gradient(0deg, ${g} 0 1px, transparent 1px 40px), repeating-linear-gradient(90deg, ${g} 0 1px, transparent 1px 40px)`, parts.root);
  const T = towerPaths();
  parts.tower = svgBox(620, 940, T.svg, `left:1180px;top:70px;filter:drop-shadow(0 0 6px ${mix(C.accent, '#000', 0, 0.75)})`, parts.root, '0 0 620 940');
  parts.tp = Array.from(parts.tower.querySelectorAll('path')).map((p, i) => ({ p, d0: T.delay[i] || 0 }));
  parts.bar = el('div', `position:absolute;left:110px;top:0;width:10px;height:0;background:${C.accent};transform-origin:50% 0;transform:scaleY(0)`, parts.root);
  parts.kickS = up(S.kicker || '');
  parts.kick = el('div', `position:absolute;left:140px;top:0;font:700 28px ${FM};color:${C.ink};opacity:.86;letter-spacing:.06em;white-space:pre`, parts.root);
  parts.tl = [];
  parts.wipe = el('div', `position:absolute;left:0;top:0;width:14px;height:1080px;background:${C.accent};opacity:0`);
  POST.push(() => {
    const r = wrapFit(up(S.title || S.headline || S.name || ''), FH, 700, 120, 64, 960, 3);
    const lh = Math.round(r.size * 1.04), tot = r.lines.length * lh;
    const hasRow = !!(str(S.years) || str(S.place));
    const block = (parts.kickS ? 56 : 0) + tot + (hasRow ? 92 : 0);
    const y0 = Math.max(110, Math.round(520 - block / 2));
    parts.kick.style.top = y0 + 'px';
    const ty = y0 + (parts.kickS ? 56 : 0);
    r.lines.forEach((ln, i) => {
      const m = el('div', `position:absolute;left:140px;top:${ty + i * lh}px;width:1100px;height:${lh}px;overflow:hidden`, parts.root);
      const inner = el('div', `font:700 ${r.size}px ${FH};color:${C.ink};line-height:${lh}px;white-space:nowrap;letter-spacing:.01em;transform:translateY(105%)`, m);
      inner.textContent = ln; parts.tl.push(inner);
    });
    parts.bar.style.top = (ty + 6) + 'px'; parts.bar.style.height = Math.max(0, tot - 12) + 'px';
    if (hasRow) {
      parts.row = el('div', `position:absolute;left:140px;top:${ty + tot + 34}px;display:flex;align-items:center;gap:22px;white-space:nowrap;opacity:0`, parts.root);
      if (str(S.years)) { const p = el('div', `height:56px;line-height:56px;padding:0 26px;border-radius:28px;background:${C.accent2};font:700 30px ${FM};color:${C.ink};letter-spacing:.04em;white-space:pre`, parts.row); p.textContent = up(S.years); }
      if (str(S.place)) { const p = el('div', `font:600 26px ${FS};color:${C.ink};opacity:.8;letter-spacing:.08em`, parts.row); p.textContent = up(S.place); }
    }
  });
};
FRAME.title = function (t) {
  parts.grid.style.transform = `translate(${(-6 * t).toFixed(1)}px,${(-3 * t).toFixed(1)}px)`;
  parts.tp.forEach(o => drawPath(o.p, t, B(0.2 + o.d0 * 2.4), B(0.7)));
  parts.tower.style.transform = `translateY(${(-5 * t).toFixed(1)}px)`;
  parts.bar.style.transform = `scaleY(${SS(t, B(0.15), B(0.6)).toFixed(3)})`;
  const ks = parts.kickS, n = Math.floor(ks.length * seg(t, B(0.2), B(0.2) + Math.min(B(1.2), ks.length * 0.04)));
  parts.kick.textContent = ks ? ks.slice(0, n) + ((n < ks.length || Math.floor(t * 2) % 2 === 0) ? '▌' : ' ') : '';
  parts.tl.forEach((e, i) => { const p = eo3(seg(t, B(0.45 + i * 0.14), B(1.05 + i * 0.14))); e.style.transform = `translateY(${((1 - p) * 105).toFixed(2)}%)`; });
  if (parts.row) { const p = eo3(seg(t, B(1.3), B(1.65))); parts.row.style.opacity = p; parts.row.style.transform = `translateY(${((1 - p) * 16).toFixed(1)}px)`; }
  const q = SS(t, OUT, D);
  parts.root.style.clipPath = q > 0 ? `inset(0 0 0 ${(q * 100).toFixed(2)}%)` : 'none';
  parts.wipe.style.opacity = q > 0 && q < 1 ? 1 : 0;
  parts.wipe.style.transform = `translateX(${(q * 1920 - 7).toFixed(1)}px)`;
};

// ═══ speaker_badge — lower-third: dark panel, violet bar, name bold + title light (optional portrait cell) ═══════
BUILD.speaker_badge = function () {
  parts.bg = footLayer(S.frame || null, 'filter:saturate(.88)');
  setVig(0.25);
  const hasPh = !!S.photo; if (hasPh) need(S.photo);
  parts.pw = 560;
  parts.panel = el('div', 'position:absolute;left:80px;top:780px;width:560px;height:140px');
  el('div', `position:absolute;left:0;top:0;right:0;bottom:0;background:${mix(C.ground, '#000', 0, 0.94)};box-shadow:0 16px 44px rgba(0,0,0,.38)`, parts.panel);
  parts.bar = el('div', `position:absolute;left:0;top:0;width:10px;height:140px;background:${C.accent};transform-origin:50% 0;transform:scaleY(0)`, parts.panel);
  if (hasPh) parts.ph = el('div', `position:absolute;left:0px;top:0px;width:140px;height:140px;background:#333 url(${S.photo}) center 22%/cover no-repeat;filter:grayscale(.4) sepia(.22) contrast(1.06);box-shadow:inset 0 0 0 1px rgba(255,255,255,.18);opacity:0`, parts.panel);
  const tx = hasPh ? 152 : 40; parts.tx = tx;
  const role = str(S.role || S.title);
  parts.name = el('div', `position:absolute;left:${tx}px;top:${role ? 28 : 46}px;font:600 38px ${FS};color:${C.ink};white-space:nowrap;letter-spacing:.02em;line-height:46px`, parts.panel);
  parts.name.textContent = up(S.name || S.subject || '');
  if (role) { parts.role = el('div', `position:absolute;left:${tx}px;top:82px;font:600 24px ${FS};color:${C.ink};opacity:.66;white-space:nowrap;letter-spacing:.03em;line-height:30px`, parts.panel); parts.role.textContent = role; }
  POST.push(() => {
    const maxText = 900 - tx - 44;
    fitW(parts.name, maxText, 38, 22); if (parts.role) fitW(parts.role, maxText, 24, 15);
    const w = Math.max(parts.name.scrollWidth, parts.role ? parts.role.scrollWidth : 0);
    parts.pw = Math.max(560, Math.min(900, tx + w + 44)); parts.panel.style.width = parts.pw + 'px';
  });
};
FRAME.speaker_badge = function (t) {
  push(parts.bg, t, 0.035, -10);
  const p = eo3(seg(t, 0, B(0.4))), q = eio3(seg(t, OUT, OUT + 0.3));
  parts.panel.style.transform = `translateX(${(-(parts.pw + 100) * (1 - p)).toFixed(1)}px)`;
  parts.panel.style.clipPath = q > 0 ? `inset(0 ${(q * 100).toFixed(2)}% 0 0)` : 'none';
  parts.bar.style.transform = `scaleY(${eo3(seg(t, B(0.05), B(0.35))).toFixed(3)})`;
  reveal(parts.name, t, B(0.25), B(0.6)); reveal(parts.role, t, B(0.38), B(0.75));
  if (parts.ph) parts.ph.style.opacity = eo3(seg(t, B(0.2), B(0.5))).toFixed(3);
};

// ═══ date_badge — top-left violet pill, typewriter date that inks in, place typed beneath ═════════════════════════
BUILD.date_badge = function () {
  parts.bg = footLayer(S.frame || null, '');
  setVig(0.2);
  const s = up(S.date || S.year || S.value || '');
  parts.pill = el('div', `position:absolute;left:60px;top:60px;height:70px;min-width:220px;padding:0 30px;box-sizing:border-box;border-radius:35px;background:${C.accent2};text-align:center;white-space:pre;font:700 32px ${FM};line-height:70px;color:${C.ink};letter-spacing:.04em;box-shadow:0 8px 26px rgba(0,0,0,.35);opacity:0`);
  parts.ch = Array.from(s).map(c => { const sp = el('span', 'opacity:0;white-space:pre', parts.pill); sp.textContent = c; return sp; });
  parts.placeS = up(S.place || '');
  if (parts.placeS) parts.place = el('div', `position:absolute;left:66px;top:146px;font:700 20px ${FM};color:${C.ink};letter-spacing:.08em;white-space:pre;text-shadow:0 2px 8px rgba(0,0,0,.85),0 0 2px rgba(0,0,0,.9)`);
  POST.push(() => { let f = 32; while (parts.pill.scrollWidth > 760 && f > 20) { f -= 2; parts.pill.style.fontSize = f + 'px'; } });
};
FRAME.date_badge = function (t) {
  push(parts.bg, t, 0.025);
  const o = 1 - seg(t, D - 0.2, D);
  parts.pill.style.opacity = (seg(t, 0, 0.3) * o).toFixed(3);
  parts.ch.forEach((e, i) => { e.style.opacity = seg(t, 0.04 + i * 0.022, 0.14 + i * 0.022).toFixed(3); });
  if (parts.place) {
    const s = parts.placeS, n = Math.floor(s.length * seg(t, B(0.4), B(0.4) + Math.min(B(1.0), s.length * 0.028)));
    parts.place.textContent = s.slice(0, n); parts.place.style.opacity = o.toFixed(3);
  }
};

// ═══ map_rise — isometric CAD Paris: river, Champ de Mars, blocks; the tower (or 1889 halls / 1909 wireless) rises ═
const MV = { cs: 1, sn: 0, sc: 8, ox: 0, oy: 0 };
function pj(x, y, z) { const xr = x * MV.cs - y * MV.sn, yr = x * MV.sn + y * MV.cs;
  return [MV.ox + (xr - yr) * 0.866 * MV.sc, MV.oy + (xr + yr) * 0.5 * MV.sc - z * MV.sc]; }
function dep(x, y) { return x * (MV.cs + MV.sn) + y * (MV.cs - MV.sn); }
function poly(x, pts, fill, stroke, lw) {
  x.beginPath(); pts.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); x.closePath();
  if (fill) { x.fillStyle = fill; x.fill(); } if (stroke) { x.strokeStyle = stroke; x.lineWidth = lw || 1; x.stroke(); }
}
function rectFlat(x, a, b, c, d, fill) { poly(x, [pj(a, b, 0), pj(c, b, 0), pj(c, d, 0), pj(a, d, 0)], fill); }
const COLN = { top: '#F3F3F4', s1: '#D4D5DA', s2: '#BABBC2', line: 'rgba(40,40,50,.22)' };
function colH(boost) { return { top: mix(C.muted, '#FFFFFF', 0.28 + boost), s1: mix(C.muted, '#FFFFFF', 0.06 + boost * 0.5),
  s2: mix(C.muted, '#000000', 0.2), line: 'rgba(70,35,10,.4)' }; }
const NRM = [[0, -1], [1, 0], [0, 1], [-1, 0]], COR = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
function drawBox(x, b, h, col) {
  const c = [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]];
  for (let i = 0; i < 4; i++) {
    const [nx, ny] = NRM[i]; if (nx * (MV.cs + MV.sn) + ny * (MV.cs - MV.sn) <= 0.0001) continue;
    const nxr = nx * MV.cs - ny * MV.sn, nyr = nx * MV.sn + ny * MV.cs, a = c[i], e = c[(i + 1) % 4];
    poly(x, [pj(a[0], a[1], 0), pj(e[0], e[1], 0), pj(e[0], e[1], h), pj(a[0], a[1], h)], (nxr - nyr) > 0 ? col.s1 : col.s2, col.line, 1);
  }
  poly(x, c.map(p => pj(p[0], p[1], h)), col.top, col.line, 1);
}
const TL = [[0, 6.25], [2.8, 4.7], [5.7, 3.5], [11.5, 2.0], [19, 1.05], [27.6, 0.42], [30, 0.12]];
function drawTower(x, r, col) {
  const L = TL.map(([z, h]) => [z * r, h]), lw = Math.max(1, MV.sc * 0.16);
  const cp = (ci, k) => [COR[ci][0] * L[k][1], COR[ci][1] * L[k][1], L[k][0]];
  const P3 = (ci, k) => { const a = cp(ci, k); return pj(a[0], a[1], a[2]); };
  const Pm = (ci, cj, f, k) => { const a = cp(ci, k), b = cp(cj, k); return pj(lerp(a[0], b[0], f), lerp(a[1], b[1], f), a[2]); };
  const L2 = (a, b) => { x.moveTo(a[0], a[1]); x.lineTo(b[0], b[1]); };
  const vis = [];
  for (let i = 0; i < 4; i++) { const [nx, ny] = NRM[i]; if (nx * (MV.cs + MV.sn) + ny * (MV.cs - MV.sn) > 0) vis.push(i); }
  vis.forEach(i => {
    const j = (i + 1) % 4;
    for (let k = 2; k < L.length - 1; k++) poly(x, [P3(i, k), P3(j, k), P3(j, k + 1), P3(i, k + 1)], col.face);
    for (let k = 0; k < 2; k++) {
      poly(x, [P3(i, k), Pm(i, j, 0.28, k), Pm(i, j, 0.28, k + 1), P3(i, k + 1)], col.face);
      poly(x, [Pm(j, i, 0.28, k), P3(j, k), P3(j, k + 1), Pm(j, i, 0.28, k + 1)], col.face);
    }
    const a = Pm(i, j, 0.28, 0), b = Pm(j, i, 0.28, 0), m0 = cp(i, 0), m1 = cp(j, 0);
    const c = pj((m0[0] + m1[0]) / 2, (m0[1] + m1[1]) / 2, L[2][0] * 1.25);
    x.beginPath(); x.moveTo(a[0], a[1]); x.quadraticCurveTo(c[0], c[1], b[0], b[1]); x.strokeStyle = col.edge; x.lineWidth = lw * 0.8; x.stroke();
    x.beginPath();
    for (let k = 2; k < L.length - 2; k++) { L2(P3(i, k), P3(j, k + 1)); L2(P3(j, k), P3(i, k + 1)); }
    for (let k = 0; k < 2; k++) { L2(P3(i, k), Pm(i, j, 0.28, k + 1)); L2(Pm(i, j, 0.28, k), P3(i, k + 1));
      L2(P3(j, k), Pm(j, i, 0.28, k + 1)); L2(Pm(j, i, 0.28, k), P3(j, k + 1)); }
    x.strokeStyle = col.brace; x.lineWidth = lw * 0.5; x.stroke();
  });
  x.strokeStyle = col.edge; x.lineWidth = lw;
  for (let c = 0; c < 4; c++) { x.beginPath(); for (let k = 0; k < L.length; k++) { const p = P3(c, k); k ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1]); } x.stroke(); }
  [2, 3, 5].forEach(k => poly(x, [0, 1, 2, 3].map(c => P3(c, k)), col.top, col.edge, lw * 0.6));
  const a = pj(0, 0, L[6][0]), b = pj(0, 0, L[6][0] + 1.6 * r);
  x.beginPath(); x.moveTo(a[0], a[1]); x.lineTo(b[0], b[1]); x.strokeStyle = col.edge; x.lineWidth = lw * 0.7; x.stroke();
}
function ringAt(x, cx, cy, z, rr, style, lw) {
  x.beginPath(); for (let i = 0; i <= 56; i++) { const a = i / 56 * Math.PI * 2, p = pj(cx + rr * Math.cos(a), cy + rr * Math.sin(a), z); i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1]); }
  x.strokeStyle = style; x.lineWidth = lw; x.stroke();
}
BUILD.map_rise = function () {
  ground.style.background = C.street;
  setVig(0.3, 58);
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  cv.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px'; scene.appendChild(cv);
  parts.ctx = cv.getContext('2d');
  const f = str(S.focus).toLowerCase();
  parts.focus = (f === 'pavilions' || f === 'antenna') ? f : 'tower';
  const pv = parts.focus === 'pavilions', champEnd = pv ? 68 : 86;
  parts.champEnd = champEnd;
  const yc = x => -22 + 0.0012 * x * x; parts.yc = yc;
  const objs = [];
  const R = 143;
  for (let gx = -R; gx < R; gx += 11) for (let gy = -R; gy < R; gy += 11) {
    const cx = gx + 5.5, cy = gy + 5.5;
    if (Math.abs(cy - yc(cx)) < 11) continue;
    if (Math.abs(cx) < 16 && cy > -18 && cy < 102) continue;
    if (Math.abs(cx) < 19 && cy > -66 && cy < -30) continue;
    const base = 1.7 + rnd() * 1.4 + (rnd() < 0.06 ? 1.6 : 0);
    const add = (b, h) => objs.push({ b, h, cx: (b[0] + b[2]) / 2, cy: (b[1] + b[3]) / 2 });
    if (rnd() < 0.45) {
      const h2 = Math.max(1.2, base + (rnd() - 0.5) * 0.8);
      if (rnd() < 0.5) { add([gx + 1, gy + 1, gx + 5.2, gy + 10], base); add([gx + 5.8, gy + 1, gx + 10, gy + 10], h2); }
      else { add([gx + 1, gy + 1, gx + 10, gy + 5.2], base); add([gx + 1, gy + 5.8, gx + 10, gy + 10], h2); }
    } else add([gx + 1, gy + 1, gx + 10, gy + 10], base);
  }
  objs.push({ b: [-10.5, 88, 10.5, 97], h: 2.6, cx: 0, cy: 92.5 });                          // École Militaire
  for (let i = 0; i < 9; i++) { const a = (200 + i * 17.5) * Math.PI / 180, px = 16 * Math.cos(a), py = -50 + 16 * Math.sin(a);
    const tall = i === 3 || i === 5;                                                          // Trocadéro crescent
    objs.push({ b: [px - 1.6, py - 1.6, px + 1.6, py + 1.6], h: tall ? 4.6 : 2.3, cx: px, cy: py }); }
  if (pv) {
    const hl = (b, h) => objs.push({ b, h, cx: (b[0] + b[2]) / 2, cy: (b[1] + b[3]) / 2, hl: true });
    hl([-11, 70, 11, 83], 4.3);                                                                // Galerie des Machines
    hl([-6, 62, 6, 69.5], 3.4);                                                                // central dome
    for (let k = 0; k < 4; k++) { const y0 = 22 + k * 10.5; hl([-11, y0, -7.4, y0 + 9], 1.6); hl([7.4, y0, 11, y0 + 9], 1.6); }
  }
  objs.push({ tower: true, cx: 0, cy: 0 });
  parts.objs = objs;
  parts.trees = [];
  for (let y = -12; y < champEnd; y += 2.6) { parts.trees.push([-10.3, y]); parts.trees.push([10.3, y]); }
  for (let x = -19; x <= 19; x += 2.6) { parts.trees.push([x, -33]); }
  const lab = str(S.label || S.place);
  if (lab) {
    parts.lab = el('div', `position:absolute;left:0;top:0;padding:10px 22px 10px 28px;background:${mix(C.ground, '#000', 0, 0.92)};font:600 30px ${FS};color:${C.ink};letter-spacing:.06em;white-space:nowrap;line-height:36px;opacity:0`);
    el('div', `position:absolute;left:0;top:0;width:6px;height:100%;background:${C.accent}`, parts.lab);
    el('span', '', parts.lab).textContent = up(lab);
    parts.labW = 300;
    POST.push(() => { fitW(parts.lab, 700, 30, 18); parts.labW = parts.lab.offsetWidth || 300; });
  }
};
FRAME.map_rise = function (t) {
  const x = parts.ctx, foc = parts.focus, pv = foc === 'pavilions', m = SS(t, 0, D);
  const th = (num(S.rotate, 24) + 30 * m) * Math.PI / 180;
  MV.cs = Math.cos(th); MV.sn = Math.sin(th);
  MV.sc = lerp(5.8, pv ? 8.0 : 9.4, m);
  const tg = [lerp(-30, 0, m), lerp(pv ? 6 : 44, pv ? 46 : -4, m)];
  MV.ox = 0; MV.oy = 0; const q0 = pj(tg[0], tg[1], 0);
  MV.ox = 960 - q0[0]; MV.oy = (pv ? 600 : 740) - q0[1];
  const ra = B(2.6), rb = pv ? B(4.2) : B(5.0);
  const rise = foc === 'tower' ? eio3(seg(t, ra, rb)) : 1;
  const pav = pv ? eio3(seg(t, ra, rb)) : 1;
  const pq = seg(t, rb, rb + B(1.3)), pulse = Math.sin(Math.PI * pq);
  x.fillStyle = C.street; x.fillRect(0, 0, W, H);
  const yc = parts.yc, ce = parts.champEnd;
  rectFlat(x, -11.5, -16, 11.5, ce, mix(C.park, '#FFFFFF', 0.18));
  rectFlat(x, -7, 0, 7, ce - 4, mix(C.park, '#FFFFFF', 0.3));
  rectFlat(x, -21, -64, 21, -30, mix(C.park, '#FFFFFF', 0.18));
  const rv = []; for (let xx = -175; xx <= 175; xx += 10) rv.push(pj(xx, yc(xx) - 5.5, 0));
  for (let xx = 175; xx >= -175; xx -= 10) rv.push(pj(xx, yc(xx) + 5.5, 0));
  poly(x, rv, C.water);
  rectFlat(x, -2.2, yc(0) - 6.8, 2.2, yc(0) + 6.8, '#E4E4E8');
  const tr = Math.max(1.5, MV.sc * 0.62); x.fillStyle = mix(C.park, '#000000', 0.12);
  parts.trees.forEach(p => { const s = pj(p[0], p[1], 0); x.beginPath(); x.arc(s[0], s[1], tr, 0, Math.PI * 2); x.fill(); });
  if (foc !== 'pavilions') poly(x, COR.map(c => pj(c[0] * 6.25, c[1] * 6.25, 0)), mix(C.muted, '#FFFFFF', 0.45, 0.55), mix(C.muted, '#000', 0.1), 1.5);
  const objs = parts.objs; objs.forEach(o => { o.d = dep(o.cx, o.cy); });
  const order = objs.slice().sort((a, b) => a.d - b.d);
  const tcol = pv ? { face: 'rgba(150,150,162,.32)', edge: '#7A7B85', top: '#C9CAD0', brace: 'rgba(110,110,122,.6)' }
    : { face: mix(C.muted, '#FFFFFF', 0.1 + pulse * 0.25, 0.42), edge: mix(C.muted, '#000000', 0.25), top: mix(C.muted, '#FFFFFF', 0.3 + pulse * 0.3), brace: mix(C.muted, '#000000', 0.2, 0.75) };
  order.forEach(o => {
    if (o.tower) { if (rise > 0.004) drawTower(x, rise, tcol); return; }
    if (o.hl) { const h = o.h * pav; if (h > 0.03) drawBox(x, o.b, h, colH(pulse * 0.3)); return; }
    drawBox(x, o.b, o.h, COLN);
  });
  const cY = pv ? 72 : 0;
  if (pq > 0 && pq < 1) {
    ringAt(x, 0, cY, 0, 8 + 30 * eo3(pq), mix(C.muted, '#FFFFFF', 0, (1 - pq) * 0.9), 4);
    const q2 = clamp(pq * 1.4 - 0.4); if (q2 > 0 && q2 < 1) ringAt(x, 0, cY, 0, 8 + 22 * eo3(q2), mix(C.muted, '#FFFFFF', 0.4, (1 - q2) * 0.7), 2);
  }
  if (foc === 'antenna') for (let k = 0; k < 4; k++) {
    const s = (t - ra - k * B(0.9)) / B(2.6);
    if (s > 0 && s < 1) ringAt(x, 0, 0, 31.2, 2 + 46 * eo3(s), mix(C.accent, '#FFFFFF', 0.1, (1 - s) * 0.85), 3);
  }
  const cc = [1820, 120], n0 = pj(0, 0, 0), n1 = pj(0, -10, 0);
  let vx = n1[0] - n0[0], vy = n1[1] - n0[1]; const vl = Math.hypot(vx, vy) || 1; vx /= vl; vy /= vl;
  x.beginPath(); x.arc(cc[0], cc[1], 34, 0, Math.PI * 2); x.strokeStyle = 'rgba(30,30,36,.45)'; x.lineWidth = 2; x.stroke();
  poly(x, [[cc[0] + vx * 28, cc[1] + vy * 28], [cc[0] - vy * 9, cc[1] + vx * 9], [cc[0] + vy * 9, cc[1] - vx * 9]], C.accent);
  if (parts.lab) {
    const an = pv ? pj(0, 76, 4.3 * pav) : pj(0, 0, 30 * rise + 1.6), la = seg(t, rb, rb + B(0.35));
    const lw = parts.labW || 300, lx = clamp(an[0] + 90, 60, 1880 - lw), ly = clamp(an[1] - 110, 60, 860);
    parts.lab.style.opacity = la.toFixed(3);
    parts.lab.style.transform = `translate(${lx.toFixed(1)}px,${ly.toFixed(1)}px)`;
    if (la > 0) {
      x.globalAlpha = la; x.beginPath(); x.moveTo(an[0], an[1]); x.lineTo(lx, ly + 28);
      x.strokeStyle = 'rgba(30,30,36,.85)'; x.lineWidth = 2; x.stroke();
      x.beginPath(); x.arc(an[0], an[1], 5, 0, Math.PI * 2); x.fillStyle = C.accent; x.fill(); x.globalAlpha = 1;
    }
  }
};

// ═══ document_push — the real clipping, pushed 1.0→1.12 under a tightening vignette (or a printed page in type) ══
function paperPage(par) {
  const ink = '#1E1E24';
  const pg = el('div', `position:absolute;left:330px;top:24px;width:1260px;height:1560px;overflow:hidden;background:radial-gradient(ellipse 60% 40% at 28% 18%, rgba(255,255,255,.4), rgba(255,255,255,0) 70%),radial-gradient(ellipse 45% 35% at 82% 64%, rgba(150,110,60,.14), rgba(0,0,0,0) 70%),${C.paper};box-shadow:0 30px 90px rgba(0,0,0,.65);transform:rotate(-1deg);transform-origin:50% 30%`, par);
  el('div', `position:absolute;left:40px;right:40px;top:38px;height:6px;border-top:3px solid ${ink};border-bottom:1px solid ${ink}`, pg);
  parts.mast = el('div', `position:absolute;left:0;width:1260px;top:62px;text-align:center;font:900 132px ${FP};color:${ink};white-space:nowrap;line-height:1.05`, pg);
  parts.mast.textContent = str(S.paper || S.source || '');
  const dt = str(S.date);
  if (dt) { const d = el('div', `position:absolute;left:40px;right:40px;top:222px;height:46px;border-top:1px solid ${ink};border-bottom:2px solid ${ink};text-align:center;font:italic 400 26px ${FP};color:${ink};line-height:46px;white-space:nowrap;overflow:hidden`, pg); d.textContent = dt; }
  POST.push(() => {
    fitW(parts.mast, 1160, 132, 56);
    let y = 300;
    const hl = str(S.headline || S.title);
    if (hl) {
      const r = wrapFit(hl, FP, 700, 74, 40, 1120, 3), lh = Math.round(r.size * 1.12);
      r.lines.forEach((ln, i) => { const d = el('div', `position:absolute;left:0;width:1260px;top:${y + i * lh}px;text-align:center;font:700 ${r.size}px ${FP};color:${ink};white-space:nowrap;line-height:${lh}px`, pg); d.textContent = ln; });
      const lw = tw(r.lines[r.lines.length - 1] || '', `700 ${r.size}px ${FP}`) + 40, uy = y + r.lines.length * lh + 2;
      parts.ul = svgBox(lw, 24, `<path d="M4 14 Q${(lw * 0.3).toFixed(0)} 6 ${(lw * 0.55).toFixed(0)} 12 T${(lw - 4).toFixed(0)} 10" fill="none" stroke="${C.accent}" stroke-width="6" stroke-linecap="round" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1" opacity=".85"/>`, `left:${(630 - lw / 2).toFixed(0)}px;top:${uy}px`, pg).querySelector('path');
      y = uy + 52;
    }
    el('div', `position:absolute;left:40px;right:40px;top:${y}px;border-top:1px solid ${ink}`, pg);
    y += 26;
    for (let c = 0; c < 3; c++) {
      const cx = 40 + c * 400;
      if (c) el('div', `position:absolute;left:${cx - 20}px;top:${y}px;width:0;height:${1540 - y}px;border-left:1px solid rgba(30,30,36,.35)`, pg);
      let line = 0;
      for (let yy = y; yy < 1520; yy += 22) {
        const end = rnd() < 0.12, ind = line === 0 ? 30 : 0;
        const w = (end ? 0.3 + rnd() * 0.4 : 0.9 + rnd() * 0.1) * (360 - ind);
        el('div', `position:absolute;left:${cx + ind}px;top:${yy}px;width:${w.toFixed(0)}px;height:9px;background:rgba(30,30,36,${(0.32 + rnd() * 0.12).toFixed(2)})`, pg);
        line = end ? 0 : line + 1; if (end) yy += 10;
      }
    }
  });
}
BUILD.document_push = function () {
  ground.style.background = 'radial-gradient(ellipse 80% 80% at 50% 50%, #3A332B 0%, #17140F 100%)';
  parts.cam = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:50% 46%');
  if (S.photo) {
    need(S.photo);
    el('div', `position:absolute;left:-80px;top:-80px;width:2080px;height:1240px;background:url(${S.photo}) center/cover no-repeat;filter:blur(30px) brightness(.42) sepia(.6)`, parts.cam);
    el('div', `position:absolute;left:110px;top:40px;width:1700px;height:1000px;background:url(${S.photo}) center/contain no-repeat;filter:sepia(.28) contrast(1.06) drop-shadow(0 20px 40px rgba(0,0,0,.6))`, parts.cam);
  } else paperPage(parts.cam);
  parts.sweep = el('div', 'position:absolute;left:-600px;top:0;width:3120px;height:1080px;background:linear-gradient(105deg, rgba(255,240,210,0) 42%, rgba(255,240,210,.10) 50%, rgba(255,240,210,0) 58%);mix-blend-mode:screen');
};
FRAME.document_push = function (t) {
  const m = SM(t / D);
  parts.cam.style.transform = `translate(${(-12 * m).toFixed(2)}px,${(-6 * m).toFixed(2)}px) scale(${(1 + 0.12 * m).toFixed(4)})`;
  parts.sweep.style.transform = `translateX(${lerp(-1400, 1400, t / D).toFixed(1)}px)`;
  const r = lerp(80, 64, m);
  vig.style.background = `radial-gradient(ellipse ${r.toFixed(1)}% ${r.toFixed(1)}% at 50% 48%, rgba(0,0,0,0) 45%, rgba(0,0,0,${lerp(0.55, 0.78, m).toFixed(3)}) 100%)`;
  if (parts.ul) drawPath(parts.ul, t, B(2.0), B(1.1));
};

// ═══ number_callout — a riveted steel plate, violet figure, snapped in on a hard cut over blurred footage ═════════
BUILD.number_callout = function () {
  ground.style.backgroundColor = C.ground; ground.style.transformOrigin = '50% 50%';
  setVig(0.35);
  el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;background:radial-gradient(ellipse 55% 60% at 82% 76%, rgba(18,18,22,.72) 0%, rgba(18,18,22,0) 72%)');
  parts.wrap = el('div', 'position:absolute;right:80px;top:640px;display:flex;flex-direction:column;align-items:flex-end');
  parts.plate = el('div', `position:relative;height:196px;padding:0 56px;background:linear-gradient(180deg,#F7F4EE,#E2DCD0);box-shadow:0 18px 50px rgba(0,0,0,.45), inset 0 0 0 2px rgba(0,0,0,.08);white-space:nowrap;line-height:196px;font:700 160px ${FH};color:${C.accent};letter-spacing:-.005em;backface-visibility:hidden;transform:translateZ(0)`, parts.wrap);
  el('span', '', parts.plate).textContent = up(S.value || S.number || '');
  const unit = str(S.unit);
  if (unit) { const u = el('span', `font-size:.44em;margin-left:.18em;letter-spacing:.02em`, parts.plate); u.textContent = up(unit); }
  parts.rv = [[16, 16], [null, 16], [16, null], [null, null]].map(([l, tp]) =>
    el('div', `position:absolute;${l != null ? 'left:16px' : 'right:16px'};${tp != null ? 'top:16px' : 'bottom:16px'};width:14px;height:14px;border-radius:7px;background:radial-gradient(circle at 35% 35%, #FFFFFF 0%, #A9A49B 55%, #6E6A63 100%);box-shadow:0 1px 2px rgba(0,0,0,.4);opacity:0`, parts.plate));
  const lab = str(S.label);
  if (lab) {
    parts.lab = el('div', `position:relative;margin-top:10px;padding:12px 24px 12px 30px;background:${mix(C.ground, '#000', 0, 0.92)};font:600 28px ${FS};color:${C.ink};letter-spacing:.06em;white-space:nowrap;line-height:32px`, parts.wrap);
    el('div', `position:absolute;left:0;top:0;width:6px;height:100%;background:${C.accent}`, parts.lab);
    el('span', '', parts.lab).textContent = up(lab);
  }
  POST.push(() => {
    let s = 160; while (parts.plate.scrollWidth > 900 && s > 80) { s -= 6; parts.plate.style.fontSize = s + 'px'; }
    if (parts.lab) fitW(parts.lab, 900, 28, 18);
  });
};
FRAME.number_callout = function (t) {
  const m = SM(t / D);
  ground.style.transform = `translateX(${(-14 * m).toFixed(2)}px) scale(${(1.06 + 0.025 * m).toFixed(4)})`;
  parts.plate.style.transform = 'translateZ(0)';
  parts.rv.forEach((e, i) => { e.style.opacity = t >= 0.06 * (i + 1) ? 1 : 0; });
};

// ═══ petition_ledge — the 1887 protest: a ledger of names drifting up the left third, each signed in ink ═════════
function sigPath(w, h) {
  let x = 4, d = `M${x} ${(h * 0.6).toFixed(1)}`;
  const n = 5 + Math.floor(rnd() * 4);
  for (let i = 0; i < n; i++) {
    const nx = x + (w * 0.8) / n * (0.7 + rnd() * 0.6), ny = h * (0.35 + rnd() * 0.5);
    const c1x = x + (nx - x) * 0.2 + rnd() * 10, c1y = rnd() < 0.5 ? h * (-0.1 + rnd() * 0.3) : h * (0.8 + rnd() * 0.2);
    const c2x = x + (nx - x) * 0.9 - rnd() * 30, c2y = h * rnd();
    d += ` C${c1x.toFixed(1)} ${c1y.toFixed(1)} ${c2x.toFixed(1)} ${c2y.toFixed(1)} ${nx.toFixed(1)} ${ny.toFixed(1)}`; x = nx;
  }
  d += ` M${(w * 0.05).toFixed(1)} ${(h * 0.92).toFixed(1)} Q${(w * 0.5).toFixed(1)} ${(h * 0.7).toFixed(1)} ${Math.min(w, x + 10).toFixed(1)} ${(h * 0.86).toFixed(1)}`;
  return d;
}
BUILD.petition_ledge = function () {
  if (S.photo) { need(S.photo); parts.bg = el('div', `position:absolute;left:0;top:0;width:1920px;height:1080px;background:#2A241C url(${S.photo}) center 30%/cover no-repeat;filter:sepia(.3) contrast(1.05) brightness(.92);transform-origin:70% 40%`); }
  else { ground.style.backgroundColor = C.ground; ground.style.transformOrigin = '70% 40%'; parts.bg = ground; }
  setVig(0.4);
  el('div', `position:absolute;left:0;top:0;width:640px;height:1080px;background:linear-gradient(90deg, rgba(14,14,18,.35), rgba(30,30,36,0)), ${mix(C.ground, '#000', 0, 0.4)}`);
  parts.edge = el('div', `position:absolute;left:638px;top:0;width:3px;height:1080px;background:${C.accent};transform-origin:50% 0;transform:scaleY(0)`);
  parts.headS = up(S.title || S.source || '');
  parts.head = el('div', `position:absolute;left:70px;top:70px;width:540px;font:700 24px ${FM};color:${C.ink};letter-spacing:.05em;white-space:pre;overflow:hidden;text-shadow:0 2px 8px rgba(0,0,0,.7)`);
  parts.rule = el('div', `position:absolute;left:70px;top:112px;width:500px;height:2px;background:${C.accent};transform-origin:0 50%;transform:scaleX(0)`);
  const names = arr(S.names).map(n => str(typeof n === 'object' && n ? n.name : n)).filter(Boolean).slice(0, 40);
  const n = names.length || Math.max(6, Math.min(30, Math.round(num(S.count, 14))));
  parts.win = el('div', 'position:absolute;left:0;top:150px;width:640px;height:750px;overflow:hidden;-webkit-mask-image:linear-gradient(180deg,transparent 0,#000 60px,#000 690px,transparent 750px);mask-image:linear-gradient(180deg,transparent 0,#000 60px,#000 690px,transparent 750px)');
  parts.list = el('div', 'position:absolute;left:0;top:0;width:640px', parts.win);
  parts.rows = [];
  for (let i = 0; i < n; i++) {
    const r = el('div', `position:absolute;left:0;top:${50 + i * 96}px;width:640px;height:96px`, parts.list);
    const no = el('div', `position:absolute;left:70px;top:2px;font:400 18px ${FM};color:${mix(C.accent, '#FFFFFF', 0.55)};letter-spacing:.06em`, r);
    no.textContent = String(i + 1).padStart(2, '0');
    let nm = null;
    if (names[i]) { nm = el('div', `position:absolute;left:120px;top:0;font:400 22px ${FM};color:${C.ink};white-space:nowrap;letter-spacing:.04em;opacity:.5;text-shadow:0 2px 6px rgba(0,0,0,.7)`, r); nm.textContent = up(names[i]); }
    const tick = el('div', `position:absolute;left:100px;top:8px;width:9px;height:9px;background:${C.accent};opacity:0`, r);
    const sg = svgBox(340, 46, `<path d="${sigPath(340, 46)}" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1" opacity=".92"/>`, `left:120px;top:32px;filter:drop-shadow(0 1px 3px rgba(0,0,0,.6))`, r);
    el('div', 'position:absolute;left:70px;top:88px;width:500px;height:1px;background:rgba(255,255,255,.18)', r);
    parts.rows.push({ nm, tick, sig: sg.querySelector('path') });
  }
  parts.travel = Math.max(60, Math.min(560, n * 96 + 60 - 700));
  const tally = str(S.tally);
  if (tally) { parts.tally = el('div', `position:absolute;left:70px;top:906px;font:700 20px ${FM};color:${C.ink};letter-spacing:.08em;white-space:nowrap;opacity:0;text-shadow:0 2px 6px rgba(0,0,0,.8)`); parts.tally.textContent = up(tally); }
  POST.push(() => { parts.rows.forEach(r => { if (r.nm) fitW(r.nm, 470, 22, 14); }); });
};
FRAME.petition_ledge = function (t) {
  if (parts.bg) parts.bg.style.transform = `scale(${(1.02 + 0.035 * SM(t / D)).toFixed(4)})`;
  parts.edge.style.transform = `scaleY(${eo3(seg(t, 0, B(0.6))).toFixed(3)})`;
  const hs = parts.headS, n = Math.floor(hs.length * seg(t, B(0.1), B(0.1) + Math.min(B(0.9), hs.length * 0.03)));
  parts.head.textContent = hs.slice(0, n);
  parts.rule.style.transform = `scaleX(${eo3(seg(t, B(0.3), B(0.9))).toFixed(3)})`;
  parts.list.style.transform = `translateY(${(-parts.travel * (t / D)).toFixed(2)}px)`;
  parts.rows.forEach((r, i) => {
    const a = B(0.35 + i * 0.32);
    drawPath(r.sig, t, a, B(0.55));
    const s = seg(t, a, a + B(0.25));
    if (r.nm) r.nm.style.opacity = lerp(0.72, 1, s).toFixed(3);
    r.tick.style.opacity = t >= a ? 1 : 0;
  });
  if (parts.tally) parts.tally.style.opacity = seg(t, B(1.2), B(1.5)).toFixed(3);
};

// ═══ structure_comp — silhouettes rise from one baseline at true relative height, against a metre ruler ═════════
const SIL = {
  tower: [0.42, 'M0 100 Q24 66 34 44 L44 14 L48 3 L50 0 L52 3 L56 14 L66 44 Q76 66 100 100 L78 100 Q50 70 22 100 Z'],
  cathedral: [0.62, 'M0 100 V0 H30 V44 H44 L50 28 L56 44 H70 V0 H100 V100 Z'],
  arch: [0.9, 'M0 100 V0 H100 V100 H67 V52 Q50 30 33 52 V100 Z'],
  dome: [1.15, 'M0 100 V62 H18 V46 H30 Q32 22 46 15 V6 H48.5 V0 H51.5 V6 H54 V15 Q68 22 70 46 H82 V62 H100 V100 Z'],
  obelisk: [0.11, 'M30 100 L40 6 L50 0 L60 6 L70 100 Z'],
  pyramid: [1.57, 'M0 100 L50 0 L100 100 Z'],
  spire: [0.5, 'M8 100 V42 H22 L30 6 L38 42 H62 L70 6 L78 42 H92 V100 Z'],
  block: [0.6, 'M0 100 V0 H100 V100 Z'],
};
function fmtH(h) { if (h >= 1000 && typeof fmt === 'function') { try { return fmt(h, 0); } catch (e) { /* fall through */ } } return Number.isInteger(h) ? String(h) : h.toFixed(1); }
BUILD.structure_comp = function () {
  darkGround(); setVig(0.45, 55);
  parts.root = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:50% 70%');
  const items = arr(S.items).filter(o => o && typeof o === 'object').slice(0, 7).map(o => {
    const sh = str(o.shape).toLowerCase();
    return { name: str(o.name || o.label), h: Math.max(1, num(o.h != null ? o.h : o.height, 1)), shape: SIL[sh] ? sh : 'block', v: str(o.value) };
  });
  if (!items.length) items.push({ name: '', h: 300, shape: 'tower', v: '' });
  const n = items.length, maxH = items.reduce((m, i) => Math.max(m, i.h), 1);
  const base = 760, top = 200, k = (base - top) / maxH, unit = str(S.unit || 'm');
  const steps = [5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000];
  const step = steps.find(s => maxH / s <= 6) || 10000;
  parts.grid = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;opacity:0', parts.root);
  for (let v = step; v <= maxH * 1.001; v += step) {
    const y = base - v * k;
    el('div', `position:absolute;left:200px;top:${y.toFixed(1)}px;width:1520px;height:0;border-top:1px dashed rgba(255,255,255,.13)`, parts.grid);
    const l = el('div', `position:absolute;left:60px;top:${(y - 12).toFixed(1)}px;width:126px;text-align:right;font:400 18px ${FM};color:rgba(255,255,255,.55);white-space:nowrap`, parts.grid);
    l.textContent = fmtH(v) + (v + step > maxH * 1.001 ? ' ' + unit : '');
  }
  parts.base = el('div', `position:absolute;left:200px;top:${base}px;width:1520px;height:2px;background:${C.ink};transform-origin:0 50%;transform:scaleX(0)`, parts.root);
  let hero = Math.round(num(S.hero, -1));
  if (!(hero >= 0 && hero < n)) hero = items.reduce((b, it, i) => it.h > items[b].h ? i : b, 0);
  const x0 = 260, x1 = 1700, slot = (x1 - x0) / n;
  parts.it = items.map((it, i) => {
    const hp = it.h * k, asp = SIL[it.shape][0], wp = Math.max(8, Math.min(slot * 0.86, hp * asp));
    const cx = x0 + slot * (i + 0.5);
    const isH = i === hero;
    const sil = svgBox(wp, hp, `<path d="${SIL[it.shape][1]}" fill="${isH ? C.muted : mix(C.muted, '#FFFFFF', 0.35)}" ${isH ? 'stroke="#FFFFFF" stroke-width="1.6" vector-effect="non-scaling-stroke"' : ''}/>`, `left:${(cx - wp / 2).toFixed(1)}px;top:${(base - hp).toFixed(1)}px;clip-path:inset(100% 0 0 0)`, parts.root, '0 0 100 100');
    let nm = null, hv = null;
    if (it.name) { nm = el('div', `position:absolute;left:${(cx - slot / 2 + 4).toFixed(1)}px;width:${(slot - 8).toFixed(1)}px;top:784px;text-align:center;font:600 24px ${FS};color:${C.ink};white-space:nowrap;letter-spacing:.04em;line-height:28px;opacity:0`, parts.root); nm.textContent = up(it.name); }
    hv = el('div', `position:absolute;left:${(cx - slot / 2).toFixed(1)}px;width:${slot.toFixed(1)}px;top:${it.name ? 818 : 784}px;text-align:center;font:700 20px ${FM};color:${mix(C.muted, '#FFFFFF', 0.25)};white-space:nowrap;opacity:0`, parts.root);
    hv.textContent = it.v || (fmtH(it.h) + ' ' + unit);
    return { sil, nm, hv, cx, top: base - hp, isH, slot };
  });
  const H_ = parts.it[hero];
  parts.heroLine = el('div', `position:absolute;left:200px;top:${H_.top.toFixed(1)}px;width:${Math.max(0, H_.cx - 200).toFixed(1)}px;height:0;border-top:2px dashed ${mix(C.accent, '#FFFFFF', 0.35)};transform-origin:100% 50%;transform:scaleX(0)`, parts.root);
  POST.push(() => { parts.it.forEach(o => { if (o.nm) fitW(o.nm, o.slot - 8, 24, 13); }); });
};
FRAME.structure_comp = function (t) {
  parts.root.style.transform = `scale(${(1 + 0.02 * SM(t / D)).toFixed(4)})`;
  parts.grid.style.opacity = seg(t, 0, B(0.5)).toFixed(3);
  parts.base.style.transform = `scaleX(${eo3(seg(t, 0, B(0.4))).toFixed(3)})`;
  const n = parts.it.length, dur = B(0.55);
  parts.it.forEach((o, i) => {
    const a = B(0.25) + i * B(1.5 / n), p = eo3(seg(t, a, a + dur));
    o.sil.style.clipPath = `inset(${((1 - p) * 100).toFixed(2)}% 0 0 0)`;
    const lp = seg(t, a + dur * 0.6, a + dur + 0.2);
    if (o.nm) o.nm.style.opacity = lp.toFixed(3);
    o.hv.style.opacity = lp.toFixed(3);
  });
  parts.heroLine.style.transform = `scaleX(${eo3(seg(t, B(1.9), B(2.35))).toFixed(3)})`;
};

// ═══ entry points ═══════════════════════════════════════════════════════════════════════════════════════════════
function build() {
  fontsReady();
  BUILD[TYPE]();
  if (typeof grain === 'function' && TYPE !== 'map_rise') { try { grain(0.045); } catch (e) { /* optional */ } }
  window.__wait = Promise.all(WAIT);
}
function frame(t) {
  if (!parts.__post) { parts.__post = 1; POST.forEach(f => { try { f(); } catch (e) { /* layout best-effort */ } }); }
  FRAME[TYPE](clamp(t, 0, D));
}
