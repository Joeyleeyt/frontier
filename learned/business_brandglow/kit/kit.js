/* gen_msft — "How Microsoft Swallowed a $4 Billion AI Startup"
   Learned from a viral business documentary (v21/ms/STYLE.md): one glow colour from the subject's brand over
   near-black, black-and-white people, literal keywords, back-lit silhouettes, PART cards in metallic caps inside a
   HUD, an AI prompt bar that types the chapter's question, photo prints the camera dives into, a highlighter quote
   card, a chrome money count, a word that swaps. The camera never stops (smoothstep, peak 1.5x).
   This film glows Azure blue (the swallower); OpenAI keeps a cold mint as its own colour; red is one word at a time.
   Fonts: MM Sans (Montserrat var 100-900), MM UI (Inter var), MM Hand (Caveat). */

const CSS = `
.ms{font-family:'MM Sans',Montserrat,Helvetica,Arial,sans-serif}
.ui{font-family:'MM UI',Inter,Helvetica,Arial,sans-serif}
.hand{font-family:'MM Hand',Caveat,cursive}
.tnum{font-variant-numeric:tabular-nums;font-feature-settings:'tnum' 1}
.metal{background:linear-gradient(180deg,#FFFFFF 0%,#EAF6FF 36%,#A9D8FF 50%,#F4FBFF 64%,#C2E4FF 100%);
  -webkit-background-clip:text;background-clip:text;color:transparent}
.chrome{background:linear-gradient(180deg,#FFFFFF 0%,#D9DEE3 30%,#7D868F 50%,#EEF1F4 66%,#A7AFB7 100%);
  -webkit-background-clip:text;background-clip:text;color:transparent}
.sweep{background:linear-gradient(100deg,rgba(255,255,255,0) 42%,rgba(255,255,255,.95) 50%,rgba(255,255,255,0) 58%);
  background-size:300% 100%;-webkit-background-clip:text;background-clip:text;color:transparent}
.tag{display:inline-block;background:#F2F4F5;color:#0B0C0D;font-weight:700;padding:3px 12px 4px;border-radius:2px;white-space:nowrap}
`;

const BLUE = P.glow || '#3DB4FF', CORE = P.core || '#EAF6FF', MINT = P.mint || '#91FFCD', RED = P.red || '#E10505';
const HI = P.hi || '#F5FF23', GROUND = P.ground || '#070809', GRIDC = P.grid || '#202325', SLATE = P.slate || '#1E2A2C';
const DESK = P.desk || '#3E2B22', CARD = P.card || '#0C1722', PAPER = P.paper || '#F3ECEC';
const MSC = ['#F25022', '#7FBA00', '#00A4EF', '#FFB900'];          // the Microsoft mark's four panes (real colours)

/* ── small tools ─────────────────────────────────────────────────────────── */
const ss = x => { x = clamp(x); return x * x * (3 - 2 * x); };        // smoothstep: peak speed 1.5x the average
const sst = (t, a, b) => ss(seg(t, a, b));
function rgba(h, a) { h = String(h || '#000').replace('#', ''); if (h.length === 3) h = h.split('').map(c => c + c).join('');
  const n = parseInt(h, 16); return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`; }
function glowTS(c, s) { s = s == null ? 1 : s; return `0 0 ${3 * s}px ${CORE},0 0 ${14 * s}px ${c},0 0 ${38 * s}px ${rgba(c, .65)},0 0 ${90 * s}px ${rgba(c, .35)}`; }
function add(html, parent) { const e = $(html); (parent || CAM).appendChild(e); return e; }
function cnv(parent, w, h, css) { const c = document.createElement('canvas'); c.width = w || W; c.height = h || H;
  c.style.cssText = 'position:absolute;left:0;top:0;width:' + (w || W) + 'px;height:' + (h || H) + 'px;' + (css || '');
  (parent || CAM).appendChild(c); return c; }
function blurIn(el, p, o) {  // the After-Effects arrival: blurred, a touch too big, settles (no bounce)
  o = o || {}; const e = eo5(clamp(p)), dy = o.dy == null ? 0 : o.dy, sc = o.scale == null ? 1.08 : o.scale, b = o.blur == null ? 16 : o.blur;
  el.style.opacity = clamp(p * 2.2);
  el.style.filter = (p >= 1 ? '' : `blur(${(1 - e) * b}px) `) + (o.filter || '');
  el.style.transform = `translate3d(${(o.dx || 0) * (1 - e)}px,${dy * (1 - e)}px,0) scale(${lerp(sc, 1, e)})` + (o.tf || '');
}
function hashN(i, k) { let x = Math.sin((i + 1) * 127.1 + (k + 1) * 311.7 + (S.seed || 7) * 74.7) * 43758.5453; return x - Math.floor(x); }
function words(s) { return String(s || '').trim().split(/\s+/).filter(Boolean); }
function loadImg(src) { return new Promise(res => { if (!src) return res(null); const im = new Image(); im.onload = () => res(im); im.onerror = () => res(null); im.src = src; }); }
let CAM = null, FX = [], WAIT = [];
const later = p => { WAIT.push(p); return p; };

/* ── grounds ─────────────────────────────────────────────────────────────── */
function setup(kind) {
  ground.style.backgroundImage = 'none'; ground.style.background = GROUND;
  CAM = add('<div id="cam" style="position:absolute;inset:0;transform-origin:50% 50%"></div>', scene);
  vig.style.background = 'radial-gradient(ellipse at 50% 46%,rgba(0,0,0,0) 46%,rgba(0,0,0,.62) 100%)';
  grain(0.05);
  if (kind === 'grid') gridGround();
  if (kind === 'slate') { ground.style.background = `radial-gradient(ellipse at 50% 42%,#2E3A3B 0%,${SLATE} 45%,#0F1617 100%)`; }
  if (kind === 'desk') deskGround();
  if (kind === 'footage') {
    if (S.ground) { ground.style.backgroundImage = `url(${S.ground})`; ground.style.filter = 'grayscale(.35) brightness(.55) contrast(1.05)'; }
  }
}
function gridGround() {
  const c = cnv(CAM, W + 240, H + 140, 'left:-120px;top:-70px'), x = c.getContext('2d');
  x.fillStyle = GROUND; x.fillRect(0, 0, c.width, c.height);
  x.strokeStyle = GRIDC; x.lineWidth = 1.2;
  for (let gx = 12; gx < c.width; gx += 106) { x.beginPath(); x.moveTo(gx + .5, 0); x.lineTo(gx + .5, c.height); x.stroke(); }
  for (let gy = 26; gy < c.height; gy += 106) { x.beginPath(); x.moveTo(0, gy + .5); x.lineTo(c.width, gy + .5); x.stroke(); }
  const r = x.createRadialGradient(c.width / 2, c.height * .42, 80, c.width / 2, c.height * .5, c.width * .62);
  r.addColorStop(0, 'rgba(0,0,0,0)'); r.addColorStop(1, 'rgba(0,0,0,.78)'); x.fillStyle = r; x.fillRect(0, 0, c.width, c.height);
  dust(CAM, 26, .25);
}
function deskGround() {
  const c = cnv(CAM, W + 300, H + 200, 'left:-150px;top:-100px'), x = c.getContext('2d');
  const g = x.createRadialGradient(c.width * .55, c.height * .38, 60, c.width * .5, c.height * .5, c.width * .7);
  g.addColorStop(0, '#6A4A38'); g.addColorStop(.5, DESK); g.addColorStop(1, '#140D0A');
  x.fillStyle = g; x.fillRect(0, 0, c.width, c.height);
  const im = x.getImageData(0, 0, c.width, c.height), d = im.data;      // paper-grain noise + a few scratches
  for (let i = 0; i < d.length; i += 4) { const n = (hashN(i, 3) - .5) * 18; d[i] += n; d[i + 1] += n; d[i + 2] += n; }
  x.putImageData(im, 0, 0);
  x.strokeStyle = 'rgba(255,235,210,.07)'; x.lineWidth = 1;
  for (let i = 0; i < 26; i++) { const a = hashN(i, 9) * c.width, b = hashN(i, 4) * c.height; x.beginPath(); x.moveTo(a, b);
    x.quadraticCurveTo(a + 60 * hashN(i, 5), b + 40, a + 160 * hashN(i, 6) - 40, b + 120 * hashN(i, 7)); x.stroke(); }
  add(`<div style="position:absolute;left:-200px;top:-260px;width:1100px;height:900px;border-radius:50%;
       background:radial-gradient(closest-side,rgba(255,196,130,.30),rgba(255,160,90,0));mix-blend-mode:screen"></div>`);
  dust(CAM, 34, .45);
}
// floating dust: specks that drift upward on a few depth planes (the reference's prompt and print grounds)
function dust(parent, n, op) {
  const c = cnv(parent, W, H, 'pointer-events:none'), x = c.getContext('2d');
  const P_ = [...Array(n)].map((_, i) => ({ x: hashN(i, 1) * W, y: hashN(i, 2) * H, z: .3 + hashN(i, 3) * .9, r: 1 + hashN(i, 4) * 2.6 }));
  FX.push(t => { x.clearRect(0, 0, W, H);
    for (const p of P_) { const y = ((p.y - t * 14 * p.z) % H + H) % H, xx = p.x + Math.sin(t * .5 + p.y) * 10 * p.z;
      x.fillStyle = `rgba(235,240,240,${op * (0.35 + .65 * p.z)})`; x.beginPath(); x.arc(xx, y, p.r * p.z, 0, 7); x.fill(); } });
}

/* ── the Microsoft mark (the film's emblem) ──────────────────────────────── */
function mark(size, mode) {          // mode: color | metal | neon
  const s = size, q = s * .47, gap = s * .06;
  let h = `<svg width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" style="overflow:visible"><defs>
    <linearGradient id="mt" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".45" stop-color="#DDF0FF"/>
    <stop offset=".55" stop-color="#7FC4FF"/><stop offset="1" stop-color="#E8F5FF"/></linearGradient></defs>`;
  [[0, 0], [q + gap, 0], [0, q + gap], [q + gap, q + gap]].forEach(([a, b], i) => {
    if (mode === 'color') h += `<rect x="${a}" y="${b}" width="${q}" height="${q}" fill="${MSC[i]}"/>`;
    else if (mode === 'neon') h += `<rect x="${a + 3}" y="${b + 3}" width="${q - 6}" height="${q - 6}" fill="none" stroke="#FFFFFF" stroke-width="${Math.max(3, s * .022)}"/>`;
    else h += `<rect x="${a}" y="${b}" width="${q}" height="${q}" fill="url(#mt)" stroke="rgba(255,255,255,.9)" stroke-width="${s * .008}"/>
               <rect x="${a + q * .08}" y="${b + q * .08}" width="${q * .84}" height="${q * .84}" fill="none" stroke="rgba(30,90,160,.35)" stroke-width="${s * .01}"/>`;
  });
  return h + '</svg>';
}
function brandMark(brand, size) {     // a real brand's own mark where the kit can draw it; else its name set plainly
  const b = String(brand || '').toLowerCase();
  if (b.startsWith('microsoft') || b === 'msft') return `<span style="display:inline-flex;align-items:center;gap:${size * .28}px">${mark(size, 'color')}<span class="ui" style="font-weight:600;font-size:${size * 1.05}px;color:#F4F6F8;letter-spacing:-.01em">Microsoft</span></span>`;
  return `<span class="ui" style="font-weight:600;font-size:${size * 1.1}px;color:#F4F6F8;letter-spacing:-.02em">${esc(brand)}</span>`;
}

/* ── photographs: black-and-white people that sit in the dark ────────────── */
// S.cut (a real cutout, when the engine made one) is used as it is. Otherwise a flat studio background is keyed out
// by a flood fill from the border; a busy background falls back to a soft oval vignette into the ground.
function personImg(parent, src, box, o) {
  o = o || {};
  const wrap = add(`<div style="position:absolute;left:${box.x}px;top:${box.y}px;width:${box.w}px;height:${box.h}px"></div>`, parent);
  later(loadImg(S.cut || src).then(im => {
    if (!im) return;
    const c = document.createElement('canvas'), k = Math.min(1, 1400 / Math.max(im.width, im.height));
    c.width = Math.round(im.width * k); c.height = Math.round(im.height * k);
    const x = c.getContext('2d'); x.drawImage(im, 0, 0, c.width, c.height);
    let keyed = !!S.cut;
    if (!keyed) keyed = keyFlat(x, c.width, c.height);
    const id = x.getImageData(0, 0, c.width, c.height), d = id.data;
    for (let i = 0; i < d.length; i += 4) {          // B&W, contrast up, blacks kept deep
      let v = .299 * d[i] + .587 * d[i + 1] + .114 * d[i + 2]; v = clamp((v / 255 - .5) * (o.contrast || 1.28) + .5 + (o.lift || 0)) * 255;
      d[i] = d[i + 1] = d[i + 2] = v; }
    x.putImageData(id, 0, 0);
    // fit: cover the box, keep the head in it (portraits put the face in the top third)
    const r = Math.max(box.w / c.width, box.h / c.height), w = c.width * r, h = c.height * r;
    c.style.cssText = `position:absolute;width:${w}px;height:${h}px;left:${(box.w - w) / 2}px;top:${o.anchorTop ? 0 : box.h - h}px`;
    if (!keyed) {
      const m = 'radial-gradient(ellipse 46% 58% at 50% 46%,#000 52%,rgba(0,0,0,0) 100%)';
      c.style.webkitMaskImage = m; c.style.maskImage = m;
    } else {
      const m = 'linear-gradient(180deg,#000 78%,rgba(0,0,0,0) 100%)';     // the body fades out at the bottom
      c.style.webkitMaskImage = m; c.style.maskImage = m;
    }
    wrap.appendChild(c); wrap.dataset.keyed = keyed ? '1' : '0';
  }));
  return wrap;
}
function keyFlat(x, w, h) {
  const id = x.getImageData(0, 0, w, h), d = id.data, N = w * h;
  const at = i => [d[i * 4], d[i * 4 + 1], d[i * 4 + 2]];
  const bord = [];
  for (let i = 0; i < w; i += 4) { bord.push(at(i)); bord.push(at((h - 1) * w + i)); }
  for (let j = 0; j < h; j += 4) { bord.push(at(j * w)); bord.push(at(j * w + w - 1)); }
  const med = [0, 1, 2].map(k => bord.map(b => b[k]).sort((a, b) => a - b)[bord.length >> 1]);
  const spread = bord.filter(b => Math.abs(b[0] - med[0]) + Math.abs(b[1] - med[1]) + Math.abs(b[2] - med[2]) < 60).length / bord.length;
  if (spread < .55) return false;                   // the border is not one flat colour: not a studio portrait
  const bg = new Uint8Array(N), st = [];
  const near = p => { const o = p * 4; return Math.abs(d[o] - med[0]) + Math.abs(d[o + 1] - med[1]) + Math.abs(d[o + 2] - med[2]) < 54; };
  for (let i = 0; i < w; i++) { st.push(i, (h - 1) * w + i); } for (let j = 0; j < h; j++) { st.push(j * w, j * w + w - 1); }
  let n = 0;
  while (st.length) { const p = st.pop(); if (bg[p] || !near(p)) continue; bg[p] = 1; n++;
    const px = p % w, py = (p / w) | 0;
    if (px > 0) st.push(p - 1); if (px < w - 1) st.push(p + 1); if (py > 0) st.push(p - w); if (py < h - 1) st.push(p + w); }
  const share = n / N;
  if (share < .08 || share > .8) return false;
  // feather: alpha from a 5x5 box over the mask
  const a = new Float32Array(N);
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) { let s = 0, c = 0;
    for (let v = -2; v <= 2; v++) for (let u = -2; u <= 2; u++) { const ii = i + u, jj = j + v; if (ii < 0 || jj < 0 || ii >= w || jj >= h) continue; s += bg[jj * w + ii]; c++; }
    a[j * w + i] = 1 - s / c; }
  for (let p = 0; p < N; p++) d[p * 4 + 3] = Math.round(255 * a[p]);
  x.putImageData(id, 0, 0);
  return true;
}

/* ── silhouettes: people from behind, back-lit (the reference's staging for "people facing a power") ────────── */
function personPath(x, cx, base, h, k) {
  const tilt = (hashN(k, 11) - .5) * .12, hr = h * (.1 + hashN(k, 12) * .02);
  const top = base - h;
  x.beginPath();
  x.moveTo(cx - h * .40, base + 40);
  x.bezierCurveTo(cx - h * .40, top + h * .58, cx - h * .36, top + h * .44, cx - h * .12, top + h * .38);
  x.lineTo(cx - h * .06, top + h * .28); x.lineTo(cx + h * .06, top + h * .28);
  x.lineTo(cx + h * .12, top + h * .38);
  x.bezierCurveTo(cx + h * .36, top + h * .44, cx + h * .40, top + h * .58, cx + h * .40, base + 40);
  x.closePath();
  x.ellipse(cx + tilt * h * .3, top + h * .15, hr, hr * 1.28, tilt, 0, Math.PI * 2);
  for (let i = 0; i < 4; i++) {                       // hair: a few bumps so every head differs
    const a = -2.4 + i * .55 + hashN(k, 20 + i) * .3; x.moveTo(cx + Math.cos(a) * hr, top + h * .15 + Math.sin(a) * hr * 1.2);
    x.arc(cx + Math.cos(a) * hr * .92, top + h * .15 + Math.sin(a) * hr * 1.18, hr * (.22 + hashN(k, 30 + i) * .2), 0, 7); }
}
function crowd(c, rows, opt) {
  const x = c.getContext('2d'); opt = opt || {};
  rows.forEach((r, ri) => {
    for (let i = 0; i < r.n; i++) {
      const k = ri * 40 + i, cx = (i + .5 + (hashN(k, 1) - .5) * .5) * (c.width / r.n), h = r.h * (.88 + hashN(k, 2) * .22);
      x.save(); x.shadowColor = opt.rim || 'rgba(235,245,255,.85)'; x.shadowBlur = r.rim || 22;
      x.fillStyle = r.fill || '#050607'; personPath(x, cx, r.base, h, k); x.fill(); x.restore();
      x.fillStyle = r.fill || '#050607'; personPath(x, cx, r.base, h, k); x.fill();
    }
  });
}

/* ── icons (white line glyphs that glow) ─────────────────────────────────── */
function icon(kind, s) {
  const st = `fill="none" stroke="#FFFFFF" stroke-width="${s * .07}" stroke-linecap="round" stroke-linejoin="round"`;
  if (kind === 'lock') return `<svg width="${s}" height="${s}" viewBox="0 0 100 100"><rect x="20" y="44" width="60" height="46" rx="8" fill="#FFFFFF"/><path d="M34 44 V30 a18 18 0 0 1 36 0 V20" ${st} stroke-width="9"/></svg>`;
  if (kind === 'chip') return `<svg width="${s}" height="${s}" viewBox="0 0 100 100"><rect x="26" y="26" width="48" height="48" rx="6" ${st} stroke-width="7"/><rect x="40" y="40" width="20" height="20" fill="#FFFFFF"/>${[34, 50, 66].map(v => `<path d="M${v} 26 V12 M${v} 74 V88 M26 ${v} H12 M74 ${v} H88" ${st} stroke-width="6"/>`).join('')}</svg>`;
  if (kind === 'cloud') return `<svg width="${s}" height="${s}" viewBox="0 0 100 100"><path d="M28 74 h46 a16 16 0 0 0 0-32 a22 22 0 0 0-42-6 a17 17 0 0 0-4 38 z" fill="#FFFFFF"/></svg>`;
  if (kind === 'gpu') return `<svg width="${s}" height="${s}" viewBox="0 0 100 100"><rect x="10" y="30" width="80" height="40" rx="5" ${st} stroke-width="6"/><circle cx="38" cy="50" r="12" ${st} stroke-width="6"/><circle cx="66" cy="50" r="12" ${st} stroke-width="6"/></svg>`;
  return '';
}

/* ═══════════════════════════════ build ═══════════════════════════════════ */
function build() {
  const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
  const T = S.type;
  parts = {};

  /* TITLE — the film's emblem flashes in metallic, the title rises over it in glowing metallic caps, a light
     sweep crosses the letters, everything drifts toward the camera. */
  if (T === 'title') {
    setup('black');
    parts.em = add(`<div style="position:absolute;left:${960 - 270}px;top:${540 - 330}px;width:540px;height:540px;filter:drop-shadow(0 0 30px ${rgba(BLUE, .9)}) drop-shadow(0 0 90px ${rgba(BLUE, .5)})">${mark(540, 'metal')}</div>`);
    parts.t = add(`<div class="ms" style="position:absolute;left:0;width:1920px;top:470px;text-align:center;font-weight:900;font-size:128px;letter-spacing:-.01em;line-height:1;text-transform:uppercase;white-space:nowrap"><span class="metal" style="filter:drop-shadow(0 0 14px ${BLUE}) drop-shadow(0 0 42px ${rgba(BLUE, .6)})">${esc(S.text || '')}</span></div>`);
    parts.sw = add(`<div class="ms sweep" style="position:absolute;left:0;width:1920px;top:470px;text-align:center;font-weight:900;font-size:128px;letter-spacing:-.01em;line-height:1;text-transform:uppercase;white-space:nowrap">${esc(S.text || '')}</div>`);
    fit(parts.t, 1720, 128, 70); parts.sw.style.fontSize = parts.t.style.fontSize;
    parts.s = add(`<div class="ms" style="position:absolute;left:0;width:1920px;top:640px;text-align:center;font-weight:700;font-size:40px;letter-spacing:.16em;color:${CORE};text-transform:uppercase;text-shadow:${glowTS(BLUE, .6)}">${esc(S.sub || '')}</div>`);
  }

  /* CHAPTER — black, the emblem flashes, a dark plate wipes open, PART n over the chapter name in metallic heavy
     caps, a HUD of ticks and arcs turns slowly around it, the card settles back, fades to black. */
  else if (T === 'chapter') {
    setup('black');
    parts.em = add(`<div style="position:absolute;left:${960 - 260}px;top:${540 - 260}px;width:520px;height:520px;filter:drop-shadow(0 0 26px ${rgba(BLUE, .95)}) drop-shadow(0 0 80px ${rgba(BLUE, .5)})">${mark(520, S.emblem === 'neon' ? 'neon' : 'metal')}</div>`);
    let hud = `<svg width="1400" height="1000" viewBox="-700 -500 1400 1000" style="overflow:visible">`;
    for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4 + Math.PI / 8, r0 = 330, r1 = 372;
      hud += `<line x1="${Math.cos(a) * r0}" y1="${Math.sin(a) * r0}" x2="${Math.cos(a) * r1}" y2="${Math.sin(a) * r1}" stroke="${CORE}" stroke-width="2" opacity=".8"/>`;
      hud += `<circle cx="${Math.cos(a + .2) * 410}" cy="${Math.sin(a + .2) * 410}" r="2.5" fill="${CORE}" opacity=".7"/>`; }
    hud += `<path d="M -300 -150 A 335 335 0 0 1 -150 -300" stroke="${BLUE}" stroke-width="3" fill="none" opacity=".9"/>
            <path d="M 300 150 A 335 335 0 0 1 150 300" stroke="${BLUE}" stroke-width="3" fill="none" opacity=".9"/>
            <path d="M -440 0 L -400 0 M 400 0 L 440 0 M 0 -440 L 0 -400 M 0 400 L 0 440" stroke="${CORE}" stroke-width="2"/></svg>`;
    parts.hud = add(`<div style="position:absolute;left:260px;top:40px;width:1400px;height:1000px;filter:drop-shadow(0 0 8px ${BLUE})">${hud}</div>`);
    parts.plate = add(`<div style="position:absolute;left:${960 - 600}px;top:${540 - 128}px;width:1200px;height:256px;background:rgba(6,12,18,.74);
      box-shadow:inset 0 0 0 1px ${rgba(BLUE, .45)},0 0 60px rgba(0,0,0,.6)"></div>`);
    parts.pt = add(`<div class="ms" style="position:absolute;left:0;width:1920px;top:${540 - 102}px;text-align:center;font-weight:800;font-size:46px;letter-spacing:.04em;color:${CORE};text-transform:uppercase;text-shadow:${glowTS(BLUE, .55)}">${esc(S.tag || '')}</div>`);
    parts.t = add(`<div class="ms" style="position:absolute;left:0;width:1920px;top:${540 - 48}px;text-align:center;font-weight:900;font-size:150px;line-height:1;letter-spacing:-.005em;text-transform:uppercase;white-space:nowrap"><span class="metal" style="filter:drop-shadow(0 0 10px ${BLUE}) drop-shadow(0 0 34px ${rgba(BLUE, .7)})">${esc(S.text || '')}</span></div>`);
    fit(parts.t, 1120, 150, 70);
    parts.sw = add(`<div class="ms sweep" style="position:absolute;left:0;width:1920px;top:${540 - 48}px;text-align:center;font-weight:900;font-size:${parts.t.style.fontSize};line-height:1;letter-spacing:-.005em;text-transform:uppercase;white-space:nowrap">${esc(S.text || '')}</div>`);
  }

  /* PROMPT — an AI chat bar: the camera pushes onto it, the question types itself, the cursor clicks send, and the
     answer is the chapter: a small PART tag over a big glowing name. */
  else if (T === 'prompt') {
    setup('slate'); dust(CAM, 46, .5);
    parts.box = add(`<div style="position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:960px 560px"></div>`);
    parts.hd = add(`<div class="ui" style="position:absolute;left:0;width:1920px;top:376px;text-align:center;font-size:40px;font-weight:500;color:rgba(240,246,246,.92)">${esc(S.hint || 'What can I help with?')}</div>`, parts.box);
    parts.bar = add(`<div style="position:absolute;left:420px;top:458px;width:1080px;height:170px;border-radius:34px;background:rgba(255,255,255,.07);
      box-shadow:inset 0 0 0 1.5px rgba(255,255,255,.17),0 30px 80px rgba(0,0,0,.35)"></div>`, parts.box);
    parts.q = add(`<div class="ui" style="position:absolute;left:470px;top:486px;width:980px;font-size:36px;font-weight:400;color:rgba(255,255,255,.92);white-space:nowrap;overflow:hidden"></div>`, parts.box);
    parts.ph = add(`<div class="ui" style="position:absolute;left:470px;top:486px;font-size:36px;color:rgba(255,255,255,.42)">${esc(S.placeholder || 'Ask anything')}</div>`, parts.box);
    const pill = (x, w, label) => `<div class="ui" style="position:absolute;left:${x}px;top:560px;width:${w}px;height:50px;border-radius:25px;box-shadow:inset 0 0 0 1.5px rgba(255,255,255,.28);color:rgba(255,255,255,.75);font-size:22px;line-height:50px;text-align:center">${label}</div>`;
    add(pill(458, 50, '+') + pill(522, 140, 'Search') + pill(676, 150, 'Reason'), parts.box);
    parts.send = add(`<div style="position:absolute;left:1408px;top:548px;width:68px;height:68px;border-radius:50%;background:rgba(255,255,255,.88);display:flex;align-items:center;justify-content:center">
      <svg width="30" height="30" viewBox="0 0 30 30"><path d="M15 25 V6 M7 13 L15 5 L23 13" stroke="#111" stroke-width="3.2" fill="none" stroke-linecap="round"/></svg></div>`, parts.box);
    parts.cur = add(`<svg style="position:absolute;left:0;top:0" width="34" height="46" viewBox="0 0 34 46"><path d="M3 3 L3 37 L12 29 L18 43 L24 40 L18 27 L30 27 Z" fill="#fff" stroke="#111" stroke-width="2.4" stroke-linejoin="round"/></svg>`, parts.box);
    parts.rev = add(`<div style="position:absolute;left:0;top:0;width:1920px;height:1080px;opacity:0;transform-origin:960px 560px"></div>`);
    if (S.tag) add(`<div class="ms tag" style="position:absolute;left:50%;top:446px;transform:translateX(-50%);font-size:24px;letter-spacing:.06em">${esc(S.tag)}</div>`, parts.rev);
    parts.nm = add(`<div class="ui" style="position:absolute;left:0;width:1920px;top:492px;text-align:center;font-size:132px;font-weight:300;letter-spacing:-.01em;color:#F4F8F8;text-shadow:0 0 6px rgba(255,255,255,.9),0 0 30px rgba(255,255,255,.55),0 0 80px ${rgba(BLUE, .45)};white-space:nowrap">${esc(S.text || '')}</div>`, parts.rev);
    fit(parts.nm, 1700, 132, 70);
  }

  /* TRACKER — the person: a black-and-white photograph in the dark at the left third, their company's mark over
     the chest, the name typed in bold white beside them, one line under it with ONE word lit yellow, a man seen
     from behind at the right edge (the person they are dealing with). The camera pushes in slowly. */
  else if (T === 'tracker') {
    setup('grid');
    if (S.shoulder !== false) {
      const c = cnv(CAM, 900, 1080, 'left:1240px;top:0;filter:blur(1.2px)');
      const x = c.getContext('2d'); x.save(); x.shadowColor = 'rgba(200,215,230,.35)'; x.shadowBlur = 30; x.fillStyle = '#0C0E10';
      personPath(x, 470, 1080, 1060, 3); x.fill(); x.restore();
      const g = x.createLinearGradient(0, 0, 900, 0); g.addColorStop(0, 'rgba(120,130,140,.22)'); g.addColorStop(.4, 'rgba(20,22,24,0)');
      x.globalCompositeOperation = 'source-atop'; x.fillStyle = g; x.fillRect(0, 0, 900, 1080);
      parts.sh = c;
    }
    parts.ph = personImg(CAM, S.photo || S.frame || S.ground, { x: 90, y: 90, w: 760, h: 990 }, {});
    if (S.mark) parts.mk = add(`<div style="position:absolute;left:520px;top:640px;width:250px;height:250px;filter:drop-shadow(0 12px 30px rgba(0,0,0,.6))">${String(S.mark).toLowerCase().startsWith('micro') ? mark(250, 'color') : ''}</div>`);
    parts.nm = add(`<div class="ms" style="position:absolute;left:860px;top:300px;font-weight:700;font-size:92px;color:#F5F6F7;white-space:nowrap;letter-spacing:-.01em;text-shadow:0 2px 24px rgba(0,0,0,.6)"></div>`);
    parts.rl = add(`<div class="ms" style="position:absolute;left:866px;top:414px;width:900px;font-weight:600;font-size:34px;color:rgba(235,238,240,.92);line-height:1.3"></div>`);
    const key = String(S.key || '').toLowerCase();
    parts.rw = words(S.role).map(w => { const sp = document.createElement('span'); sp.textContent = w + ' ';
      if (key && key.split(/\s+/).includes(w.toLowerCase().replace(/[^\p{L}\p{N}%$]/gu, ''))) sp.style.color = HI;
      sp.style.opacity = 0; parts.rl.appendChild(sp); return sp; });
  }

  /* DATE — black grid, the YEAR pops in white, the person's face slides in beside it, ONE red word lands under it. */
  else if (T === 'date') {
    setup('grid');
    const cw = S.photo ? 1640 : 1920;                     // with a face at the right, the type centres in the rest
    parts.y = add(`<div class="ms" style="position:absolute;left:0;width:${cw}px;top:340px;text-align:center;font-weight:800;font-size:200px;color:#FFFFFF;line-height:1;letter-spacing:-.02em;text-shadow:0 0 40px rgba(255,255,255,.16)">${esc(S.year || '')}</div>`);
    if (S.day) parts.d = add(`<div class="ms" style="position:absolute;left:0;width:${cw}px;top:290px;text-align:center;font-weight:700;font-size:40px;letter-spacing:.24em;color:rgba(255,255,255,.75);text-transform:uppercase">${esc(S.day)}</div>`);
    if (S.photo) parts.f = personImg(CAM, S.photo, { x: 1330, y: 230, w: 520, h: 560 }, { anchorTop: true });
    if (S.word) {
      const wb = add(`<div class="ms" style="position:absolute;left:0;width:${cw}px;top:548px;text-align:center;font-weight:800;font-size:150px;color:${RED};line-height:1.1;letter-spacing:-.02em;white-space:nowrap"><span style="display:inline-block;padding:0 .08em">${esc(S.word)}</span></div>`);
      parts.w = wb.firstChild;                         // the wipe runs across the word itself, not the row
    }
  }

  /* CROWD — an audience seen from behind, back-lit; the WORD rises above their heads, two glowing icons beside it,
     red smoke climbs from the corners when the line turns dark (smoke: true). */
  else if (T === 'crowd') {
    setup('black');
    add(`<div style="position:absolute;left:260px;top:-120px;width:1400px;height:900px;border-radius:50%;background:radial-gradient(closest-side,rgba(225,238,255,.30),rgba(120,170,230,.10) 55%,rgba(0,0,0,0))"></div>`);
    parts.w = add(`<div class="ms" style="position:absolute;left:0;width:1920px;top:150px;text-align:center;font-weight:900;font-size:290px;line-height:1;color:#FFFFFF;letter-spacing:-.02em;white-space:nowrap;text-shadow:0 0 40px rgba(255,255,255,.35)">${esc(S.word || '')}</div>`);
    fit(parts.w, 1500, 290, 120);
    // 10-fps read: the word comes up letter by letter out of grey (each 0.3 s, 0.2 s apart), a small rise
    parts.wl = [...String(S.word || '')].map(ch => { const sp = document.createElement('span'); sp.textContent = ch;
      sp.style.display = 'inline-block'; sp.style.whiteSpace = 'pre'; return sp; });
    parts.w.textContent = ''; parts.wl.forEach(sp => parts.w.appendChild(sp));
    const ic = S.icons || 'none';
    if (ic !== 'none') { parts.ic = [300, 1460].map(x => add(`<div style="position:absolute;left:${x}px;top:330px;width:170px;height:170px;filter:drop-shadow(0 0 16px #fff) drop-shadow(0 0 50px rgba(255,255,255,.6))">${icon(ic, 170)}</div>`)); }
    if (S.smoke) { parts.sm = cnv(CAM, 960, 540, `width:1920px;height:1080px;filter:blur(14px);mix-blend-mode:screen`); }
    parts.cr = cnv(CAM, W + 200, H, 'left:-100px');
    crowd(parts.cr, [{ n: 9, h: 520, base: 1130, rim: 16, fill: '#0A0B0C' }, { n: 6, h: 760, base: 1240, rim: 26 }]);
  }

  /* BRAND — three people at glowing monitors seen from behind, the company's mark above them, a KICKER word drops in
     over it; a white label at the left, a pie meter filling at the right. */
  else if (T === 'brand') {
    setup('grid');
    // 10-fps read: the shot opens on a bright smoky bloom behind the desks that falls to the dark grid in 0.6 s
    parts.bloom = add(`<div style="position:absolute;left:-200px;top:-300px;width:2320px;height:1500px;background:radial-gradient(ellipse at 50% 55%,rgba(255,255,255,.95),rgba(225,230,236,.55) 35%,rgba(0,0,0,0) 70%)"></div>`);
    const dk = cnv(CAM, W, H); const x = dk.getContext('2d');
    [[560, 1], [960, 2], [1360, 3]].forEach(([cx, k]) => {
      x.save(); x.shadowColor = 'rgba(230,240,255,.9)'; x.shadowBlur = 40; x.fillStyle = '#F2F6FA'; x.fillRect(cx - 120, 818, 240, 150); x.restore();
      x.fillStyle = 'rgba(255,255,255,.95)'; x.fillRect(cx - 120, 818, 240, 150);
      x.save(); x.shadowColor = 'rgba(220,232,245,.5)'; x.shadowBlur = 14; x.fillStyle = '#08090A'; personPath(x, cx - 20 + k * 6, 1120, 360, k + 50); x.fill(); x.restore();
      x.fillStyle = '#08090A'; personPath(x, cx - 20 + k * 6, 1120, 360, k + 50); x.fill(); });
    x.fillStyle = '#060708'; x.fillRect(0, 990, W, 90);
    parts.mk = add(`<div style="position:absolute;left:0;width:1920px;top:440px;text-align:center;filter:drop-shadow(0 0 22px rgba(255,255,255,.18))">${brandMark(S.brand || 'Microsoft', 120)}</div>`);
    parts.k = add(`<div class="ms" style="position:absolute;left:0;width:1920px;top:180px;text-align:center;font-weight:900;font-size:230px;line-height:1;color:#FFFFFF;letter-spacing:-.02em;white-space:nowrap;text-shadow:0 0 34px rgba(255,255,255,.25)">${esc(S.kicker || '')}</div>`);
    fit(parts.k, 1300, 230, 100);
    parts.kl = [...String(S.kicker || '')].map(ch => { const sp = document.createElement('span'); sp.textContent = ch;
      sp.style.display = 'inline-block'; sp.style.whiteSpace = 'pre'; return sp; });
    parts.k.textContent = ''; parts.kl.forEach(sp => parts.k.appendChild(sp));
    parts.lb = (S.labels || []).slice(0, 2).map((l, i) => add(`<div style="position:absolute;left:150px;top:${210 + i * 92}px"><span class="ms tag" style="font-size:30px">${esc(typeof l === 'string' ? l : l.text)}</span></div>`));
    if (S.meter) {
      const v = clamp(Number(S.meter.value || 100) / 100);
      parts.mv = v; parts.me = add(`<div style="position:absolute;left:1500px;top:210px;width:200px;height:200px"><svg width="200" height="200" viewBox="-100 -100 200 200"><circle r="92" fill="none" stroke="rgba(255,255,255,.25)" stroke-width="3"/><path id="pie" fill="#FFFFFF"/></svg></div>`);
      parts.pie = parts.me.querySelector('#pie');
      parts.mt = add(`<div style="position:absolute;left:1500px;top:430px;width:200px;text-align:center"><span class="ms tag" style="font-size:26px">${esc(S.meter.label || '')}</span></div>`);
    }
  }

  /* PRINT — a real photograph as a print with a warm white border on a dark wooden desk, a second print out of
     focus behind; the camera drifts, the print turns, then the camera dives into it until the photo is the frame;
     handwritten names write on with drawn arrows to the people. */
  else if (T === 'print') {
    setup('desk');
    const src = S.frame || S.photo || S.ground || '';
    parts.p2 = add(`<div style="position:absolute;left:1240px;top:150px;width:620px;height:400px;background:${PAPER};padding:16px;box-shadow:0 30px 60px rgba(0,0,0,.6);transform:rotate(9deg);filter:blur(7px) brightness(.8)">
      <div style="width:100%;height:100%;background:url(${S.ground || src}) center/cover;filter:grayscale(.5) sepia(.25)"></div></div>`);
    parts.p = add(`<div style="position:absolute;left:${960 - 560}px;top:${540 - 330}px;width:1120px;height:660px;background:${PAPER};padding:30px;
      box-shadow:0 40px 80px rgba(0,0,0,.65),0 6px 14px rgba(0,0,0,.45);transform-origin:50% 50%">
      <div style="position:relative;width:100%;height:100%;overflow:hidden;background:url(${src}) center/cover;filter:sepia(.18) contrast(1.05) saturate(.85)">
      <div style="position:absolute;inset:0;box-shadow:inset 0 0 80px rgba(60,30,10,.35)"></div></div></div>`);
    parts.leak = add(`<div style="position:absolute;left:900px;top:-300px;width:1400px;height:900px;border-radius:50%;background:radial-gradient(closest-side,rgba(255,170,90,.32),rgba(255,120,60,0));mix-blend-mode:screen;opacity:.0"></div>`);
    parts.labs = add(`<svg style="position:absolute;left:0;top:0;overflow:visible" width="1920" height="1080"></svg>`, scene);
    parts.lab = (S.labels || []).slice(0, 3).map((l, i) => {
      const tx = (l.x != null ? l.x : .3 + i * .35) * W, ty = (l.y != null ? l.y : .45) * H;
      const lx = clamp(tx + (i % 2 ? 110 : -170), 80, 1700), ly = Math.max(70, ty - 250);
      const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      p.setAttribute('d', `M ${lx + 60} ${ly + 30} C ${lx + 20} ${ly + 120}, ${tx - 40} ${ty - 120}, ${tx} ${ty - 30}`);
      p.setAttribute('stroke', '#FFFFFF'); p.setAttribute('stroke-width', '4'); p.setAttribute('fill', 'none'); p.setAttribute('stroke-linecap', 'round');
      p.style.filter = 'drop-shadow(0 2px 6px rgba(0,0,0,.6))'; parts.labs.appendChild(p); const L = p.getTotalLength();
      p.style.strokeDasharray = L; p.style.strokeDashoffset = L;
      const tEl = add(`<div class="hand" style="position:absolute;left:${lx - 40}px;top:${ly - 52}px;font-size:66px;font-weight:600;color:#FFFFFF;white-space:nowrap;text-shadow:0 2px 10px rgba(0,0,0,.7)"></div>`, scene);
      return { p, L, el: tEl, text: String(l.text || l || '') };
    });
    if (S.year) parts.yr = add(`<div class="hand" style="position:absolute;left:520px;top:700px;font-size:110px;font-weight:600;color:#FFFFFF;opacity:0;text-shadow:0 3px 14px rgba(0,0,0,.6)">${esc(S.year)}</div>`);
  }

  /* QUOTE — a post or a line someone said: a glowing brand line draws, opens into a bright box, the box retracts and
     leaves the dark card with the words; a yellow highlighter sweeps behind the key phrase. */
  else if (T === 'quote') {
    setup('footage');
    ground.style.filter = 'grayscale(1) brightness(.22) contrast(1.1) blur(3px)';
    const qw = 1240, qx = 960 - qw / 2;
    parts.card = add(`<div style="position:absolute;left:${qx}px;top:310px;width:${qw}px;height:460px;background:linear-gradient(180deg,${CARD},#060B10);
      box-shadow:inset 0 0 0 1.5px ${rgba(BLUE, .6)},0 0 50px ${rgba(BLUE, .28)},0 0 140px ${rgba(BLUE, .14)};overflow:hidden;clip-path:inset(0 50% 0 50%)"></div>`);
    const av = S.photo ? `<div style="width:64px;height:64px;border-radius:50%;background:url(${S.photo}) center/cover;filter:grayscale(1)"></div>`
      : (String(S.mark || '').toLowerCase().startsWith('micro') ? `<div style="width:64px;height:64px;display:flex;align-items:center;justify-content:center">${mark(46, 'color')}</div>` : '');
    parts.hd = add(`<div style="position:absolute;left:70px;top:56px;display:flex;align-items:center;gap:18px">${av}
      <div><div class="ui" style="font-weight:700;font-size:30px;color:#F2F5F7">${esc(S.who || '')}</div>
      <div class="ui" style="font-size:24px;color:rgba(220,230,238,.55)">${esc(S.handle || '')}${S.date ? ' · ' + esc(S.date) : ''}</div></div></div>`, parts.card);
    parts.q = add(`<div class="ui" style="position:absolute;left:70px;top:166px;width:${qw - 140}px;font-size:42px;line-height:1.36;font-weight:500;color:#F4F7F9"></div>`, parts.card);
    const key = String(S.key || '');
    const txt = String(S.text || ''), ki = key ? txt.toLowerCase().indexOf(key.toLowerCase()) : -1;
    // the highlighter is the span's own background (cloned per line), so a phrase that wraps is marked on each line
    if (ki >= 0) parts.q.innerHTML = `“${esc(txt.slice(0, ki))}<span id="hk" style="background:linear-gradient(${HI},${HI}) no-repeat 0 70%/0% 84%;-webkit-box-decoration-break:clone;box-decoration-break:clone;padding:0 5px;margin:0 -5px">${esc(txt.slice(ki, ki + key.length))}</span>${esc(txt.slice(ki + key.length))}”`;
    else parts.q.innerHTML = `“${esc(txt)}”`;
    if (parts.q.offsetHeight > 270) parts.q.style.fontSize = '34px';
    parts.hk = parts.q.querySelector('#hk');
    parts.ln = add(`<div style="position:absolute;left:${958}px;top:310px;width:3px;height:460px;background:${rgba(BLUE, .8)};box-shadow:0 0 12px ${BLUE};transform-origin:50% 50%"></div>`);
    // bright skeleton blocks over the header and over the words (measured from the laid-out text)
    const hb = parts.hd.getBoundingClientRect(), qb = parts.q.getBoundingClientRect();
    const sk = (r, pad) => add(`<div style="position:absolute;left:${r.left - pad}px;top:${r.top - pad}px;width:${r.width + 2 * pad}px;height:${r.height + 2 * pad}px;
      background:linear-gradient(180deg,#D8F0FF,#8FD0FF);box-shadow:0 0 26px ${BLUE},0 0 70px ${rgba(BLUE, .5)};opacity:0"></div>`);
    parts.skH = sk(hb, 6); parts.skQ = sk(qb, 10);
  }

  /* NUMBER — the sum: a dark scene under a blue backlight, out-of-focus banknotes drifting down, the figure in
     chrome counting up and landing, the label under it. */
  else if (T === 'number') {
    setup('footage');
    ground.style.filter = 'grayscale(.6) brightness(.32) contrast(1.15) blur(5px)';
    add(`<div style="position:absolute;left:360px;top:-80px;width:1200px;height:900px;border-radius:50%;background:radial-gradient(closest-side,${rgba(BLUE, .42)},${rgba(BLUE, .10)} 60%,rgba(0,0,0,0));mix-blend-mode:screen"></div>`);
    parts.bills = cnv(CAM, W, H, 'filter:blur(2.2px)');
    parts.billsF = cnv(CAM, W, H, 'filter:blur(9px)');
    parts.n = add(`<div class="ms tnum" style="position:absolute;left:0;width:1920px;top:400px;text-align:center;font-weight:800;font-size:170px;line-height:1;letter-spacing:-.01em;white-space:nowrap;filter:drop-shadow(0 6px 20px rgba(0,0,0,.7)) drop-shadow(0 0 30px ${rgba(BLUE, .35)})"><span class="chrome" id="nv"></span></div>`);
    parts.nv = parts.n.querySelector('#nv');
    parts.l = add(`<div class="ms" style="position:absolute;left:0;width:1920px;top:610px;text-align:center;font-weight:700;font-size:40px;letter-spacing:.18em;color:${CORE};text-transform:uppercase;text-shadow:${glowTS(BLUE, .45)}">${esc(S.label || '')}</div>`);
    // the figure: digits count, everything else (currency, commas, letters) stays as written
    const v = String(S.value || '0'); const m = v.match(/[\d.,]+/);
    parts.pre = m ? v.slice(0, m.index) : ''; parts.post = m ? v.slice(m.index + m[0].length) : v;
    parts.num = m ? Number(m[0].replace(/,/g, '')) : 0; parts.dec = m && m[0].includes('.') ? m[0].split('.')[1].length : 0;
    parts.from = Number(String(S.from || '0').replace(/[^\d.]/g, '')) || 0;
    parts.nv.textContent = parts.pre + fmt(parts.num, parts.dec) + parts.post;     // measured at its final width
    fit(parts.n, 1700, 170, 90);
  }

  /* NETWORK — the company as a white node on a soft blue city map; lines grow out to what it powers. */
  else if (T === 'network') {
    setup('black');
    const c = cnv(CAM, W + 400, H + 260, 'left:-200px;top:-130px;filter:blur(1.4px)'), x = c.getContext('2d');
    x.fillStyle = '#7FB3C0'; x.fillRect(0, 0, c.width, c.height);
    for (let i = 0; i < 9; i++) {                          // parks and water: soft blobs
      x.fillStyle = i % 3 ? '#5E9A92' : '#6DA7B6'; x.beginPath();
      const cx = hashN(i, 1) * c.width, cy = hashN(i, 2) * c.height, r = 140 + hashN(i, 3) * 260;
      for (let a = 0; a <= 12; a++) { const ang = a / 12 * Math.PI * 2, rr = r * (.7 + hashN(i, 10 + a) * .5);
        const px = cx + Math.cos(ang) * rr, py = cy + Math.sin(ang) * rr * .7; a ? x.lineTo(px, py) : x.moveTo(px, py); }
      x.closePath(); x.fill(); }
    x.strokeStyle = 'rgba(255,255,255,.22)'; x.lineWidth = 1.4;     // the street grid
    for (let i = 0; i < 70; i++) { const a = hashN(i, 40) * c.width, b = hashN(i, 41) * c.height, ang = (hashN(i, 42) > .5 ? .2 : 1.77);
      x.beginPath(); x.moveTo(a, b); x.lineTo(a + Math.cos(ang) * 600, b + Math.sin(ang) * 600); x.stroke(); }
    x.strokeStyle = 'rgba(190,70,90,.75)'; x.lineWidth = 3;            // a few arterial roads
    for (let i = 0; i < 4; i++) { x.beginPath(); x.moveTo(-50, hashN(i, 50) * c.height);
      x.bezierCurveTo(c.width * .3, hashN(i, 51) * c.height, c.width * .6, hashN(i, 52) * c.height, c.width + 50, hashN(i, 53) * c.height); x.stroke(); }
    const vg = x.createRadialGradient(c.width / 2, c.height / 2, 200, c.width / 2, c.height / 2, c.width * .62);
    vg.addColorStop(0, 'rgba(10,40,70,0)'); vg.addColorStop(1, 'rgba(6,24,44,.75)'); x.fillStyle = vg; x.fillRect(0, 0, c.width, c.height);
    const nodes = (S.nodes || []).slice(0, 6);
    parts.svg = add(`<svg style="position:absolute;left:0;top:0;overflow:visible" width="1920" height="1080"></svg>`);
    parts.ln = []; parts.pins = [];
    nodes.forEach((nd, i) => {
      const a = -Math.PI / 2 + (i + .5) / nodes.length * Math.PI * 2 + .3, r = 400 + (i % 2) * 70;
      const px = 960 + Math.cos(a) * r * 1.25, py = 540 + Math.sin(a) * r * .78;
      const l = document.createElementNS('http://www.w3.org/2000/svg', 'line');
      l.setAttribute('x1', 960); l.setAttribute('y1', 540); l.setAttribute('x2', 960); l.setAttribute('y2', 540);
      l.setAttribute('stroke', '#FFFFFF'); l.setAttribute('stroke-width', '3'); l.style.filter = 'drop-shadow(0 0 6px rgba(255,255,255,.8))';
      parts.svg.appendChild(l); parts.ln.push({ l, px, py });
      const pw = add(`<div style="position:absolute;left:${px}px;top:${py}px;transform:translate(-50%,-15px)"></div>`);
      parts.pins.push(add(`<div style="display:flex;flex-direction:column;align-items:center;gap:12px">
        <div style="width:30px;height:30px;border-radius:50%;background:#1B6FB8;box-shadow:0 0 0 5px rgba(255,255,255,.9),0 0 24px rgba(0,0,0,.4)"></div>
        <span class="ms tag" style="font-size:28px">${esc(typeof nd === 'string' ? nd : nd.text)}</span></div>`, pw));
    });
    parts.node = add(`<div style="position:absolute;left:${960 - 130}px;top:${540 - 130}px;width:260px;height:260px;border-radius:50%;background:#FFFFFF;
      box-shadow:0 0 0 10px rgba(255,255,255,.25),0 20px 60px rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center">
      <span class="ui" style="font-weight:600;font-size:46px;color:#2C5E7E;letter-spacing:-.02em;text-align:center;line-height:1.05;padding:0 18px">${esc(S.center || '')}</span></div>`);
  }

  /* SWAP — a white neon word over a dark black-and-white photograph; on the beat the word changes. */
  else if (T === 'swap') {
    setup('black');
    if (S.photo || S.ground) parts.ph = personImg(CAM, S.photo || S.ground, { x: 460, y: 0, w: 1000, h: 1080 }, { contrast: 1.15, lift: -.18 });
    add(`<div style="position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,rgba(0,0,0,.15),rgba(0,0,0,.75))"></div>`);
    const neon = s => `<div class="ms" style="position:absolute;left:0;width:1920px;top:430px;text-align:center;font-weight:600;font-size:170px;line-height:1;color:#FFFFFF;white-space:nowrap;letter-spacing:-.01em;
      text-shadow:0 0 4px #fff,0 0 16px rgba(255,255,255,.9),0 0 40px ${rgba(BLUE, .9)},0 0 90px ${rgba(BLUE, .6)}">${esc(s)}</div>`;
    parts.a = add(neon(S.from || '')); parts.b = add(neon(S.to || ''));
    fit(parts.a, 1600, 170, 80); fit(parts.b, 1600, 170, 80);
    if (S.mark) parts.mk = add(`<div style="position:absolute;left:150px;top:420px;width:200px;height:200px;filter:drop-shadow(0 0 14px #fff) drop-shadow(0 0 40px ${BLUE})">${mark(200, 'neon')}</div>`);
  }

  /* HOOK — the cold open's question set in big white caps in the empty part of a real shot, word by word, out of a
     white flash (once per film, inside the first 30 s). */
  else if (T === 'hook') {
    setup('black');
    const src = S.frame || S.ground || '';
    parts.bg = add(`<div style="position:absolute;left:-40px;top:-24px;width:2000px;height:1128px;background:url(${src}) center/cover;filter:saturate(.8) contrast(1.06) brightness(.9)"></div>`);
    add(`<div style="position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 45%,rgba(0,0,0,.6) 100%)"></div>`);
    const side = S.side || 'center', cx = side === 'left' ? 560 : side === 'right' ? 1360 : 960;
    parts.blk = add(`<div class="ms" style="position:absolute;left:${cx - 430}px;width:860px;top:0;height:1080px;display:flex;align-items:center;justify-content:center;text-align:center;font-weight:800;font-size:84px;line-height:1.04;color:#FFFFFF;text-transform:uppercase;text-shadow:0 0 36px rgba(0,0,0,.55),0 0 8px rgba(255,255,255,.35)"><div id="hw"></div></div>`);
    const hw = parts.blk.querySelector('#hw');
    parts.hw = words(S.text).map(w => { const sp = document.createElement('span'); sp.textContent = w + ' '; sp.style.display = 'inline-block'; sp.style.whiteSpace = 'pre'; sp.style.opacity = 0; hw.appendChild(sp); return sp; });
    parts.flash = add(`<div style="position:absolute;inset:0;background:#FFFFFF;pointer-events:none"></div>`, scene);
  }

  window.__wait = Promise.all(WAIT);
}

/* ═══════════════════════════════ frame ═══════════════════════════════════ */
function camera(t, a0, a1, o) {     // whole-frame move: smoothstep only (peak 1.5x average speed)
  o = o || {}; const p = ss(t / Math.max(.1, D));
  const s = lerp(a0, a1, p), x = lerp(o.x0 || 0, o.x1 || 0, p), y = lerp(o.y0 || 0, o.y1 || 0, p);
  CAM.style.transform = `translate3d(${x}px,${y}px,0) scale(${s})`;
}
function fadeOut(t, d) { const p = seg(t, D - (d || .45), D); scene.style.opacity = 1 - ss(p); }

function frame(t) {
  const T = S.type;
  for (const f of FX) f(t);

  if (T === 'title') {
    camera(t, 1.0, 1.07);
    const e = seg(t, .25, .65), ee = eo5(e);
    parts.em.style.opacity = clamp(e * 2.2) * lerp(1, .38, sst(t, 1.0, 1.8));
    parts.em.style.transform = `scale(${lerp(1.3, 1, ee) * lerp(1, .9, sst(t, 1.0, D))})`;
    parts.em.style.filter = `blur(${(1 - ee) * 22}px) brightness(${1 + 1.6 * Math.max(0, 1 - Math.abs(t - .62) / .25)}) drop-shadow(0 0 30px ${rgba(BLUE, .9)}) drop-shadow(0 0 90px ${rgba(BLUE, .5)})`;
    blurIn(parts.t, seg(t, .95, 1.55), { scale: 1.07, blur: 18 });
    parts.sw.style.backgroundPosition = `${lerp(110, -10, sst(t, 2.0, 3.0))}% 0`; parts.sw.style.opacity = t > 2 && t < 3.1 ? 1 : 0;
    blurIn(parts.s, seg(t, 1.6, 2.1), { dy: 16, scale: 1.0, blur: 10 });
    fadeOut(t, .5);
  }

  else if (T === 'chapter') {
    camera(t, 1.0, .94);
    // 10-fps read of the reference: 0.2 s black, then the camera starts INSIDE the emblem and pulls back out of it
    // in 0.6 s (over-exposed, motion-blurred), the emblem settles and dims; the plate opens from a centre bar at
    // 1.1-1.5, the name glows up at 1.25-1.7, PART lands last (1.5-1.9).
    const e = seg(t, .2, .85), ee = eo3(e);
    parts.em.style.opacity = (t < .2 ? 0 : 1) * lerp(1, .32, sst(t, 1.1, 1.8));
    parts.em.style.transform = `scale(${lerp(5.2, 1, ee)}) rotate(${lerp(-24, 0, ee) + lerp(0, 4, ss(t / D))}deg)`;
    parts.em.style.filter = `blur(${(1 - ee) * 14}px) brightness(${1 + 1.4 * (1 - ee) + .6 * Math.max(0, 1 - Math.abs(t - .95) / .2)}) drop-shadow(0 0 26px ${rgba(BLUE, .95)})`;
    const pl = sst(t, 1.1, 1.5); parts.plate.style.clipPath = `inset(0 ${49.5 - 49.5 * pl}% 0 ${49.5 - 49.5 * pl}%)`;
    parts.plate.style.opacity = t < 1.1 ? 0 : 1;
    blurIn(parts.pt, seg(t, 1.5, 1.9), { dy: -10, scale: 1.0, blur: 10 });
    blurIn(parts.t, seg(t, 1.25, 1.75), { scale: 1.05, blur: 16 });
    parts.sw.style.backgroundPosition = `${lerp(110, -10, sst(t, 1.9, 2.9))}% 0`; parts.sw.style.opacity = t > 1.9 && t < 3.0 ? 1 : 0;
    parts.hud.style.opacity = sst(t, 1.3, 2.0) * .9;
    parts.hud.style.transform = `rotate(${t * 6}deg) scale(${lerp(1.08, 1, sst(t, 1.3, 2.2))})`;
    fadeOut(t, 1.0);
  }

  else if (T === 'prompt') {
    // fixed beats (the sound marks sit on them): typing 1.0 -> tq whatever the length, click tc, reveal tr
    const tq = Math.min(3.0, D - 2.0), tc = tq + .55, tr = tc + .35, len = String(S.ask || '').length;
    const cam = lerp(.66, 1.0, sst(t, 0, 1.6)) * lerp(1, 1.04, sst(t, tr, D));
    parts.box.style.transform = `scale(${cam})`; parts.box.style.opacity = 1 - sst(t, tr - .1, tr + .25);
    const n = clamp((t - 1.0) / Math.max(.4, tq - 1.0) * len, 0, len);
    parts.q.innerHTML = n > 0 ? typed(S.ask || '', n, '|') : ''; parts.ph.style.opacity = n > 0 ? 0 : 1;
    const cx = lerp(1180, 1438, sst(t, tq - .25, tc - .08)), cy = lerp(700, 586, sst(t, tq - .25, tc - .08));
    parts.cur.style.transform = `translate(${cx}px,${cy}px)`; parts.cur.style.opacity = t > tq - .4 ? 1 : 0;
    const k = Math.max(0, 1 - Math.abs(t - tc) / .1); parts.send.style.transform = `scale(${1 - .08 * k})`;
    parts.send.style.boxShadow = `0 0 ${60 * k}px rgba(255,255,255,${.9 * k})`;
    const r = seg(t, tr, tr + .55); parts.rev.style.opacity = ss(r);
    parts.rev.style.transform = `scale(${lerp(1.06, 1, eo5(r)) * lerp(1, 1.05, sst(t, tr, D))})`;
    parts.rev.style.filter = r < 1 ? `blur(${(1 - eo5(r)) * 12}px)` : '';
    fadeOut(t, .6);
  }

  else if (T === 'tracker') {
    camera(t, 1.0, 1.06, { x0: 0, x1: 18 });
    blurIn(parts.ph, seg(t, 0, .5), { dx: -40, scale: 1.03, blur: 10 });
    if (parts.sh) { parts.sh.style.transform = `translateX(${lerp(160, 0, eo3(seg(t, 0, .9)))}px)`; }
    if (parts.mk) blurIn(parts.mk, seg(t, .7, 1.1), { scale: 1.25, blur: 12 });
    const nm = String(S.name || ''), n = clamp((t - .55) * 22, 0, nm.length);
    parts.nm.textContent = nm.slice(0, Math.floor(n));
    parts.rw.forEach((sp, i) => { const p = seg(t, 1.3 + i * .07, 1.6 + i * .07); sp.style.opacity = p; });
  }

  else if (T === 'date') {
    camera(t, 1.0, .95);
    // 10-fps read: the year snaps in within 0.1-0.2 s; the face does not slide, it is uncovered from the bottom up
    // (an ink edge receding over the head, 0.5 s); the red word wipes in left to right with a soft edge (0.4 s)
    blurIn(parts.y, seg(t, .05, .22), { scale: 1.12, blur: 10 });
    if (parts.d) blurIn(parts.d, seg(t, .3, .6), { dy: -12, scale: 1, blur: 8 });
    if (parts.f) { const p = sst(t, 1.0, 1.55); parts.f.style.opacity = t < 1.0 ? 0 : 1;
      parts.f.style.transform = `scale(${lerp(1.04, 1, p)})`;
      const edge = 100 - 100 * p; parts.f.style.webkitMaskImage = parts.f.style.maskImage =
        `linear-gradient(180deg,rgba(0,0,0,0) ${edge - 6}%,#000 ${edge + 6}%)`; }
    if (parts.w) {
      const t0 = S.word_at != null ? Number(S.word_at) : Math.min(1.7, D * .38), p = sst(t, t0, t0 + .4);
      parts.w.style.opacity = t < t0 ? 0 : 1;
      parts.w.style.webkitMaskImage = parts.w.style.maskImage = `linear-gradient(90deg,#000 ${p * 120 - 14}%,rgba(0,0,0,0) ${p * 120}%)`;
      parts.w.style.filter = p < 1 ? `blur(${(1 - p) * 3}px)` : '';
    }
  }

  else if (T === 'crowd') {
    camera(t, 1.0, 1.05, { y0: 0, y1: 10 });
    parts.wl.forEach((sp, i) => { const p = seg(t, .9 + i * .2, 1.2 + i * .2);
      sp.style.opacity = clamp(p * 1.6); sp.style.color = `rgb(${lerp(120, 255, p)},${lerp(120, 255, p)},${lerp(120, 255, p)})`;
      sp.style.transform = `translateY(${(1 - eo3(p)) * 30}px)`; });
    (parts.ic || []).forEach((ic, i) => blurIn(ic, seg(t, .1 + i * .15, .55 + i * .15), { scale: 1.3, blur: 12 }));
    if (parts.sm) {
      const x = parts.sm.getContext('2d'); x.clearRect(0, 0, 960, 540);
      const t0 = S.smoke_at != null ? Number(S.smoke_at) : D * .62, k = clamp((t - t0) / 1.6);
      if (k > 0) for (let i = 0; i < 70; i++) {
        const side = i % 2 ? 1 : 0, life = (hashN(i, 1) + (t - t0) * .35) % 1;
        const bx = side ? 960 - hashN(i, 2) * 260 : hashN(i, 2) * 260, by = 560 - life * 420 * (.6 + hashN(i, 3) * .6);
        const r = 30 + life * 110 * (.6 + hashN(i, 4));
        const g = x.createRadialGradient(bx, by, 0, bx, by, r);
        g.addColorStop(0, `rgba(200,16,30,${.55 * k * (1 - life)})`); g.addColorStop(1, 'rgba(120,10,20,0)');
        x.fillStyle = g; x.beginPath(); x.arc(bx, by, r, 0, 7); x.fill(); }
    }
  }

  else if (T === 'brand') {
    camera(t, 1.0, 1.05);
    blurIn(parts.mk, seg(t, .15, .65), { scale: 1.06, blur: 12 });
    parts.bloom.style.opacity = 1 - sst(t, 0, .7);
    const n = parts.kl.length, st = Math.min(.25, .9 / Math.max(1, n));      // letter by letter out of grey
    parts.kl.forEach((sp, i) => { const p = seg(t, .8 + i * st, 1.1 + i * st), g = lerp(110, 255, p);
      sp.style.opacity = clamp(p * 1.6); sp.style.color = `rgb(${g},${g},${g})`; sp.style.transform = `translateY(${(1 - eo3(p)) * -26}px)`; });
    parts.lb.forEach((l, i) => blurIn(l, seg(t, 1.8 + i * .5, 2.2 + i * .5), { dx: -30, scale: 1, blur: 8 }));
    if (parts.pie) {
      const v = parts.mv * eo3(seg(t, 2.6, 3.6)), a = v * Math.PI * 2 - Math.PI / 2;
      parts.me.style.opacity = sst(t, 2.4, 2.7);
      parts.pie.setAttribute('d', v >= .999 ? 'M 0 -84 A 84 84 0 1 1 -0.01 -84 Z' : `M 0 0 L 0 -84 A 84 84 0 ${v > .5 ? 1 : 0} 1 ${Math.cos(a) * 84} ${Math.sin(a) * 84} Z`);
      blurIn(parts.mt, seg(t, 3.0, 3.4), { dy: 10, scale: 1, blur: 6 });
    }
  }

  else if (T === 'print') {
    const dive = S.dive === false ? D + 9 : Math.max(2.2, D - 2.6);                // the camera dives into the print here
    const pre = sst(t, 0, dive), dv = sst(t, dive, dive + 1.1);
    CAM.style.transform = `translate3d(${lerp(-40, 0, pre)}px,${lerp(20, 0, pre)}px,0) scale(${lerp(1.0, 1.08, pre) * lerp(1, 1.86, dv)})`;
    parts.p.style.transform = `rotate(${lerp(-5.5, -2.5, pre) * (1 - dv)}deg)`;
    parts.p2.style.transform = `rotate(${9 + 4 * pre}deg) translateX(${-60 * pre}px)`;
    parts.leak.style.opacity = .5 * Math.sin(Math.PI * seg(t, 0, D));
    if (parts.yr) { const p = seg(t, .6, 1.2); parts.yr.style.opacity = clamp(p * 2) * (1 - dv); parts.yr.style.clipPath = `inset(0 ${100 - 100 * p}% 0 0)`; }
    const t0 = S.dive === false ? 1.0 : dive + 1.15;
    parts.lab.forEach((L, i) => { const a = t0 + i * .7, n = clamp((t - a) * 14, 0, L.text.length);
      L.el.textContent = L.text.slice(0, Math.floor(n)); L.p.style.strokeDashoffset = L.L * (1 - sst(t, a + .2, a + .8)); });
  }

  else if (T === 'quote') {
    camera(t, 1.0, 1.04);
    // 10-fps read: a dim vertical line (0.1-0.35), the card opens from a 40 px bar to full width (0.45-0.95), bright
    // skeleton blocks stand where the header and the words will be, grow (0.55-1.05), then retract left to right
    // and leave the text (header 1.0-1.3, words 1.15-1.6); the highlighter goes on at 1.9-2.4.
    const a = sst(t, .1, .35); parts.ln.style.transform = `scaleY(${a})`; parts.ln.style.opacity = .7 * (1 - sst(t, .5, .6));
    const b = sst(t, .45, .95), half = Math.max(0, 48.4 - 48.4 * b);          // opens from a 40 px bar
    parts.card.style.clipPath = `inset(0 ${half}% 0 ${half}%)`;
    parts.card.style.opacity = t < .45 ? 0 : 1;
    const sk = (el, g0, g1, r0, r1) => { const g = sst(t, g0, g1), r = sst(t, r0, r1);
      el.style.opacity = t < g0 ? 0 : 1; el.style.clipPath = `inset(0 ${100 - 100 * g}% 0 ${100 * r}%)`; };
    sk(parts.skH, .55, .8, 1.0, 1.3); sk(parts.skQ, .65, 1.05, 1.15, 1.6);
    parts.hd.style.opacity = t > .8 ? 1 : 0; parts.q.style.opacity = t > 1.05 ? 1 : 0;     // only under the blocks
    if (parts.hk) { const h = sst(t, 1.9, 2.4); parts.hk.style.backgroundSize = `${h * 100}% 84%`; parts.hk.style.color = h > .35 ? '#0A0B0C' : ''; }
  }

  else if (T === 'number') {
    camera(t, 1.0, 1.06);
    for (const [cv, n0, sz, op] of [[parts.billsF, 6, 1.8, .45], [parts.bills, 12, 1.0, .6]]) {
      const x = cv.getContext('2d'); x.clearRect(0, 0, W, H);
      for (let i = 0; i < n0; i++) {
        const k = i + (sz > 1 ? 100 : 0), sp = 90 + hashN(k, 1) * 80, y = ((hashN(k, 2) * (H + 300) + t * sp) % (H + 300)) - 150;
        const xx = hashN(k, 3) * W + Math.sin(t * 1.3 + k) * 40, ang = t * (hashN(k, 4) - .5) * 2.4 + k, flip = Math.cos(t * (1 + hashN(k, 5) * 2) + k);
        x.save(); x.translate(xx, y); x.rotate(ang); x.scale(flip, 1); x.globalAlpha = op;
        const w = 120 * sz, h = 52 * sz; x.fillStyle = '#C9D2C2'; x.fillRect(-w / 2, -h / 2, w, h);
        x.strokeStyle = 'rgba(60,80,60,.55)'; x.lineWidth = 2 * sz; x.strokeRect(-w / 2 + 6 * sz, -h / 2 + 6 * sz, w - 12 * sz, h - 12 * sz);
        x.fillStyle = 'rgba(70,90,70,.4)'; x.beginPath(); x.ellipse(0, 0, h * .3, h * .32, 0, 0, 7); x.fill(); x.restore(); }
    }
    const p = seg(t, .25, Math.min(D * .55, 2.2));
    const v = lerp(parts.from, parts.num, eo3(p));
    parts.nv.textContent = parts.pre + fmt(p >= 1 ? parts.num : v, parts.dec) + parts.post;
    const s = seg(t, .2, .7); parts.n.style.opacity = clamp(s * 2); parts.n.style.transform = `translateX(${(1 - eo5(s)) * -120}px)`;
    blurIn(parts.l, seg(t, 1.0, 1.5), { dy: 14, scale: 1, blur: 8 });
  }

  else if (T === 'network') {
    camera(t, 1.08, 1.0, { x0: 30, x1: -20 });
    blurIn(parts.node, seg(t, .1, .55), { scale: 1.4, blur: 14 });
    parts.ln.forEach((L, i) => { const p = sst(t, .7 + i * .18, 1.2 + i * .18);
      L.l.setAttribute('x2', lerp(960, L.px, p)); L.l.setAttribute('y2', lerp(540, L.py, p)); });
    parts.pins.forEach((pn, i) => blurIn(pn, seg(t, 1.05 + i * .18, 1.45 + i * .18), { scale: 1.3, blur: 10 }));
  }

  else if (T === 'hook') {
    camera(t, 1.0, 1.05);
    parts.flash.style.opacity = S.flash === false ? 0 : 1 - ss(seg(t, 0, .28));
    const at = Array.isArray(S.word_at) ? S.word_at : null;
    parts.hw.forEach((sp, i) => { const a = at && at[i] != null ? Number(at[i]) : .32 + i * .3, p = seg(t, a, a + .16);
      sp.style.opacity = p > 0 ? 1 : 0; sp.style.transform = `scale(${lerp(1.2, 1, eo3(p))})`; sp.style.filter = p > 0 && p < 1 ? `blur(${(1 - p) * 6}px)` : ''; });
  }

  else if (T === 'swap') {
    camera(t, 1.02, 1.08);
    if (parts.ph) parts.ph.style.opacity = sst(t, 0, .6);
    const at = S.swap_at != null ? Number(S.swap_at) : D * .45;
    blurIn(parts.a, seg(t, .15, .6), { scale: 1.05, blur: 14 });
    const o = sst(t, at, at + .35);
    if (t >= at) { parts.a.style.opacity = 1 - o; parts.a.style.transform = `translateY(${o * 90}px)`; parts.a.style.filter = `blur(${o * 14}px)`; }
    const n = seg(t, at + .12, at + .55); parts.b.style.opacity = clamp(n * 2); parts.b.style.transform = `translateY(${(1 - eo5(n)) * -110}px)`;
    parts.b.style.filter = n < 1 ? `blur(${(1 - eo5(n)) * 14}px)` : '';
    if (parts.mk) blurIn(parts.mk, seg(t, .3, .8), { scale: 1.2, blur: 10 });
  }
}
