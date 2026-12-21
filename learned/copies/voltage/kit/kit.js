/* copy_voltage — the boss's three cards for VOLTAGE (three screenshots, 2026-12-16):
   date_title   a date or a figure, huge and white over the dimmed footage, a thin red line either side, the year spaced below
   split_list   the clip on the left, a black grid board on the right: serif lines with a small red dot, one after another
   torn_panel   a torn black grid sheet over the picture: red heading, red lines, a glowing red diamond before each
   Every word comes from S; everything on screen is a function of t alone. */
const FB = "'VK Sans','Montserrat',Arial,sans-serif", FS = "'VK Serif','Lora',Georgia,serif";
const RED = '#E3262B', INK = '#F6F0F0';
const str = s => String(s == null ? '' : s).replace(/\*/g, '').trim();
const up = s => str(s).toLocaleUpperCase(S.lang || undefined);
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const txt = it => str(it && typeof it === 'object' ? (it.text || it.label) : it);
function hsh(n, m = 0) { let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((S.seed || 7) | 0, 1442695041)) | 0; h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296; }
function el(css, parent, html, tag) { const e = document.createElement(tag || 'div'); if (css) e.style.cssText = css; if (html != null) e.innerHTML = html; (parent || scene).appendChild(e); return e; }
const WAIT = [], A = [], add = f => A.push(f);
function need(src) { const p = new Promise(r => { if (!src) return r(null); const i = new Image(); i.onload = i.onerror = () => r([i.naturalWidth, i.naturalHeight]); i.src = src; }); WAIT.push(p); return p; }
function shrink(e, maxW, big, small) { let s = big; e.style.fontSize = s + 'px'; while (e.getBoundingClientRect().width > maxW && s > small) { s -= 2; e.style.fontSize = s + 'px'; } return s; }
// the second each line is said (S.item_at), else spread evenly
function times(n, first, tail) {
  if (!n) return [];
  const said = arr(S.item_at).map(Number).filter(isFinite), end = Math.max(first + 0.2, D - tail);
  let at = said.length === n ? said.slice() : Array.from({ length: n }, (_, i) => first + i * Math.min(1.8, (end - first) / Math.max(1, n - 1)));
  at[0] = Math.max(first, Math.min(at[0], first + 1.2)); for (let i = 1; i < n; i++) at[i] = Math.max(at[i], at[i - 1] + 0.4);
  if (n > 1 && at[n - 1] > end) { const a0 = at[0], k = Math.max(0.1, end - a0) / (at[n - 1] - a0); at = at.map(a => a0 + (a - a0) * k); }
  return at;
}
function grid(parent, step, line, base) {
  el('position:absolute;inset:0;background-color:' + base + ';background-image:linear-gradient(90deg,' + line + ' 0 1.5px,transparent 1.5px),linear-gradient(0deg,' + line + ' 0 1.5px,transparent 1.5px);background-size:' + step + 'px ' + step + 'px', parent);
}
function bDate() {
  const src = S.frame || S.ground || ''; need(src); ground.style.display = 'none'; document.body.style.background = '#0b0b0c';
  const im = el('position:absolute;inset:0;background:url(' + src + ') center/cover no-repeat;filter:brightness(.5) saturate(.82)');
  el('position:absolute;inset:0;background:radial-gradient(ellipse 70% 60% at 50% 52%,rgba(0,0,0,.18),rgba(0,0,0,.42))');
  const main = up(S.main || S.date || S.text), sub = str(S.sub || S.year);
  const row = el('position:absolute;left:0;width:' + W + 'px;top:' + (sub ? 396 : 440) + 'px;height:210px;display:flex;align-items:center;justify-content:center;gap:50px');
  const l1 = el('width:98px;height:4px;background:' + RED + ';transform-origin:100% 50%;flex:none', row);
  const w = el('white-space:nowrap;font:800 168px/1.2 ' + FB + ';color:' + INK + ';text-shadow:0 5px 22px rgba(0,0,0,.45)', row);
  const l2 = el('width:98px;height:4px;background:' + RED + ';transform-origin:0 50%;flex:none', row);
  w.textContent = main; shrink(w, 1440, 168, 70); w.innerHTML = [...main].map(c => '<span style="display:inline-block;white-space:pre">' + esc(c) + '</span>').join('');
  const cs = [...w.children];
  add(t => {
    im.style.transform = 'scale(' + (1.03 + 0.012 * t) + ')'; const p = eo5(seg(t, 0.42, 0.95)); l1.style.transform = l2.style.transform = 'scaleX(' + p + ')';
    cs.forEach((c, i) => { const q = eo3(seg(t, 0.06 + i * 0.026, 0.46 + i * 0.026)); c.style.opacity = q; c.style.filter = q < 1 ? 'blur(' + ((1 - q) * 14).toFixed(1) + 'px)' : 'none'; c.style.transform = 'translateY(' + ((1 - q) * 26) + 'px)'; });
  });
  if (sub) {
    const y = el('position:absolute;left:0;width:' + W + 'px;top:596px;text-align:center;font:600 92px/1.2 ' + FB + ';color:#EAD9DB;text-shadow:0 4px 16px rgba(0,0,0,.5);white-space:nowrap'); const i = el('display:inline-block', y, null, 'span'); i.textContent = sub; i.style.letterSpacing = '.1em'; shrink(i, 1300, 92, 40);
    add(t => { const q = eo3(seg(t, 0.5, 1.15)); i.style.opacity = q; i.style.letterSpacing = lerp(0.42, 0.16, q) + 'em'; i.style.marginRight = -lerp(0.42, 0.16, q) + 'em'; });
  }
}
function bSplit() {
  const src = S.frame || S.photo || S.ground || '', X = 1060; need(src); ground.style.display = 'none'; document.body.style.background = '#101011';
  const win = el('position:absolute;left:0;top:0;width:' + X + 'px;height:' + H + 'px;overflow:hidden;background:#101011'), im = el('position:absolute;inset:0;background:url(' + src + ') center/cover no-repeat', win);
  const p = el('position:absolute;left:' + X + 'px;top:0;width:' + (W - X) + 'px;height:' + H + 'px;overflow:hidden'); grid(p, 37, 'rgba(255,255,255,.045)', '#121213');
  el('position:absolute;inset:0;background:radial-gradient(ellipse 90% 80% at 50% 50%,rgba(0,0,0,0),rgba(0,0,0,.5))', p);
  const rule = el('position:absolute;left:' + (X - 2) + 'px;top:0;width:5px;height:' + H + 'px;background:#F4F2EE;transform-origin:50% 0');
  add(t => { im.style.transform = 'scale(' + (1.03 + 0.013 * t) + ')'; const q = eo5(seg(t, 0, 0.5)); p.style.transform = 'translateX(' + ((1 - q) * (W - X)) + 'px)'; rule.style.transform = 'scaleY(' + eo3(seg(t, 0.02, 0.5)) + ')'; win.style.width = lerp(W, X, q) + 'px'; rule.style.left = (lerp(W, X, q) - 2) + 'px'; });
  const its = arr(S.items).map(txt).filter(Boolean).slice(0, 6), at = times(its.length, 0.55, 1.4), box = el('position:absolute;left:74px;right:40px;top:0;height:' + H + 'px;display:flex;flex-direction:column;justify-content:center;gap:20px', p);
  let size = 52; const rows = its.map(s => { const r = el('position:relative;font:400 52px/1.34 ' + FS + ';color:#F3EFE9;width:max-content;max-width:746px', box); r.textContent = s; return r; });
  while (size > 48 && rows.some(r => r.offsetHeight > size * 1.34 * 1.6)) { size -= 2; rows.forEach(r => { r.style.fontSize = size + 'px'; }); }   // then a long line wraps
  if (rows.some(r => r.offsetHeight > size * 1.34 * 1.6)) { box.style.gap = '30px'; rows.forEach(r => { r.style.lineHeight = 1.22; }); }
  rows.forEach((r, i) => { const d = el('position:absolute;left:-20px;top:' + size * 0.2 + 'px;width:9px;height:9px;background:' + RED + ';border-radius:2px', r);
    add(t => { const a = at[i], q = eo3(seg(t, a, a + 0.42)); r.style.opacity = q; r.style.clipPath = 'inset(-10px ' + ((1 - q) * 100) + '% -10px -40px)'; d.style.transform = 'scale(' + (t < a ? 0 : eback(seg(t, a, a + 0.3))) + ')'; }); });
}
function bTorn() {
  const src = S.photo || S.frame || S.ground || ''; need(src); ground.style.display = 'none'; document.body.style.background = '#8d8f92';
  const im = el('position:absolute;inset:0;background:url(' + src + ') center/cover no-repeat;transform-origin:72% 50%'); el('position:absolute;inset:0;background:radial-gradient(ellipse 74% 74% at 60% 50%,rgba(0,0,0,0) 40%,rgba(0,0,0,.55))');
  const PW = 960, PH = 800, top = 150, pts = [], n = 56, m = 46; let q0 = 0; const j = a => hsh(5, q0++) * a;
  for (let i = 0; i <= n; i++) pts.push([PW * i / n - 14, 6 + j(13)]); for (let i = 1; i <= m; i++) pts.push([PW - 4 - j(17), PH * i / m]); for (let i = n; i >= 0; i--) pts.push([PW * i / n - 14, PH - 4 - j(15)]);
  const sh = el('position:absolute;left:0;top:' + top + 'px;width:' + PW + 'px;height:' + PH + 'px;filter:drop-shadow(10px 14px 18px rgba(0,0,0,.6))'), p = el('position:absolute;inset:0;clip-path:polygon(' + pts.map(v => v[0].toFixed(1) + 'px ' + v[1].toFixed(1) + 'px').join(',') + ')', sh);
  grid(p, 33, 'rgba(255,255,255,.075)', '#1B1B1C'); el('position:absolute;inset:0;background:radial-gradient(ellipse 90% 90% at 45% 40%,rgba(255,255,255,.05),rgba(0,0,0,.35))', p);
  const c = el('position:absolute;left:0;top:0', p, null, 'canvas'); c.width = PW; c.height = PH; const x = c.getContext('2d');   // scuffs on the sheet
  for (let i = 0; i < 70; i++) { x.fillStyle = 'rgba(255,255,255,' + (0.03 + hsh(i, 1) * 0.1) + ')'; x.beginPath(); x.arc(hsh(i, 2) * PW, hsh(i, 3) * PH, 0.6 + hsh(i, 4) * 2.2, 0, 7); x.fill(); } x.lineWidth = 1.2;
  for (let i = 0; i < 12; i++) { x.strokeStyle = 'rgba(255,255,255,' + (0.05 + hsh(i, 5) * 0.09) + ')'; const a = hsh(i, 6) * PW, b = hsh(i, 7) * PH; x.beginPath(); x.moveTo(a, b); x.lineTo(a + (hsh(i, 8) - .5) * 60, b + (hsh(i, 9) - .5) * 50); x.stroke(); }
  const SHD = '4px 4px 0 #000,5px 6px 5px rgba(0,0,0,.6)', its = arr(S.items).map(txt).filter(Boolean).slice(0, 5), at = times(its.length, 0.85, 1.4);
  const hw = el('position:absolute;left:0;width:' + PW + 'px;top:104px;display:flex;justify-content:center', p), h = el('font:800 68px/1.2 ' + FB + ';color:' + RED + ';text-shadow:' + SHD + ';white-space:nowrap', hw); h.textContent = str(S.title || S.heading); shrink(h, 810, 68, 34);
  add(t => { im.style.transform = 'scale(' + (1.03 + 0.012 * t) + ')'; const q = eo5(seg(t, 0, 0.55)); sh.style.transform = 'translateX(' + ((1 - q) * -1040) + 'px) rotate(' + ((1 - q) * -3) + 'deg)'; const k = eo3(seg(t, 0.36, 0.72)); h.style.opacity = k; h.style.transform = 'translateY(' + ((1 - k) * 22) + 'px)'; });
  const y0 = 264, gap = Math.min(100, 450 / Math.max(1, its.length)); let size = 46; const L = its.map((s, i) => { const r = el('position:absolute;left:140px;top:' + (y0 + i * gap) + 'px;height:64px;display:flex;align-items:center;white-space:nowrap;font:800 46px/64px ' + FB + ';color:' + RED + ';text-shadow:3px 3px 0 #000,4px 5px 4px rgba(0,0,0,.6)', p), i_ = el('', r, null, 'span'); i_.textContent = s; return [r, i_]; });
  L.forEach(([r, e]) => { size = Math.min(size, shrink(e, 770, 46, 40)); });
  const wrapped = L.map(([r, e]) => { e.style.fontSize = size + 'px'; if (e.getBoundingClientRect().width <= 775) return 0; r.style.whiteSpace = 'normal'; r.style.width = '775px'; r.style.lineHeight = '50px'; r.style.height = 'auto'; return 1; });
  const ys = []; let yy = y0; const many = its.length + wrapped.reduce((a, b) => a + b * 0.5, 0) > 4.6; L.forEach(([r], i) => { ys.push(yy); r.style.top = (yy + (wrapped[i] ? 7 : 0)) + 'px'; yy += (many ? 84 : 100) + (wrapped[i] ? 44 : 0); });
  L.forEach(([r], i) => { const gl = el('position:absolute;left:34px;top:' + (ys[i] - 34) + 'px;width:132px;height:132px;background:radial-gradient(circle,rgba(255,42,36,.62) 0%,rgba(255,30,26,.22) 38%,rgba(255,30,26,0) 68%)', p), d = el('position:absolute;left:86px;top:' + (ys[i] + 18) + 'px;width:28px;height:28px;background:#FF2B2B;border:4px solid #FFF1EE;transform:rotate(45deg)', p);
    add(t => { const a = at[i], q = eo3(seg(t, a, a + 0.4)); r.style.opacity = q; r.style.transform = 'translateX(' + ((1 - q) * 40) + 'px)'; d.style.transform = 'rotate(' + (45 + (1 - q) * 120) + 'deg) scale(' + (t < a ? 0 : eback(seg(t, a, a + 0.34))) + ')'; gl.style.opacity = t < a ? 0 : seg(t, a, a + 0.15) * (0.8 + 0.2 * Math.sin((t - a) * 3.4)); }); });
}
const TYPES = { date_title: bDate, split_list: bSplit, torn_panel: bTorn };
function build() { (TYPES[S.type] || bDate)(); window.__wait = Promise.all(WAIT); }
function frame(t) { for (const f of A) f(t); }
