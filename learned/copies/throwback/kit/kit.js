/* copy_throwback — hand-built from frames, 2026-12-17. THROWBACK (2026-12-17): built from the study of one channel about cheap old homes: its countdown cards, typewriter prices, graph paper, year ruler, call-outs, cost slips and light leaks. Its look, never its name, words or footage. */
// ── shared base (SYNDICATE + THROWBACK, 2026-12-17): every visible word comes from S, every pixel is a function of t alone ──
const FT = "'TW Type','Special Elite','Courier Prime',monospace", FO = "'TW Cond','Oswald','Arial Narrow',sans-serif", FA = "'TW Anton','Anton',Impact,sans-serif";
const FM = "'TW Geo','Montserrat',Arial,sans-serif", FL = "'TW Serif','Lora',Georgia,serif", FI = "'TW Script','Gelasio',Georgia,serif", FC = "'TW Mono','Courier Prime','Courier New',monospace";
const str = s => String(s == null ? '' : s).replace(/\*/g, '').trim(), up = s => str(s).toLocaleUpperCase(S.lang || undefined);
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const txt = it => str(it && typeof it === 'object' ? (it.text || it.label || it.name) : it);
function hsh(n, m = 0) { let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((S.seed || 7) | 0, 1442695041)) | 0; h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296; }
function el(css, parent, html, tag) { const e = document.createElement(tag || 'div'); if (css) e.style.cssText = css; if (html != null) e.innerHTML = html; (parent || scene).appendChild(e); return e; }
const WAIT = [], A = [], add = f => A.push(f);
function need(src) { const p = new Promise(r => { if (!src) return r(null); const i = new Image(); i.onload = i.onerror = () => r([i.naturalWidth, i.naturalHeight]); i.src = src; }); WAIT.push(p); return p; }
const wide = e => e.getBoundingClientRect().width, tall = e => e.getBoundingClientRect().height;
function shrink(e, maxW, big, small) { let s = big; e.style.fontSize = s + 'px'; while (wide(e) > maxW && s > small) { s -= 2; e.style.fontSize = s + 'px'; } return s; }
function shrinkH(e, maxH, big, small) { let s = big; e.style.fontSize = s + 'px'; while (tall(e) > maxH && s > small) { s -= 2; e.style.fontSize = s + 'px'; } return s; }
function canvas(css, parent, w, h) { const c = el(css, parent, null, 'canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')]; }
// the second each list item is said (S.item_at), else spread evenly
function times(n, first, tail, step) {
  if (!n) return [];
  const said = arr(S.item_at).map(Number).filter(isFinite), end = Math.max(first + 0.2, D - tail);
  let at = said.length === n ? said.slice() : Array.from({ length: n }, (_, i) => first + i * Math.min(step || 1.6, (end - first) / Math.max(1, n - 1)));
  at[0] = Math.max(first, Math.min(at[0], first + 1.2)); for (let i = 1; i < n; i++) at[i] = Math.max(at[i], at[i - 1] + 0.4);
  if (n > 1 && at[n - 1] > end) { const a0 = at[0], k = Math.max(0.1, end - a0) / (at[n - 1] - a0); at = at.map(a => a0 + (a - a0) * k); }
  return at;
}
// the second each word is said (S.word_at), else an even typist
function wordTimes(n, first, tail) {
  const said = arr(S.word_at).map(Number).filter(isFinite), room = Math.max(0.6, D - tail - first), step = Math.min(0.3, room / Math.max(1, n));
  let at = said.length === n ? said.map(a => Math.max(first, a)) : Array.from({ length: n }, (_, i) => first + i * step);
  for (let i = 1; i < n; i++) at[i] = Math.max(at[i], at[i - 1] + 0.05);
  const end = D - Math.min(tail, 1); if (n > 1 && at[n - 1] > end) { const k = (end - at[0]) / Math.max(0.1, at[n - 1] - at[0]); at = at.map(a => at[0] + (a - at[0]) * k); }
  return at;
}
function typeWords(box, text, at, css) {            // word after word, each coming up out of grey
  const ws = text.split(/\s+/).filter(Boolean);
  return ws.map((w, i) => {
    const s = el((css || '') + ';display:inline-block;white-space:pre', box, null, 'span'); s.textContent = w + (i < ws.length - 1 ? ' ' : '');
    add(t => { const q = seg(t, at[i], at[i] + 0.26); s.style.opacity = q <= 0 ? 0 : 0.28 + 0.72 * q; }); return s;
  });
}
function typeChars(e, s, a, cps, cursor) {          // a typewriter, with its cursor while it writes
  const n = s.length; e.style.whiteSpace = 'pre';
  add(t => { const k = Math.floor((t - a) * cps), on = t >= a && (k < n + 4 ? 1 : Math.floor((t - a) * 2) % 2 === 0); e.innerHTML = esc(s.slice(0, Math.max(0, k))) + (cursor && t < D ? '<span style="opacity:' + (on ? 1 : 0) + '">|</span>' : ''); });
}
function shot(o = {}) {                             // the picture of the moment, pushed in slowly (never faster than 0.9 %/s)
  const src = o.src || S.frame || S.photo || S.ground || ''; need(src); ground.style.display = 'none'; document.body.style.background = o.base || '#0b0b0c';
  const f = 'brightness(' + (o.bright == null ? 1 : o.bright) + ') saturate(' + (o.sat == null ? 1 : o.sat) + ') contrast(' + (o.con == null ? 1 : o.con) + ')' + (o.blur ? ' blur(' + o.blur + 'px)' : '');
  const g = el('position:absolute;inset:-' + (o.blur ? 30 : 0) + 'px;background:url(' + src + ') center/cover no-repeat;filter:' + f, o.parent);
  add(t => { g.style.transform = 'scale(' + (1.015 + 0.009 * t) + ')'; }); return g;
}
const vignette = (k, parent) => el('position:absolute;inset:0;pointer-events:none;background:radial-gradient(ellipse 78% 78% at 50% 48%,rgba(0,0,0,0) 42%,rgba(0,0,0,' + k + ') 100%)', parent);
function waves(parent) {                            // black paper with thin contour waves, brighter at the edges
  ground.style.display = 'none'; document.body.style.background = '#000'; const X = W + 160, Y = H + 160, p0 = hsh(1, 2) * 6;
  const [c, x] = canvas('position:absolute;left:-80px;top:-80px', parent, X, Y); x.fillStyle = '#020202'; x.fillRect(0, 0, X, Y); x.lineWidth = 3.2; x.strokeStyle = '#3c3c3e';
  for (let k = -14; k < 62; k++) { x.beginPath(); for (let i = 0; i <= X; i += 10) { const y = k * 27 + 62 * Math.sin(i / 235 + k * 0.085 + p0) + 34 * Math.sin(i / 118 - k * 0.11 + p0 * 2) + i * 0.16; i ? x.lineTo(i, y) : x.moveTo(i, y); } x.stroke(); }
  const g = x.createRadialGradient(X / 2, Y / 2, 120, X / 2, Y / 2, X * 0.56); g.addColorStop(0, 'rgba(0,0,0,.93)'); g.addColorStop(0.55, 'rgba(0,0,0,.62)'); g.addColorStop(1, 'rgba(0,0,0,.12)'); x.fillStyle = g; x.fillRect(0, 0, X, Y);
  add(t => { c.style.transform = 'translate(' + (-4.5 * t) + 'px,' + (-2.4 * t) + 'px)'; }); return c;
}
function gridPaper(base, line, step, w) {
  ground.style.display = 'none'; document.body.style.background = base;
  const g = el('position:absolute;inset:-80px;background-color:' + base + ';background-image:linear-gradient(90deg,' + line + ' 0 ' + w + 'px,transparent ' + w + 'px),linear-gradient(0deg,' + line + ' 0 ' + w + 'px,transparent ' + w + 'px);background-size:' + step + 'px ' + step + 'px');
  add(t => { g.style.transform = 'translate(' + (-2.4 * t) + 'px,' + (-1.1 * t) + 'px)'; }); el('position:absolute;inset:0;background:radial-gradient(ellipse 85% 85% at 50% 48%,rgba(255,255,255,.20),rgba(70,60,40,.13))'); return g;
}
function tornPts(w, h, k, amp, flatLeft) {
  const p = [], nx = Math.max(6, Math.round(w / 17)), ny = Math.max(4, Math.round(h / 17)); let q = 0; const j = a => hsh(k, q++) * a;
  for (let i = 0; i <= nx; i++) p.push([w * i / nx, j(amp)]); for (let i = 1; i <= ny; i++) p.push([w - j(amp), h * i / ny]);
  for (let i = nx; i >= 0; i--) p.push([w * i / nx, h - j(amp)]); for (let i = ny; i > 0; i--) p.push([flatLeft ? 0 : j(amp), h * i / ny]);
  return 'polygon(' + p.map(v => v[0].toFixed(1) + 'px ' + v[1].toFixed(1) + 'px').join(',') + ')';
}
function paperLabel(s, x, y, right) {               // a torn strip of cream paper that grows with the word typed on it
  const probe = el('position:absolute;visibility:hidden;white-space:pre;font:400 74px/1.2 ' + FT + ';letter-spacing:.075em'); probe.textContent = s; const sz = shrink(probe, 1150, 74, 40), w = wide(probe) + 66, h = sz * 1.42; probe.remove();
  const o = el('position:absolute;top:' + y + 'px;' + (right ? 'right' : 'left') + ':' + x + 'px;width:' + w + 'px;height:' + h + 'px;filter:drop-shadow(0 5px 8px rgba(0,0,0,.42))');
  const b = el('position:absolute;inset:0;background:linear-gradient(180deg,#F1ECDD,#E4DDC9);clip-path:' + tornPts(w, h, 21, 7), o), i = el('position:absolute;left:33px;top:' + (sz * 0.25) + 'px;font:400 ' + sz + 'px/1.2 ' + FT + ';letter-spacing:.075em;color:#141312;-webkit-text-stroke:1.1px #141312', b);
  typeChars(i, s, 0.3, 17); add(t => { const n = s.length, q = clamp(((t - 0.3) * 17 + 2) / n); o.style.clipPath = 'inset(-14px ' + ((1 - eo3(clamp(t < 0.12 ? 0 : Math.max(q, 0.12)))) * 100) + '% -14px -14px)'; }); return o;
}
// the bundle of banknotes falls onto the stack, one after another; a pill with the figure, the note under it
function money(pill, ink, bundles, sepia) {
  ground.style.display = 'none'; document.body.style.background = '#fff'; el('position:absolute;inset:0;background:radial-gradient(ellipse 80% 80% at 55% 50%,#fff,#EFEFF0)');
  const gr = el('position:absolute;left:620px;top:220px;width:1040px;height:760px;background-image:linear-gradient(90deg,#B9B9BD 0 2px,transparent 2px),linear-gradient(0deg,#B9B9BD 0 2px,transparent 2px);background-size:138px 138px;-webkit-mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000 55%,transparent 100%);mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000 55%,transparent 100%)');
  add(t => { gr.style.opacity = seg(t, 0.05, 0.4); });
  const sv = el('position:absolute;left:0;top:0;width:1920px;height:1080px', null, '<svg width="1920" height="1080"><g id="kn"><path id="dl" d="M70 965 L1890 285" stroke="#555" stroke-width="3" stroke-dasharray="22 18" fill="none"/></g></svg>');
  const dl = sv.querySelector('#dl'); add(t => { const q = eo3(seg(t, 0.35, 1.1)); dl.style.clipPath = 'inset(0 ' + ((1 - q) * 100) + '% 0 0)'; });
  const kn = el('position:absolute;left:-40px;top:985px;width:0;height:0'); [0, 72, 144, 216, 288].forEach(a => el('position:absolute;left:92px;top:-35px;width:270px;height:70px;border-radius:35px;background:#050505;transform-origin:-92px 35px;transform:rotate(' + a + 'deg)', kn));
  add(t => { kn.style.transform = 'rotate(' + (-46 + 100 * eo3(seg(t, 0, 1.2)) + 3.2 * t) + 'deg) scale(' + (0.6 + 0.4 * eo3(seg(t, 0, 0.5))) + ')'; });
  const box = el('position:absolute;left:640px;top:150px;width:1000px;height:820px'); add(t => { box.style.transform = 'scale(' + (1 + 0.006 * t) + ')'; });
  if (typeof CASH !== 'undefined') { need(CASH); for (let i = 0; i < bundles; i++) { const b = el('position:absolute;left:60px;width:880px;height:660px;top:' + (190 - i * 58 + (5 - bundles) * -22) + 'px;background:url(' + CASH + ') center/contain no-repeat' + (sepia ? ';filter:sepia(.55) saturate(1.1) hue-rotate(-12deg) brightness(1.06)' : ''), box), a = 0.12 + i * 0.13; add(t => { const q = seg(t, a, a + 0.3); b.style.opacity = q; b.style.transform = 'translateY(' + ((1 - eo3(q)) * -90) + 'px)'; }); } }
  const v = str(S.value || S.main || S.amount), p = el('position:absolute;left:70px;top:72px;height:132px;border-radius:62px;background:' + pill + ';padding:0 46px;display:flex;align-items:center;font:800 112px/1 ' + FM + ';letter-spacing:-.015em;color:' + ink + ';white-space:pre;transform-origin:0 50%');
  p.textContent = v; shrink(p, 1050, 112, 60); p.innerHTML = [...v].map(c => '<span>' + esc(c) + '</span>').join(''); [...p.children].forEach((c, i) => add(t => { c.style.opacity = seg(t, 0.5 + i * 0.06, 0.72 + i * 0.06); }));
  add(t => { const q = eback(seg(t, 0.34, 0.7)); p.style.transform = 'scaleX(' + Math.max(0, q) + ')'; });
  const lb = el('position:absolute;left:76px;top:222px;font:400 54px/1.2 ' + FO + ';letter-spacing:.06em;color:#2b2b2d;white-space:pre'); const L = up(S.label || S.sub); lb.textContent = L; const ls = shrink(lb, 1000, 54, 32); lb.style.fontSize = ls + 'px'; typeChars(lb, L, 0.75, 30);
}
function torn(parent) {                             // a torn black grid sheet over the picture, red lines behind glowing diamonds
  const PW = 960, PH = 760, top = 165, o = el('position:absolute;left:-14px;top:' + top + 'px;width:' + PW + 'px;height:' + PH + 'px;filter:drop-shadow(10px 14px 18px rgba(0,0,0,.6))', parent);
  const p = el('position:absolute;inset:0;background-color:#1A1A1B;background-image:linear-gradient(90deg,rgba(255,255,255,.075) 0 1.5px,transparent 1.5px),linear-gradient(0deg,rgba(255,255,255,.075) 0 1.5px,transparent 1.5px);background-size:33px 33px;clip-path:' + tornPts(PW, PH, 5, 15, true), o);
  el('position:absolute;inset:0;background:radial-gradient(ellipse 90% 90% at 45% 40%,rgba(255,255,255,.05),rgba(0,0,0,.35))', p);
  const its = arr(S.items).map(txt).filter(Boolean).slice(0, 5), title = str(S.title), at = times(its.length, 0.7, 1.4), SH = '3px 3px 0 #000,4px 5px 4px rgba(0,0,0,.6)';
  if (title) { const h = el('position:absolute;left:130px;top:96px;font:800 58px/1.2 ' + FM + ';color:#F2EEE8;text-shadow:' + SH + ';white-space:nowrap', p); h.textContent = title; shrink(h, 770, 58, 34); add(t => { h.style.opacity = seg(t, 0.35, 0.7); }); }
  const box = el('position:absolute;left:130px;width:790px;top:' + (title ? 200 : 60) + 'px;height:' + (PH - (title ? 250 : 120)) + 'px;display:flex;flex-direction:column;justify-content:center;gap:34px', p); let size = 50;
  const rows = its.map(s => { const r = el('position:relative;font:800 50px/1.22 ' + FM + ';color:#E2203A;text-shadow:' + SH, box); r.textContent = s; return r; });
  while (size > 36 && rows.some(r => tall(r) > size * 2.6 || r.scrollWidth > 792)) { size -= 2; rows.forEach(r => { r.style.fontSize = size + 'px'; }); }
  rows.forEach((r, i) => {
    const gl = el('position:absolute;left:-112px;top:' + (size * 0.61 - 66) + 'px;width:132px;height:132px;background:radial-gradient(circle,rgba(255,42,52,.6) 0%,rgba(255,30,40,.2) 38%,rgba(255,30,40,0) 68%)', r), d = el('position:absolute;left:-59px;top:' + (size * 0.61 - 14) + 'px;width:27px;height:27px;background:#E2203A;border:4px solid #FFF1EE', r);
    const ws = [...r.childNodes].find(n => n.nodeType === 3), s = ws.textContent, sp = el('', null, null, 'span'); r.replaceChild(sp, ws); sp.innerHTML = s.split(' ').map(w => '<span style="display:inline-block;white-space:pre">' + [...w].map(c => '<i style="display:inline-block;font-style:normal">' + esc(c) + '</i>').join('') + '</span>').join(' '); const cs = [...sp.querySelectorAll('i')];
    add(t => { const a = at[i]; cs.forEach((c, k) => { const q = eo3(seg(t, a + k * 0.016, a + 0.26 + k * 0.016)); c.style.opacity = q; c.style.transform = 'translateY(' + ((1 - q) * 46) + 'px) rotate(' + ((1 - q) * 22) + 'deg)'; }); d.style.transform = 'rotate(45deg) scale(' + (t < a ? 0 : eback(seg(t, a, a + 0.34))) + ')'; gl.style.opacity = t < a ? 0 : seg(t, a, a + 0.15) * (0.8 + 0.2 * Math.sin((t - a) * 3.4)); });
  });
  add(t => { const q = eo5(seg(t, 0, 0.5)); o.style.transform = 'translateX(' + ((1 - q) * -1040) + 'px)'; });
}
const CRIM = '#841B33', CHAR = '#3A3A3A', RED = '#C8142F', PINK = '#E0124F';
const cover = (src, css, parent) => { need(src); return el(css + ';background:#26262a url(' + (src || '') + ') center 35%/cover no-repeat', parent); };

// ── chapter: the number drawn as a hollow outline, "Number Fourteen" dropping in letter by letter, a red rule, the item ──
function bChapter() {
  ground.style.display = 'none'; const num = str(S.numeral || S.n), odd = (parseInt(num, 10) || 1) % 2 === 1, base = odd ? 'linear-gradient(180deg,#050101 0%,#120304 45%,#3A0407 100%)' : 'linear-gradient(180deg,#171B1F,#23282D)'; document.body.style.background = odd ? '#120304' : '#1c2125'; el('position:absolute;inset:0;background:' + base); grain(0.06);
  const face = odd ? FT : FO, w8 = odd ? 400 : 600, sv = el('position:absolute;left:0;top:0;width:' + W + 'px;height:' + H + 'px', null, '<svg width="1920" height="1080"><text x="960" y="520" text-anchor="middle" font-family="TW Anton,Anton" font-size="500" letter-spacing="14" fill="none" stroke="' + (odd ? '#8C8482' : '#B4402F') + '" stroke-width="2.4" stroke-dasharray="1500" opacity=".62">' + esc(num) + '</text></svg>'), tx = sv.querySelector('text');
  const word = str(S.kicker) || ('Number ' + num), box = el('position:absolute;left:0;width:' + W + 'px;top:430px;text-align:center;white-space:nowrap;font:' + w8 + ' 190px/1.2 ' + face + ';color:#F3F0EB;text-shadow:0 8px 26px rgba(0,0,0,.55)'), b = el('display:inline-block', box, null, 'span'); b.textContent = word; shrink(b, 1560, 190, 90); const ww = wide(b), hh = tall(b); b.innerHTML = [...word].map(c => '<i style="display:inline-block;font-style:normal;white-space:pre">' + esc(c) + '</i>').join(''); const cs = [...b.children], ord = cs.map((_, i) => hsh(i, 31));
  const y = 430 + hh + 8, r = el('position:absolute;left:' + (W / 2 - ww / 2) + 'px;top:' + y + 'px;width:' + ww + 'px;height:5px;background:' + (odd ? '#C33A33' : '#D11F2E'));
  const sub = up(str(S.title).replace(/^(?:number|no\.?|#)\s*[\w-]+\s*[:.,\-–—]\s*/i, '')), s = el('position:absolute;left:210px;width:1500px;top:' + (y + 34) + 'px;text-align:center;text-wrap:balance;font:400 78px/1.25 ' + (odd ? FT : FO) + ';letter-spacing:' + (odd ? '.02em' : '.01em') + ';color:' + (odd ? '#D0423B' : '#B9BCBF')); s.textContent = sub; shrinkH(s, 200, 78, 44); const fs = s.style.fontSize; s.innerHTML = sub.split(' ').map(w => '<span style="display:inline-block;white-space:pre">' + [...w].map(c => '<i style="font-style:normal">' + esc(c) + '</i>').join('') + '</span>').join(' '); s.style.fontSize = fs; const sc = [...s.querySelectorAll('i')];
  add(t => { tx.setAttribute('stroke-dashoffset', 1500 * (1 - eio3(seg(t, 0.05, 1.5)))); cs.forEach((c, i) => { const a = 0.12 + ord[i] * 0.42, q = seg(t, a, a + 0.22); c.style.opacity = q; }); r.style.clipPath = 'inset(0 0 0 ' + ((1 - eo3(seg(t, 0.55, 1))) * 100) + '%)'; sc.forEach((c, i) => { c.style.opacity = seg(t, 0.7 + i * 0.025, 0.85 + i * 0.025); }); });
}
// ── price_line: the figure rolls in like a meter, the word beside it, over the dim, soft picture ──
function bPrice() {
  shot({ bright: 0.36, sat: 0.72, blur: 3 }); vignette(0.75); const fig = str(S.value || S.main), tail = str(S.tail || S.label), b = el('position:absolute;left:0;width:' + W + 'px;top:0;height:' + H + 'px;display:flex;align-items:center;justify-content:center;font:400 250px/1.3 ' + FT + ';color:#F1EEE9;white-space:pre'), i = el('display:flex', b); i.textContent = fig + (tail ? ' ' + tail : ''); const z = shrink(i, 1600, 250, 96); i.textContent = '';
  let d = 0; [...fig].forEach(c => { const o = el('position:relative;display:inline-block;height:1.3em;overflow:hidden', i, null, 'span'); if (!/\d/.test(c)) { o.textContent = c; add(t => { o.style.opacity = seg(t, 0, 0.2); }); return; } const n = +c, k = d++, col = el('position:absolute;left:0;top:0', o, null, 'span'), end = 0.95 + k * 0.28, turns = 8 + k * 5; const ghost = el('visibility:hidden', o, '0', 'span'); for (let j = 0; j <= turns; j++) el('display:block;height:1.3em', col, String((n - (turns - j) % 10 + 10) % 10), 'span'); add(t => { const q = eo3(seg(t, 0.02, end)); col.style.transform = 'translateY(' + (-q * turns * 1.3) + 'em)'; o.style.opacity = 0.55 + 0.45 * seg(t, end - 0.3, end); }); });
  if (tail) { const s = el('display:inline-block;margin-left:.28em', i, null, 'span'); s.textContent = tail; add(t => { const q = eo3(seg(t, 0.85, 1.35)); s.style.opacity = q; s.style.transform = 'translateY(' + ((1 - q) * 0.4) + 'em)'; }); } add(t => { i.style.transform = 'scale(' + (1 + 0.007 * t) + ')'; });
}
// ── stat_box: a figure on a black plate in the middle of the picture, what it is under it ──
function bStat() {
  shot({ bright: 0.86 }); const v = str(S.value || S.main), o = el('position:absolute;left:0;width:' + W + 'px;top:386px;display:flex;justify-content:center'), p = el('background:rgba(10,10,12,.92);border-radius:14px;padding:38px 66px 14px;overflow:hidden', o), m = el('font:400 160px/1.2 ' + FT + ';color:#F8F6F2;-webkit-text-stroke:4px #F8F6F2;white-space:nowrap', p); m.textContent = v; shrink(m, 1300, 160, 80);
  const s = el('position:absolute;left:0;width:' + W + 'px;top:640px;text-align:center;font:400 60px/1.2 ' + FT + ';color:#fff;letter-spacing:.02em;text-shadow:0 3px 10px rgba(0,0,0,.85)'); s.textContent = up(S.label || S.sub); add(t => { const q = eo3(seg(t, 0, 0.35)), k = eo5(seg(t, 0.28, 0.75)); p.style.opacity = q; m.style.transform = 'translateY(' + ((1 - k) * 110) + '%)'; s.style.opacity = seg(t, 0.8, 1.25); });
}
// ── graph_pair: two pictures inside dashed red frames on cream graph paper, the second sliding in on its words ──
function bPair() {
  gridPaper('#F1EDE1', '#8C897F', 67, 2.4); const ph = arr(S.item_photos), its = arr(S.items).slice(0, 2), at = times(2, 0.1, 1.3, 1.8), Z = [[70, 190, 890, 660], [1130, 130, 560, 760]];
  Z.forEach(([x, y, w, h], i) => { if (!ph[i]) return; const o = el('position:absolute;left:' + x + 'px;top:' + y + 'px;width:' + w + 'px;height:' + h + 'px'), im = cover(ph[i], 'position:absolute;inset:0', o); o.insertAdjacentHTML('beforeend', '<svg style="position:absolute;inset:-3px;width:' + (w + 6) + 'px;height:' + (h + 6) + 'px"><rect x="3" y="3" width="' + w + '" height="' + h + '" fill="none" stroke="#B3122E" stroke-width="5" stroke-dasharray="15 9"/></svg>'); const c = txt(its[i]); if (c) { const l = el('position:absolute;left:0;right:0;top:' + (h + 20) + 'px;text-align:center;font:400 46px/1.2 ' + FT + ';color:#1c1a18;white-space:nowrap', o), s = el('', l, null, 'span'); s.textContent = c; let z = 46; while (z > 28 && wide(s) > w + 40) { z -= 2; l.style.fontSize = z + 'px'; } } const rc = o.querySelector('rect');
    add(t => { const a = i ? at[1] : 0.05, q = eo5(seg(t, a, a + 0.6)); o.style.opacity = seg(t, a, a + 0.3); o.style.transform = 'translate(' + (i ? (1 - q) * -190 : (1 - q) * -120) + 'px,' + (i ? -2 : 2) * t + 'px)'; rc.setAttribute('stroke-dashoffset', -14 * t); }); });
}
// ── photo_caption: one picture in a thin white frame on black, its caption typed under it ──
function bCaption() {
  ground.style.display = 'none'; document.body.style.background = '#000'; const o = cover(S.photo || S.frame, 'position:absolute;left:400px;top:120px;width:1120px;height:724px;border:5px solid #F4F2EE'); const s = str(S.label || S.text), c = el('position:absolute;left:0;width:' + W + 'px;top:890px;text-align:center;font:400 70px/1.2 ' + FT + ';color:#F4F2EE;text-shadow:0 0 14px rgba(255,255,255,.35)'), i = el('display:inline-block;text-align:left;white-space:pre', c, null, 'span'); i.textContent = s; shrink(i, 1600, 70, 40); i.style.width = (wide(i) + 8) + 'px'; typeChars(i, s, 0.3, 24);
  add(t => { const q = eo3(seg(t, 0, 0.4)); o.style.opacity = q; o.style.transform = 'scale(' + (0.975 + 0.025 * q + 0.004 * t) + ')'; });
}
// ── split_list: the picture left of a white rule, a black linen board with a typed heading and red-dotted lines right ──
function bSplit() {
  const src = S.photo || S.frame || '', X = 922; need(src); ground.style.display = 'none'; document.body.style.background = '#131313'; const win = el('position:absolute;left:0;top:0;width:' + X + 'px;height:' + H + 'px;overflow:hidden'), im = cover(src, 'position:absolute;inset:0', win);
  const p = el('position:absolute;left:' + X + 'px;right:0;top:0;height:' + H + 'px;background-color:#131313;background-image:repeating-linear-gradient(90deg,rgba(255,255,255,.022) 0 2px,transparent 2px 7px),repeating-linear-gradient(0deg,rgba(255,255,255,.022) 0 2px,transparent 2px 9px)'), rule = el('position:absolute;left:' + (X - 3) + 'px;top:0;width:6px;height:' + H + 'px;background:#F4F2EE');
  const b = el('position:absolute;left:62px;right:50px;top:0;height:' + H + 'px;display:flex;flex-direction:column;justify-content:center', p), ti = str(S.title); if (ti) { const h = el('font:400 88px/1.14 ' + FT + ';color:#F7F5F1;text-shadow:0 0 16px rgba(255,255,255,.55);margin-bottom:38px', b); h.textContent = ti; shrinkH(h, 220, 88, 54); add(t => { const q = eo3(seg(t, 0.3, 0.7)); h.style.opacity = q; h.style.transform = 'translateY(' + ((1 - q) * 20) + 'px)'; }); }
  const its = arr(S.items).map(txt).filter(Boolean).slice(0, 6), at = times(its.length, 0.65, 1.3); let z = 52; const rows = its.map(s => { const r = el('position:relative;padding-left:22px;font:400 52px/1.28 ' + FL + ';color:#F1EEE9;margin-bottom:18px', b); r.textContent = s; return r; }); while (z > 36 && rows.reduce((a, r) => a + tall(r) + 18, 0) > 620) { z -= 2; rows.forEach(r => { r.style.fontSize = z + 'px'; }); }
  rows.forEach((r, i) => { const d = el('position:absolute;left:-6px;top:' + z * 0.18 + 'px;width:11px;height:11px;border-radius:50%;background:#E3262B', r); add(t => { const q = eo3(seg(t, at[i], at[i] + 0.4)); r.style.opacity = q; r.style.transform = 'translateX(' + ((1 - q) * 36) + 'px)'; }); });
  add(t => { im.style.transform = 'scale(' + (1.03 + 0.009 * t) + ')'; const q = eo5(seg(t, 0, 0.5)); p.style.transform = 'translateX(' + ((1 - q) * (W - X)) + 'px)'; rule.style.transform = 'translateX(' + ((1 - q) * (W - X)) + 'px)'; win.style.width = lerp(W, X, q) + 'px'; });
}
// ── split_circles: a crimson half and a charcoal half, a round picture on each ──
function bCircles() {
  ground.style.display = 'none'; document.body.style.background = CHAR; const ph = arr(S.item_photos), its = arr(S.items).slice(0, 2), at = times(2, 0.1, 1.2, 1.5); el('position:absolute;left:960px;top:0;width:960px;height:' + H + 'px;background:' + CHAR); const l = el('position:absolute;left:0;top:0;width:960px;height:' + H + 'px;background:' + CRIM); add(t => { l.style.clipPath = 'inset(0 0 ' + ((1 - eo5(seg(t, 0, 0.45))) * 100) + '% 0)'; });
  [0, 1].forEach(i => { if (!ph[i]) return; const c = txt(its[i]), o = cover(ph[i], 'position:absolute;left:' + (i * 960 + 190) + 'px;top:' + (c ? 170 : 250) + 'px;width:580px;height:580px;border-radius:50%;box-shadow:0 18px 40px rgba(0,0,0,.45)'), a = i ? at[1] : 0.15; let s = null; if (c) { s = el('position:absolute;left:' + (i * 960 + 40) + 'px;width:880px;top:816px;text-align:center;font:400 64px/1.2 ' + FT + ';color:#F5F2ED'); s.textContent = c; shrinkH(s, 170, 64, 40); } add(t => { const q = eback(seg(t, a, a + 0.5)); o.style.transform = 'scale(' + Math.max(0, q) * (1 + 0.005 * t) + ')'; if (s) s.style.opacity = seg(t, a + 0.35, a + 0.75); }); });
}
// ── callout_shot: the picture small and tilted in a dark room, two or three notes led out of it in pink ──
function bCallShot() {
  ground.style.display = 'none'; document.body.style.background = '#121212'; el('position:absolute;inset:0;background:radial-gradient(ellipse 70% 70% at 50% 46%,#232323,#0d0d0d)'); const its = arr(S.items).map(txt).filter(Boolean).slice(0, 3), n = its.length, at = times(n, 0.5, 1.2, 0.9), w = 760, h = 500, o = cover(S.photo || S.frame, 'position:absolute;left:' + (W - w) / 2 + 'px;top:' + (n > 2 ? 260 : 320) + 'px;width:' + w + 'px;height:' + h + 'px;outline:4px solid ' + PINK + ';box-shadow:0 30px 70px rgba(0,0,0,.7)'), T0 = n > 2 ? 260 : 320, B = T0 + h;
  add(t => { const q = eo5(seg(t, 0, 0.6)); o.style.transform = 'perspective(1400px) rotateY(' + (-13 * q + 3.2 * t) + 'deg) rotateX(' + (5 - 0.8 * t) + 'deg) scale(' + (0.7 + 0.3 * q) + ')'; o.style.opacity = seg(t, 0, 0.3); });
  const Q = [[[600, T0 - 10], [480, T0 - 100], [250, T0 - 100]], [[1320, T0 - 10], [1440, T0 - 100], [1670, T0 - 100]], [[960, B + 12], [960, B + 96], [900, B + 130]]], sv = el('position:absolute;inset:0', null, '<svg width="1920" height="1080"></svg>').firstChild;
  its.forEach((s, i) => { const p = Q[i], L = p.slice(1).reduce((a, q, k) => a + Math.hypot(q[0] - p[k][0], q[1] - p[k][1]), 0), e = document.createElementNS('http://www.w3.org/2000/svg', 'polyline'); e.setAttribute('points', p.map(q => q.join(',')).join(' ')); e.setAttribute('fill', 'none'); e.setAttribute('stroke', PINK); e.setAttribute('stroke-width', '6'); e.setAttribute('stroke-dasharray', L); sv.appendChild(e); const x = i === 2 ? 560 : i ? 1290 : 120, d = el('position:absolute;left:' + x + 'px;width:' + (i === 2 ? 800 : 510) + 'px;' + (i === 2 ? 'top:' + (B + 140) + 'px;text-align:center' : 'bottom:' + (H - T0 + 112) + 'px;text-align:' + (i ? 'right' : 'left')) + ';font:700 46px/1.2 ' + FM + ';color:#FAF7F5;text-shadow:0 0 14px rgba(224,18,79,.75)'); d.textContent = s; shrinkH(d, 170, 46, 32); add(t => { e.setAttribute('stroke-dashoffset', L * (1 - eo3(seg(t, at[i], at[i] + 0.4)))); d.style.opacity = seg(t, at[i] + 0.25, at[i] + 0.6); }); });
}
// ── callout_item: the thing itself cut out on a maroon glow, its ghost behind it, boxed notes wired to it ──
function bCallItem() {
  ground.style.display = 'none'; document.body.style.background = '#0a0203'; el('position:absolute;inset:0;background:radial-gradient(ellipse 72% 70% at 50% 50%,#2A060C 0,#130307 52%,#050102 100%)'); const src = S.cut || ''; need(src || S.photo); if (src) { const gh = el('position:absolute;left:160px;top:60px;width:1600px;height:960px;background:url(' + src + ') center/contain no-repeat;opacity:.16;filter:saturate(.4)'); add(t => { gh.style.transform = 'scale(' + (1.08 + 0.012 * t) + ')'; }); }
  const o = src ? el('position:absolute;left:330px;top:200px;width:1260px;height:680px;background:url(' + src + ') center/contain no-repeat;filter:drop-shadow(0 30px 34px rgba(0,0,0,.75))') : cover(S.photo, 'position:absolute;left:470px;top:230px;width:980px;height:620px;box-shadow:0 30px 60px rgba(0,0,0,.7)'); add(t => { const q = eo5(seg(t, 0, 0.6)); o.style.opacity = seg(t, 0, 0.25); o.style.transform = 'translateX(' + ((1 - q) * 260) + 'px) scale(' + (1 + 0.007 * t) + ')'; });
  const lab = arr(S.items).map(txt).slice(0, 4), pts = arr(S.points), B0 = src ? [330, 200, 1260, 680] : [470, 230, 980, 620], slot = [[560, 110, 0, 0], [1390, 120, 1, 0], [520, 950, 0, 1], [1360, 950, 1, 1]], sv = el('position:absolute;inset:0', null, '<svg width="1920" height="1080"></svg>').firstChild, at = times(lab.length, 0.55, 1.2, 0.9);
  WAIT.push(need(src || S.photo).then(sz => { const [bx0, by0, bw, bh] = B0, [iw, ih] = sz || [bw, bh], k = (src ? Math.min : Math.max)(bw / iw, bh / ih), ox = bx0 + (bw - iw * k) / 2, oy = by0 + (bh - ih * k) / 2, free = slot.slice();
    lab.forEach((s, i) => { const p = pts[i]; if (!p || !s) return; const px = clamp(ox + p[0] * iw * k, bx0, bx0 + bw), py = clamp(oy + p[1] * ih * k, by0, by0 + bh); free.sort((a, b) => (Math.abs(a[0] - px) + Math.abs(a[1] - py)) - (Math.abs(b[0] - px) + Math.abs(b[1] - py))); const [bx, by, rt] = free.shift(), g = document.createElementNS('http://www.w3.org/2000/svg', 'g'), L = Math.abs(px - bx) + Math.abs(py - by); g.innerHTML = '<polyline points="' + bx + ',' + by + ' ' + px + ',' + by + ' ' + px + ',' + py + '" fill="none" stroke="#F4737C" stroke-width="4" stroke-dasharray="' + L + '"/><circle cx="' + px + '" cy="' + py + '" r="9" fill="#FF98A0"/>'; sv.appendChild(g);
      const w = el('position:absolute;top:' + (by - 48) + 'px;' + (rt ? 'left:' + (bx - 10) : 'right:' + (W - bx - 10)) + 'px;background:#080607;border:3px solid #8E8A89;border-radius:16px;padding:16px 34px;font:700 50px/1.2 ' + FM + ';color:#FF3346;white-space:nowrap;text-shadow:0 0 12px rgba(255,40,60,.35)'); w.textContent = s; shrink(w, rt ? W - bx - 30 : bx - 30, 50, 30); const pl = g.firstChild, c = g.lastChild; add(t => { const a = at[i], q = eo3(seg(t, a, a + 0.25)); w.style.opacity = q; w.style.transform = 'scale(' + (0.86 + 0.14 * q) + ')'; pl.setAttribute('stroke-dashoffset', L * (1 - eo3(seg(t, a + 0.1, a + 0.5)))); c.setAttribute('opacity', seg(t, a + 0.42, a + 0.55)); }); }); }));
}
// ── year_dial: the years run back under a white dot on a thin line ──
function bDial() {
  shot({ bright: 0.42, sat: 0.75 }); vignette(0.7); const y = parseInt(str(S.year || S.value), 10) || 1980, from = parseInt(str(S.from), 10) || 2026, ln = el('position:absolute;left:360px;top:488px;width:1200px;height:3px;background:linear-gradient(90deg,transparent,#fff 30%,#fff 70%,transparent)'), d = el('position:absolute;left:936px;top:466px;width:48px;height:48px;border-radius:50%;background:#fff;border:7px solid rgba(255,255,255,.35);background-clip:padding-box;box-shadow:0 0 22px rgba(255,255,255,.6)'), v = el('position:absolute;left:0;width:' + W + 'px;top:536px;text-align:center;font:700 118px/1.2 ' + FM + ';color:#fff;text-shadow:0 5px 20px rgba(0,0,0,.6)'), s = str(S.label), l = s ? el('position:absolute;left:0;width:' + W + 'px;top:692px;text-align:center;font:400 54px/1.2 ' + FT + ';color:#E9E5DF') : null; if (l) l.textContent = s;
  add(t => { const q = eio3(seg(t, 0.15, 1.55)); v.textContent = String(Math.round(lerp(from, y, q))); ln.style.transform = 'scaleX(' + eo3(seg(t, 0, 0.5)) + ')'; d.style.transform = 'scale(' + eback(seg(t, 0.05, 0.4)) * (1 + 0.1 * Math.sin(t * 4) * (q < 1 ? 1 : 0.4)) + ')'; if (l) l.style.opacity = seg(t, 1.5, 1.95); });
}
// ── versus: then against now — two rounded pictures, black against oxblood, a spaced caption under each ──
function bVersus() {
  ground.style.display = 'none'; document.body.style.background = '#0b0707'; el('position:absolute;left:0;top:0;width:960px;height:' + H + 'px;background:radial-gradient(ellipse 80% 70% at 50% 45%,#1C1212,#070505)'); const r = el('position:absolute;left:960px;top:0;width:960px;height:' + H + 'px;background:radial-gradient(ellipse 80% 70% at 50% 45%,#5A0B18,#320610)'), ph = arr(S.item_photos), its = arr(S.items).slice(0, 2), at = times(2, 0.1, 1.2, 1.3); add(t => { r.style.transform = 'translateX(' + ((1 - eo5(seg(t, 0.1, 0.6))) * 960) + 'px)'; });
  [0, 1].forEach(i => { if (!ph[i]) return; const o = cover(ph[i], 'position:absolute;left:' + (i ? 1080 : 180) + 'px;top:214px;width:660px;height:480px;border-radius:30px;box-shadow:0 24px 50px rgba(0,0,0,.5)'), s = el('position:absolute;left:' + (i * 960 + 50) + 'px;width:860px;top:768px;text-align:center;font:500 48px/1.3 ' + FM + ';letter-spacing:.07em;color:#EFEBE6'), a = i ? at[1] : 0.1; s.textContent = up(txt(its[i])); shrinkH(s, 140, 48, 32); add(t => { const q = eo5(seg(t, a, a + 0.55)); o.style.opacity = seg(t, a, a + 0.2); o.style.transform = 'scale(' + ((0.12 + 0.88 * q) * (1 + 0.005 * t)) + ')'; s.style.opacity = seg(t, a + 0.4, a + 0.8); }); });
}
// ── card_slide: rounded pictures travelling over white graph paper, one after the other ──
function bSlide() {
  gridPaper('#E9E9E9', '#A6A6A6', 66, 2); const ph = arr(S.item_photos).filter(Boolean).slice(0, 4), n = ph.length, its = arr(S.items), at = times(n, 0.1, 1.2, 1.8), w = 1660, g = 180, row = el('position:absolute;left:0;top:0;width:0;height:0');
  ph.forEach((s, i) => { const c = txt(its[i]); cover(s, 'position:absolute;left:' + (i * (w + g) + (W - w) / 2) + 'px;top:' + (c ? 70 : 118) + 'px;width:' + w + 'px;height:844px;border-radius:64px;box-shadow:0 16px 34px rgba(0,0,0,.45)', row); if (c) { const l = el('position:absolute;left:' + (i * (w + g)) + 'px;width:' + W + 'px;top:944px;text-align:center;font:400 62px/1.2 ' + FT + ';color:#1b1b1c', row); l.textContent = c; } });
  add(t => { let f = -0.35 * (1 - eo5(seg(t, 0, 0.6))); for (let i = 1; i < n; i++) f += eio3(seg(t, at[i] - 0.5, at[i] + 0.2)); row.style.transform = 'translateX(' + (-f * (w + g) - 5 * t) + 'px)'; });
}
// ── year_ruler: dotted paper, a ruler of years that slides to the one named, the thing itself above it on a red plate ──
function bRuler() {
  ground.style.display = 'none'; document.body.style.background = '#EFEFEF'; el('position:absolute;inset:0;background-color:#F0F0EF;background-image:radial-gradient(circle,#8d8d8d 0 2.2px,transparent 2.6px);background-size:34px 34px'); el('position:absolute;inset:0;background:radial-gradient(ellipse 40% 60% at 20% 40%,rgba(0,0,0,.05),transparent),radial-gradient(ellipse 34% 60% at 80% 70%,rgba(0,0,0,.05),transparent)');
  const y = parseInt(str(S.year), 10) || 1985, from = parseInt(str(S.from), 10) || (y - 5), ST = 276, Y = 624, row = el('position:absolute;left:960px;top:0;width:0;height:0'); el('position:absolute;left:0;top:' + Y + 'px;width:' + W + 'px;height:6px;background:#141414'); const lo = Math.min(y, from) - 6, hi = Math.max(y, from) + 6, T = [];
  for (let k = lo; k <= hi; k++) { const x = (k - y) * ST; el('position:absolute;left:' + (x - 2) + 'px;top:' + (Y - 36) + 'px;width:4px;height:38px;background:#141414', row); el('position:absolute;left:' + (x + ST / 2 - 2) + 'px;top:' + (Y - 22) + 'px;width:4px;height:24px;background:#141414', row); const n = el('position:absolute;left:' + (x - 130) + 'px;width:260px;top:' + (Y + 28) + 'px;text-align:center;font:400 62px/1.2 ' + FM + ';color:#8b8b8b', row); n.textContent = k; T.push([k, n]); }
  const d = el('position:absolute;left:912px;top:' + (Y + 128) + 'px;width:96px;height:96px', null, '<svg width="96" height="96"><path d="M48 0 L94 52 L48 92 L2 52 Z" fill="' + RED + '"/></svg>'), src = S.cut || S.photo || ''; need(src); const im = S.cut ? el('position:absolute;left:560px;top:40px;width:800px;height:440px;background:url(' + src + ') 50% 100%/contain no-repeat') : el('position:absolute;left:680px;top:50px;width:560px;height:420px;background:url(' + src + ') center/cover no-repeat;border:10px solid #fff;box-shadow:0 12px 26px rgba(0,0,0,.3)');
  const b = el('position:absolute;left:0;width:' + W + 'px;top:494px;display:flex;justify-content:center'), p = el('background:#B80A2E;border-radius:34px;padding:12px 44px;font:700 42px/1.1 ' + FM + ';color:#FFF3F3;letter-spacing:.02em;white-space:nowrap', b); p.textContent = up(S.label); shrink(p, 1200, 42, 28);
  add(t => { const q = eio3(seg(t, 0.05, 1.05)), c = lerp(from, y, q); row.style.transform = 'translateX(' + ((y - c) * ST - 1.5 * t) + 'px)'; T.forEach(([k, n]) => { n.style.color = k === y && q > 0.97 ? '#111' : '#8b8b8b'; }); d.style.transform = 'scale(' + eback(seg(t, 0.95, 1.3)) + ')'; const r = eo5(seg(t, 1.05, 1.6)); im.style.opacity = seg(t, 1.05, 1.25); im.style.transform = 'translateY(' + ((1 - r) * 90) + 'px)'; p.style.clipPath = 'inset(0 ' + ((1 - eo3(seg(t, 1.3, 1.75))) * 50) + '% round 34px)'; p.style.opacity = t > 1.3 ? 1 : 0; });
}
// ── cost_slip: what it came to, line by line, on a cream slip in the corner of the picture ──
function bSlip() {
  shot({ src: S.photo || S.frame, bright: 0.92 }); const its = arr(S.items).slice(0, 5), n = its.length, at = times(n, 0.45, 1.6, 1), o = el('position:absolute;right:110px;bottom:110px;min-width:620px;max-width:1000px;background:#F2EEE3;box-shadow:0 18px 44px rgba(0,0,0,.45);padding:40px 46px 36px'); const row = (a, b, big) => { const r = el('display:flex;justify-content:space-between;gap:60px;font:' + (big ? 800 : 500) + ' ' + (big ? 56 : 46) + 'px/1.4 ' + FM + ';color:#141414;white-space:nowrap', o); el('', r, esc(a)); el('font-weight:800', r, esc(b)); return r; };
  const R = its.map(i => row(str(i.label || i.text), str(i.show || i.value))), ln = el('height:4px;background:#141414;margin:18px 0 14px;transform-origin:0 50%', o), tot = row(str(S.total_label) || 'Total', str(S.total), 1); while (o.scrollWidth > 1000) { [...R, tot].forEach(r => { r.style.fontSize = (parseFloat(r.style.fontSize) - 2) + 'px'; }); if (parseFloat(tot.style.fontSize) < 34) break; }
  const e = Math.min(D - 1.3, Math.max((n ? at[n - 1] : 0.4) + 0.8, D - 3.2)); add(t => { const q = eo5(seg(t, 0, 0.5)); o.style.transform = 'translateY(' + ((1 - q) * 520) + 'px)'; R.forEach((r, i) => { r.style.opacity = seg(t, at[i], at[i] + 0.3); }); ln.style.transform = 'scaleX(' + eo3(seg(t, e - 0.4, e)) + ')'; tot.style.opacity = seg(t, e, e + 0.3); });
}
// ── pointer_tag: one black label led out of a point in the picture ──
function bTag() {
  shot({ bright: 0.95 }); const P0 = arr(S.points)[0] || [0.42, 0.56], flip = P0[0] > 0.56 ? -1 : 1, px = clamp(P0[0], 0.05, 0.95) * W, py = clamp(P0[1], 0.08, 0.95) * H, bx = px + 110 * flip, by = py > 340 ? py - 240 : py + 240, ex = bx + 170 * flip, L = Math.hypot(bx - px, by - py) + 220, sv = el('position:absolute;inset:0', null, '<svg width="1920" height="1080"><polyline points="' + px + ',' + py + ' ' + bx + ',' + by + ' ' + ex + ',' + by + '" fill="none" stroke="#fff" stroke-width="8" stroke-linejoin="round" stroke-dasharray="' + L + '"/><circle cx="' + px + '" cy="' + py + '" r="16" fill="#fff"/><circle cx="' + ex + '" cy="' + by + '" r="14" fill="#fff"/></svg>'), P_ = sv.querySelector('polyline'), C = sv.querySelectorAll('circle'), w = el('position:absolute;' + (flip > 0 ? 'left:' + (ex + 24) : 'right:' + (W - ex + 24)) + 'px;top:' + (by - 48) + 'px;background:#141417;padding:24px 34px 12px;font:400 60px/1.1 ' + FT + ';color:#fff;white-space:nowrap'); w.textContent = up(S.label || S.text); shrink(w, flip > 0 ? W - ex - 70 : ex - 70, 60, 34);
  add(t => { C[0].setAttribute('r', 16 * eback(seg(t, 0.1, 0.35))); P_.setAttribute('stroke-dashoffset', L * (1 - eo3(seg(t, 0.25, 0.65)))); C[1].setAttribute('r', 14 * seg(t, 0.6, 0.7)); w.style.clipPath = 'inset(0 ' + ((1 - eo3(seg(t, 0.62, 0.95))) * 100) + '% 0 0)'; });
}
function bLabel() { shot({ bright: 0.96 }); vignette(0.3); paperLabel(up(S.label || S.text), 80, /t/.test(str(S.pos)) ? 80 : 900); }
// ── old_ad: a catalogue page, an advert, a brochure, whole, on a white desk ──
function bAd() {
  ground.style.display = 'none'; document.body.style.background = '#fff'; el('position:absolute;inset:0;background:radial-gradient(ellipse 80% 80% at 50% 45%,#fff,#E9E9EA)'); const im = el('position:absolute;background:#fff;border:12px solid #fff;box-shadow:0 12px 40px rgba(0,0,0,.45)', null, null, 'img'); im.src = S.photo || ''; WAIT.push(new Promise(r => { const go = () => { const a = (im.naturalWidth || 3) / (im.naturalHeight || 4), h = Math.min(990, 1640 / a), w = h * a; im.style.width = w + 'px'; im.style.height = h + 'px'; im.style.left = (W - w) / 2 + 'px'; im.style.top = (H - h) / 2 + 'px'; r(); }; if (im.complete && im.naturalWidth) go(); else im.onload = im.onerror = go; }));
  add(t => { const q = eo5(seg(t, 0, 0.55)); im.style.opacity = seg(t, 0, 0.2); im.style.transform = 'translateY(' + ((1 - q) * 140) + 'px) scale(' + (1 + 0.007 * t) + ')'; });
}
const TYPES = { chapter: bChapter, price_line: bPrice, stat_box: bStat, graph_pair: bPair, photo_caption: bCaption, split_list: bSplit, split_circles: bCircles, money_card: () => money('#A9CBEA', '#10243A', 3, true), callout_shot: bCallShot, callout_item: bCallItem, year_dial: bDial, versus: bVersus, card_slide: bSlide, year_ruler: bRuler, cost_slip: bSlip, pointer_tag: bTag, paper_label: bLabel, old_ad: bAd };
const PHOTO_ITEMS = ['evidence_wall', 'photo_reel', 'graph_pair', 'split_circles', 'versus', 'card_slide'];
function build() {
  if (PHOTO_ITEMS.includes(S.type)) { const ph = arr(S.item_photos), k = arr(S.items).map((_, i) => i).filter(i => ph[i]), at = arr(S.item_at); if (k.length < arr(S.items).length) { const its = arr(S.items); S.items = k.map(i => its[i]); S.item_photos = k.map(i => ph[i]); S.item_at = at.length === its.length ? k.map(i => at[i]) : []; } }
  (TYPES[S.type] || bCaption)(); window.__wait = Promise.all(WAIT); }
function frame(t) { for (const f of A) f(t); }
