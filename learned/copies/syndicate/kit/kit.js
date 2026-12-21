/* copy_syndicate — hand-built from frames, 2026-12-17. SYNDICATE (2026-12-17): built from the study of one organised-crime channel: its clock, evidence wall, name cards, typed lines, cuts and light leaks. Its look, never its name, words or footage. */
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
const RED = '#C3142D', PAPER = '#EFEAE0', BW = 'grayscale(1) contrast(1.12)';
const GLOW = '0 0 16px rgba(255,255,255,.42),0 0 3px rgba(255,255,255,.5)';

// ── chapter: typewriter title over a close black-and-white face or place, the wave paper showing at the edges ──
function bChapter() {
  waves(); const src = S.frame || S.ground || ''; need(src);
  if (src) { const m = el('position:absolute;inset:0;-webkit-mask-image:linear-gradient(90deg,transparent 0,#000 17%,#000 83%,transparent 100%);mask-image:linear-gradient(90deg,transparent 0,#000 17%,#000 83%,transparent 100%)'); const g = el('position:absolute;inset:-40px;background:url(' + src + ') center/cover no-repeat;filter:' + BW + ' brightness(.42) blur(3px)', m); add(t => { g.style.transform = 'scale(' + (1.12 + 0.009 * t) + ')'; }); }
  vignette(0.5); const s = str(S.title), box = el('position:absolute;left:170px;width:1580px;top:0;height:' + H + 'px;display:flex;align-items:center;justify-content:center'), b = el('text-align:center;text-wrap:balance;font:400 156px/1.36 ' + FT + ';color:#F4F2EE;text-shadow:0 6px 20px rgba(0,0,0,.6)', box), ws = s.split(/\s+/).filter(Boolean);
  b.textContent = s; shrinkH(b, 660, 156, 72); while (b.scrollWidth > 1590) { b.style.fontSize = (parseFloat(b.style.fontSize) - 4) + 'px'; } b.textContent = ''; typeWords(b, s, ws.map((_, i) => 0.22 + i * 0.2)); add(t => { b.style.transform = 'scale(' + (1 + 0.006 * t) + ')'; });
}
// ── clock_tag: the hour of the day on a striped red plate, the place on a black strip under it ──
function bClock() {
  shot({ bright: 0.84, sat: 0.94 }); vignette(0.62); const left = /left|tl/.test(str(S.pos)), w = 506, x = left ? 32 : (W - w) / 2;
  const o = el('position:absolute;left:' + x + 'px;top:54px;width:' + w + 'px'), r = el('position:relative;height:112px;border-radius:12px;background:repeating-linear-gradient(135deg,#CC1F35 0 9px,#B5182C 9px 18px);box-shadow:0 10px 24px rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center;font:400 92px/1 ' + FT + ';color:#12090B;padding-top:14px;-webkit-text-stroke:1.5px #12090B', o);
  const v = str(S.time || S.text); r.innerHTML = [...v].map(c => '<span style="display:inline-block;min-width:' + (/\d/.test(c) ? 50 : 22) + 'px;text-align:center">' + esc(c) + '</span>').join(''); while ([...r.children].reduce((a, c) => a + wide(c), 0) > w - 40 && parseFloat(r.style.fontSize) > 40) { r.style.fontSize = (parseFloat(r.style.fontSize) - 4) + 'px'; [...r.children].forEach(c => { c.style.minWidth = '0'; }); }
  const cs = [...r.children]; add(t => { cs.forEach((c, i) => { if (/\d/.test(v[i])) c.textContent = t < 0.5 + i * 0.12 ? String(Math.floor(hsh(Math.floor(t * 18), i) * 10)) : v[i]; }); const q = eback(seg(t, 0.05, 0.42)); o.style.transform = 'translateY(' + ((1 - q) * -190) + 'px)'; });
  const pl = up(S.place || S.sub); if (pl) { const k = el('position:relative;margin:-4px auto 0;width:max-content;max-width:900px;background:#0A0A0B;border-radius:0 0 10px 10px;padding:15px 30px 10px;font:400 34px/1.1 ' + FT + ';color:#F3F0EA;letter-spacing:.02em;white-space:nowrap', o); k.textContent = pl; shrink(k, 620, 34, 22); if (wide(k) > w) k.style.marginLeft = left ? '0' : (w - wide(k)) / 2 + 'px'; add(t => { const q = eo3(seg(t, 0.4, 0.75)); k.style.clipPath = 'inset(0 0 ' + ((1 - q) * 100) + '% 0)'; k.style.transform = 'translateY(' + ((1 - q) * -30) + 'px)'; }); }
}
// ── typed_line: the narrator's own sentence typed as he says it, on the wave paper ──
function bTyped() {
  waves(); const s = str(S.text), ws = s.split(/\s+/).filter(Boolean), box = el('position:absolute;left:210px;width:1500px;top:0;height:' + H + 'px;display:flex;align-items:center;justify-content:center'), b = el('text-align:center;text-wrap:balance;font:400 88px/1.52 ' + FT + ';color:#F6F5F2;text-shadow:' + GLOW, box);
  b.textContent = s; shrinkH(b, 800, 88, 50); b.textContent = ''; typeWords(b, s, wordTimes(ws.length, 0.15, 1.2));
}
// ── key_line: the thesis in white, its key words in red boxes, over the dimmed picture ──
function bKey() {
  shot({ bright: 0.36, sat: 0.8 }); const low = /b|low/.test(str(S.pos) || (hsh(3, 4) > 0.5 ? 'bl' : 'tl')), s = str(S.text), marks = arr(S.marks).map(str).filter(Boolean), parts = []; let rest = s;
  for (; rest;) { let best = null; for (const m of marks) { const i = rest.toLowerCase().indexOf(m.toLowerCase()); if (i >= 0 && (!best || i < best[0])) best = [i, m.length]; } if (!best) { parts.push([rest, 0]); break; } if (best[0]) parts.push([rest.slice(0, best[0]), 0]); parts.push([rest.slice(best[0], best[0] + best[1]), 1]); rest = rest.slice(best[0] + best[1]); }
  const gp = el('position:absolute;left:60px;width:760px;height:420px;' + (low ? 'bottom:60px' : 'top:60px') + ';background-image:linear-gradient(90deg,rgba(255,255,255,.16) 0 1px,transparent 1px),linear-gradient(0deg,rgba(255,255,255,.16) 0 1px,transparent 1px);background-size:22px 22px;-webkit-mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000,transparent);mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000,transparent)'); add(t => { gp.style.opacity = 0.8 * seg(t, 0.6, 1.4); });
  const b = el('position:absolute;left:76px;width:1240px;' + (low ? 'bottom:96px' : 'top:92px') + ';font:600 84px/1.62 ' + FO + ';color:#FAF8F4;text-shadow:0 4px 14px rgba(0,0,0,.65)'), all = []; let size = 84;
  const fill = () => { b.innerHTML = ''; all.length = 0; b.style.fontSize = size + 'px'; parts.forEach(([p, m]) => { const ws = p.split(/(\s+)/).filter(x => x !== ''); if (m) { const h = el('position:relative;display:inline-block;padding:0 .2em;margin:0 .04em;white-space:nowrap', b, null, 'span'), bg = el('position:absolute;inset:.2em 0 .16em 0;background:' + RED + ';transform-origin:0 50%', h, null, 'span'), tx = el('position:relative;font:italic 700 .93em/1.3 ' + FI + ';color:#130609;text-shadow:none', h, null, 'span'); tx.textContent = p; all.push([h, bg, p.split(/\s+/).length]); } else ws.forEach(w => { if (!w.trim()) { b.appendChild(document.createTextNode(" ")); return; } const e = el('display:inline-block;white-space:pre', b, null, 'span'); e.textContent = w; if (w.trim()) all.push([e, null, 1]); }); }); };
  fill(); while (size > 50 && (tall(b) > 560 || b.scrollWidth > 1250)) { size -= 4; fill(); }
  const n = all.reduce((a, x) => a + x[2], 0), at = wordTimes(n, 0.2, 1.3); let k = 0; all.forEach(([e, bg, c]) => { const a = at[k]; k += c; add(t => { if (bg) { const q = eo3(seg(t, a, a + 0.34)); e.style.clipPath = 'inset(-10px ' + ((1 - q) * 100) + '% -10px -4px)'; } else e.style.opacity = seg(t, a, a + 0.14); }); });
}
// ── name_card: a real person cut out in black and white before a red disc, the role, then the name typed in red ──
function bName() {
  ground.style.display = 'none'; document.body.style.background = '#232324'; const gl = el('position:absolute;inset:0;background:radial-gradient(circle at 12% 64%,rgba(196,20,45,.5) 0,rgba(196,20,45,.12) 34%,rgba(0,0,0,0) 56%)'), disc = el('position:absolute;left:-130px;top:430px;width:700px;height:700px;border-radius:50%;background:' + RED);
  add(t => { const q = eback(seg(t, 0, 0.5)); disc.style.transform = 'scale(' + q * (1 + 0.005 * t) + ')'; gl.style.opacity = seg(t, 0.5, 1.4); });
  const src = S.cut || S.photo || ''; need(src); const p = S.cut ? el('position:absolute;left:0;top:70px;width:820px;height:1010px;background:url(' + src + ') 30% 100%/contain no-repeat;filter:' + BW + ' drop-shadow(10px 4px 14px rgba(0,0,0,.45));transform-origin:30% 100%') : el('position:absolute;left:96px;top:150px;width:620px;height:780px;background:url(' + src + ') 50% 22%/cover no-repeat;filter:' + BW + ';box-shadow:0 18px 50px rgba(0,0,0,.6);border:14px solid #EDE8DD');
  add(t => { const q = eo5(seg(t, 0.1, 0.62)); p.style.opacity = seg(t, 0.1, 0.25); p.style.transform = 'translateX(' + ((1 - q) * -260) + 'px) scale(' + (1 + 0.007 * t) + ')'; });
  const role = up(S.role || S.sub), nm = up(S.name || S.title), b = el('position:absolute;left:870px;width:980px;top:0;height:' + H + 'px;display:flex;flex-direction:column;justify-content:center');
  const r = el('font:400 50px/1.3 ' + FL + ';letter-spacing:.05em;color:#B9B6B1;margin-bottom:26px', b); r.textContent = role; add(t => { r.style.opacity = seg(t, 0.95, 1.5); });
  const n = el('font:400 128px/1.1 ' + FT + ';color:#D2203A;word-spacing:100vw', b); n.textContent = nm; let s = 128; while (s > 60 && n.scrollWidth > 985) { s -= 4; n.style.fontSize = s + 'px'; } const hh = tall(n); n.style.minHeight = hh + 'px'; n.style.wordSpacing = 'normal'; const ws = nm.split(/\s+/); n.innerHTML = ''; let c = 0;
  ws.forEach(w => { const l = el('', n); [...w].forEach(ch => { const i = el('', l, null, 'span'), a = 0.6 + c++ * 0.055; i.textContent = ch; add(t => { i.style.opacity = t < a ? 0 : 0.35 + 0.65 * seg(t, a, a + 0.2); }); }); });
}
// ── evidence_wall: prints on a dark wall, a red pin in each, red thread from one to the next; the camera follows the thread ──
function bWall() {
  ground.style.display = 'none'; document.body.style.background = '#33373A'; const its = arr(S.items).slice(0, 4), ph = arr(S.item_photos), n = its.length, at = times(n, 0.35, 1.8, 2);
  const [tx, x] = canvas('position:absolute;left:0;top:0', null, W, H); x.fillStyle = '#34383B'; x.fillRect(0, 0, W, H); for (let i = 0; i < 900; i++) { x.fillStyle = 'rgba(' + (hsh(i, 1) > 0.5 ? '10,12,14' : '86,92,96') + ',' + (0.05 + hsh(i, 2) * 0.12) + ')'; x.beginPath(); x.ellipse(hsh(i, 3) * W, hsh(i, 4) * H, 4 + hsh(i, 5) * 22, 3 + hsh(i, 6) * 9, hsh(i, 7) * 3, 0, 7); x.fill(); }
  const world = el('position:absolute;left:0;top:0;width:0;height:0;transform-origin:0 0'), P_ = [[0, 0], [1240, 330], [2420, -110], [3560, 300]], pins = [];
  const sv = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); sv.setAttribute('style', 'position:absolute;left:-2000px;top:-2000px;width:9000px;height:5000px;overflow:visible;pointer-events:none');
  its.forEach((it, i) => { const [cx, cy] = P_[i], w = 900, h = 660, cap = txt(it), rot = (hsh(i, 9) - 0.5) * 5, o = el('position:absolute;left:' + (cx - w / 2) + 'px;top:' + (cy - h / 2) + 'px;width:' + w + 'px;height:' + h + 'px;background:#7A8085;box-shadow:14px 18px 34px rgba(0,0,0,.6);transform:rotate(' + rot + 'deg)', world); need(ph[i]);
    el('position:absolute;left:26px;top:26px;right:26px;bottom:' + (cap ? 104 : 34) + 'px;background:#222 url(' + (ph[i] || '') + ') center 30%/cover no-repeat;filter:saturate(.82) contrast(1.05)', o); if (cap) { const c = el('position:absolute;left:26px;right:26px;bottom:16px;text-align:center;font:400 56px/1.2 ' + FT + ';color:#131415;white-space:nowrap', o); const s_ = el('', c, null, 'span'); s_.textContent = cap; let z = 56; while (z > 30 && wide(s_) > 830) { z -= 2; c.style.fontSize = z + 'px'; } }
    pins.push([cx + (hsh(i, 8) - 0.5) * 180, cy - h / 2 - 2]); });
  world.appendChild(sv); for (let i = 1; i < n; i++) { const a = pins[i - 1], b = pins[i], l = document.createElementNS('http://www.w3.org/2000/svg', 'line'); l.setAttribute('stroke', '#B8101F'); l.setAttribute('stroke-width', '9'); l.setAttribute('stroke-linecap', 'round'); l.setAttribute('x1', a[0] + 2000); l.setAttribute('y1', a[1] + 2000); sv.appendChild(l); add(t => { const q = eio3(seg(t, at[i] - 0.75, at[i] - 0.05)); l.setAttribute('x2', lerp(a[0], b[0], q) + 2000); l.setAttribute('y2', lerp(a[1], b[1], q) + 2000); l.style.opacity = q > 0 ? 1 : 0; }); }
  pins.forEach(p => el('position:absolute;left:' + (p[0] - 40) + 'px;top:' + (p[1] - 44) + 'px;width:80px;height:80px;border-radius:50%;background:radial-gradient(circle at 36% 30%,#FF8A86 0,#E01A28 26%,#A00C18 70%,#6E0810 100%);box-shadow:10px 14px 14px rgba(0,0,0,.5)', world));
  const xs = P_.slice(0, n).map(p => p[0]), ys = P_.slice(0, n).map(p => p[1]), wideK = Math.min(0.98, 1780 / (Math.max(...xs) - Math.min(...xs) + 1000)), all = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2, wideK], K = 1.12;
  add(t => { let c = [P_[0][0], P_[0][1], K]; for (let i = 1; i < n; i++) { const q = eio3(seg(t, at[i] - 0.8, at[i])); c = [lerp(c[0], P_[i][0], q), lerp(c[1], P_[i][1], q), K - 0.2 * Math.sin(Math.PI * q)]; } const o = n > 1 ? eio3(seg(t, D - 1.5, D - 0.75)) : 0; c = c.map((v, i) => lerp(v, all[i], o)); const k = c[2] * (1 + 0.006 * t); world.style.transform = 'translate(' + (W / 2 - c[0] * k) + 'px,' + (H / 2 - c[1] * k) + 'px) scale(' + k + ')'; tx.style.transform = 'translate(' + (-c[0] * 0.02) + 'px,0) scale(1.12)'; });
  vignette(0.6);
}
// ── photo_reel: numbered prints in red frames sliding past on a curved black grid, the one spoken of sharp ──
function bReel() {
  ground.style.display = 'none'; document.body.style.background = '#000'; const [c, x] = canvas('position:absolute;inset:0', null, W, H); x.strokeStyle = 'rgba(255,255,255,.26)'; x.lineWidth = 2;
  const bend = (u, v) => { const r = (u * u + v * v); return [W / 2 + u * (1 + 0.1 * r) * 900, H / 2 + v * (1 + 0.1 * r) * 900]; };
  for (let k = -9; k <= 9; k++) { for (const hv of [0, 1]) { x.beginPath(); for (let i = -60; i <= 60; i++) { const a = i / 45, b = k / 7.5, p = hv ? bend(a, b) : bend(b, a); i > -60 ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1]); } x.stroke(); } } add(t => { c.style.transform = 'scale(' + (1.04 + 0.008 * t) + ')'; });
  const its = arr(S.items).slice(0, 6), ph = arr(S.item_photos), n = its.length, at = times(n, 0.2, 1.1, 1.5), PWd = 900, GAP = 34, row = el('position:absolute;left:0;top:0;width:0;height:0');
  const C = its.map((it, i) => { need(ph[i]); const o = el('position:absolute;left:' + (i * (PWd + GAP) - PWd / 2) + 'px;top:-300px;width:' + PWd + 'px;height:560px;border:17px solid ' + RED + ';background:#1b1b1c url(' + (ph[i] || '') + ') center 28%/cover no-repeat', row), b = el('position:absolute;left:50%;bottom:-58px;transform:translateX(-50%);background:' + RED + ';color:#F7F3EE;font:400 54px/1 ' + FT + ';padding:16px 18px 8px;white-space:nowrap', o); b.textContent = '#' + (i + 1); const nm = txt(it); if (nm) { const l = el('position:absolute;left:-40px;right:-40px;bottom:-158px;text-align:center;font:400 56px/1.2 ' + FT + ';color:#F4F1EB;white-space:nowrap;text-shadow:0 0 14px rgba(0,0,0,.9)', o), s = el('', l, null, 'span'); s.textContent = nm; let z = 56; while (z > 32 && wide(s) > 940) { z -= 2; l.style.fontSize = z + 'px'; } o._l = l; } return o; });
  add(t => { let f = 0; for (let i = 1; i < n; i++) f += eio3(seg(t, at[i] - 0.45, at[i] + 0.05)); const z = 1.14 - 0.14 * eo3(seg(t, 0, 0.6)) + 0.006 * t; row.style.transform = 'translate(' + (W / 2) + 'px,' + (H / 2 - 20) + 'px) scale(' + z + ') translateX(' + (-f * (PWd + GAP)) + 'px)'; C.forEach((o, i) => { const d = clamp(Math.abs(i - f)); o.style.filter = d > 0.02 ? 'blur(' + (d * 7) + 'px) brightness(' + (1 - 0.4 * d) + ')' : 'none'; if (o._l) o._l.style.opacity = 1 - clamp(d * 2.2); }); }); vignette(0.45);
}
// ── fact_card: a headline in Anton, a red bar, the fact in heavy sans, over the darkened picture ──
function bFact() {
  const src = S.frame || S.photo || S.ground || ''; need(src); shot({ bright: 0.96, sat: 0.12, con: 1.08 }); const d = el('position:absolute;inset:0;background:rgba(8,8,9,.8)'); add(t => { d.style.clipPath = 'circle(' + (eo3(seg(t, 0.05, 0.7)) * 1250) + 'px at 50% 48%)'; });
  const b = el('position:absolute;left:330px;width:1260px;top:0;height:' + H + 'px;display:flex;flex-direction:column;justify-content:center'), h = el('font:400 116px/1.18 ' + FA + ';color:#F3F0EB', b); h.textContent = str(S.title); shrinkH(h, 280, 116, 66);
  const r = el('position:relative;margin-top:30px;padding-left:74px', b), bar = el('position:absolute;left:0;top:6px;bottom:6px;width:42px;border-radius:20px;background:#D4101F;transform-origin:50% 0', r), p = el('text-wrap:balance;font:700 66px/1.32 ' + FM + ';color:#F3F0EB', r); p.textContent = str(S.text); shrinkH(p, 440, 66, 40); const nt = str(S.note), m = nt ? el('margin:26px 0 0 74px;font:700 36px/1.35 ' + FM + ';color:#8F8C88', b) : null; if (m) m.textContent = nt;
  add(t => { const a = eo3(seg(t, 0.3, 0.7)), q = eo3(seg(t, 0.5, 0.95)); h.style.opacity = a; h.style.transform = 'translateY(' + ((1 - a) * 24) + 'px)'; bar.style.transform = 'scaleY(' + q + ')'; p.style.opacity = q; p.style.transform = 'translateX(' + ((1 - q) * 34) + 'px)'; if (m) m.style.opacity = seg(t, 1, 1.5); });
}
// ── quote_box: words said under oath or to the press, typed on black; the light runs along them as they are read ──
function bQuote() {
  shot({ bright: 0.8, sat: 0.1, con: 1.1 }); vignette(0.5); const s = str(S.text), ws = s.split(/\s+/).filter(Boolean), o = el('position:absolute;left:0;width:' + W + 'px;top:0;height:' + H + 'px;display:flex;align-items:center;justify-content:center'), b = el('background:#0A0A0B;padding:52px 62px 44px;width:1080px;box-shadow:0 24px 60px rgba(0,0,0,.55)', o), p = el('font:400 64px/1.42 ' + FT + ';color:#EDEBE7', b);
  p.textContent = s; shrinkH(p, 620, 64, 40); p.textContent = ''; const at = wordTimes(ws.length, 0.4, 1.2); ws.forEach((w, i) => { const e = el('display:inline-block;white-space:pre', p, null, 'span'); e.textContent = w + ' '; add(t => { const q = seg(t, at[i], at[i] + 0.25); e.style.textShadow = q > 0 ? '0 0 ' + (16 * q) + 'px rgba(255,255,255,.75),0 0 2px #fff' : 'none'; e.style.webkitTextStroke = (q * 1.5) + 'px #fff'; e.style.opacity = 0.62 + 0.38 * q; }); });
  const who = str(S.who); if (who) { const k = el('margin-top:26px;font:400 36px/1.2 ' + FT + ';color:' + '#D2203A', b); k.textContent = '— ' + who; add(t => { k.style.opacity = seg(t, 0.5, 0.9); }); } add(t => { const q = eo3(seg(t, 0, 0.35)); b.style.opacity = q; b.style.transform = 'scale(' + (0.94 + 0.06 * q + 0.006 * t) + ')'; });
}
function bLabel() { shot({ bright: 0.94 }); vignette(0.35); const s = up(S.label || S.text), low = /b/.test(str(S.pos)); paperLabel(s, 80, low ? 900 : 80); }
// ── growth_chart: white line on black, typed headings ──
function bChart() {
  ground.style.display = 'none'; document.body.style.background = '#050505'; el('position:absolute;inset:0;background:#060606'); const its = arr(S.items).slice(0, 8), n = its.length, v = its.map(i => Number(i.value) || 0), top = Math.max(...v) * 1.06 || 1, X0 = 330, X1 = 1640, Y0 = 880, Y1 = 250, px = i => X0 + 110 + (X1 - X0 - 200) * (n > 1 ? i / (n - 1) : 0.5), py = a => Y0 - (Y0 - Y1) * a / top, at = times(n, 0.7, 1.3, 0.7);
  const h = el('position:absolute;left:0;width:' + W + 'px;top:88px;text-align:center;font:400 74px/1.2 ' + FT + ';color:#F4F2EE;white-space:nowrap'), hs = el('', h, null, 'span'); hs.textContent = str(S.title); let z = 74; while (z > 40 && wide(hs) > 1650) { z -= 2; h.style.fontSize = z + 'px'; } add(t => { h.style.opacity = seg(t, 0.2, 0.6); });
  const [c, x] = canvas('position:absolute;inset:0', null, W, H), f = k => k >= 1000 ? fmt(k) : String(k);
  add(t => { x.clearRect(0, 0, W, H); const g = eo3(seg(t, 0, 0.5)); x.lineWidth = 1.5; x.strokeStyle = 'rgba(255,255,255,' + 0.13 * g + ')'; x.setLineDash([5, 7]); for (let k = 1; k <= 7; k++) { const y = Y0 - (Y0 - Y1) * k / 7; x.beginPath(); x.moveTo(X0, y); x.lineTo(X0 + (X1 - X0) * g, y); x.stroke(); } for (let i = 0; i < n; i++) { x.beginPath(); x.moveTo(px(i), Y0); x.lineTo(px(i), Y0 - (Y0 - Y1) * g); x.stroke(); } x.setLineDash([]); x.lineWidth = 4; x.strokeStyle = '#F2F0EC'; x.beginPath(); x.moveTo(X0, Y0 - (Y0 - Y1 + 20) * g); x.lineTo(X0, Y0); x.lineTo(X0 + (X1 - X0) * g, Y0); x.stroke();
    x.lineWidth = 5; x.beginPath(); x.moveTo(px(0), py(v[0])); let hx = 0; for (let i = 1; i < n; i++) { const q = seg(t, Math.max(at[i - 1], at[i] - 0.8), at[i]); if (q <= 0) break; x.lineTo(lerp(px(i - 1), px(i), q), lerp(py(v[i - 1]), py(v[i]), q)); hx = i; } if (t > at[0]) x.stroke();
    its.forEach((it, i) => { const q = eback(seg(t, at[i], at[i] + 0.3)); if (t < at[i]) return; const last = i === n - 1; x.fillStyle = last ? '#D2203A' : '#fff'; x.beginPath(); x.arc(px(i), py(v[i]), (last ? 15 : 9) * q, 0, 7); x.fill(); x.textAlign = 'center'; x.font = '400 ' + (last ? 62 : 38) + "px 'TW Type'"; x.fillStyle = last ? '#F2405A' : '#E9E7E3'; x.fillText(str(it.show) || f(v[i]), px(i), py(v[i]) - 34); x.font = "400 36px 'TW Type'"; x.fillStyle = '#B9B6B0'; x.fillText(str(it.label || it.text), px(i), Y0 + 58); }); });
}
// ── record_page: a court paper, a wiretap sheet, a police file the narration quotes: one white page, the line marked ──
function bRecord() {
  ground.style.display = 'none'; document.body.style.background = '#040404'; el('position:absolute;inset:0;background:radial-gradient(ellipse 60% 70% at 50% 50%,#161616,#030303)'); const pg = el('position:absolute;left:480px;top:70px;width:960px;min-height:1200px;background:linear-gradient(180deg,#F8F7F3,#EDEBE4);box-shadow:0 0 80px rgba(255,255,255,.08);padding:84px 92px');
  const h = el('text-align:center;font:700 44px/1.25 ' + FL + ';color:#17171A', pg); h.textContent = str(S.title); const s2 = str(S.sub); if (s2) { const k = el('text-align:center;margin-top:10px;font:400 32px/1.35 ' + FL + ';color:#3b3b3f', pg); k.textContent = s2; } el('height:3px;background:#1b1b1d;margin:34px 0 40px', pg);
  const body = str(S.text), mk = str(S.mark), i = mk ? body.toLowerCase().indexOf(mk.toLowerCase()) : -1, p = el('font:400 52px/1.6 ' + FC + ';color:#1a1a1c', pg); let m = null; if (i >= 0) { el('', p, esc('“' + body.slice(0, i)), 'span'); m = el('background-image:linear-gradient(#F2B14A,#F2B14A);background-repeat:no-repeat;background-size:0% 78%;background-position:0 60%', p, esc(body.slice(i, i + mk.length)), 'span'); el('', p, esc(body.slice(i + mk.length) + '”'), 'span'); } else p.textContent = '“' + body + '”'; let z = 52; while (z > 34 && tall(p) > 700) { z -= 2; p.style.fontSize = z + 'px'; }
  add(t => { const q = eo5(seg(t, 0, 0.6)); pg.style.transform = 'translateY(' + ((1 - q) * 900 - 5 * t) + 'px) scale(' + (1 + 0.006 * t) + ')'; if (m) m.style.backgroundSize = (eio3(seg(t, 1, 2)) * 100) + '% 78%'; });
}
// ── wave_photo: a portrait, a mugshot or a narrow old picture, whole, on the wave paper ──
function bWavePhoto() {
  waves(); const src = S.photo || ''; const im = el('position:absolute;box-shadow:0 10px 50px rgba(0,0,0,.8)', null, null, 'img'), cap = str(S.label); im.src = src; WAIT.push(new Promise(r => { const go = () => { const a = (im.naturalWidth || 3) / (im.naturalHeight || 4), h = Math.min(cap ? 850 : 1000, 1500 / a), w = h * a; im.style.width = w + 'px'; im.style.height = h + 'px'; im.style.left = (W - w) / 2 + 'px'; im.style.top = (cap ? 56 : (H - h) / 2) + 'px'; r(); }; if (im.complete && im.naturalWidth) go(); else { im.onload = im.onerror = go; } }));
  add(t => { const q = eo3(seg(t, 0, 0.45)); im.style.opacity = seg(t, 0, 0.3); im.style.transform = 'scale(' + (0.965 + 0.035 * q + 0.007 * t) + ')'; }); if (cap) { const c = el('position:absolute;left:0;width:' + W + 'px;top:958px;text-align:center'), s = el('display:inline-block;text-align:left;font:400 58px/1.2 ' + FT + ';color:#F4F2EE;text-shadow:' + GLOW + ';white-space:pre', c, null, 'span'); s.textContent = cap; const w = wide(s); s.style.width = (w + 10) + 'px'; typeChars(s, cap, 0.45, 20); }
}
// ── object_card: one thing cut out, floating over its own blurred shadow ──
function bObject() {
  waves(); const src = arr(S.item_photos)[0] || ''; need(src); const g = el('position:absolute;left:560px;top:130px;width:1000px;height:900px;background:url(' + src + ') center/contain no-repeat;filter:blur(16px) brightness(.42) grayscale(.5);opacity:.8'), o = el('position:absolute;left:460px;top:80px;width:1000px;height:820px;background:url(' + src + ') center/contain no-repeat;filter:drop-shadow(0 26px 30px rgba(0,0,0,.7)) contrast(1.05)');
  add(t => { const q = eo5(seg(t, 0, 0.6)); o.style.opacity = seg(t, 0, 0.25); o.style.transform = 'translateY(' + ((1 - q) * 120) + 'px) scale(' + (0.96 + 0.04 * q + 0.008 * t) + ')'; g.style.transform = 'scale(' + (1.1 + 0.012 * t) + ')'; }); const l = str(S.label) || txt(arr(S.items)[0]), c = el('position:absolute;left:0;width:' + W + 'px;top:930px;text-align:center;font:400 70px/1.2 ' + FT + ';color:#F4F2EE;text-shadow:' + GLOW), s = el('display:inline-block;text-align:left', c, null, 'span'); s.style.whiteSpace = 'pre'; s.textContent = l; const z = shrink(s, 1600, 70, 40); s.style.width = (wide(s) + 8) + 'px'; typeChars(s, l, 0.5, 20);
}
const TYPES = { chapter: bChapter, clock_tag: bClock, typed_line: bTyped, key_line: bKey, name_card: bName, evidence_wall: bWall, photo_reel: bReel, money_card: () => money('#D9001F', '#FBECEE', 5, false), torn_list: () => { shot({ src: S.photo || S.frame, sat: 0.12, con: 1.06 }); vignette(0.45); torn(); }, fact_card: bFact, quote_box: bQuote, paper_label: bLabel, growth_chart: bChart, record_page: bRecord, wave_photo: bWavePhoto, object_card: bObject };
const PHOTO_ITEMS = ['evidence_wall', 'photo_reel', 'graph_pair', 'split_circles', 'versus', 'card_slide'];
function build() {
  if (PHOTO_ITEMS.includes(S.type)) { const ph = arr(S.item_photos), k = arr(S.items).map((_, i) => i).filter(i => ph[i]), at = arr(S.item_at); if (k.length < arr(S.items).length) { const its = arr(S.items); S.items = k.map(i => its[i]); S.item_photos = k.map(i => ph[i]); S.item_at = at.length === its.length ? k.map(i => at[i]) : []; } }
  (TYPES[S.type] || bTyped)(); window.__wait = Promise.all(WAIT); }
function frame(t) { for (const f of A) f(t); }
