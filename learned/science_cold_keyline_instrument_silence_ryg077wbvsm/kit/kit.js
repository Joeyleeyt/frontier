/* gen_the_wow_signal_72_ab95 — COLD KEYLINE INSTRUMENT SILENCE (learned)
   "The Wow! Signal: 72 Seconds From Deep Space"

   The brief pins a calm, precise, dark, minimal documentary look; this kit carries it as technique only:
   no logos, no names, no stings. Every device is a hairline instrument reading written onto a near-black void or
   onto a real, cold-graded photo. Lines write left to right with an ease-out, a single label settles in 0.3 s
   with no bounce, and then nothing moves except a slow drift of the real image. There is no glow and no
   decoration. The only red is the bracket that locks onto the circled code on the printout.

   Types and their devices:
     silencecard  the date, dead centre, wide-tracked; optional "pre" seconds of empty black before it
     title        chapter rule: mono index, a hairline written across the frame, and the title revealed by its write-head
     floatframe   a stroked archive panel sliding in on a 3° tilt that settles, with a right-aligned caption
     wave_trace   three stacked receiver traces; the centre one is drawn from the printout's own intensities
                  (6EQUJ5 -> 6,14,26,30,19,5 in 12-second bins = 72 s), the neighbours stay flat
     countdown    mono readout that scrambles and then locks; a 72-tick scale under a pulsing rule
     printcall    printout scan; a red square bracket locks onto the circled code; a leader runs to a 2-line label
     subjectid    name plate mask-wiped from the left as the photo arrives from the right
     dimline      a dimension line with end ticks drawn across the telescope (no photo: one measured wavelength)
   Everything is a function of t. Text comes only from S. Nothing is drawn below y 930. */

const C = {
  ground: P.ground || '#0B0D12', ink: P.ink || '#FFFFFF', acc: P.accent || '#4EA8DE',
  red: P.accent2 || '#D90429', mute: P.muted || '#B4BAC6', sub: P.sub || '#A0A0A0',
};
const FH = "'CK Hero','Inter','Helvetica Neue',Arial,sans-serif";
const FL = "'CK Label','Barlow Condensed','Arial Narrow',Arial,sans-serif";
const FM = "'CK Mono','Kode Mono','Courier New',monospace";
const NOM = { silencecard: 9.5, title: 7.0, floatframe: 9.5, wave_trace: 9.5, countdown: 9.5,
              printcall: 9.5, subjectid: 9.5, dimline: 9.5 };
const TYPE = NOM[S.type] ? S.type : 'silencecard';
const DD = (typeof D === 'number' && D > 0) ? D : NOM[TYPE];
const XS = Math.max(0, DD - 0.45);                       // exit start (= OUT)
const K = Math.min(1, Math.max(0.35, DD / NOM[TYPE]));    // a scene cut short plays its beats faster, never skips them
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };   // smoothstep: anything that moves
const SS = (t, a, b) => SM(seg(t, a, b));
const EO = (t, a, b) => eo3(seg(t, a, b));                        // line write-on (ease-out)
const str = s => String(s == null ? '' : s).trim();
function up(s) { s = str(s); try { return s.toLocaleUpperCase(S.lang || undefined); } catch (e) { return s.toUpperCase(); } }
const num = (v, d) => { const n = Number(v); return isFinite(n) ? n : d; };
const frac = (v, d) => clamp(num(v, d), 0, 1);
const PH = (typeof S.photo === 'string' && S.photo.length > 40) ? S.photo : '';
const GR = (typeof S.ground === 'string' && S.ground.length > 40) ? S.ground : '';
const GRADE = 'grayscale(.22) saturate(.58) brightness(.86) contrast(1.08)';
const COLD = 'linear-gradient(180deg,#2C4C6E 0%,#14243A 100%)';

function hsh(n, m) {
  let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((S.seed || 7) | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296;
}
function el(tag, css, parent, text) {
  const e = document.createElement(tag);
  if (css) e.style.cssText = css;
  if (text != null) e.textContent = text;
  (parent || scene).appendChild(e);
  return e;
}
const NS = 'http://www.w3.org/2000/svg';
function svgLayer(parent) {
  const s = document.createElementNS(NS, 'svg');
  s.setAttribute('width', W); s.setAttribute('height', H); s.setAttribute('viewBox', `0 0 ${W} ${H}`);
  s.style.cssText = 'position:absolute;left:0;top:0;overflow:visible;pointer-events:none';
  (parent || scene).appendChild(s);
  return s;
}
function sv(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  parent.appendChild(e);
  return e;
}
// a hairline that writes on along its own length (pathLength 1: dash 1, gap 2, offset 1-p)
function stroke(parent, d, col, w) {
  if (!d) return null;
  const e = sv('path', { d, fill: 'none', stroke: col, 'stroke-width': w || 2, 'stroke-linecap': 'butt',
    'stroke-linejoin': 'miter', pathLength: 1, 'stroke-dasharray': '1 2', 'stroke-dashoffset': 1 }, parent);
  e.style.opacity = 0;
  return e;
}
function draw(e, p) {
  if (!e) return;
  p = clamp(p);
  e.setAttribute('stroke-dashoffset', (1 - p).toFixed(4));
  e.style.opacity = p > 0.0008 ? 1 : 0;
}
function setT(e, extra) { if (e) e.style.transform = (e._base || '') + (extra || ''); }
// type settles: 6 px upward offset, 0.3 s, no bounce; fades with the exit
function settle(e, t, a, b, out, dy) {
  if (!e) return 0;
  const p = SS(t, a, b);
  e.style.opacity = (p * (1 - (out || 0))).toFixed(3);
  setT(e, ` translateY(${((1 - p) * (dy == null ? 6 : dy)).toFixed(2)}px)`);
  return p;
}
function fitW(e, maxW, big, small) {
  if (!e) return big;
  let s = big, guard = 0;
  e.style.fontSize = s + 'px';
  while (e.offsetWidth > maxW && s > small && guard++ < 120) { s -= 1; e.style.fontSize = s + 'px'; }
  return s;
}
function voidGround() {
  ground.style.backgroundImage = 'none';
  ground.style.background = C.ground;
  el('div', `position:absolute;inset:0;background:radial-gradient(ellipse 72% 62% at 50% 46%, #121722 0%, ${C.ground} 72%)`);
}
// a real photo, graded cold steel: desaturated toward blue-grey, blacks lifted, no tint beyond that
function photoBox(src, x, y, w, h, pos, parent, css) {
  const box = el('div', `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;overflow:hidden;${css || ''}`, parent);
  const img = el('div', `position:absolute;inset:0;background:url("${src}") ${pos || 'center'}/cover no-repeat;filter:${GRADE};transform-origin:${pos && /%/.test(pos) ? pos : '50% 50%'}`, box);
  el('div', `position:absolute;inset:0;background:${COLD};mix-blend-mode:soft-light;opacity:.72`, box);
  el('div', 'position:absolute;inset:0;background:rgba(18,26,38,.16)', box);
  box._img = img;
  return box;
}
function letterbox() {   // 2.39:1 — the bars sit under the engine's captions; all graphic text stays inside 138..930
  el('div', 'position:absolute;left:0;top:0;width:1920px;height:138px;background:#000');
  el('div', 'position:absolute;left:0;top:942px;width:1920px;height:138px;background:#000');
}
function waitImg(src) {
  return new Promise(res => {
    if (!src) return res();
    const i = new Image();
    i.onload = () => { const d = i.decode ? i.decode() : Promise.resolve(); d.then(res, res); };
    i.onerror = () => res();
    i.src = src;
  });
}
function monoSplit(parent, value, unit, size) {
  const v = str(value), u = up(unit);
  if (v) el('span', `color:${C.ink}`, parent, up(v));
  if (u) el('span', `color:${C.acc};margin-left:${v ? '.45em' : '0'}`, parent, u);
}

const BUILD = {}, FRAME = {}, LAYOUT = {};

// ═══ silencecard — the date, alone ══════════════════════════════════════════════════════════════════════════════════
BUILD.silencecard = () => {
  voidGround();
  const g = parts;
  const ttl = up(S.title || S.date || S.value || '');
  g.title = el('div', `position:absolute;left:960px;top:480px;font-family:${FH};font-weight:800;font-size:96px;line-height:1;
    letter-spacing:.12em;padding-left:.12em;color:${C.ink};white-space:nowrap;opacity:0;transform-origin:50% 50%`, scene, ttl);
  g.title._base = 'translate(-50%,-50%)';
  const sb = up(S.sub || S.place || '');
  if (sb) {
    g.sub = el('div', `position:absolute;left:960px;top:580px;font-family:${FL};font-weight:600;font-size:36px;line-height:1;
      letter-spacing:.24em;padding-left:.24em;color:${C.mute};white-space:nowrap;opacity:0`, scene, sb);
    g.sub._base = 'translate(-50%,-50%)';
  }
  setT(g.title); setT(g.sub);
};
LAYOUT.silencecard = () => {
  const g = parts;
  fitW(g.title, 1640, 96, 40);
  if (g.sub) fitW(g.sub, 1500, 44, 26);
};
FRAME.silencecard = t => {
  const g = parts, x = SS(t, XS, DD);
  const pre = B(clamp(num(S.pre, 0), 0, 3));
  const p = SS(t, pre, pre + B(1.5));
  g.title.style.opacity = (p * (1 - x)).toFixed(3);
  setT(g.title, ` scale(${(1 + 0.04 * p).toFixed(4)})`);
  if (g.sub) { const q = SS(t, pre + B(0.5), pre + B(1.6)); g.sub.style.opacity = (q * (1 - x)).toFixed(3); }
};

// ═══ title — chapter rule, the title revealed by the line's write-head ══════════════════════════════════════════════
BUILD.title = () => {
  voidGround();
  const g = parts;
  g.x0 = 360; g.x1 = 1560; g.y = 548;
  g.L = svgLayer();
  g.line = stroke(g.L, `M${g.x0} ${g.y} H${g.x1}`, C.ink, 2);
  g.t0 = stroke(g.L, `M${g.x0} ${g.y - 8} V${g.y + 8}`, C.acc, 2);
  g.t1 = stroke(g.L, `M${g.x1} ${g.y - 8} V${g.y + 8}`, C.acc, 2);
  const idx = str(S.index || S.chapter || '');
  if (idx) {
    g.idx = el('div', `position:absolute;left:${g.x0}px;top:${g.y - 146}px;font-family:${FM};font-size:22px;line-height:1;
      letter-spacing:.1em;color:${C.acc};white-space:nowrap;opacity:0`, scene, up(idx));
  }
  g.title = el('div', `position:absolute;left:${g.x0}px;top:${g.y - 26}px;font-family:${FH};font-weight:800;font-size:56px;
    line-height:1.05;letter-spacing:.12em;color:${C.ink};white-space:nowrap;clip-path:inset(-30% 100% -30% 0)`, scene,
    up(S.title || S.text || ''));
  g.title._base = 'translateY(-100%)'; setT(g.title);
  const sb = up(S.sub || '');
  if (sb) {
    g.sub = el('div', `position:absolute;left:${g.x0}px;top:${g.y + 22}px;font-family:${FL};font-weight:600;font-style:italic;
      font-size:28px;line-height:1.1;letter-spacing:.1em;color:${C.mute};white-space:nowrap;opacity:0`, scene, sb);
  }
};
LAYOUT.title = () => {
  const g = parts;
  fitW(g.title, g.x1 - g.x0, 76, 36);
  if (g.sub) fitW(g.sub, g.x1 - g.x0, 28, 18);
  g.tw = Math.max(1, g.title.offsetWidth);
};
FRAME.title = t => {
  const g = parts, x = SS(t, XS, DD), k = 1 - x;
  draw(g.t0, EO(t, B(0.05), B(0.2)) * k);
  const lp = EO(t, B(0.15), B(0.85));
  draw(g.line, lp * k);
  draw(g.t1, EO(t, B(0.85), B(1.0)) * k);
  const head = lp * k * (g.x1 - g.x0);
  const rev = clamp(head / (g.tw || 1));
  g.title.style.clipPath = `inset(-30% ${((1 - rev) * 100).toFixed(2)}% -30% 0)`;
  settle(g.idx, t, B(0.5), B(0.8), x);
  settle(g.sub, t, B(1.0), B(1.3), x);
};

// ═══ floatframe — the stroked archive panel ═════════════════════════════════════════════════════════════════════════
BUILD.floatframe = () => {
  const g = parts;
  if (!GR) voidGround();
  else el('div', 'position:absolute;inset:0;background:linear-gradient(90deg,rgba(11,13,18,.55) 0%,rgba(11,13,18,.2) 60%,rgba(11,13,18,.35) 100%)');
  const cap = up(S.caption || S.name || S.place || ''), sb = up(S.sub || '');
  if (PH) {
    g.pan = el('div', `position:absolute;left:1180px;top:240px;width:600px;height:600px;box-sizing:border-box;border:2px solid ${C.ink};
      background:#000;overflow:hidden;transform-origin:50% 50%`, scene);
    g.ph = photoBox(PH, 0, 0, 596, 596, 'center 45%', g.pan);
    g.cap = el('div', `position:absolute;right:140px;top:836px;text-align:right;white-space:nowrap;opacity:0`, scene);
    if (cap) g.c1 = el('div', `font-family:${FL};font-weight:600;font-size:24px;line-height:1.2;letter-spacing:.1em;color:${C.ink}`, g.cap, cap);
    if (sb) g.c2 = el('div', `font-family:${FL};font-weight:600;font-style:italic;font-size:20px;line-height:1.25;letter-spacing:.1em;color:${C.sub}`, g.cap, sb);
  } else {   // no photo: the place in type, anchored to a rule written from the right edge
    g.L = svgLayer();
    g.rule = stroke(g.L, 'M1780 560 H1300', C.ink, 2);
    g.cap = el('div', `position:absolute;right:140px;top:470px;text-align:right;white-space:nowrap;opacity:0`, scene);
    g.cap._base = 'translateY(-50%)';
    if (cap) g.c1 = el('div', `font-family:${FL};font-weight:600;font-size:64px;line-height:1.05;letter-spacing:.06em;color:${C.ink}`, g.cap, cap);
    if (sb) {
      g.sub2 = el('div', `position:absolute;right:140px;top:580px;text-align:right;font-family:${FL};font-weight:600;font-style:italic;
        font-size:28px;line-height:1.2;letter-spacing:.1em;color:${C.sub};white-space:nowrap;opacity:0`, scene, sb);
    }
  }
};
LAYOUT.floatframe = () => {
  const g = parts;
  if (PH) { if (g.c1) fitW(g.c1, 900, 30, 20); if (g.c2) fitW(g.c2, 900, 24, 16); }
  else { if (g.c1) fitW(g.c1, 1300, 64, 30); if (g.sub2) fitW(g.sub2, 1300, 28, 18); }
};
FRAME.floatframe = t => {
  const g = parts, x = SS(t, XS, DD);
  if (GR) ground.style.transform = `scale(${(1.03 + 0.0025 * t).toFixed(5)})`;
  const p = SS(t, 0, B(0.7));
  if (g.pan) {
    const tilt = 3 * (1 - SS(t, 0, B(0.9)));
    const tx = (1 - p) * 900 + x * 900;
    g.pan.style.transform = `translateX(${tx.toFixed(1)}px) rotate(${tilt.toFixed(3)}deg)`;
    g.ph._img.style.transform = `scale(${(1.03 + 0.003 * t).toFixed(5)})`;
    const q = settle(g.cap, t, B(0.9), B(1.2), x);
    if (x > 0) setT(g.cap, ` translateX(${(x * 900).toFixed(1)}px) translateY(${((1 - q) * 6).toFixed(2)}px)`);
  } else {
    draw(g.rule, EO(t, B(0.1), B(0.7)) * (1 - x));
    settle(g.cap, t, B(0.5), B(0.8), x);
    settle(g.sub2, t, B(0.75), B(1.05), x);
  }
};

// ═══ wave_trace — three stacked receiver traces, the centre one drawn from the printout's intensities ═══════════════
function codeValues(code) {   // printout encoding: 0-9 as is, A=10 ... Z=35, blank = 0
  return Array.from(code).map(ch => /[0-9]/.test(ch) ? +ch : (/[A-Z]/.test(ch) ? ch.charCodeAt(0) - 55 : 0));
}
BUILD.wave_trace = () => {
  voidGround();
  const g = parts;
  g.L = svgLayer();
  const code = up(S.code || '').replace(/\s+/g, '').slice(0, 24);
  const vals = codeValues(code);
  const real = vals.length >= 2 && Math.max.apply(null, vals) > 0;
  const X0 = 200, X1 = 1720, YC = 424, AMP = 150;
  const n = real ? vals.length : 0, vmax = real ? Math.max.apply(null, vals) : 1;
  const kx = [0], ky = [0];
  if (real) vals.forEach((v, i) => { kx.push((i + 0.5) / n); ky.push(v / vmax); });
  kx.push(1); ky.push(0);
  const f = xf => {
    if (!real) return 0.92 * Math.exp(-Math.pow((xf - 0.5) / 0.15, 2) / 2);
    let k = 0;
    while (k < kx.length - 2 && xf > kx[k + 1]) k++;
    const u = clamp((xf - kx[k]) / ((kx[k + 1] - kx[k]) || 1));
    const p0 = ky[Math.max(0, k - 1)], p1 = ky[k], p2 = ky[k + 1], p3 = ky[Math.min(ky.length - 1, k + 2)];
    const y = 0.5 * (2 * p1 + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u);
    return clamp(y, 0, 1.1);
  };
  const N = 380;
  g.sx = []; g.sy = []; g.cum = [0];
  let d = '';
  for (let i = 0; i <= N; i++) {
    const xf = i / N, x = X0 + xf * (X1 - X0), y = YC - AMP * f(xf);
    g.sx.push(x); g.sy.push(y);
    d += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
    if (i) g.cum.push(g.cum[i - 1] + Math.hypot(x - g.sx[i - 1], y - g.sy[i - 1]));
  }
  g.total = g.cum[N] || 1;
  g.top = stroke(g.L, 'M280 378 H1640', C.mute, 2);
  g.bot = stroke(g.L, 'M280 470 H1640', C.mute, 2);
  g.mid = stroke(g.L, d, C.ink, 2);
  if (real) {
    let tk = '';
    for (let i = 0; i <= n; i++) { const x = X0 + (X1 - X0) * i / n; tk += `M${x.toFixed(1)} 480 V488`; }
    g.ticks = stroke(g.L, tk, C.mute, 1.5);
    g.chars = vals.map((v, i) => {
      const x = X0 + (X1 - X0) * (i + 0.5) / n;
      const e = el('div', `position:absolute;left:${x.toFixed(1)}px;top:494px;font-family:${FM};font-size:18px;line-height:1;
        color:${C.mute};white-space:nowrap;opacity:0`, scene, code.charAt(i));
      e._base = 'translateX(-50%)'; setT(e);
      return { e, x };
    });
  } else g.chars = [];
  g.cur = sv('path', { d: 'M0 -16 V16', stroke: C.acc, 'stroke-width': 2, fill: 'none' }, g.L);
  g.cur.style.opacity = 0;
  if (str(S.value) || str(S.unit)) {
    g.lab = el('div', `position:absolute;left:960px;top:540px;font-family:${FM};font-size:26px;line-height:1;letter-spacing:.08em;
      white-space:nowrap;opacity:0`, scene);
    monoSplit(g.lab, S.value, S.unit);
    g.lab._base = 'translateX(-50%)'; setT(g.lab);
  }
};
function traceHead(p) {
  const g = parts, target = clamp(p) * g.total, c = g.cum;
  let lo = 0, hi = c.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (c[m] < target) lo = m; else hi = m; }
  const u = clamp((target - c[lo]) / ((c[hi] - c[lo]) || 1));
  return [lerp(g.sx[lo], g.sx[hi], u), lerp(g.sy[lo], g.sy[hi], u)];
}
LAYOUT.wave_trace = () => { if (parts.lab) fitW(parts.lab, 1400, 40, 22); };
FRAME.wave_trace = t => {
  const g = parts, x = SS(t, XS, DD), k = 1 - x;
  const po = EO(t, 0, B(1.0)), pc = EO(t, B(0.1), B(1.2));
  draw(g.top, po * k); draw(g.bot, po * k); draw(g.mid, pc * k);
  draw(g.ticks, EO(t, B(0.35), B(1.3)) * k);
  const hp = pc * k, hd = traceHead(hp);
  g.cur.setAttribute('transform', `translate(${hd[0].toFixed(1)} ${hd[1].toFixed(1)})`);
  const cop = SS(t, B(0.1), B(0.2)) * (1 - SS(t, B(1.1), B(1.35))) * k;
  g.cur.style.opacity = (hp > 0.001 ? cop : 0).toFixed(3);
  for (let i = 0; i < g.chars.length; i++) {
    const c = g.chars[i];
    c.e.style.opacity = (SM(clamp((hd[0] - c.x + 12) / 36)) * k).toFixed(3);
  }
  settle(g.lab, t, B(1.2), B(1.6), x);
};

// ═══ countdown — the seventy-two second readout ═════════════════════════════════════════════════════════════════════
BUILD.countdown = () => {
  voidGround();
  const g = parts;
  g.val = str(S.value || '72');
  const size = clamp(num(S.size, 96), 32, 140);
  g.num = el('div', `position:absolute;left:960px;top:820px;font-family:${FM};font-size:${size}px;line-height:1;letter-spacing:.04em;
    color:${C.ink};white-space:nowrap;opacity:0`, scene, g.val);
  g.num._base = 'translate(-50%,-50%)'; setT(g.num);
  const u = up(S.unit || '');
  if (u) {
    g.unit = el('div', `position:absolute;left:1100px;top:820px;font-family:${FM};font-size:20px;line-height:1;letter-spacing:.14em;
      color:${C.mute};white-space:nowrap;opacity:0`, scene, u);
    g.unit._base = 'translateY(-50%)'; setT(g.unit);
  }
  g.L = svgLayer();
  g.rule = stroke(g.L, 'M800 852 H1120', C.acc, 2);
  const nv = parseInt(g.val.replace(/[^0-9]/g, ''), 10);
  const nt = (nv >= 2 && nv <= 240) ? nv : 0;
  if (nt) {
    const major = Math.max(0, Math.floor(num(S.major, 0)));
    let dm = '', dM = '';
    for (let i = 0; i <= nt; i++) {
      const xx = (800 + 320 * i / nt).toFixed(1);
      if (major > 0 && i % major === 0) dM += `M${xx} 860 V872`; else dm += `M${xx} 860 V865`;
    }
    g.tk = stroke(g.L, dm, C.mute, 1);
    if (dM) g.tkM = stroke(g.L, dM, C.acc, 2);
  }
};
LAYOUT.countdown = () => {
  const g = parts;
  g.numW = g.num.offsetWidth || 60;
  if (g.unit) fitW(g.unit, 640, 34, 20);
};
FRAME.countdown = t => {
  const g = parts, x = SS(t, XS, DD), k = 1 - x;
  const op = SS(t, 0, B(0.15)) * k;
  const chars = Array.from(g.val), n = Math.max(1, chars.length);
  let s = '';
  for (let i = 0; i < chars.length; i++) {
    const lock = B(0.8) + (i + 1) * B(0.8) / n;
    if (t >= lock || !/[0-9]/.test(chars[i])) s += chars[i];
    else s += String(Math.floor(hsh(Math.floor(t * 12), i + 1) * 10) % 10);
  }
  if (g.num.textContent !== s) g.num.textContent = s;
  g.num.style.opacity = op.toFixed(3);
  if (g.unit) {
    g.unit.style.left = (960 + (g.numW || 60) / 2 + 22).toFixed(1) + 'px';
    g.unit.style.opacity = (SS(t, B(1.2), B(1.5)) * k).toFixed(3);
  }
  draw(g.rule, EO(t, B(0.8), B(1.6)) * (x > 0 ? 1 : 1));
  draw(g.tk, EO(t, B(0.9), B(1.7)));
  draw(g.tkM, EO(t, B(1.0), B(1.8)));
  const PS = B(1.6);
  let pulse = 1;
  if (t > PS) { const ph = ((t - PS) / 0.5) % 1; pulse = 0.55 + 0.45 * Math.pow(1 - ph, 3); }
  if (g.rule) { g.rule.setAttribute('stroke-opacity', pulse.toFixed(3)); g.rule.style.opacity = g.rule.style.opacity === '0' ? 0 : k; }
  if (g.tk) g.tk.style.opacity = g.tk.style.opacity === '0' ? 0 : k;
  if (g.tkM) g.tkM.style.opacity = g.tkM.style.opacity === '0' ? 0 : k;
};

// ═══ printcall — the bracket locks onto the circled code ════════════════════════════════════════════════════════════
BUILD.printcall = () => {
  voidGround();
  const g = parts;
  g.code = up(S.code || '').replace(/\s+/g, '').slice(0, 16);
  g.mx = frac(S.mark_x, 0.5); g.my = frac(S.mark_y, 0.5);
  const lab = up(S.label || '');
  if (PH) {
    const bw = 1100, bh = 460, bx = 410, by = 300;
    g.ph = photoBox(PH, bx, by, bw, bh, `${(g.mx * 100).toFixed(2)}% ${(g.my * 100).toFixed(2)}%`, scene);
    g.ph._img.style.filter = 'grayscale(.18) saturate(.62) brightness(.9) contrast(1.1)';
    g.ph.style.opacity = 0;
    const ms = clamp(num(S.mark_size, 120), 30, 300);
    g.cx = bx + g.mx * bw; g.cy = by + g.my * bh; g.hw = ms / 2; g.hh = ms / 2;
    g.mode = 'side';
  } else if (g.code) {
    // no scan: the code in type, each character with the intensity it encodes (a fact read off the printout)
    const vals = codeValues(g.code), n = g.code.length;
    const cell = Math.min(128, 1400 / Math.max(1, n));
    g.cell = cell;
    g.row = el('div', `position:absolute;left:960px;top:430px;white-space:nowrap;font-size:0`, scene);
    g.row._base = 'translate(-50%,-50%)'; setT(g.row);
    g.vrow = el('div', `position:absolute;left:960px;top:546px;white-space:nowrap;font-size:0`, scene);
    g.vrow._base = 'translate(-50%,-50%)'; setT(g.vrow);
    g.cells = []; g.vcells = [];
    for (let i = 0; i < n; i++) {
      g.cells.push(el('span', `display:inline-block;width:${cell}px;text-align:center;font-family:${FM};font-size:${Math.round(cell * 0.94)}px;
        line-height:1;color:${C.ink};opacity:0`, g.row, g.code.charAt(i)));
      g.vcells.push(el('span', `display:inline-block;width:${cell}px;text-align:center;font-family:${FM};font-size:22px;line-height:1;
        color:${C.mute};opacity:0`, g.vrow, String(vals[i])));
    }
    g.cx = 960; g.cy = 462; g.hw = n * cell / 2 + 28; g.hh = 122;
    g.mode = 'down';
  } else {
    g.mode = 'none';
  }
  g.L = svgLayer();
  if (g.mode !== 'none') {
    g.br = sv('path', { d: '', fill: 'none', stroke: C.red, 'stroke-width': 2, 'stroke-linecap': 'butt', 'stroke-linejoin': 'miter' }, g.L);
    g.br.style.opacity = 0;
  }
  const showCode = PH && g.code;
  if (g.mode !== 'none' && (showCode || lab)) {
    g.lab = el('div', `position:absolute;left:0;top:0;white-space:nowrap;opacity:0`, scene);
    if (showCode) g.l1 = el('div', `font-family:${FM};font-size:32px;line-height:1.1;letter-spacing:.08em;color:${C.ink}`, g.lab, g.code);
    if (lab) g.l2 = el('div', `font-family:${FL};font-weight:600;font-size:26px;line-height:1.2;letter-spacing:.08em;color:${C.ink}`, g.lab, lab);
  }
};
LAYOUT.printcall = () => {
  const g = parts;
  if (!g.lab) return;
  if (g.l1) fitW(g.l1, 520, 44, 28);
  if (g.l2) fitW(g.l2, 520, 34, 22);
  const lw = Math.max(80, g.lab.offsetWidth), lh = Math.max(30, g.lab.offsetHeight);
  const cx = g.cx, cy = g.cy, hw = g.hw, hh = g.hh;
  if (g.mode === 'down') {
    const y0 = cy + hh, y1 = Math.min(y0 + 70, 860 - lh);
    g.lead = stroke(g.L, `M${cx} ${y0} V${y1}`, C.acc, 2);
    g.lab.style.left = cx + 'px'; g.lab.style.top = (y1 + 14) + 'px'; g.lab.style.textAlign = 'center';
    g.lab._base = 'translateX(-50%)';
    return;
  }
  const right = cx + hw + 194 + lw <= 1800;
  const left = !right && cx - hw - 194 - lw >= 120;
  const sx = right || !left ? 1 : -1;
  const upward = cy - hh - 40 - lh / 2 >= 160;
  const sy = upward ? -1 : 1;
  const ax = cx + sx * hw, ay = cy + sy * hh;
  const ex = ax + sx * 40, ey = clamp(ay + sy * 40, 160 + lh / 2, 920 - lh / 2);
  const lx = ax + sx * 180;
  g.lead = stroke(g.L, `M${ax.toFixed(1)} ${ay.toFixed(1)} L${ex.toFixed(1)} ${ey.toFixed(1)} H${lx.toFixed(1)}`, C.acc, 2);
  if (sx > 0) { g.lab.style.left = (lx + 14) + 'px'; g.lab.style.textAlign = 'left'; }
  else { g.lab.style.left = Math.max(40, lx - 14 - lw) + 'px'; g.lab.style.textAlign = 'right'; }
  g.lab.style.top = ey + 'px';
  g.lab._base = 'translateY(-50%)';
};
function bracketPath(cx, cy, hw, hh) {
  const L = Math.max(8, Math.min(18, Math.min(hw, hh) * 0.5));
  let d = '';
  [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([sx, sy]) => {
    const px = cx + sx * hw, py = cy + sy * hh;
    d += `M${(px - sx * L).toFixed(1)} ${py.toFixed(1)} H${px.toFixed(1)} V${(py - sy * L).toFixed(1)}`;
  });
  return d;
}
FRAME.printcall = t => {
  const g = parts, x = SS(t, XS, DD), k = 1 - x;
  // the silence first: an empty frame, then the printout surfaces from the dark
  if (g.ph) {
    g.ph.style.opacity = (SS(t, B(0.8), B(1.8)) * (1 - 0.35 * x)).toFixed(3);
    g.ph._img.style.transform = `scale(${(1.02 + 0.0025 * t).toFixed(5)})`;
  }
  if (g.cells) {
    for (let i = 0; i < g.cells.length; i++) {
      const a = B(0.8) + i * B(0.11);
      g.cells[i].style.opacity = (t >= a ? 1 : 0) * k;
      g.vcells[i].style.opacity = (SS(t, B(1.5) + i * B(0.06), B(1.75) + i * B(0.06)) * k).toFixed(3);
    }
  }
  if (g.br) {
    const a = B(2.0), lock = SS(t, a, a + B(0.25));
    const rel = SS(t, XS, Math.min(DD, XS + 0.3));
    const s = 1 + 0.8 * (1 - lock) + 0.6 * rel;
    g.br.setAttribute('d', bracketPath(g.cx, g.cy, g.hw * s, g.hh * s));
    g.br.style.opacity = (SS(t, a, a + B(0.12)) * (1 - rel)).toFixed(3);
  }
  draw(g.lead, EO(t, B(2.25), B(2.65)) * k);
  settle(g.lab, t, B(2.65), B(2.95), x);
};

// ═══ subjectid — name plate mask wipe ═══════════════════════════════════════════════════════════════════════════════
BUILD.subjectid = () => {
  voidGround();
  const g = parts;
  g.big = !PH;
  if (PH) {
    g.ph = photoBox(PH, 880, 160, 860, 770, 'center 22%', scene);
    g.ph.style.webkitMaskImage = 'linear-gradient(90deg, transparent 0%, #000 24%, #000 100%)';
    g.ph.style.maskImage = 'linear-gradient(90deg, transparent 0%, #000 24%, #000 100%)';
    g.ph.style.opacity = 0;
  }
  const xx = 400, y = g.big ? 500 : 700, rw = g.big ? 640 : 360;
  g.nameW = el('div', `position:absolute;left:${xx}px;top:${y - (g.big ? 92 : 54)}px;white-space:nowrap;clip-path:inset(-20% 100% -20% 0)`, scene);
  g.name = el('div', `display:inline-block;font-family:${FL};font-weight:600;font-size:${g.big ? 84 : 42}px;line-height:1;
    letter-spacing:.04em;color:${C.ink};white-space:nowrap`, g.nameW, up(S.name || S.subject || ''));
  g.L = svgLayer();
  g.rule = stroke(g.L, `M${xx} ${y} H${xx + rw}`, C.acc, 2);
  const role = up(S.role || S.sub || '');
  if (role) {
    g.role = el('div', `position:absolute;left:${xx}px;top:${y + 14}px;font-family:${FL};font-weight:600;font-style:italic;
      font-size:${g.big ? 30 : 20}px;line-height:1.15;letter-spacing:.08em;color:${C.sub};white-space:nowrap;opacity:0`, scene, role);
  }
};
LAYOUT.subjectid = () => {
  const g = parts, mw = g.big ? 1120 : 460;
  fitW(g.name, mw, g.big ? 84 : 42, 22);
  if (g.role) fitW(g.role, mw, g.big ? 30 : 20, 14);
};
FRAME.subjectid = t => {
  const g = parts, x = SS(t, XS, DD), k = 1 - x;
  if (g.ph) {
    const p = SS(t, 0, B(0.4));
    g.ph.style.opacity = (Math.min(1, p * 1.4) * k).toFixed(3);
    g.ph.style.transform = `translateX(${((1 - p) * 140).toFixed(1)}px)`;
    g.ph._img.style.transform = `scale(${(1.02 + 0.003 * t).toFixed(5)})`;
  }
  const r = SS(t, B(0.2), B(0.7));
  const hide = clamp(1 - r + x);
  g.nameW.style.clipPath = `inset(-20% ${(hide * 100).toFixed(2)}% -20% 0)`;
  draw(g.rule, EO(t, B(0.2), B(0.7)) * k);
  settle(g.role, t, B(0.7), B(1.0), x);
};

// ═══ dimline — frequency dimension line ═════════════════════════════════════════════════════════════════════════════
BUILD.dimline = () => {
  voidGround();
  const g = parts;
  g.L = svgLayer();
  const sp = Array.isArray(S.span) ? S.span : [];
  let s0 = frac(sp[0], 0.22), s1 = frac(sp[1], 0.72);
  if (s1 - s0 < 0.08) { s0 = 0.22; s1 = 0.72; }
  if (PH) {
    const bx = 240, by = 210, bw = 1280, bh = 600;
    g.ph = photoBox(PH, bx, by, bw, bh, 'center 50%', scene);
    g.ph.style.opacity = 0;
    const lyMax = (880 - 40 - by) / bh;
    g.y = by + Math.min(frac(S.line_y, 0.68), lyMax) * bh;
    g.x0 = bx + s0 * bw; g.x1 = bx + s1 * bw;
    g.noteX = 1556; g.noteY = g.y; g.noteAlign = 'left'; g.noteMax = 340;
  } else {
    // no photo: one wavelength, measured — the frequency drawn as the length it implies
    const X0 = 360, X1 = 1560, YW = 450, A = 64, per = 400;
    let d = '';
    for (let xx = X0; xx <= X1; xx += 4) d += (xx === X0 ? 'M' : 'L') + xx + ' ' + (YW - A * Math.sin((xx - X0) / per * Math.PI * 2)).toFixed(1);
    g.wave = stroke(g.L, d, C.ink, 2);
    const c1 = X0 + per * 1.25, c2 = X0 + per * 2.25;
    g.y = 620; g.x0 = c1; g.x1 = c2;
    g.ext = stroke(g.L, `M${c1} ${YW - A + 10} V${g.y + 10} M${c2} ${YW - A + 10} V${g.y + 10}`, C.mute, 1);
    g.noteX = 960; g.noteY = 716; g.noteAlign = 'center'; g.noteMax = 1200;
  }
  g.line = stroke(g.L, `M${g.x0.toFixed(1)} ${g.y.toFixed(1)} H${g.x1.toFixed(1)}`, C.ink, 2);
  g.ticks = [
    stroke(g.L, `M${g.x0.toFixed(1)} ${g.y.toFixed(1)} V${(g.y - 7).toFixed(1)}`, C.ink, 2),
    stroke(g.L, `M${g.x0.toFixed(1)} ${g.y.toFixed(1)} V${(g.y + 7).toFixed(1)}`, C.ink, 2),
    stroke(g.L, `M${g.x1.toFixed(1)} ${g.y.toFixed(1)} V${(g.y - 7).toFixed(1)}`, C.ink, 2),
    stroke(g.L, `M${g.x1.toFixed(1)} ${g.y.toFixed(1)} V${(g.y + 7).toFixed(1)}`, C.ink, 2),
  ];
  if (str(S.value) || str(S.unit)) {
    g.val = el('div', `position:absolute;left:${((g.x0 + g.x1) / 2).toFixed(1)}px;top:${(g.y + 22).toFixed(1)}px;font-family:${FM};
      font-size:24px;line-height:1;letter-spacing:.08em;white-space:nowrap;opacity:0`, scene);
    monoSplit(g.val, S.value, S.unit);
    g.val._base = 'translateX(-50%)'; setT(g.val);
  }
  const note = up(S.note || S.sub || '');
  if (note) {
    g.note = el('div', `position:absolute;left:${g.noteX}px;top:${g.noteY}px;font-family:${FL};font-weight:600;font-style:italic;
      font-size:24px;line-height:1.15;letter-spacing:.1em;color:${C.mute};white-space:nowrap;text-align:${g.noteAlign};opacity:0`, scene, note);
    g.note._base = g.noteAlign === 'center' ? 'translateX(-50%)' : 'translateY(-50%)'; setT(g.note);
  }
};
LAYOUT.dimline = () => {
  const g = parts;
  if (g.val) fitW(g.val, Math.max(220, Math.min(900, (g.x1 - g.x0) + 260)), 24, 16);
  if (g.note) fitW(g.note, g.noteMax, 24, 14);
};
FRAME.dimline = t => {
  const g = parts, x = SS(t, XS, DD), k = 1 - x;
  let o = 0;   // beat offset: without the photo the wave is drawn first
  if (g.ph) {
    g.ph.style.opacity = (SS(t, 0, B(0.5)) * (1 - 0.4 * x)).toFixed(3);
    g.ph._img.style.transform = `scale(${(1.02 + 0.003 * t).toFixed(5)})`;
    o = B(0.3);
  } else {
    draw(g.wave, EO(t, 0, B(1.0)) * k);
    draw(g.ext, EO(t, B(0.8), B(1.1)) * k);
    o = B(1.0);
  }
  draw(g.line, EO(t, o, o + B(0.6)) * k);
  const tp = EO(t, o + B(0.6), o + B(0.9)) * k;
  for (let i = 0; i < g.ticks.length; i++) draw(g.ticks[i], tp);
  settle(g.val, t, o + B(0.9), o + B(1.3), x);
  settle(g.note, t, o + B(1.1), o + B(1.5), x);
};

// ═══ entry points ═══════════════════════════════════════════════════════════════════════════════════════════════════
function build() {
  vig.style.background = 'radial-gradient(ellipse 80% 76% at 50% 50%, rgba(0,0,0,0) 58%, rgba(0,0,0,.5) 100%)';
  try { (BUILD[TYPE] || BUILD.silencecard)(); } catch (e) { /* keep the frame dark rather than broken */ }
  letterbox();
  try { if (typeof grain === 'function') grain(0.03); } catch (e) { }
  const waits = [waitImg(PH)];
  if (document.fonts && document.fonts.ready) waits.push(document.fonts.ready.then(() => 0, () => 0));
  window.__wait = Promise.all(waits);
}
function frame(t) {
  t = clamp(num(t, 0), 0, Math.max(0, DD - 0.225));
  if (!parts._laid) {
    parts._laid = 1;
    try { const l = LAYOUT[TYPE]; if (l) l(); } catch (e) { }
  }
  try { const f = FRAME[TYPE]; if (f) f(t); } catch (e) { }
}
