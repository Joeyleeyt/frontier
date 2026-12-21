/* copy_hometown — HOMETOWN: a local-history countdown drawn from the study of one channel's edit (2026-12-16).
   Cream Anton capitals, one rust accent, navy boards, beige graph paper, taped torn photographs, county maps.
   chapter · state_map · region_map · taped_timeline · paper_flow · quote_card · side_list · bar_compare ·
   big_line · record_card · taped_photo · grid_photo · split_photos · name_row
   Every visible word comes from S. Everything on screen is a function of t alone. */
const C = { navy: '#15191F', navy2: '#0B0C10', ink: P.ink || '#ECE4D9', rust: P.accent || '#B24A2B', peach: P.accent3 || '#F0BFA0',
  grid: '#D8D4C8', chip: '#FBF8EE', black: '#17181B', land: '#535C6D', side: '#2F3642', water: '#0D0E12', line: 'rgba(226,224,216,.62)',
  tape: 'rgba(214,203,178,.86)', paper: '#E9E2D0' };
const FA = "'HT Anton','Anton',Impact,sans-serif", FO = "'HT Oswald','Oswald','Arial Narrow',sans-serif", FM = "'HT Mono','Courier Prime','Courier New',monospace";
const str = s => String(s == null ? '' : s).replace(/\*/g, '').trim();
const up = s => str(s).toLocaleUpperCase(S.lang || undefined);
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const num = (v, d) => { const n = Number(v); return isFinite(n) ? n : d; };
const txt = it => str(it && typeof it === 'object' ? (it.text || it.label || it.name) : it);
function hsh(n, m = 0) {
  let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((S.seed || 7) | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296;
}
function el(css, parent, html, tag) {
  const e = document.createElement(tag || 'div'); if (css) e.style.cssText = css; if (html != null) e.innerHTML = html;
  (parent || scene).appendChild(e); return e;
}
const WAIT = [];
function need(src) {
  const p = new Promise(r => { if (!src) return r(null); const i = new Image(); i.onload = i.onerror = () => r([i.naturalWidth, i.naturalHeight]); i.src = src; });
  WAIT.push(p); return p;
}
const A = [];                                   // the animation list: every entry is f(t)
const add = f => A.push(f);
const rise = (t, a, d = 0.36) => eo5(seg(t, a, a + d));

// ── grounds ──
function navy() {
  ground.style.display = 'none';
  el(`position:absolute;inset:0;background:radial-gradient(ellipse 78% 80% at 50% 46%,#1B2027 0%,${C.navy} 46%,${C.navy2} 100%)`);
  grain(0.07);
}
function graphPaper() {
  ground.style.display = 'none';
  const g = el(`position:absolute;left:-70px;top:-70px;width:${W + 140}px;height:${H + 140}px;background-color:${C.grid};
    background-image:linear-gradient(90deg,rgba(108,100,86,.30) 0 2px,transparent 2px),linear-gradient(0deg,rgba(108,100,86,.30) 0 2px,transparent 2px);background-size:66px 66px`);
  el('position:absolute;inset:0;background:radial-gradient(ellipse 80% 80% at 50% 48%,rgba(255,252,240,.22),rgba(92,80,60,.16))');
  add(t => { g.style.transform = `translate(${-2.2 * t}px,${-1.2 * t}px)`; });
  grain(0.05);
}
function film(bright, sat) {                     // the moment's own footage, pushed in slowly
  const src = S.frame || S.photo || S.ground || ''; need(src); ground.style.display = 'none';
  document.body.style.background = C.navy;
  const g = el(`position:absolute;inset:0;background:url(${src}) center/cover no-repeat;filter:brightness(${bright}) saturate(${sat == null ? 1 : sat});transform-origin:50% 50%`);
  add(t => { g.style.transform = `scale(${1.02 + 0.011 * t})`; });
  return { g, src };
}
// the light leak this edit cuts on: a yellow-orange burn already falling when the scene opens
function leak() {
  const a = el('position:absolute;inset:0;pointer-events:none;z-index:60;background:radial-gradient(ellipse 95% 120% at 18% 45%,#FFF59A 0%,#FFD84A 34%,#F2933C 62%,#6B3413 100%)');
  add(t => {
    const p = 1 - seg(t, 0, 0.42); a.style.opacity = Math.pow(p, 1.6); a.style.display = p > 0 ? 'block' : 'none';
    a.style.transform = `translateX(${-340 * (1 - p)}px) scale(1.2)`;
  });
}

// ── type ──
const SH = '0 3px 10px rgba(0,0,0,.55)';
function masked(css, s, parent) {                // a line that rises out of its own baseline
  const m = el(`position:absolute;overflow:hidden;white-space:nowrap;${css}`, parent);
  const i = el('display:inline-block;will-change:transform', m); i.textContent = s; m._i = i; return m;
}
function lift(m, at, d = 0.4) {
  add(t => { const p = rise(t, at, d); m._i.style.transform = `translateY(${(1 - p) * 105}%)`; m.style.visibility = p > 0 ? 'visible' : 'hidden'; });
}
function shrink(e, maxW, big, small) {
  let s = big; e.style.fontSize = s + 'px';
  while (e.getBoundingClientRect().width > maxW && s > small) { s -= 2; e.style.fontSize = s + 'px'; }
  return s;
}
function boardTitle(parent) {                    // the heading of a board: kicker, title, rust underline that draws itself
  const k = up(S.kicker), h = up(S.title); let y = 46;
  if (k) {
    const r = el(`position:absolute;left:80px;top:${y + 23}px;width:34px;height:5px;background:${C.rust};transform-origin:0 50%`, parent);
    const m = masked(`left:126px;top:${y}px;font:500 36px/1.4 ${FO};letter-spacing:.17em;color:${C.ink}`, k, parent);
    add(t => { r.style.transform = `scaleX(${rise(t, 0.12)})`; }); lift(m, 0.15); y += 54;
  }
  if (!h) return y;
  const m = masked(`left:80px;top:${y}px;font:400 88px/1.16 ${FA};letter-spacing:.005em;color:${C.ink};text-shadow:${SH}`, h, parent);
  shrink(m._i, 1480, 88, 48);
  const w = m._i.getBoundingClientRect().width, hh = m.getBoundingClientRect().height;
  const u = el(`position:absolute;left:80px;top:${y + hh + 8}px;width:${w}px;height:6px;background:${C.rust};transform-origin:0 50%`, parent);
  lift(m, 0.22, 0.42); add(t => { u.style.transform = `scaleX(${eo3(seg(t, 0.48, 0.95))})`; });
  return y + hh + 14;
}

// ── torn, taped photographs ──
function torn(w, h, k, amp) {
  const p = [], nx = Math.round(w / 34), ny = Math.round(h / 34), j = i => (hsh(k, i) - 0.5) * 2 * amp; let q = 0;
  for (let i = 0; i <= nx; i++) p.push([w * i / nx, amp + j(q++)]);
  for (let i = 1; i <= ny; i++) p.push([w - amp + j(q++), h * i / ny]);
  for (let i = nx - 1; i >= 0; i--) p.push([w * i / nx, h - amp + j(q++)]);
  for (let i = ny - 1; i >= 1; i--) p.push([amp + j(q++), h * i / ny]);
  return 'polygon(' + p.map(v => `${v[0].toFixed(1)}px ${v[1].toFixed(1)}px`).join(',') + ')';
}
function print(parent, cx, cy, w, h, src, k, deg, tape) {  // centred on cx, cy
  need(src);
  const o = el(`position:absolute;left:${cx - w / 2}px;top:${cy - h / 2}px;width:${w}px;height:${h}px;filter:drop-shadow(0 12px 16px rgba(0,0,0,.5));transform-origin:50% 0`, parent);
  const b = el(`position:absolute;inset:0;background:#F3EEE2;clip-path:${torn(w, h, k * 7 + 1, 5)}`, o);
  el(`position:absolute;left:5px;top:5px;width:${w - 10}px;height:${h - 10}px;background:#2a2a2a url(${src}) center/cover no-repeat;clip-path:${torn(w - 10, h - 10, k * 7 + 3, 5)}`, b);
  if (tape !== false) {
    const tw = Math.min(170, w * 0.4), zig = [];
    for (let i = 0; i <= 6; i++) zig.push(`${i % 2 ? 0 : 5}px ${i * 6}px`);
    for (let i = 6; i >= 0; i--) zig.push(`${tw - (i % 2 ? 0 : 5)}px ${i * 6}px`);
    el(`position:absolute;left:${w / 2 - tw / 2 + (hsh(k, 91) - 0.5) * 40}px;top:-18px;width:${tw}px;height:36px;background:linear-gradient(180deg,rgba(228,218,194,.9),${C.tape});clip-path:polygon(${zig.join(',')});transform:rotate(${(hsh(k, 92) - 0.5) * 5}deg)`, o);
  }
  o._deg = deg; return o;
}
function dropAt(o, t, at) {                      // it falls the last few centimetres and settles at its angle
  const p = seg(t, at, at + 0.46), e = eback(p); o.style.opacity = seg(t, at, at + 0.1);
  return `translateY(${(1 - eo3(p)) * -46}px) rotate(${o._deg + (1 - e) * 6}deg) scale(${lerp(1.16, 1, eo3(p))})`;
}
// the second each list item lands on: its own words (S.item_at), else spread evenly
function itemTimes(n, first, tail) {
  if (!n) return [];
  const said = arr(S.item_at).map(Number).filter(isFinite), end = Math.max(first + 0.2, D - tail);
  let at = said.length === n ? said.slice() : Array.from({ length: n }, (_, i) => first + i * Math.min(2.6, (end - first) / Math.max(1, n - 1)));
  at[0] = Math.max(first, Math.min(at[0], first + 1.2));
  for (let i = 1; i < n; i++) at[i] = Math.max(at[i], at[i - 1] + 0.45);
  if (n > 1 && at[n - 1] > end) { const a0 = at[0], k = Math.max(0.1, end - a0) / (at[n - 1] - a0); at = at.map(a => a0 + (a - a0) * k); }
  return at;
}

// ── chapter: NUMBER / 15 / [ITEM] ──
function bChapter() {
  const f = film(0.78, 0.96);
  const blur = [1, 2, 3, 4, 5, 6].map(() => el(`position:absolute;inset:0;background:url(${f.src}) center/cover no-repeat;filter:brightness(.86);opacity:0`));
  add(t => {                                     // the whip into the card: the picture arrives zoom-blurred and settles
    const p = 1 - eo3(seg(t, 0, 0.42));
    blur.forEach((b, i) => {
      b.style.display = p > 0.01 ? 'block' : 'none'; b.style.opacity = p > 0.01 ? (0.52 / (1 + i * 0.35)) * Math.min(1, p * 2.4) : 0;
      b.style.transform = `scale(${1.04 + p * 0.085 * (i + 1)}) rotate(${p * 0.5 * (i + 1)}deg)`;
    });
  });
  el('position:absolute;inset:0;background:radial-gradient(ellipse 60% 62% at 50% 46%,rgba(0,0,0,.30),rgba(0,0,0,.06) 70%,rgba(0,0,0,.34))');
  const numeral = str(S.numeral || (S.layout ? '' : S.n));
  const name = up(str(S.title).replace(/^(?:number|no\.?|#)\s*[\w-]+\s*[:.,\-–—]\s*/i, ''));
  const k = numeral ? up(str(S.kicker).replace(/\s*\S+$/, '') || 'NUMBER') : up(S.kicker);
  const row = el(`position:absolute;left:0;width:${W}px;top:252px;display:flex;justify-content:center;align-items:center;gap:26px`);
  const d1 = el(`width:58px;height:5px;background:${C.rust};transform-origin:100% 50%`, row);
  const km = el(`font:500 46px/1.2 ${FO};letter-spacing:.3em;margin-right:-.3em;color:${C.ink};text-shadow:${SH}`, row); km.textContent = k;
  const d2 = el(`width:58px;height:5px;background:${C.rust};margin-left:14px;transform-origin:0 50%`, row);
  add(t => { km.style.opacity = rise(t, 0.2); d1.style.transform = d2.style.transform = `scaleX(${rise(t, 0.34, 0.4)})`; });
  let y = 338;
  if (numeral) {
    const m = masked(`left:0;width:${W}px;text-align:center;top:312px;height:352px;font:400 300px/352px ${FA};letter-spacing:-.005em;color:${C.ink}`, numeral);
    m._i.style.textShadow = '0 6px 26px rgba(0,0,0,.45)'; lift(m, 0.24, 0.46); y = 690;
  }
  const size = numeral ? 84 : 120;
  const box = el(`position:absolute;left:0;width:${W}px;top:${y}px;display:flex;justify-content:center`);
  const b = el(`background:${C.rust};padding:14px 34px 16px;white-space:nowrap;font:400 ${size}px/1.16 ${FA};color:${C.ink};box-shadow:0 10px 30px rgba(0,0,0,.35)`, box);
  b.textContent = name; shrink(b, 1640, size, 44);
  add(t => { const p = eio3(seg(t, 0.46, 0.86)), q = 50 - 50 * p; b.style.clipPath = `inset(0 ${q}% 0 ${q}%)`; b.style.opacity = p > 0 ? 1 : 0; });
  const of = Math.round(num(S.of, 0)), n = Math.round(num(numeral, 0));
  if (of > 2 && of <= 40 && n) {                 // how far down the list: one tick an item, this one lit
    const w = Math.min(44, (900 - (of - 1) * 10) / of);
    const tk = el(`position:absolute;left:0;width:${W}px;top:936px;display:flex;justify-content:center;gap:10px`);
    for (let i = 0; i < of; i++) {
      const e = el(`width:${w}px;height:6px;background:${i === of - n ? C.rust : i < of - n ? 'rgba(236,228,217,.62)' : 'rgba(236,228,217,.24)'}`, tk);
      add(t => { e.style.transform = `scaleY(${rise(t, 0.62 + i * 0.018, 0.25)})`; });
    }
  }
}

// ── maps ──
function bMap(region) {
  ground.style.display = 'none'; document.body.style.background = C.water;
  const g = S.geo || { states: [], land: [], lakes: [], names: [] }, v = S.view;
  const X = lon => lon * Math.PI / 180, Y = lat => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
  const x0 = X(v[0]), x1 = X(v[2]), y0 = Y(v[1]), y1 = Y(v[3]);
  const bx = region ? [150, 1770] : [430, 1490], by = region ? [215, 1010] : [228, 1030];
  const k = Math.min((bx[1] - bx[0]) / (x1 - x0), (by[1] - by[0]) / (y1 - y0)), mx = (x0 + x1) / 2, my = (y0 + y1) / 2, cx = (bx[0] + bx[1]) / 2, cy = (by[0] + by[1]) / 2;
  const pr = (lon, lat) => [cx + (X(lon) - mx) * k, cy - (Y(lat) - my) * k];
  const cam = el(`position:absolute;inset:0;transform-origin:${cx}px ${cy}px`), R = 1.5;
  const cv = css => {
    const c = el(`position:absolute;left:0;top:0;width:${W}px;height:${H}px;${css || ''}`, cam, null, 'canvas'); c.width = W * R; c.height = H * R;
    const x = c.getContext('2d'); x.scale(R, R); x.lineJoin = 'round'; return [c, x];
  };
  const path = (x, G) => {
    x.beginPath();
    for (const p of G.coordinates) for (const r of p) r.forEach((q, i) => { const a = pr(q[0], q[1]); i ? x.lineTo(a[0], a[1]) : x.moveTo(a[0], a[1]); });
  };
  const [, b] = cv(); b.fillStyle = C.water; b.fillRect(0, 0, W, H);
  for (const l of g.land) { path(b, l.g); b.fillStyle = '#262C36'; b.fill('evenodd'); b.strokeStyle = 'rgba(200,205,215,.16)'; b.lineWidth = 1.4; b.stroke(); }
  for (const s of g.states) if (!s.me) {
    path(b, s.g); b.fillStyle = region ? '#454E5E' : C.side; b.fill('evenodd');
    b.strokeStyle = region ? C.line : 'rgba(206,210,220,.24)'; b.lineWidth = region ? 1.8 : 1.5; b.stroke();
  }
  for (const s of g.states) if (s.me) { path(b, s.g); b.fillStyle = C.land; b.fill('evenodd'); }
  for (const l of g.lakes) { path(b, l.g); b.fillStyle = C.water; b.fill('evenodd'); }
  const hots = [];
  for (const c of g.counties || []) { path(b, c.g); b.strokeStyle = C.line; b.lineWidth = 1.5; b.stroke(); if (c.hot) hots.push(c.g); }
  for (const s of g.states) if (s.hot) hots.push(s.g);
  for (const s of g.states) if (s.me) { path(b, s.g); b.strokeStyle = 'rgba(236,232,222,.85)'; b.lineWidth = 2.4; b.stroke(); }
  if (hots.length) {
    const [hc, h] = cv('opacity:0');
    for (const G of hots) { path(h, G); h.fillStyle = C.rust; h.globalAlpha = 0.74; h.fill('evenodd'); h.globalAlpha = 1; h.strokeStyle = '#D9774F'; h.lineWidth = 2; h.stroke(); }
    add(t => { hc.style.opacity = eo3(seg(t, 0.62, 1.05)); });
  }
  if (region) for (const s of g.states) if (s.hot) {
    const r = s.g.coordinates.map(p => p[0]).sort((a, c) => c.length - a.length)[0].map(q => pr(q[0], q[1])), xs = r.map(q => q[0]), ys = r.map(q => q[1]);
    const e = el(`position:absolute;left:${(Math.min(...xs) + Math.max(...xs)) / 2 - 250}px;width:500px;text-align:center;top:${(Math.min(...ys) + Math.max(...ys)) / 2 - 22}px;font:500 32px/1.3 ${FO};letter-spacing:.2em;color:${C.ink}`, cam);
    e.textContent = up(s.n); add(t => { e.style.opacity = seg(t, 0.8, 1.1); });
  }
  el('position:absolute;inset:0;background:radial-gradient(ellipse 74% 76% at 50% 52%,rgba(0,0,0,0) 46%,rgba(6,7,10,.62) 100%)');
  // pins: a ring lands, a leader draws, the name's box opens; a label never covers another one
  const its = arr(S.items), at = itemTimes(its.length, 1.05, 1.7), taken = [];
  const pins = el(`position:absolute;inset:0;transform-origin:${cx}px ${cy}px`);
  const pts = its.map(it => pr(it.lon, it.lat)); pts.forEach(p => taken.push([p[0] - 16, p[1] - 16, p[0] + 16, p[1] + 16]));
  its.forEach((it, i) => {
    const [px, py] = pts[i], size = its.length > 5 ? 42 : 52;
    const ln = el(`position:absolute;left:${px}px;top:${py - 1.5}px;height:3px;background:${C.rust};transform-origin:0 50%`, pins);
    const lab = el(`position:absolute;background:#15171B;border-left:5px solid ${C.rust};padding:6px 20px 8px 18px;white-space:nowrap;font:400 ${size}px/1.16 ${FA};color:${C.ink};box-shadow:0 8px 20px rgba(0,0,0,.45)`, pins);
    lab.textContent = up((it.tag ? it.tag + ' ' : '') + txt(it)); const w = lab.offsetWidth, h = lab.offsetHeight;
    let best = null, low = 1e9;
    const spots = [[38, -h - 26], [-38 - w, -h - 26], [38, 26], [-38 - w, 26], [52, -h / 2], [-52 - w, -h / 2], [64, -h - 90], [-64 - w, -h - 90], [64, 90], [-64 - w, 90]];
    for (const [q0, [dx, dy]] of spots.entries()) {
      const r = [px + dx, py + dy, px + dx + w, py + dy + h]; let c = q0 * 3;
      if (r[0] < 40 || r[2] > W - 40 || r[1] < 190 || r[3] > H - 36) c += 900;
      for (const q of taken) { const ox = Math.min(r[2] + 8, q[2]) - Math.max(r[0] - 8, q[0]), oy = Math.min(r[3] + 8, q[3]) - Math.max(r[1] - 8, q[1]); if (ox > 0 && oy > 0) c += 40 + ox * oy * 0.02; }
      if (c < low) { low = c; best = r; }
    }
    taken.push(best); lab.style.left = best[0] + 'px'; lab.style.top = best[1] + 'px';
    const right = best[0] + w / 2 < px, ex = right ? best[2] : best[0], ey = clamp(py, best[1] + 8, best[3] - 8);
    const ang = Math.atan2(ey - py, ex - px); ln.style.width = Math.hypot(ex - px, ey - py) + 'px';
    const ring = el(`position:absolute;left:${px - 14}px;top:${py - 14}px;width:28px;height:28px;border-radius:50%;background:${C.rust};border:5px solid #1A1512;box-shadow:0 0 0 2px rgba(236,228,217,.25)`, pins);
    const pulse = el(`position:absolute;left:${px - 14}px;top:${py - 14}px;width:28px;height:28px;border-radius:50%;border:3px solid ${C.rust}`, pins);
    add(t => {
      const a = at[i], p = eback(seg(t, a, a + 0.28)), q = seg(t, a + 0.1, a + 0.75), o = eo3(seg(t, a + 0.22, a + 0.52));
      ring.style.transform = `scale(${t < a ? 0 : p})`; pulse.style.transform = `scale(${1 + q * 2.6})`; pulse.style.opacity = t < a + 0.1 ? 0 : 1 - q;
      ln.style.transform = `rotate(${ang}rad) scaleX(${rise(t, a + 0.12, 0.2)})`;
      lab.style.clipPath = right ? `inset(-20px 0 -20px ${(1 - o) * 100}%)` : `inset(-20px ${(1 - o) * 100}% -20px 0)`; lab.style.visibility = o > 0 ? 'visible' : 'hidden';
    });
  });
  add(t => { cam.style.transform = pins.style.transform = `scale(${1 + 0.0052 * t})`; });
  const t0 = boardTitle(), tw = Math.max(...[...scene.children].filter(e => e._i).map(e => e.getBoundingClientRect().right), 0);
  taken.push([0, 0, tw + 40, t0 + 34]);
  for (const n of g.names || []) {
    const p = pr(n.at[0], n.at[1]), e = el(`position:absolute;white-space:nowrap;font:300 25px/1.3 ${FO};letter-spacing:.2em;color:rgba(236,228,217,.66)`, cam); e.textContent = up(n.n);
    const w = e.offsetWidth, r = [p[0] - w / 2, p[1] - 20, p[0] + w / 2, p[1] + 20]; e.style.left = r[0] + 'px'; e.style.top = r[1] + 'px';
    if (r[0] < 30 || r[2] > W - 30 || r[1] < 30 || r[3] > H - 30 || taken.some(q => r[0] - 14 < q[2] && r[2] + 14 > q[0] && r[1] - 10 < q[3] && r[3] + 10 > q[1])) e.remove();
  }
  grain(0.06);
}

// ── taped_timeline ──
function bTimeline() {
  navy(); const cam = el('position:absolute;inset:0;transform-origin:50% 45%'); add(t => { cam.style.transform = `scale(${1 + 0.0035 * t})`; });
  boardTitle(cam);
  const its = arr(S.items).slice(0, 4), n = its.length, at = itemTimes(n, 0.55, 1.6), pics = arr(S.item_photos), any = pics.some(Boolean), y = any ? 436 : 560;
  const xs = its.map((_, i) => n === 1 ? 960 : 250 + i * (1420 / (n - 1))), gap = n > 1 ? xs[1] - xs[0] : 900;
  const base = el(`position:absolute;left:112px;top:${y - 1}px;height:3px;width:${W - 224}px;background:rgba(214,208,196,.72);transform-origin:0 50%`, cam);
  add(t => {                                     // the line runs on to each date as it is said
    let x = 0;
    for (let i = 0; i < n; i++) { const to = i === n - 1 && n > 1 ? W - 112 : xs[i]; x = lerp(x, to - 112, eio3(seg(t, at[i] - 0.35, at[i] + 0.12))); }
    base.style.transform = `scaleX(${clamp(x / (W - 224))})`;
  });
  its.forEach((it, i) => {
    const g = el('position:absolute;inset:0', cam), x = xs[i], yr = str(it.year || it.text || ''), lab = str(it.label || it.note || '');
    const ym = masked(`left:${x - 350}px;width:700px;text-align:center;top:${y - 152}px;height:124px;font:400 98px/124px ${FA};color:${C.ink}`, up(yr), g);
    ym._i.style.textShadow = SH; shrink(ym._i, Math.min(660, gap * 0.94), 98, 46); lift(ym, at[i], 0.4);
    const dot = el(`position:absolute;left:${x - 11}px;top:${y - 11}px;width:22px;height:22px;border-radius:50%;background:${C.rust};box-shadow:0 0 0 5px rgba(21,25,31,.95)`, g);
    const lm = el(`position:absolute;left:0;top:${y + 26}px;font:500 32px/1.34 ${FO};letter-spacing:.11em;color:${C.ink};text-align:center;width:max-content;max-width:${Math.min(620, gap - 34)}px`, g);
    lm.textContent = up(lab); lm.style.whiteSpace = 'nowrap'; const room = Math.min(680, gap - 24); lm.style.maxWidth = 'none';
    if (shrink(lm, room, 32, 25) <= 25 && lm.offsetWidth > room) { lm.style.fontSize = '29px'; lm.style.whiteSpace = 'normal'; lm.style.maxWidth = Math.min(560, room) + 'px'; }
    const lw = lm.offsetWidth; lm.style.left = clamp(x - lw / 2, 60, W - lw - 60) + 'px';
    add(t => {
      const a = at[i], c = eo3(seg(t, a + 0.16, a + 0.62));
      dot.style.transform = `scale(${t < a ? 0 : eback(seg(t, a, a + 0.3)) * (i === n - 1 && n > 1 ? 1.3 : 1)})`; lm.style.clipPath = `inset(-6px ${(1 - c) * 100}% -6px 0)`;
      const past = i < n - 1 ? eio3(seg(t, at[i + 1] + 0.25, at[i + 1] + 0.85)) : 0; g.style.opacity = 1 - 0.42 * past;
    });
    if (pics[i]) {
      const w = Math.min(440, gap - 50), h = w * 0.66;
      const o = print(g, clamp(x, w / 2 + 84, W - w / 2 - 84), y + 150 + h / 2 + (lm.offsetHeight > 60 ? 34 : 0), w, h, pics[i], i + 1, (hsh(i, 5) - 0.5) * 5);
      add(t => { o.style.transform = dropAt(o, t, at[i] + 0.18); });
    }
  });
}

// ── paper_flow ──
function kickerOn(dark, y, x) {
  const r = el(`position:absolute;left:${x}px;top:${y + 30}px;width:50px;height:6px;background:${C.rust};transform-origin:0 50%`);
  const m = masked(`left:${x + 68}px;top:${y}px;font:600 50px/1.3 ${FO};letter-spacing:.13em;color:${dark ? C.ink : C.black}`, up(S.kicker || S.title));
  shrink(m._i, 1560, 50, 30); add(t => { r.style.transform = `scaleX(${rise(t, 0.1)})`; }); lift(m, 0.14);
}
function bFlow() {
  graphPaper(); kickerOn(false, 142, 134);
  const its = arr(S.items).slice(0, 4), n = its.length, at = itemTimes(n, 0.4, 1.3);
  const row = el(`position:absolute;left:0;width:${W}px;top:360px;height:470px;display:flex;align-items:center;justify-content:center`);
  const size = n > 3 ? 46 : 58, bw = n > 3 ? 340 : 440; let full = 0;
  its.forEach((it, i) => {
    if (i) {
      const a = el('flex:none;width:104px;height:60px;margin:0 14px', row, `<svg width="104" height="60"><path d="M4 30H92" stroke="${C.rust}" stroke-width="6" fill="none" stroke-dasharray="92"/><path d="M74 12L96 30L74 48" stroke="${C.rust}" stroke-width="6" fill="none"/></svg>`);
      const [p, q] = a.querySelectorAll('path'); full += 132;
      add(t => { const v = eo3(seg(t, at[i] - 0.22, at[i] + 0.08)); p.style.strokeDashoffset = 92 * (1 - v); q.style.opacity = seg(v, 0.7, 1); });
    }
    const last = i === n - 1 && n > 1;
    const b = el(`flex:none;max-width:${bw}px;padding:26px 34px 30px;border-radius:12px;text-align:center;font:600 ${size}px/1.3 ${FO};${last ? `background:${C.rust};color:${C.chip}` : `background:${C.chip};color:${C.black};border:4px solid ${C.black}`};box-shadow:5px 8px 12px rgba(60,48,30,.28)`, row);
    b.textContent = up(txt(it)); full += b.offsetWidth;
    add(t => { const p = seg(t, at[i], at[i] + 0.34); b.style.opacity = seg(t, at[i], at[i] + 0.08); b.style.transform = `scale(${lerp(0.72, 1, eback(p))})`; });
  });
  if (full > W - 160) row.style.transform = `scale(${(W - 160) / full})`;
}

// ── quote_card ──
function bQuote() {
  film(0.36, 0.8); el('position:absolute;inset:0;background:linear-gradient(90deg,rgba(12,13,17,.62),rgba(12,13,17,.22) 70%,rgba(12,13,17,.34))');
  const s = str(S.text || S.quote).replace(/^[“"']+|[”"']+$/g, ''), hot = str(S.hot).toLowerCase(), words = s.split(/\s+/);
  let from, to = words.length; const low = s.toLowerCase(), at0 = hot ? low.indexOf(hot) : -1;
  if (at0 >= 0) { from = low.slice(0, at0).split(/\s+/).filter(Boolean).length; to = from + hot.split(/\s+/).length; } else from = Math.ceil(words.length * 0.5);
  const top = words.length > 12 ? 250 : 310;
  const q = el(`position:absolute;left:176px;top:${top - 40}px;width:104px;height:72px`, null, `<svg width="104" height="72" viewBox="0 0 104 72"><path d="M0 72V36L22 0H44L30 34H46V72ZM56 72V36L78 0H100L86 34H102V72Z" fill="${C.rust}"/></svg>`);
  add(t => { q.style.transform = `scale(${eback(seg(t, 0.08, 0.42))})`; q.style.opacity = seg(t, 0.05, 0.15); });
  const b = el(`position:absolute;left:176px;top:${top + 68}px;width:1500px;font:500 ${words.length > 16 ? 76 : words.length > 9 ? 88 : 100}px/1.36 ${FO};color:${C.ink};text-shadow:0 3px 12px rgba(0,0,0,.7)`);
  const said = arr(S.word_at).map(Number), room = Math.max(0.8, D - 1.9), step = Math.min(0.3, room / words.length), end = words.length - 1;
  let at = words.map((_, i) => said.length === words.length && isFinite(said[i]) ? said[i] : 0.3 + i * step);
  if (at[end] > room) { const a0 = Math.min(0.3, at[0]), z = at[end], z0 = at[0]; at = at.map(a => a0 + (a - z0) * (room - a0) / Math.max(0.1, z - z0)); }
  words.forEach((w, i) => {
    const e = el(`display:inline-block;margin-right:.26em;color:${i >= from && i < to ? C.peach : C.ink}`, b, null, 'span'); e.textContent = w;
    add(t => { const p = seg(t, at[i] - 0.04, at[i] + 0.2); e.style.opacity = p; e.style.transform = `translateY(${(1 - eo3(p)) * 16}px)`; });
  });
  let by = up(S.by || S.who); const bare = v => up(v).replace(/[^\p{L}\p{N}]+/gu, ' ').trim(); if (bare(s).includes(bare(by))) by = '';   // a note that repeats the line says nothing
  if (by) {
    const y = top + 68 + b.offsetHeight + 26, a = Math.min(at[end] + 0.25, D - 1.2);
    const r = el(`position:absolute;left:176px;top:${y + 22}px;width:46px;height:5px;background:${C.rust};transform-origin:0 50%`);
    const m = masked(`left:242px;top:${y}px;font:500 36px/1.4 ${FO};letter-spacing:.16em;color:${C.ink}`, by); lift(m, a); add(t => { r.style.transform = `scaleX(${rise(t, a)})`; });
  }
}

// ── side_list ──
function bSide() {
  navy(); const src = S.photo || S.frame || S.ground || '', w = 1148; need(src);
  const win = el(`position:absolute;left:0;top:0;width:${w}px;height:${H}px;overflow:hidden`), im = el(`position:absolute;inset:0;background:url(${src}) center/cover no-repeat`, win);
  const r = el(`position:absolute;left:${w}px;top:0;width:6px;height:${H}px;background:${C.rust};transform-origin:50% 0`);
  add(t => { im.style.transform = `scale(${1.03 + 0.012 * t})`; r.style.transform = `scaleY(${eo3(seg(t, 0.05, 0.5))})`; });
  const its = arr(S.items).slice(0, 5), at = itemTimes(its.length, 0.7, 1.4);
  const box = el(`position:absolute;left:${w + 76}px;width:${W - w - 130}px;top:0;height:${H}px;display:flex;flex-direction:column;justify-content:center`);
  const h = el(`font:400 88px/1.12 ${FA};color:${C.ink};overflow:hidden`, box), hi = el('', h); hi.textContent = up(S.title);
  let s = 88; while (h.offsetHeight > 310 && s > 50) { s -= 4; h.style.fontSize = s + 'px'; }
  const u = el(`width:74px;height:6px;background:${C.rust};margin:24px 0 34px;transform-origin:0 50%;flex:none`, box);
  add(t => { hi.style.transform = `translateY(${(1 - rise(t, 0.2, 0.42)) * 105}%)`; u.style.transform = `scaleX(${rise(t, 0.5)})`; });
  its.forEach((it, i) => {
    const q = el('display:flex;align-items:baseline;gap:34px;margin-bottom:26px', box, `<span style="font:500 34px/1.3 ${FO};color:${C.rust};letter-spacing:.06em;flex:none">${String(i + 1).padStart(2, '0')}</span><span style="font:400 ${its.length > 4 ? 48 : 56}px/1.26 ${FO};color:${C.ink}">${esc(txt(it))}</span>`);
    add(t => { const p = eo3(seg(t, at[i], at[i] + 0.4)); q.style.opacity = p; q.style.transform = `translateX(${(1 - p) * 34}px)`; });
  });
}

// ── bar_compare ──
function bBars() {
  navy(); boardTitle();
  const its = arr(S.items).slice(0, 4), vals = its.map(i => Math.max(0, num(i.value, 0))), top = Math.max(...vals, 1e-9), n = its.length;
  const bw = n > 3 ? 230 : 304, gap = n > 2 ? 150 : 244, full = n * bw + (n - 1) * gap, bx0 = (W - full) / 2, yb = 896, hm = 440, at = itemTimes(n, 0.6, 1.8);
  const l = el(`position:absolute;left:${bx0 - 120}px;top:${yb}px;width:${full + 240}px;height:4px;background:rgba(214,208,196,.6);transform-origin:50% 50%`);
  add(t => { l.style.transform = `scaleX(${eo3(seg(t, 0.25, 0.7))})`; });
  its.forEach((it, i) => {
    const h = Math.max(8, hm * vals[i] / top), x = bx0 + i * (bw + gap), hot = it.hot != null ? !!it.hot : i === n - 1, shown = str(it.show || it.value);
    const b = el(`position:absolute;left:${x}px;top:${yb - h}px;width:${bw}px;height:${h}px;background:${hot ? C.rust : C.ink};transform-origin:50% 100%`);
    const vw = el(`position:absolute;left:${x + bw / 2 - 350}px;width:700px;text-align:center;font:400 132px/1.1 ${FA};color:${hot ? C.peach : C.ink};white-space:nowrap`), v = el('', vw, null, 'span');
    v.textContent = shown; const fs = shrink(v, bw + gap * 0.8, 132, 48);
    const m = el(`position:absolute;left:${x + bw / 2 - 260}px;width:520px;text-align:center;top:${yb + 28}px;font:500 40px/1.3 ${FO};letter-spacing:.15em;color:${C.ink}`); m.textContent = up(it.label || it.text);
    const mt = /^([^\d]*)([\d.,]+)(.*)$/.exec(shown), val = mt ? Number(mt[2].replace(/,/g, '')) : NaN, dec = mt && mt[2].includes('.') ? mt[2].split('.')[1].length : 0;
    add(t => {
      const p = eo3(seg(t, at[i], at[i] + 0.9)); b.style.transform = `scaleY(${p})`; vw.style.top = `${yb - h * p - fs * 1.22 - 12}px`;
      vw.style.opacity = seg(t, at[i], at[i] + 0.15); m.style.opacity = seg(t, at[i], at[i] + 0.3);
      if (isFinite(val)) v.textContent = p >= 0.999 ? shown : mt[1] + (mt[2].includes(',') ? fmt(val * p, dec) : (val * p).toFixed(dec)) + mt[3];
    });
  });
}

// ── big_line ──
function bLine() {
  navy();
  if (S.shape && S.shape.g) {                    // the state, faint, behind the words
    const b = S.shape.b, Y = l => Math.log(Math.tan(Math.PI / 4 + l * Math.PI / 360)) * 180 / Math.PI;
    const k = Math.min(760 / (b[2] - b[0]), 700 / (Y(b[3]) - Y(b[1]))), cx = (b[0] + b[2]) / 2, cy = (Y(b[1]) + Y(b[3])) / 2;
    const d = S.shape.g.coordinates.map(p => p.map(r => 'M' + r.map(q => `${((q[0] - cx) * k).toFixed(1)} ${((cy - Y(q[1])) * k).toFixed(1)}`).join('L') + 'Z').join('')).join('');
    const s = el('position:absolute;inset:0;transform-origin:50% 50%', null, `<svg width="${W}" height="${H}" viewBox="${-W / 2} ${-H / 2} ${W} ${H}"><path d="${d}" fill="#262B33"/></svg>`);
    add(t => { s.style.transform = `scale(${1.0 + 0.012 * t})`; s.style.opacity = seg(t, 0, 0.4); });
  }
  const box = el('position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px');
  const top = up(S.top), main = up(S.main || S.text), hot = up(S.hot), sub = up(S.sub);
  const line = (s, size, html) => {
    const m = el('overflow:hidden;white-space:nowrap', box), i = el(`display:inline-block;font:400 ${size}px/1.18 ${FA};color:${C.ink};text-shadow:${SH}`, m, html);
    if (html == null) i.textContent = s; m._i = i; shrink(i, 1640, size, 40); return m;
  };
  if (top) lift(line(top, 78), 0.15);
  const i = hot ? main.indexOf(hot) : -1;
  lift(line(main, 150, i >= 0 ? `${esc(main.slice(0, i))}<span style="color:${C.rust}">${esc(hot)}</span>${esc(main.slice(i + hot.length))}`
    : `${esc(main)}${hot ? ` <span style="color:${C.rust}">${esc(hot)}</span>` : ''}`), top ? 0.5 : 0.18, 0.46);
  if (sub) {
    const e = el(`font:300 42px/1.4 ${FO};letter-spacing:.28em;color:rgba(236,228,217,.86);margin-top:14px;text-align:center;max-width:1640px`, box); e.textContent = sub;
    add(t => { e.style.opacity = seg(t, 1.0, 1.35); });
  }
}

// ── record_card: a typed record, its figure circled ──
function bRecord() {
  navy(); const fig = str(S.figure);
  const cam = el('position:absolute;inset:0;transform-origin:42% 60%');
  const k = el(`position:absolute;left:0;width:${W}px;text-align:center;top:176px;font:500 44px/1.3 ${FO};letter-spacing:.2em;color:rgba(236,228,217,.86)`, cam); k.textContent = up(S.source || S.kicker);
  const card = el(`position:absolute;left:340px;top:282px;width:1240px;height:560px;background:${C.paper};box-shadow:0 26px 60px rgba(0,0,0,.6);transform:rotate(-1.2deg)`, cam);
  el('position:absolute;inset:0;background:radial-gradient(ellipse 90% 90% at 40% 30%,rgba(255,255,255,.35),rgba(120,98,60,.16))', card);
  [[130, 34, 900], [130, 68, 690], [130, 478, 900], [130, 512, 690]].forEach(q => el(`position:absolute;left:${q[0]}px;top:${q[1]}px;width:${q[2]}px;height:9px;border-radius:4px;background:rgba(110,100,82,.26)`, card));
  const L = [up(S.head || S.title), str(S.line || S.text), fig].map((s, i) => {
    const e = el(`position:absolute;left:130px;top:${128 + i * 100}px;white-space:nowrap;font:400 54px/1.3 ${FM};color:#1C1B19`, card); e.textContent = s;
    const z = shrink(e, 1010, i === 2 ? 66 : 54, 30); e._w = e.offsetWidth; e._h = z * 1.3; e._s = s; return e;
  });
  const cps = Math.max(26, L.reduce((a, e) => a + e._s.length, 0) / Math.max(1.2, D - 3.2)); let a0 = 0.45;
  L.forEach(e => { e._a = a0; a0 += e._s.length / cps + 0.12; });
  const done = Math.min(a0 + 0.1, D - 1.4);
  if (fig) {
    const e = L[2], w = e._w + 90, h = e._h + 44;
    const sv = el(`position:absolute;left:85px;top:306px`, card, `<svg width="${w}" height="${h}" style="overflow:visible"><path d="M${w * 0.72} 8C${w * 0.3} -10 ${-w * 0.02} ${h * 0.12} 4 ${h * 0.54}C10 ${h * 1.04} ${w * 0.78} ${h * 1.12} ${w - 4} ${h * 0.56}C${w + 6} ${h * 0.12} ${w * 0.66} -6 ${w * 0.4} 10" fill="none" stroke="${C.rust}" stroke-width="8" stroke-linecap="round" pathLength="100" stroke-dasharray="100"/></svg>`), p = sv.querySelector('path');
    add(t => { const v = eio3(seg(t, done, done + 0.5)); p.style.strokeDashoffset = 100 * (1 - v); sv.style.opacity = v > 0 ? 1 : 0; });
  }
  add(t => {
    L.forEach(e => { e.textContent = e._s.slice(0, Math.max(0, Math.floor((t - e._a) * cps))); }); k.style.opacity = seg(t, 0.1, 0.4);
    const p = eo5(seg(t, 0, 0.5)), z = eio3(seg(t, done - 0.3, done + 0.7)); cam.style.transform = `translateY(${(1 - p) * 60}px) scale(${1 + 0.006 * t + 0.2 * z})`;
  });
}

// ── one photograph: torn on navy, or a rounded print on graph paper ──
function sized(then) { WAIT.push(need(S.photo).then(d => then(d && d[0] ? d[0] / d[1] : 1.5))); }
function bTaped() {
  navy(); const k = up(S.kicker || S.label);
  sized(r => {
    const hM = k ? 800 : 880, w = Math.min(1500, hM * r), h = w / r, o = print(null, 960, k ? 590 : 540, w, h, S.photo, 3, (hsh(1, 5) - 0.5) * 4, S.tape);
    add(t => { o.style.transform = dropAt(o, t, 0.02) + ` scale(${1 + 0.009 * t})`; });
  });
  if (k) { const m = masked(`left:0;width:${W}px;text-align:center;top:64px;font:600 46px/1.4 ${FO};letter-spacing:.17em;color:#D9774F`, k); shrink(m._i, 1640, 46, 28); lift(m, 0.25); }
}
function bGrid() {
  graphPaper(); const k = up(S.label);
  sized(r => {
    const hM = k ? 790 : 850, w = Math.min(1420, hM * r), h = w / r;
    const o = el(`position:absolute;left:${960 - w / 2}px;top:${(k ? 470 : 540) - h / 2}px;width:${w}px;height:${h}px;border-radius:26px;overflow:hidden;box-shadow:0 16px 34px rgba(70,56,34,.4)`), i = el(`position:absolute;inset:0;background:url(${S.photo}) center/cover no-repeat`, o);
    add(t => { const p = eo5(seg(t, 0, 0.5)); o.style.opacity = seg(t, 0, 0.14); o.style.transform = `translateY(${(1 - p) * 70}px) scale(${lerp(0.94, 1, p)})`; i.style.transform = `scale(${1.02 + 0.01 * t})`; });
  });
  if (k) {
    const b = el(`position:absolute;left:0;width:${W}px;top:910px;display:flex;justify-content:center`), e = el(`font:400 66px/1.2 ${FA};color:${C.black};white-space:nowrap`, b); e.textContent = k; shrink(e, 1500, 66, 36);
    add(t => { const p = rise(t, 0.35); e.style.opacity = p; e.style.transform = `translateY(${(1 - p) * 26}px)`; });
  }
}

// ── split_photos: two or three things side by side, each with its chip ──
function bSplit() {
  ground.style.display = 'none'; document.body.style.background = '#14171C';
  const pics = arr(S.item_photos), use = arr(S.items).map((it, i) => [it, pics[i]]).filter(x => x[1]).slice(0, 3), n = use.length, G = 12;
  if (n < 2) throw new Error('split_photos: two photographs are needed');
  const R = n === 2 ? [[0, 0, (W - G) / 2, H], [(W + G) / 2, 0, (W - G) / 2, H]]
    : [[0, 0, (W - G) / 2, H], [(W + G) / 2, 0, (W - G) / 2, (H - G) / 2], [(W + G) / 2, (H + G) / 2, (W - G) / 2, (H - G) / 2]], at = itemTimes(n, 0.02, 1.2);
  use.forEach(([it, src], i) => {
    need(src); const [x, y, w, h] = R[i], o = el(`position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;overflow:hidden;background:#1d2129`);
    el(`position:absolute;inset:-40px;background:url(${src}) center/cover no-repeat;filter:blur(26px) brightness(.6)`, o);
    const im = el(`position:absolute;inset:0;background:url(${src}) center/${n === 2 ? 'contain' : 'cover'} no-repeat`, o);
    const c = el(`position:absolute;left:30px;bottom:36px;background:${C.ink};color:${C.black};font:600 38px/1.2 ${FO};letter-spacing:.09em;padding:9px 20px 11px;white-space:nowrap;box-shadow:0 5px 14px rgba(0,0,0,.35)`, o);
    c.textContent = up(txt(it)); shrink(c, w - 70, 38, 22);
    add(t => {
      const p = eo5(seg(t, at[i], at[i] + 0.46)), q = eo3(seg(t, at[i] + 0.26, at[i] + 0.6));
      o.style.clipPath = `inset(0 0 ${(1 - p) * 100}% 0)`; im.style.transform = `scale(${1.02 + 0.011 * t})`; c.style.clipPath = `inset(-8px ${(1 - q) * 100}% -20px 0)`;
    });
  });
}

// ── name_row ──
function bNames() {
  navy(); const its = arr(S.items).map(txt).filter(Boolean).slice(0, 12), k = up(S.kicker || S.title), at = itemTimes(its.length, 0.35, 1.2);
  const box = el(`position:absolute;left:150px;right:150px;top:0;height:${H}px;display:flex;flex-direction:column;justify-content:center;align-items:center`);
  if (k) { const m = el('overflow:hidden;margin-bottom:44px', box), i = el(`display:inline-block;font:600 48px/1.4 ${FO};letter-spacing:.2em;color:#D9774F`, m); i.textContent = k; m._i = i; lift(m, 0.1); }
  const r = el('display:flex;flex-wrap:wrap;justify-content:center;gap:18px 0;text-align:center', box), size = its.length > 8 ? 62 : its.length > 4 ? 76 : 96;
  its.forEach((s, i) => {
    const w = el('display:flex;align-items:center', r), e = el(`font:400 ${size}px/1.2 ${FA};color:${C.ink};text-shadow:${SH}`, w); e.textContent = up(s);
    if (i < its.length - 1) el(`width:12px;height:12px;border-radius:50%;background:${C.rust};margin:0 28px`, w);
    add(t => { const p = rise(t, at[i], 0.34); w.style.opacity = p; w.style.transform = `translateY(${(1 - p) * 30}px)`; });
  });
}

const TYPES = { chapter: bChapter, state_map: () => bMap(false), region_map: () => bMap(true), taped_timeline: bTimeline, paper_flow: bFlow, quote_card: bQuote,
  side_list: bSide, bar_compare: bBars, big_line: bLine, record_card: bRecord, taped_photo: bTaped, grid_photo: bGrid, split_photos: bSplit, name_row: bNames };
const LEAKS = { taped_timeline: 1, big_line: 1, record_card: 1, name_row: 1 };
function build() { (TYPES[S.type] || bLine)(); if (LEAKS[S.type] && S.leak !== false) leak(); window.__wait = Promise.all(WAIT); }
function frame(t) { for (const f of A) f(t); }
