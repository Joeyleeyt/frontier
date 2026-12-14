/* gen_how_leicester_city_b203 — TILTED PRINT ARCHIVE (learned)
   Film: "How Leicester City Won the Premier League at 5000-1" (2015-16 · Leicester · King Power Stadium).

   LEARNED, not invented: rebuilt from the edit grammar of a viral reference in this niche. Technique only — no name,
   no crest, no logo, no sting of the reference channel.

   The grammar: real footage and real photographs alternate with clean graphic panels that state ONE fact at a time.
   Photos land as tilted, white-bordered prints that slide in on smoothstep, hold, and clear together. Interviews sit
   in letterbox bars with a single lower-third name tag. Numbers live on a plain dark-navy ground, set in tracked gold
   caps or tabular mono, counting with staggered steps before they clear. Nothing is decorative: every device carries
   a name, a date, a number or a place.

   Types — on the dark ground: title · odds · ledger · polaroid
           on the footage / photos: nametag · letterbox · stamp · pair
   Fonts: LK Hero (Montserrat ExtraBold), LK Label (Poppins 500/700), LK Mono (Space Mono Bold).
   Everything on screen is computed from t alone; all motion is smoothstep (peak speed 1.5x the average) or a slow
   linear drift. The bottom 13% (y > 940) never carries text. */

const PP = (typeof P === 'object' && P) ? P : {};
const C = {
  ground: PP.ground || '#0A1628', ink: PP.ink || '#FFFFFF', accent: PP.accent || '#C9A54C',
  accent2: PP.accent2 || '#2B4C8C', muted: PP.muted || '#B8C2D1', bar: '#000000', paper: '#FBFAF6',
};
const FH = "'LK Hero','Montserrat','Arial Black',Arial,sans-serif";
const FL = "'LK Label','Poppins',Arial,sans-serif";
const FM = "'LK Mono','Space Mono','Courier New',monospace";
const NOM = { title: 5.0, odds: 4.5, polaroid: 6.0, nametag: 4.0, letterbox: 5.0, ledger: 5.0, pair: 4.5, stamp: 3.0 };
const TYPE = Object.prototype.hasOwnProperty.call(NOM, S.type) ? S.type : 'title';
const K = Math.min(1, D / (NOM[TYPE] || D));               // a scene cut short plays its beats faster, never skips one
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };   // smoothstep: every move of type and frame
const SS = (t, a, b) => (b <= a ? (t >= b ? 1 : 0) : SM(seg(t, a, b)));
const str = v => (v == null ? '' : String(v)).trim();
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const num = (v, d) => {
  const n = parseFloat(String(v == null ? '' : v).replace(/[^\d.\-]/g, ''));
  return isFinite(n) ? n : d;
};
const isImg = v => typeof v === 'string' && v.length > 32;
if (S.lang) { try { document.documentElement.lang = String(S.lang); } catch (e) { /* keep default */ } }

// ── colour helpers ──────────────────────────────────────────────────────────────────────────────────────────────────
function rgb(h) {
  h = str(h).replace('#', '');
  if (h.length === 3) h = h.split('').map(c => c + c).join('');
  const n = parseInt(h.slice(0, 6), 16);
  if (!isFinite(n)) return [0, 0, 0];
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function rgba(h, a) { const c = rgb(h); return `rgba(${c[0]},${c[1]},${c[2]},${a})`; }
function mix(a, b, p) { const x = rgb(a), y = rgb(b); return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * p)).join(',')})`; }

// ── DOM helpers ─────────────────────────────────────────────────────────────────────────────────────────────────────
function el(tag, css, parent, text) {
  const e = document.createElement(tag);
  if (css) e.style.cssText = css;
  if (text != null) e.textContent = text;
  (parent || scene).appendChild(e);
  return e;
}
const FITS = [], WAITS = [];
// shrink one nowrap line to maxW (re-run once the bundled fonts are ready, so the measure is true)
function fitW(e, maxW, big, small) {
  if (!e) return;
  const job = () => {
    e.style.fontSize = big + 'px';
    const w = Math.max(e.scrollWidth || 0, e.offsetWidth || 0);
    if (w > maxW && w > 0) e.style.fontSize = Math.max(small, Math.floor(big * maxW / w)) + 'px';
  };
  FITS.push(job); job();
}
function need(src) {
  if (!isImg(src)) return;
  WAITS.push(new Promise(res => {
    const i = new Image();
    i.onload = () => { const d = i.decode ? i.decode().catch(() => {}) : Promise.resolve(); d.then(res, res); };
    i.onerror = () => res();
    i.src = src;
  }));
}
function finish() {
  let fonts = Promise.resolve();
  try {
    if (document.fonts && document.fonts.load) {
      fonts = Promise.all([
        document.fonts.load(`800 140px 'LK Hero'`), document.fonts.load(`500 38px 'LK Label'`),
        document.fonts.load(`700 40px 'LK Label'`), document.fonts.load(`700 30px 'LK Mono'`),
      ]).catch(() => {}).then(() => (document.fonts.ready || Promise.resolve())).catch(() => {});
    }
  } catch (e) { fonts = Promise.resolve(); }
  const refit = fonts.then(() => { FITS.forEach(f => { try { f(); } catch (e) { /* ignore */ } }); });
  window.__wait = Promise.all(WAITS.concat([refit])).catch(() => {});
}
// split a line into letter spans (for left-to-right reveals and typed stamps)
function letters(parent, text) {
  return Array.from(str(text)).map(ch => el('span', 'display:inline-block;white-space:pre', parent, ch === ' ' ? '\u00A0' : ch));
}

// ── stages ──────────────────────────────────────────────────────────────────────────────────────────────────────────
let world = null;
function voidStage() {
  ground.style.backgroundImage = 'none';
  ground.style.background = `radial-gradient(ellipse 64% 58% at 50% 44%, ${mix(C.ground, C.accent2, 0.26)} 0%, ${C.ground} 60%, ${mix(C.ground, '#000000', 0.45)} 100%)`;
  ground.style.filter = 'none';
  ground.style.transform = 'none';
  world = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:50% 46%');
  vig.style.background = 'radial-gradient(ellipse 80% 76% at 50% 48%, rgba(0,0,0,0) 58%, rgba(0,0,0,.42) 100%)';
  try { grain(0.035); } catch (e) { /* grain optional */ }
}
function footStage(src) {
  const img = isImg(src) ? src : (isImg(S.ground) ? S.ground : '');
  if (img) {
    ground.style.backgroundImage = `url("${img}")`;
    ground.style.backgroundSize = 'cover';
    ground.style.backgroundPosition = 'center';
    ground.style.backgroundRepeat = 'no-repeat';
    need(img);
  } else {
    ground.style.backgroundImage = 'none';
    ground.style.background = C.ground;
  }
  ground.style.transformOrigin = '50% 50%';
  // natural grade, warm highlights, slight lift in the shadows
  el('div', 'position:absolute;inset:0;pointer-events:none;background:linear-gradient(180deg,rgba(255,200,140,.07),rgba(255,176,110,.04));mix-blend-mode:soft-light');
  el('div', 'position:absolute;inset:0;pointer-events:none;background:rgba(30,40,64,.06);mix-blend-mode:lighten');
  vig.style.background = 'radial-gradient(ellipse 85% 80% at 50% 50%, rgba(0,0,0,0) 62%, rgba(0,0,0,.28) 100%)';
}
// the slow lateral drift on footage (linear: peak speed = average speed)
function drift(t, amt) {
  const p = t / Math.max(D, 0.1), a = amt == null ? 0.03 : amt;
  ground.style.transform = `translateX(${lerp(-12, 12, p).toFixed(2)}px) scale(${(1.02 + a * p).toFixed(4)})`;
}
function voidCam(t) {
  if (!world) return;
  const p = t / Math.max(D, 0.1), ex = SS(t, OUT, D);
  world.style.transform = `translate(${lerp(8, -8, p).toFixed(2)}px,${(-8 * ex).toFixed(2)}px) scale(${(1 + 0.016 * p).toFixed(4)})`;
  world.style.opacity = String(1 - ex);
}
const exitP = t => SS(t, OUT, D);

// ═══ BUILD ══════════════════════════════════════════════════════════════════════════════════════════════════════════
const BUILD = {
  // Tracked title hold: gold wide-tracked caps at y 430, 600 px gold rule at 520, label at 570
  title() {
    voidStage();
    let hero = str(S.title || S.hero || S.text || S.name);
    let lab = str(S.label || S.sub || S.date);
    if (!hero && lab) { hero = lab; lab = ''; }
    const size = num(S.size, 168);
    if (str(S.chapter)) {
      parts.chap = el('div', `position:absolute;left:960px;top:318px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FM};font-weight:700;font-size:26px;letter-spacing:.24em;color:${C.muted};text-transform:uppercase`, world, str(S.chapter));
      fitW(parts.chap, 1200, 26, 16);
    }
    parts.hero = el('div', `position:absolute;left:960px;top:430px;transform:translate(-50%,-50%);white-space:nowrap;
      font-family:${FH};font-weight:800;font-size:${size}px;line-height:1.1;letter-spacing:.18em;padding-left:.18em;
      text-transform:uppercase;color:${C.accent};text-shadow:0 0 34px ${rgba(C.accent, 0.18)}`, world);
    parts.letters = letters(parts.hero, hero);
    fitW(parts.hero, 1720, size, 52);
    parts.rule = el('div', `position:absolute;left:660px;top:519px;width:600px;height:3px;background:${C.accent};
      transform:scaleX(0);transform-origin:50% 50%`, world);
    if (lab) {
      parts.label = el('div', `position:absolute;left:960px;top:570px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FL};font-weight:500;font-size:38px;line-height:1.3;letter-spacing:.16em;text-transform:uppercase;color:${C.ink};opacity:0`, world, lab);
      fitW(parts.label, 1500, 38, 22);
    }
  },

  // Odds count: a giant figure that rolls like a betting-shop odometer and lands on the price, label beneath
  odds() {
    voidStage();
    const raw = S.value != null ? S.value : (S.to != null ? S.to : S.odds);
    const to = num(raw, NaN);
    const from = num(S.from, 0);
    const suffix = str(S.suffix), prefix = str(S.prefix);
    const size = num(S.size, 220);
    parts.row = el('div', `position:absolute;left:960px;top:380px;transform:translate(-50%,-50%);white-space:nowrap;
      font-family:${FH};font-weight:800;font-size:${size}px;line-height:1.12;color:${C.ink};letter-spacing:0;opacity:0`, world);
    parts.static = !isFinite(to) || Math.abs(to) >= 1e9;
    if (parts.static) {
      el('span', 'display:inline-block;white-space:pre', parts.row, prefix + str(raw) + suffix);
    } else {
      parts.from = Math.abs(from); parts.to = Math.abs(Math.round(to));
      if (prefix) el('span', 'display:inline-block;vertical-align:top;line-height:1.12em;white-space:pre;padding-right:.04em', parts.row, prefix);
      const nd = Math.max(1, Math.min(9, String(Math.round(Math.max(parts.from, parts.to))).length));
      parts.cells = [];
      for (let i = 0; i < nd; i++) {
        const cell = el('div', `display:inline-block;position:relative;width:.8em;height:1.12em;overflow:hidden;vertical-align:top;
          -webkit-mask-image:linear-gradient(180deg,transparent 0,#000 10%,#000 90%,transparent 100%);
          mask-image:linear-gradient(180deg,transparent 0,#000 10%,#000 90%,transparent 100%)`, parts.row);
        const strip = el('span', 'position:absolute;left:0;top:0;width:100%;height:1.12em;text-align:center;line-height:1.12em;display:block;transform-origin:50% 50%', cell, '0');
        /* one live digit per cell: the glyph is the only text box, so nothing sits outside its cell */
        strip._pl = Math.pow(10, nd - 1 - i);
        parts.cells.push(strip);
      }
      if (suffix) el('span', 'display:inline-block;vertical-align:top;line-height:1.12em;white-space:pre;padding-left:.03em', parts.row, suffix);
    }
    fitW(parts.row, 1720, size, 100);
    if (str(S.kicker)) {
      parts.kick = el('div', `position:absolute;left:960px;top:176px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FL};font-weight:500;font-size:34px;letter-spacing:.18em;text-transform:uppercase;color:${C.muted};opacity:0`, world, str(S.kicker));
      fitW(parts.kick, 1400, 34, 20);
    }
    if (str(S.label)) {
      parts.label = el('div', `position:absolute;left:960px;top:640px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FM};font-weight:700;font-size:38px;letter-spacing:.12em;text-transform:uppercase;color:${C.accent};opacity:0`, world, str(S.label));
      fitW(parts.label, 1600, 38, 22);
    }
  },

  // Tilted print stack: up to five white-bordered prints, scattered across the centre band, captioned
  polaroid() {
    const imgs = [S.photo, S.ground].filter(isImg);
    voidStage();
    imgs.forEach(need);
    let caps = arr(S.captions).map(str).filter(Boolean);
    if (!caps.length) caps = [S.caption, S.place, S.subject].map(str).filter(Boolean);
    if (!caps.length && str(S.heading)) caps = [str(S.heading)];
    let n = imgs.length ? Math.max(3, Math.min(5, Math.round(num(S.count, 4)))) : Math.max(3, Math.min(5, caps.length || 3));
    if (imgs.length && caps.length > n) n = Math.min(5, caps.length);
    const SL5 = [[500, 455], [755, 520], [960, 430], [1175, 515], [1420, 455]];
    const slots = [];
    for (let i = 0; i < n; i++) {
      if (n === 5) slots.push(SL5[i].slice());
      else slots.push([n > 1 ? lerp(400, 1520, i / (n - 1)) : 960, i % 2 ? 515 : 450]);
    }
    const CROP = [[1.0, 50, 32], [1.0, 50, 50], [1.7, 32, 38], [1.55, 70, 46], [1.35, 55, 68]];
    parts.prints = [];
    for (let i = 0; i < n; i++) {
      const cx = clamp(slots[i][0] + (rnd() - 0.5) * 24, 330, 1590);
      const cy = clamp(slots[i][1] + (rnd() - 0.5) * 30, 390, 545);
      let r = (i % 2 ? 1 : -1) * (2 + rnd() * 5);
      r = clamp(r, -8, 7);
      const pr = el('div', `position:absolute;left:0;top:0;width:360px;height:420px;background:${C.paper};
        box-shadow:0 26px 50px rgba(0,0,0,.5),0 3px 8px rgba(0,0,0,.35);z-index:${10 + i};will-change:transform`, world);
      const win = el('div', `position:absolute;left:16px;top:16px;width:328px;height:316px;overflow:hidden;background:${C.ground}`, pr);
      const img = imgs.length ? imgs[i % imgs.length] : '';
      if (img) {
        const cr = CROP[i % CROP.length];
        el('div', `position:absolute;inset:0;background:url("${img}") ${cr[1]}% ${cr[2]}%/cover no-repeat;
          transform-origin:${cr[1]}% ${cr[2]}%;transform:scale(${cr[0]});filter:saturate(.96) contrast(1.04) sepia(.07)`, win);
        el('div', 'position:absolute;inset:0;box-shadow:inset 0 0 0 1px rgba(0,0,0,.14),inset 0 0 34px rgba(0,0,0,.2)', win);
      } else {
        // no photo: the print becomes a type card (the fact itself), never an empty frame
        const tx = el('div', `position:absolute;left:24px;right:24px;top:50%;transform:translateY(-50%);text-align:center;
          font-family:${FL};font-weight:700;font-size:34px;line-height:1.18;color:${C.ink};overflow-wrap:break-word`, win, caps[i] || '');
        tx.style.maxHeight = '280px'; tx.style.overflow = 'hidden';
        if (str(S.date)) el('div', `position:absolute;left:0;right:0;bottom:22px;text-align:center;font-family:${FM};font-weight:700;
          font-size:20px;letter-spacing:.14em;color:${C.accent};text-transform:uppercase`, win, str(S.date));
      }
      el('div', `position:absolute;left:16px;top:346px;width:328px;height:2px;background:${C.accent}`, pr);
      const capText = img ? (caps[i] || '') : '';
      if (capText) {
        const cap = el('div', `position:absolute;left:180px;top:383px;transform:translate(-50%,-50%);white-space:nowrap;
          font-family:${FL};font-weight:500;font-size:26px;line-height:1.2;color:${C.ground}`, pr, capText);
        fitW(cap, 320, 26, 15);
      }
      const side = Math.abs(cx - 960) < 60 ? 0 : (cx < 960 ? -1 : 1);
      pr._cx = cx; pr._cy = cy; pr._r = r; pr._i = i;
      pr._sx = side === 0 ? cx : cx + side * 1400;
      pr._sy = side === 0 ? cy - 1050 : cy - 150;
      pr._sr = r - (side === 0 ? 4 : side * 6);
      pr.style.transform = `translate(${pr._sx - 180}px,${pr._sy - 210}px) rotate(${pr._sr}deg)`;
      parts.prints.push(pr);
    }
    if (str(S.heading)) {
      parts.head = el('div', `position:absolute;left:960px;top:96px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FL};font-weight:500;font-size:34px;letter-spacing:.18em;text-transform:uppercase;color:${C.ink};opacity:0`, world, str(S.heading));
      fitW(parts.head, 1200, 34, 20);
    }
    if (str(S.date) && imgs.length) {
      parts.date = el('div', `position:absolute;right:40px;top:60px;height:56px;box-sizing:border-box;padding:0 14px;min-width:240px;
        display:flex;align-items:center;justify-content:center;border:2px solid ${C.muted};white-space:nowrap;
        font-family:${FM};font-weight:700;font-size:22px;letter-spacing:.08em;text-transform:uppercase;color:${C.ink};opacity:0`, world, str(S.date));
      fitW(parts.date, 700, 22, 15);
    }
  },

  // Lower-third name tag on sharp interview footage
  nametag() {
    footStage(S.frame);
    const name = str(S.name || S.subject), role = str(S.role || S.title);
    if (!name && !role) return;
    parts.pill = el('div', `position:absolute;left:120px;top:800px;height:96px;min-width:460px;max-width:1200px;box-sizing:border-box;
      padding:0 40px 0 30px;border-radius:48px;background:${rgba(C.accent2, 0.9)};display:flex;flex-direction:column;justify-content:center;
      box-shadow:0 10px 30px rgba(0,0,0,.28);opacity:0`);
    if (name) {
      const m = el('div', 'overflow:hidden;line-height:1.08', parts.pill);
      parts.name = el('div', `white-space:nowrap;font-family:${FL};font-weight:700;font-size:40px;line-height:1.08;color:${C.ink}`, m, name);
      fitW(parts.name, 1100, 40, 24);
    }
    if (role) {
      const m = el('div', 'overflow:hidden;line-height:1.25;margin-top:2px', parts.pill);
      parts.role = el('div', `white-space:nowrap;font-family:${FL};font-weight:500;font-size:26px;line-height:1.25;letter-spacing:.08em;
        text-transform:uppercase;color:${C.muted}`, m, role);
      fitW(parts.role, 1100, 26, 16);
    }
  },

  // Letterbox interview: bars close to a 1920x800 window; an optional place/date line sits IN the top bar
  letterbox() {
    footStage(S.frame);
    const bh = clamp(num(S.bar, 140), 80, 140);
    parts.bh = bh;
    parts.top = el('div', `position:absolute;left:0;top:0;width:1920px;height:${bh}px;background:${C.bar};transform:translateY(-100%)`);
    parts.bot = el('div', `position:absolute;left:0;bottom:0;width:1920px;height:${bh}px;background:${C.bar};transform:translateY(100%)`);
    if (str(S.line)) {
      parts.line = el('div', `position:absolute;left:120px;top:${bh / 2}px;transform:translateY(-50%);white-space:nowrap;
        font-family:${FL};font-weight:500;font-size:24px;letter-spacing:.2em;text-transform:uppercase;color:${C.muted};opacity:0`, parts.top, str(S.line));
      fitW(parts.line, 1100, 24, 16);
    }
    if (str(S.date)) {
      parts.date = el('div', `position:absolute;right:120px;top:${bh / 2}px;transform:translateY(-50%);white-space:nowrap;
        font-family:${FM};font-weight:700;font-size:30px;letter-spacing:.12em;text-transform:uppercase;color:${C.accent};opacity:0`, parts.top, str(S.date));
      fitW(parts.date, 480, 30, 20);
    }
  },

  // Season ledger: four mono columns that count up in staggered steps; the points figure in gold
  ledger() {
    voidStage();
    let cols = arr(S.columns || S.figures).map(c => (c && typeof c === 'object') ? { value: c.value != null ? c.value : c.figure, label: c.label }
      : { value: c, label: '' });
    if (!cols.length) {
      const vs = arr(S.values), ls = arr(S.labels);
      cols = vs.map((v, i) => ({ value: v, label: ls[i] }));
    }
    if (!cols.length && S.value != null) cols = [{ value: S.value, label: S.label }];
    cols = cols.filter(c => str(c.value)).slice(0, 5);
    const n = cols.length, CW = 300, GAP = 40;
    const total = n * CW + Math.max(0, n - 1) * GAP, x0 = 960 - total / 2;
    const acc = S.accent != null && isFinite(Number(S.accent)) ? Math.round(Number(S.accent)) : n - 1;
    parts.cols = cols.map((c, i) => {
      const sv = str(c.value);
      const m = sv.match(/^(\D*?)(-?\d[\d,]*(?:\.\d+)?)(.*)$/);
      const col = { x: x0 + i * (CW + GAP) };
      if (m) {
        col.pre = m[1]; col.post = m[3]; col.comma = m[2].indexOf(',') >= 0;
        col.dec = (m[2].split('.')[1] || '').length;
        col.target = parseFloat(m[2].replace(/,/g, ''));
        if (!isFinite(col.target)) col.target = null;
      }
      col.show = v => col.target == null ? sv : col.pre + (col.comma ? fmt(v, col.dec) : v.toFixed(col.dec)) + col.post;
      col.fig = el('div', `position:absolute;left:${col.x}px;top:404px;width:${CW}px;height:150px;text-align:center;white-space:nowrap;
        font-family:${FM};font-weight:700;font-size:120px;line-height:150px;color:${i === acc ? C.accent : C.ink};opacity:0`, world);
      col.span = el('span', `display:inline-block;width:${sv.length}ch;text-align:right`, col.fig, sv);
      fitW(col.fig, CW, 120, 56);
      if (str(c.label)) {
        col.lab = el('div', `position:absolute;left:${col.x + CW / 2}px;top:584px;transform:translateX(-50%);white-space:nowrap;
          font-family:${FL};font-weight:500;font-size:40px;letter-spacing:.12em;text-transform:uppercase;color:${C.muted};opacity:0`, world, str(c.label));
        fitW(col.lab, CW, 40, 22);
      }
      if (i === acc) col.rule = el('div', `position:absolute;left:${col.x + CW / 2 - 80}px;top:566px;width:160px;height:3px;background:${C.accent};transform:scaleX(0)`, world);
      if (i > 0) col.div = el('div', `position:absolute;left:${col.x - GAP / 2}px;top:424px;width:1px;height:200px;background:${rgba(C.muted, 0.28)};transform:scaleY(0)`, world);
      return col;
    });
    if (str(S.heading)) {
      parts.head = el('div', `position:absolute;left:960px;top:300px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FL};font-weight:500;font-size:34px;letter-spacing:.18em;text-transform:uppercase;color:${C.ink};opacity:0`, world, str(S.heading));
      fitW(parts.head, 1500, 34, 20);
    }
    if (str(S.note)) {
      parts.note = el('div', `position:absolute;left:960px;top:712px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FM};font-weight:700;font-size:36px;letter-spacing:.12em;text-transform:uppercase;color:${C.accent};opacity:0`, world, str(S.note));
      fitW(parts.note, 1500, 36, 22);
    }
    if (!n && !parts.head) {
      parts.head = el('div', `position:absolute;left:960px;top:470px;transform:translateX(-50%);white-space:nowrap;
        font-family:${FH};font-weight:800;font-size:96px;letter-spacing:.18em;text-transform:uppercase;color:${C.accent};opacity:0`, world, str(S.title || S.label));
      fitW(parts.head, 1700, 96, 40);
    }
  },

  // Split pair: the person's photo left, the match moment right, a 4 px gold seam at x 960
  pair() {
    const L = isImg(S.photo) ? S.photo : '';
    const R = isImg(S.frame) ? S.frame : (isImg(S.ground) ? S.ground : '');
    ground.style.backgroundImage = 'none';
    ground.style.background = C.ground;
    ground.style.transform = 'none';
    need(L); need(R);
    const half = (x, img, pos, cap, sub) => {
      const pan = el('div', `position:absolute;left:${x}px;top:0;width:958px;height:1080px;overflow:hidden;background:${C.ground};opacity:0`);
      const o = { pan };
      if (img) {
        o.img = el('div', `position:absolute;inset:0;background:url("${img}") ${pos}/cover no-repeat;transform-origin:50% 40%;
          filter:saturate(1.02) contrast(1.03)`, pan);
        el('div', 'position:absolute;left:0;top:0;width:100%;height:360px;background:linear-gradient(180deg,rgba(10,22,40,.85),rgba(10,22,40,0))', pan);
        if (cap) {
          o.cap = el('div', `position:absolute;left:60px;top:80px;white-space:nowrap;font-family:${FL};font-weight:500;font-size:30px;
            letter-spacing:.12em;text-transform:uppercase;color:${C.ink};text-shadow:0 2px 10px rgba(0,0,0,.6);opacity:0`, pan, cap);
          fitW(o.cap, 840, 30, 18);
          o.rule = el('div', `position:absolute;left:60px;top:132px;width:56px;height:3px;background:${C.accent};transform:scaleX(0);transform-origin:0 50%`, pan);
        }
        if (sub) {
          o.sub = el('div', `position:absolute;left:60px;top:148px;white-space:nowrap;font-family:${FM};font-weight:700;font-size:22px;
            letter-spacing:.1em;text-transform:uppercase;color:${C.muted};text-shadow:0 2px 8px rgba(0,0,0,.6);opacity:0`, pan, sub);
          fitW(o.sub, 840, 22, 14);
        }
      } else {
        // no image for this half: it states its fact in type on the navy ground
        o.big = el('div', `position:absolute;left:479px;top:470px;transform:translate(-50%,-50%);white-space:nowrap;font-family:${FH};
          font-weight:800;font-size:92px;letter-spacing:.1em;padding-left:.1em;text-transform:uppercase;color:${x ? C.ink : C.accent};opacity:0`, pan, cap || '');
        fitW(o.big, 820, 92, 34);
        if (sub) {
          o.sub = el('div', `position:absolute;left:479px;top:560px;transform:translateX(-50%);white-space:nowrap;font-family:${FM};font-weight:700;
            font-size:26px;letter-spacing:.12em;text-transform:uppercase;color:${C.muted};opacity:0`, pan, sub);
          fitW(o.sub, 820, 26, 16);
        }
      }
      return o;
    };
    parts.L = half(0, L, 'center 25%', str(S.left || S.subject), str(S.left_sub));
    parts.R = half(962, R, 'center center', str(S.right), str(S.right_sub));
    parts.seam = el('div', `position:absolute;left:958px;top:0;width:4px;height:1080px;background:${C.accent};transform:scaleY(0)`);
  },

  // Corner date stamp: a hairline mono dateline, top right, on the match footage
  stamp() {
    footStage(S.frame);
    const place = str(S.place), date = str(S.date);
    const one = str(S.text) || (!place || !date ? (date || place || str(S.label)) : '');
    if (!one && !(place && date)) return;
    parts.box = el('div', `position:absolute;right:40px;top:60px;height:56px;min-width:240px;max-width:1300px;box-sizing:border-box;padding:0 14px;
      display:flex;align-items:center;justify-content:center;white-space:nowrap;border:2px solid ${C.muted};background:${rgba(C.ground, 0.32)};
      font-family:${FM};font-weight:700;font-size:22px;letter-spacing:.08em;text-transform:uppercase;color:${C.ink};
      transform-origin:100% 0;opacity:0`);
    parts.chars = [];
    if (one) parts.chars = letters(parts.box, one);
    else {
      const a = el('span', 'white-space:pre', parts.box); parts.chars = parts.chars.concat(letters(a, place));
      el('span', `display:inline-block;width:1px;height:26px;background:${C.muted};margin:0 14px;opacity:.8`, parts.box);
      const b = el('span', `white-space:pre;color:${C.accent}`, parts.box); parts.chars = parts.chars.concat(letters(b, date));
    }
    fitW(parts.box, 1300, 22, 14);
  },
};

// ═══ FRAME ══════════════════════════════════════════════════════════════════════════════════════════════════════════
const FRAME = {
  title(t) {
    voidCam(t);
    const L = parts.letters || [], n = L.length || 1;
    L.forEach((s, i) => {
      const a = B(0.04 + 0.78 * i / n), p = SS(t, a, a + B(0.42));
      s.style.opacity = p.toFixed(3);
      s.style.transform = `translateY(${((1 - p) * 26).toFixed(2)}px)`;
      s.style.filter = p < 1 ? `blur(${((1 - p) * 6).toFixed(2)}px)` : 'none';
    });
    if (parts.rule) parts.rule.style.transform = `scaleX(${SS(t, B(0.6), B(1.2)).toFixed(4)})`;
    if (parts.chap) {
      const p = SS(t, B(0.2), B(0.7));
      parts.chap.style.opacity = p.toFixed(3);
      parts.chap.style.transform = `translate(-50%,${((1 - p) * 10).toFixed(2)}px)`;
    }
    if (parts.label) {
      const p = SS(t, B(0.95), B(1.5));
      parts.label.style.opacity = p.toFixed(3);
      parts.label.style.transform = `translate(-50%,${((1 - p) * 14).toFixed(2)}px)`;
    }
  },

  odds(t) {
    voidCam(t);
    const ent = SS(t, 0, B(0.3));
    const land = SS(t, B(2.4), B(2.9));
    parts.row.style.opacity = ent.toFixed(3);
    parts.row.style.transform = `translate(-50%,-50%) scale(${(0.97 + 0.03 * ent).toFixed(4)})`;
    parts.row.style.textShadow = `0 0 ${Math.round(46 * land)}px ${rgba(C.accent, (0.32 * land).toFixed(3))}`;
    if (!parts.static && parts.cells) {
      const p = SS(t, B(0.05), B(2.5));
      const v = Math.abs(lerp(parts.from, parts.to, p));
      parts.cells.forEach(strip => {
        const pl = strip._pl;
        let pos;
        if (p >= 1) pos = Math.floor(parts.to / pl) % 10;
        else if (pl === 1) pos = v % 10;
        else {
          const d = Math.floor(v / pl) % 10, lower = (v % pl) / pl;
          pos = d + SM(clamp((lower - 0.92) / 0.08));
        }
        const di = ((Math.floor(pos + 0.5) % 10) + 10) % 10; strip.textContent = String(di); strip.style.transform = `scale(${(1 - 0.05 * Math.abs(pos - Math.round(pos))).toFixed(4)})`;
        const ref = p >= 1 ? parts.to : v;
        const lit = pl === 1 ? 1 : clamp((ref / pl - 0.92) / 0.08);
        strip.style.opacity = (0.16 + 0.84 * lit).toFixed(3);
      });
    }
    if (parts.kick) {
      const p = SS(t, B(0.2), B(0.7));
      parts.kick.style.opacity = p.toFixed(3);
      parts.kick.style.transform = `translate(-50%,${((1 - p) * 10).toFixed(2)}px)`;
    }
    if (parts.label) {
      const p = SS(t, B(2.3), B(2.8));
      parts.label.style.opacity = p.toFixed(3);
      parts.label.style.transform = `translate(-50%,${((1 - p) * 14).toFixed(2)}px)`;
    }
  },

  polaroid(t) {
    voidCam(t);
    const prints = parts.prints || [], n = prints.length, lp = t / Math.max(D, 0.1);
    prints.forEach((pr, i) => {
      const a = B(0.25 * i), p = SS(t, a, a + B(0.55));
      const par = (i - (n - 1) / 2) * 7 * lp;               // the stack breathes apart very slowly
      const x = lerp(pr._sx, pr._cx, p) + par, y = lerp(pr._sy, pr._cy, p);
      const r = lerp(pr._sr, pr._r, p);
      pr.style.transform = `translate(${(x - 180).toFixed(2)}px,${(y - 210).toFixed(2)}px) rotate(${r.toFixed(3)}deg)`;
    });
    if (parts.head) {
      const p = SS(t, B(0.3), B(0.8));
      parts.head.style.opacity = p.toFixed(3);
      parts.head.style.transform = `translate(-50%,${((1 - p) * 10).toFixed(2)}px)`;
    }
    if (parts.date) {
      const p = SS(t, B(0.5), B(0.8));
      parts.date.style.opacity = p.toFixed(3);
      parts.date.style.transform = `scale(${(1.04 - 0.04 * p).toFixed(4)})`;
    }
  },

  nametag(t) {
    drift(t, 0.03);
    if (!parts.pill) return;
    const ex = exitP(t), p = SS(t, 0, B(0.4));
    parts.pill.style.opacity = (p * (1 - ex)).toFixed(3);
    parts.pill.style.transform = `translateX(${((1 - p) * -24).toFixed(2)}px)`;
    if (parts.name) parts.name.style.transform = `translateY(${((1 - SS(t, B(0.12), B(0.55))) * 105).toFixed(2)}%)`;
    if (parts.role) parts.role.style.transform = `translateY(${((1 - SS(t, B(0.25), B(0.7))) * 105).toFixed(2)}%)`;
  },

  letterbox(t) {
    drift(t, 0.03);
    const close = SS(t, 0, B(0.8)), open = SS(t, D - B(0.8), D);
    const k = close * (1 - open);
    parts.top.style.transform = `translateY(${(-(1 - k) * 100).toFixed(3)}%)`;
    parts.bot.style.transform = `translateY(${((1 - k) * 100).toFixed(3)}%)`;
    const tv = SS(t, B(0.6), B(1.1)) * (1 - SS(t, D - B(1.1), D - B(0.75)));
    if (parts.line) parts.line.style.opacity = tv.toFixed(3);
    if (parts.date) parts.date.style.opacity = tv.toFixed(3);
  },

  ledger(t) {
    voidCam(t);
    (parts.cols || []).forEach((c, i) => {
      const a = B(0.1 + 0.25 * i), p = SS(t, a, a + B(0.9));
      c.fig.style.opacity = SS(t, a, a + B(0.25)).toFixed(3);
      c.fig.style.transform = `translateY(${((1 - SS(t, a, a + B(0.4))) * 16).toFixed(2)}px)`;
      c.span.textContent = c.target == null ? c.show(0) : c.show(p >= 1 ? c.target : c.target * p);
      if (c.lab) {
        const q = SS(t, a + B(0.2), a + B(0.6));
        c.lab.style.opacity = q.toFixed(3);
        c.lab.style.transform = `translate(-50%,${((1 - q) * 10).toFixed(2)}px)`;
      }
      if (c.rule) c.rule.style.transform = `scaleX(${SS(t, a + B(0.6), a + B(1.1)).toFixed(4)})`;
      if (c.div) c.div.style.transform = `scaleY(${SS(t, a - B(0.1), a + B(0.4)).toFixed(4)})`;
    });
    if (parts.head) {
      const p = SS(t, 0, B(0.45));
      parts.head.style.opacity = p.toFixed(3);
      parts.head.style.transform = `translate(-50%,${((1 - p) * 10).toFixed(2)}px)`;
    }
    if (parts.note) {
      const n = (parts.cols || []).length;
      const a = B(0.1 + 0.25 * n + 0.6);
      const p = SS(t, a, a + B(0.5));
      parts.note.style.opacity = p.toFixed(3);
      parts.note.style.transform = `translate(-50%,${((1 - p) * 10).toFixed(2)}px)`;
    }
  },

  pair(t) {
    const ex = exitP(t), push = 1 + 0.04 * SS(t, 0, D);
    [parts.L, parts.R].forEach((o, k) => {
      if (!o) return;
      const p = SS(t, 0, B(0.4));
      o.pan.style.opacity = p.toFixed(3);
      o.pan.style.transform = `translateX(${((1 - p) * (k ? 36 : -36)).toFixed(2)}px)`;
      if (o.img) o.img.style.transform = `scale(${push.toFixed(4)})`;
      const c = SS(t, B(0.6), B(1.0)) * (1 - ex);
      if (o.cap) { o.cap.style.opacity = c.toFixed(3); o.cap.style.transform = `translateY(${((1 - c) * 10).toFixed(2)}px)`; }
      if (o.rule) o.rule.style.transform = `scaleX(${(SS(t, B(0.8), B(1.2)) * (1 - ex)).toFixed(4)})`;
      if (o.sub) o.sub.style.opacity = (SS(t, B(0.85), B(1.25)) * (1 - ex)).toFixed(3);
      if (o.big) {
        const q = SS(t, B(0.3), B(0.8)) * (1 - ex);
        o.big.style.opacity = q.toFixed(3);
        o.big.style.transform = `translate(-50%,calc(-50% + ${((1 - q) * 14).toFixed(2)}px)) scale(${(1 + 0.02 * t / Math.max(D, 0.1)).toFixed(4)})`;
      }
    });
    if (parts.seam) parts.seam.style.transform = `scaleY(${SS(t, B(0.1), B(0.6)).toFixed(4)})`;
  },

  stamp(t) {
    drift(t, 0.035);
    if (!parts.box) return;
    const ex = exitP(t), p = SS(t, 0, B(0.3));
    parts.box.style.opacity = (p * (1 - ex)).toFixed(3);
    parts.box.style.transform = `scale(${(1.04 - 0.04 * p).toFixed(4)})`;
    const ch = parts.chars || [], n = ch.length || 1;
    const shown = Math.floor(clamp(seg(t, B(0.12), B(0.6))) * n + 0.0001);
    ch.forEach((s, i) => { s.style.opacity = i < shown || t >= B(0.6) ? '1' : '0'; });
  },
};

function build() {
  (BUILD[TYPE] || BUILD.title)();
  finish();
}
function frame(t) {
  t = clamp(Number(t) || 0, 0, D);
  (FRAME[TYPE] || FRAME.title)(t);
}
