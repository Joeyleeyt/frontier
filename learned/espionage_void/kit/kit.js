/* gen_mole — VOID: "The FBI Agent Who Spied for Moscow for 22 Years" (autostyle v2.1 genkit, 2026-10-04)

   LEARNED, not invented: rebuilt from the edit grammar of a viral spy documentary in this niche (1.66M views, ~20x its
   channel's norm; see ~/.frontier-learn/autostyle2/build/v21/fbi/STYLE.md). Technique only — no name, logo, sting.

   The grammar: a black VOID the camera never stops travelling through. Real people and things arrive in it as glowing
   cut-outs (a portrait, insignia, emblems, white line icons, silhouettes); the narration's key words float beside them
   in lowercase heavy grotesk, white or lemon, assembling by TRACKING-IN. Consecutive void scenes enter on a pan from the
   right and leave on a pan to the left, so they cut together as one continuous camera move (the reference's uncut
   82-second collage). Out of the void: dark footage with words appearing as spoken (bar, onfootage), pure-black word
   beats (beat), VHS breakup for doubt (glitch), a typewriter macro (typewriter) and a red 1970s TV prop (tv).

   Types — void: year · portrait · emblem · money · fallen · hedcut · icons
           out of the void: beat · bar · onfootage · glitch · typewriter · tv
   Fonts: MO Sans (Inter variable 100-900), MO Type (Special Elite). Everything on screen is computed from t alone. */
const C = {
  void: '#000000', haze: P.haze || '#161616', ink: P.ink || '#F4F4F4', ink2: P.ink2 || '#D0D0D0', grey: '#9A9A9A',
  lemon: P.lemon || '#F2EE1E', box: P.box || '#F6F024', gold: P.gold || '#F0D206', red: P.red || '#D8232A',
};
const FS = "'MO Sans','Inter','Helvetica Neue',Arial,sans-serif";
const FT = "'MO Type','Special Elite','Courier New',monospace";
const NOM = { year: 4.6, portrait: 5.6, emblem: 5.0, money: 4.6, fallen: 6.0, hedcut: 5.0, icons: 5.6, beat: 3.6,
              bar: 4.0, onfootage: 4.2, glitch: 4.0, typewriter: 4.6, tv: 4.8 };
const K = Math.min(1, D / (NOM[S.type] || D));          // a scene cut short plays its beats faster, never skips them
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };   // smoothstep (peak 1.5x): every move of the frame
const SS = (t, a, b) => SM(seg(t, a, b));
const str = s => String(s == null ? '' : s).trim();
const low = s => (S.case === 'keep' ? str(s) : str(s).toLocaleLowerCase(S.lang || undefined));
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const VOID = ['year', 'portrait', 'emblem', 'money', 'fallen', 'hedcut', 'icons'];
const isVoid = VOID.includes(S.type);
const GLOW = 'drop-shadow(0 0 9px rgba(255,255,255,.55)) drop-shadow(0 0 30px rgba(255,255,255,.22))';
const GLOW_L = 'drop-shadow(0 0 9px rgba(242,238,30,.62)) drop-shadow(0 0 32px rgba(242,238,30,.26))';
const GLOW_G = 'drop-shadow(0 0 8px rgba(240,210,6,.55)) drop-shadow(0 0 28px rgba(240,210,6,.22))';
const SHADE = 'drop-shadow(0 2px 10px rgba(0,0,0,.65))';
function hsh(n, m = 0) {                                      // seeded, deterministic
  let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((S.seed || 7) | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296;
}
function el(tag, css, parent, html) {
  const e = document.createElement(tag); if (css) e.style.cssText = css; if (html != null) e.innerHTML = html;
  (parent || scene).appendChild(e); return e;
}
function svg(w, h, inner, css, parent) {
  const d = el('div', `position:absolute;width:${w}px;height:${h}px;${css || ''}`, parent);
  d.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="overflow:visible">${inner}</svg>`;
  return d;
}
// word timing: S.beat_at (seconds, from the engine when it knows them) or the narrator's cadence (~2.6 words/s)
function wordTimes(n, t0 = 0.12) {
  const ba = Array.isArray(S.beat_at) ? S.beat_at.map(Number).filter(x => isFinite(x)) : [];
  const cad = Number(S.cadence) || 0.385;
  const out = [];
  for (let i = 0; i < n; i++) out.push(ba[i] != null ? ba[i] : B(t0 + i * cad));
  return out;
}
// tracking-in: letters close from +0.45 em to -0.035 em while they fade up (the reference's word assembly)
function trackIn(e, t, t0, dur = 0.55, glow = GLOW) {
  const p = eo3(seg(t, t0, t0 + B(dur)));
  e.style.letterSpacing = lerp(0.45, -0.035, p) + 'em';
  e.style.opacity = clamp(p * 1.7);
  e.style.filter = (p < 1 ? `blur(${(1 - p) * 5}px) ` : '') + glow;
}
// a block of display type: white gradient (or lemon), lowercase grotesk, glowing
function word(parent, text, o = {}) {
  const lem = o.lemon;
  const e = el('div', `position:absolute;white-space:nowrap;font-family:${FS};font-weight:${o.w || 750};
    font-size:${o.size || 72}px;line-height:1;letter-spacing:-0.035em;${o.italic ? 'font-style:oblique 10deg;' : ''}
    ${lem ? `color:${C.lemon};` : `background:linear-gradient(180deg,#FAFAFA 0%,${o.dim ? '#B8B8B8' : '#D2D2D2'} 100%);-webkit-background-clip:text;background-clip:text;color:transparent;`}
    padding:0.06em 0.08em;${o.css || ''}`, parent);
  e.textContent = o.keep ? str(text) : low(text);
  e._lem = !!lem;
  return e;
}
function place(e, x, y, ax = 0.5, ay = 0.5, extra = '') {
  e._x = x; e._y = y; e._ax = ax; e._ay = ay;
  e.style.left = x + 'px'; e.style.top = y + 'px';
  e.style.transform = `translate(${-ax * 100}%,${-ay * 100}%)${extra}`;
}
function moveBy(e, dx, dy, extra = '') {
  e.style.transform = `translate(${-e._ax * 100}%,${-e._ay * 100}%) translate(${dx}px,${dy}px)${extra}`;
}

// ── the void: haze + camera ──────────────────────────────────────────────────────────────────────────────────────────
let world = null, haze = null;
function voidStage() {
  ground.style.display = 'none';
  document.body.style.background = C.void;
  haze = el('div', `position:absolute;left:-200px;top:-120px;width:2320px;height:1320px;
    background:radial-gradient(ellipse 46% 44% at 50% 50%, ${C.haze} 0%, #0B0B0B 42%, #000 78%)`);
  world = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:50% 50%');
  vig.style.background = 'radial-gradient(ellipse 75% 70% at 50% 50%, rgba(0,0,0,0) 55%, rgba(0,0,0,.55) 100%)';
}
function voidCam(t, o = {}) {
  if (!world) return;
  const inP = S.enter === 'cut' ? 0 : 1 - SS(t, 0, B(0.8)), outP = S.exit === 'cut' ? 0 : SS(t, D - 0.75, D);
  const enter = o.enterY ? 0 : (o.enter != null ? o.enter : 640) * inP;
  const exit = o.exitY ? 0 : -(o.exit != null ? o.exit : 600) * outP;
  const ey = (o.exitY ? -o.exitY * outP : 0) + (o.enterY ? -o.enterY * inP : 0);
  const x = enter + exit - (o.truck != null ? o.truck : 42) * t;
  const y = ey - (o.rise != null ? o.rise : 8) * t;
  const s = 1 + (o.push != null ? o.push : 0.012) * t + (o.exitPush || 0) * outP;
  world.style.transform = `translate(${x}px,${y}px) scale(${s})`;
  haze.style.transform = `translate(${x * 0.22}px,${y * 0.22}px)`;
}

// ── drawn things: emblems, line icons, silhouettes, the flag ─────────────────────────────────────────────────────────
function starPts(cx, cy, R, r, n = 5, rot = -90) {
  const p = [];
  for (let i = 0; i < n * 2; i++) {
    const a = (rot + i * 180 / n) * Math.PI / 180, rr = i % 2 ? r : R;
    p.push((cx + rr * Math.cos(a)).toFixed(1) + ',' + (cy + rr * Math.sin(a)).toFixed(1));
  }
  return p.join(' ');
}
const EMB = {
  hammer_sickle: () => `
    <defs><linearGradient id="gd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE45C"/><stop offset="1" stop-color="${C.gold}"/></linearGradient></defs>
    <polygon points="${starPts(150, 46, 40, 16)}" fill="${C.red}" stroke="#FFD24A" stroke-width="3"/>
    <path d="M118 112 A78 78 0 1 0 226 196" fill="none" stroke="url(#gd)" stroke-width="30" stroke-linecap="round"/>
    <path d="M226 196 L238 186" stroke="url(#gd)" stroke-width="30" stroke-linecap="round"/>
    <path d="M92 236 L66 268" stroke="url(#gd)" stroke-width="26" stroke-linecap="round"/>
    <path d="M110 140 L232 266" stroke="url(#gd)" stroke-width="24" stroke-linecap="round"/>
    <path d="M84 104 L136 156 L118 174 L66 122 Z" fill="url(#gd)"/>`,
  star: () => `<polygon points="${starPts(150, 150, 140, 56)}" fill="${C.red}" stroke="#FFD24A" stroke-width="8" stroke-linejoin="round"/>
    <polygon points="${starPts(150, 150, 140, 56)}" fill="none" stroke="rgba(255,255,255,.25)" stroke-width="2" transform="translate(-3,-3)"/>`,
  shield: () => `
    <defs><linearGradient id="sv" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F2F2F2"/><stop offset="1" stop-color="#8E8E8E"/></linearGradient></defs>
    <path d="M150 10 L270 46 Q272 190 150 292 Q28 190 30 46 Z" fill="url(#sv)"/>
    <path d="M150 30 L250 60 Q250 180 150 268 Q50 180 50 60 Z" fill="${C.red}"/>
    <path d="M150 18 L150 286" stroke="url(#sv)" stroke-width="16"/><path d="M110 70 H190" stroke="url(#sv)" stroke-width="12" stroke-linecap="round"/>
    <polygon points="${starPts(150, 160, 58, 23)}" fill="#FFD24A"/>`,
  seal: () => {
    let stars = '';
    for (let i = 0; i < 13; i++) { const a = (i / 13) * Math.PI * 2 - Math.PI / 2;
      stars += `<polygon points="${starPts(150 + 84 * Math.cos(a), 150 + 84 * Math.sin(a), 9, 3.6)}" fill="#FFD24A"/>`; }
    const tx = esc(str(S.seal_text || '').toUpperCase());
    return `<defs><path id="ring" d="M150 150 m-131 0 a131 131 0 1 1 262 0 a131 131 0 1 1 -262 0"/>
      <linearGradient id="gr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFE27A"/><stop offset="1" stop-color="#B88A12"/></linearGradient></defs>
      <circle cx="150" cy="150" r="146" fill="url(#gr)"/><circle cx="150" cy="150" r="128" fill="#1E3570"/>
      <circle cx="150" cy="150" r="100" fill="#22408A" stroke="#FFD24A" stroke-width="3"/>${stars}
      <path d="M118 112 H182 V166 Q182 196 150 212 Q118 196 118 166 Z" fill="#F4F4F4"/>
      <path d="M126 112 V200 M142 112 V210 M158 112 V210 M174 112 V200" stroke="${C.red}" stroke-width="8"/>
      <rect x="118" y="112" width="64" height="26" fill="#1E3570"/>
      ${tx ? `<text font-family="${FS}" font-weight="800" font-size="15" letter-spacing="2.4" fill="#1E3570" dominant-baseline="central"><textPath href="#ring" startOffset="3%">${tx}</textPath></text>` : ''}`;
  },
  badge: () => `
    <defs><linearGradient id="bd" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#E9EEF5"/><stop offset=".55" stop-color="#9AA6B8"/><stop offset="1" stop-color="#5E6A7C"/></linearGradient></defs>
    <polygon points="${starPts(150, 150, 146, 84, 6)}" fill="url(#bd)" stroke="#F6F8FB" stroke-width="3" stroke-linejoin="round"/>
    ${[0, 1, 2, 3, 4, 5].map(i => { const a = (-90 + i * 60) * Math.PI / 180; return `<circle cx="${150 + 146 * Math.cos(a)}" cy="${150 + 146 * Math.sin(a)}" r="11" fill="url(#bd)"/>`; }).join('')}
    <circle cx="150" cy="150" r="70" fill="#2E4C8C" stroke="#E9EEF5" stroke-width="6"/>
    <polygon points="${starPts(150, 150, 34, 14)}" fill="#E9EEF5"/>`,
};
const ICON = {   // white line icons, 200x200 (the reference's glowing pictograms)
  bridge: '<path d="M8 128 Q100 84 192 128"/><path d="M8 96 Q100 52 192 96"/><path d="M30 91 V122 M64 78 V109 M100 73 V106 M136 78 V109 M170 91 V122"/><path d="M30 91 L64 109 M64 78 L100 106 M100 73 L136 109 M136 78 L170 122"/><path d="M0 168 Q50 156 100 168 T200 168" opacity=".6"/>',
  bag: '<path d="M70 72 Q58 60 72 50 L100 64 L128 50 Q142 60 130 72 Q166 102 160 150 Q154 182 100 184 Q46 182 40 150 Q34 102 70 72 Z"/><path d="M84 68 Q100 80 116 68"/><path d="M78 120 Q90 140 84 160 M120 110 Q114 134 124 156" opacity=".7"/>',
  chalk: '<path d="M100 26 V186"/><rect x="50" y="34" width="100" height="44" rx="4"/><path d="M84 128 L118 116" stroke-width="16" opacity=".95"/><path d="M70 186 H130"/>',
  cash: '<rect x="22" y="56" width="140" height="84" rx="6"/><circle cx="92" cy="98" r="22"/><path d="M38 72 H52 M132 124 H146"/><path d="M40 150 H178 V74" opacity=".75"/><path d="M58 164 H192 V92" opacity=".45"/>',
  diamond: '<path d="M58 58 H142 L178 96 L100 176 L22 96 Z"/><path d="M22 96 H178 M58 58 L80 96 L100 176 L120 96 L142 58 M80 96 L100 58 L120 96"/>',
  cuffs: '<circle cx="58" cy="122" r="38"/><circle cx="142" cy="122" r="38"/><path d="M80 88 Q100 66 120 88"/><path d="M40 92 L30 76 H54 M160 92 L170 76 H146"/>',
  file: '<path d="M22 52 H78 L94 68 H178 V166 H22 Z"/><rect x="104" y="112" width="58" height="26" rx="3" transform="rotate(-8 133 125)"/><path d="M40 94 H90 M40 116 H80 M40 138 H86" opacity=".7"/>',
  print: '<path d="M100 24 Q154 24 166 84 Q172 130 150 176"/><path d="M100 46 Q140 46 146 92 Q150 128 132 168"/><path d="M100 68 Q124 68 126 100 Q128 132 114 162"/><path d="M100 90 Q106 112 98 150"/><path d="M100 24 Q46 24 34 84 Q28 130 50 176"/><path d="M100 46 Q60 46 54 92 Q50 128 68 168"/><path d="M100 68 Q76 68 74 100 Q72 132 86 162"/>',
  church: '<path d="M100 14 V52 M84 30 H116"/><path d="M46 186 V98 L100 56 L154 98 V186 Z"/><path d="M86 186 V150 Q100 134 114 150 V186"/><circle cx="100" cy="106" r="14"/>',
  phone_x: '<path d="M52 40 Q30 50 36 82 Q52 140 112 166 Q146 176 160 150 L136 124 Q124 132 110 126 Q82 112 70 86 Q66 72 76 62 Z"/><path d="M24 180 L178 26"/>',
  eye: '<path d="M14 100 Q100 24 186 100 Q100 176 14 100 Z"/><circle cx="100" cy="100" r="30"/><circle cx="100" cy="100" r="9" fill="#fff"/>',
  envelope: '<rect x="26" y="52" width="148" height="98" rx="4"/><path d="M26 54 L100 112 L174 54"/>',
  target: '<circle cx="100" cy="100" r="72"/><circle cx="100" cy="100" r="40"/><path d="M100 10 V54 M100 146 V190 M10 100 H54 M146 100 H190"/>',
  no_meet: '<circle cx="48" cy="56" r="16"/><path d="M48 74 V128 M48 90 L26 114 M48 90 L70 114 M48 128 L32 172 M48 128 L64 172"/><circle cx="152" cy="56" r="16"/><path d="M152 74 V128 M152 90 L130 114 M152 90 L174 114 M152 128 L136 172 M152 128 L168 172"/><path d="M100 20 V182" stroke-dasharray="10 12"/>',
  children: [0, 1, 2, 3, 4, 5].map(i => { const x = 20 + i * 32, s = 1 - i * 0.07, y = 186; return `<circle cx="${x}" cy="${y - 100 * s}" r="${11 * s}"/><path d="M${x} ${y - 86 * s} V${y - 40 * s} M${x} ${y - 70 * s} L${x - 12 * s} ${y - 52 * s} M${x} ${y - 70 * s} L${x + 12 * s} ${y - 52 * s} M${x} ${y - 40 * s} L${x - 9 * s} ${y} M${x} ${y - 40 * s} L${x + 9 * s} ${y}"/>`; }).join(''),
  prison: '<path d="M40 26 V180 M76 26 V180 M112 26 V180 M148 26 V180"/><path d="M24 26 H164 M24 180 H164"/>',
  tape: '<rect x="20" y="50" width="160" height="104" rx="8"/><circle cx="66" cy="100" r="20"/><circle cx="134" cy="100" r="20"/><path d="M60 154 L70 128 H130 L140 154"/>',
  coin_hand: '<circle cx="106" cy="58" r="34"/><path d="M106 40 V76 M96 48 Q106 40 116 48 Q118 58 106 58 Q94 58 96 68 Q106 76 116 68"/><path d="M20 150 Q52 120 92 134 H138 Q152 140 138 150 H104"/><path d="M20 176 H118 Q150 176 182 136"/>',
  footsteps: '<ellipse cx="70" cy="140" rx="16" ry="26"/><ellipse cx="128" cy="88" rx="16" ry="26"/><ellipse cx="62" cy="52" rx="14" ry="22" opacity=".5"/>',
};
function iconSvg(id, size, parent, css) {
  const inner = ICON[id] || ICON.file;
  return svg(size, size, `<g transform="scale(${size / 200})" fill="none" stroke="#fff" stroke-width="${(8 * 200 / size).toFixed(2)}" stroke-linecap="round" stroke-linejoin="round">${inner}</g>`, css, parent);
}
const MAN = 'M66 100 Q100 90 134 100 L170 118 Q186 126 188 150 L196 290 Q197 305 186 306 L176 306 L170 200 L166 300 L160 480 Q160 492 148 492 L118 492 L104 320 L96 320 L82 492 L52 492 Q40 492 40 480 L34 300 L30 200 L24 306 L14 306 Q3 305 4 290 L12 150 Q14 126 30 118 Z';
function flagCanvas(kind) {
  const c = document.createElement('canvas'); c.width = 2100; c.height = 1200; const x = c.getContext('2d');
  if (kind === 'soviet') {
    x.fillStyle = '#B5141B'; x.fillRect(0, 0, 2100, 1200);
    x.fillStyle = '#F2C230'; x.beginPath(); starPts(300, 260, 120, 48).split(' ').forEach((p, i) => { const [a, b] = p.split(',').map(Number); i ? x.lineTo(a, b) : x.moveTo(a, b); }); x.closePath(); x.fill();
  } else {
    for (let i = 0; i < 13; i++) { x.fillStyle = i % 2 ? '#EEEDEA' : '#B4202F'; x.fillRect(0, i * 1200 / 13, 2100, 1200 / 13 + 1); }
    const cw = 900, ch = 1200 * 7 / 13; x.fillStyle = '#273A6E'; x.fillRect(0, 0, cw, ch);
    x.fillStyle = '#F4F4F4';
    for (let r = 0; r < 9; r++) {
      const n = r % 2 ? 5 : 6;
      for (let k = 0; k < n; k++) {
        const sx = (r % 2 ? 2 : 1) * cw / 12 + k * cw / 6, sy = (r + 1) * ch / 10;
        x.beginPath(); starPts(sx, sy, 22, 9).split(' ').forEach((p, i) => { const [a, b] = p.split(',').map(Number); i ? x.lineTo(a, b) : x.moveTo(a, b); });
        x.closePath(); x.fill();
      }
    }
  }
  return c;
}
function waveFlag(cv, src, t, dim) {
  const x = cv.getContext('2d'); x.clearRect(0, 0, W, H);
  const step = 8;
  for (let sx = 0; sx < W; sx += step) {
    const ph = sx * 0.0052 - t * 2.1, dy = 22 * Math.sin(ph) + 9 * Math.sin(sx * 0.013 - t * 3.3);
    x.drawImage(src, sx * src.width / W, 0, step * src.width / W, src.height, sx, -60 + dy, step, H + 120);
    const sh = 0.5 + 0.5 * Math.cos(ph);
    x.fillStyle = `rgba(0,0,0,${(dim + 0.18 * sh).toFixed(3)})`; x.fillRect(sx, 0, step, H);
    x.fillStyle = `rgba(255,255,255,${(0.07 * Math.max(0, Math.sin(ph))).toFixed(3)})`; x.fillRect(sx, 0, step, H);
  }
}
function photoDiv(parent, w, h, src, o = {}) {
  const d = el('div', `position:absolute;width:${w}px;height:${h}px;background:url(${src}) ${o.pos || 'center 30%'}/cover no-repeat;${o.css || ''}`, parent);
  return d;
}

// ═══ void scenes ═════════════════════════════════════════════════════════════════════════════════════════════════════
const parts_ = {};
const BUILD = {
  year() {
    voidStage();
    const ic = str(S.icon);
    const vx = ic ? 760 : 960;
    parts_.val = word(world, S.value || S.year || '', { size: Number(S.size) || 190, w: 820, lemon: !!S.lemon, keep: true });
    place(parts_.val, vx, 560);
    if (S.kicker) { parts_.kick = word(world, S.kicker, { size: 46, w: 650 }); place(parts_.kick, vx, 418); }
    if (S.line) { parts_.line = word(world, S.line, { size: 40, w: 520, dim: true }); place(parts_.line, vx, 690); }
    if (ic) { parts_.icon = iconSvg(ic, 300, world); place(parts_.icon, 1500, 560); }
  },
  portrait() {
    voidStage();
    const src = S.cut || S.photo;
    if (src) {
      parts_.ph = photoDiv(world, 640, 820, src, {
        pos: S.cut ? 'center bottom' : 'center 28%',
        css: S.cut ? 'background-size:contain;' : `-webkit-mask-image:radial-gradient(ellipse 50% 54% at 50% 44%, #000 58%, transparent 100%);mask-image:radial-gradient(ellipse 50% 54% at 50% 44%, #000 58%, transparent 100%);`,
      });
      place(parts_.ph, 980, 1080 + 30, 0.5, 1);
    }
    const bl = arr(S.badges).length ? arr(S.badges) : ['badge', 'seal'];
    parts_.b = bl.slice(0, 2).map((k, i) => { const e = svg(300, 300, (EMB[k] || EMB.badge)(), '', world); e._k = k; return e; });
    if (parts_.b[0]) place(parts_.b[0], src ? 470 : 360, 250);
    if (parts_.b[1]) place(parts_.b[1], src ? 1480 : 1560, 250);
    if (S.kicker) { parts_.kick = word(world, S.kicker, { size: 64, w: 780 }); place(parts_.kick, 960, 132); }
    if (S.name) {
      parts_.name = word(world, S.name, { size: src ? 66 : 150, w: 780, lemon: true, keep: true });
      place(parts_.name, src ? 1560 : 960, src ? 640 : 600);
    }
    if (S.role) { parts_.role = word(world, S.role, { size: 40, w: 520, dim: true }); place(parts_.role, src ? 1560 : 960, src ? 712 : 720); }
  },
  emblem() {
    voidStage();
    parts_.em = svg(300, 300, (EMB[S.emblem] || EMB.hammer_sickle)(), '', world);
    place(parts_.em, 610, 540, 0.5, 0.5, ' scale(1.35)');
    const L = arr(S.lines).slice(0, 3);
    const sty = [{ size: 112, w: 820, italic: true }, { size: 84, w: 760 }, { size: 80, w: 420 }];
    const li = S.lemon != null ? Number(S.lemon) : -1;
    parts_.lines = L.map((s, i) => { const o = Object.assign({}, sty[i] || sty[2], { lemon: i === li }); const e = word(world, s, o); place(e, 1640, 400 + i * 104, 1, 0.5); return e; });
  },
  money() {
    voidStage();
    parts_.val = word(world, S.value || '', { size: 170, w: 840, lemon: true, keep: true });
    place(parts_.val, 300, 500, 0, 0.5);
    if (S.unit) { parts_.unit = word(world, S.unit, { size: 96, w: 780, lemon: true }); place(parts_.unit, 300, 640, 0, 0.5); }
    if (S.sub) { parts_.sub = word(world, S.sub, { size: 46, w: 520, dim: true }); place(parts_.sub, 306, 740, 0, 0.5); }
    parts_.ic = arr(S.icons).slice(0, 3).map((id, i) => { const e = iconSvg(id, 230, world); place(e, 1340 + i * 260, 520 + (i % 2 ? 60 : -40)); return e; });
  },
  fallen() {
    voidStage();
    const n = Math.max(1, Math.min(5, Number(S.count) || 3));
    parts_.flagSrc = S.flag === 'none' ? null : flagCanvas(S.flag === 'soviet' ? 'soviet' : 'us');
    // the flag is the backdrop at infinity: outside the camera's world, so its pan never shows an edge
    parts_.flag = document.createElement('canvas'); parts_.flag.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;opacity:0';
    parts_.flag.width = W; parts_.flag.height = H; scene.insertBefore(parts_.flag, world);
    parts_.men = [];
    for (let i = 0; i < n; i++) {
      const x = 960 + (i - (n - 1) / 2) * 390;
      const e = svg(200, 500, `<path d="${MAN}" fill="#FFFFFF"/><ellipse cx="100" cy="55" rx="34" ry="42" fill="#FFFFFF"/>`, '', world);
      place(e, x, 1080 + 40, 0.5, 1, ' scale(1.75)'); e.style.transformOrigin = '50% 100%'; parts_.men.push(e);
    }
    parts_.word = el('div', `position:absolute;white-space:nowrap;font-family:${FS};font-weight:800;font-size:${Number(S.size) || 250}px;
      letter-spacing:-0.045em;line-height:1;padding:.05em .1em;background:linear-gradient(180deg,#F4F4F4 0%,#DADADA 48%,#8C8C8C 100%);
      -webkit-background-clip:text;background-clip:text;color:transparent;opacity:0`, world);
    parts_.word.textContent = S.case === 'keep' ? str(S.word) : (str(S.word).charAt(0).toLocaleUpperCase(S.lang || undefined) + low(S.word).slice(1));
    place(parts_.word, 960, 640);
    if (S.note) { parts_.note = word(world, S.note, { size: 50, w: 700, lemon: true }); place(parts_.note, 960, 176); }
  },
  hedcut() {
    voidStage();
    const src = S.photo;
    if (src) {
      parts_.card = el('div', `position:absolute;width:520px;height:640px;background:#F6F5F2;padding:18px 18px 18px;box-sizing:border-box`, world);
      const ph = photoDiv(parts_.card, 484, 604, src, { css: 'position:relative;filter:grayscale(1) contrast(1.55) brightness(1.06)' });
      el('div', 'position:absolute;inset:0;background:repeating-linear-gradient(118deg,rgba(0,0,0,.32) 0 1.3px,transparent 1.3px 4.2px);mix-blend-mode:multiply', ph);
      el('div', 'position:absolute;inset:0;background:repeating-linear-gradient(28deg,rgba(0,0,0,.16) 0 1px,transparent 1px 5px);mix-blend-mode:multiply', ph);
      place(parts_.card, 760, 600);
    }
    parts_.name = word(world, S.name || '', { size: src ? 76 : 150, w: 780, lemon: true, keep: true });
    place(parts_.name, src ? 760 : 960, src ? 228 : 520);
    if (S.role) { parts_.role = word(world, S.role, { size: 48, w: 520, dim: true }); place(parts_.role, src ? 1090 : 960, src ? 610 : 660, src ? 0 : 0.5); }
    if (!src && S.icon) { parts_.icon = iconSvg(S.icon, 220, world); place(parts_.icon, 960, 260); }
  },
  icons() {
    voidStage();
    const ids = arr(S.icons).slice(0, 4), n = ids.length || 1;
    const labs = arr(S.labels);
    const gap = n >= 4 ? 420 : 470, x0 = 960 - (n - 1) * gap / 2 + 120;
    parts_.ic = ids.map((id, i) => { const e = iconSvg(id, 270, world); place(e, x0 + i * gap, 600); return e; });
    parts_.lab = ids.map((id, i) => { if (!labs[i]) return null; const e = word(world, labs[i], { size: 40, w: 600 }); place(e, x0 + i * gap, 790); return e; });
    const ph = arr(S.phrase).slice(0, 2);
    parts_.ph = ph.map((s, i) => { const e = word(world, s, { size: 92, w: 820, lemon: true }); place(e, 960 + 140, 214 + i * 96); return e; });
  },
};
const FRAME = {
  year(t) {
    voidCam(t, { truck: S.icon ? 70 : 46 });
    const p = eo3(seg(t, B(0.15), B(0.5)));
    moveBy(parts_.val, 0, (1 - p) * 640); parts_.val.style.opacity = clamp(p * 2.4);
    parts_.val.style.filter = (S.lemon ? GLOW_L : GLOW) + (p < 1 ? ` blur(${(1 - p) * 4}px)` : '');
    if (parts_.kick) trackIn(parts_.kick, t, B(0.75));
    if (parts_.line) trackIn(parts_.line, t, B(1.15), 0.6);
    if (parts_.icon) { const q = eo3(seg(t, B(1.7), B(2.1))); moveBy(parts_.icon, 0, (1 - q) * 520); parts_.icon.style.opacity = clamp(q * 2.4); parts_.icon.style.filter = GLOW; }
  },
  portrait(t) {
    voidCam(t, { truck: 18, push: 0.016 });
    if (parts_.ph) { const p = eo3(seg(t, B(0.1), B(0.6))); moveBy(parts_.ph, 0, (1 - p) * 300); parts_.ph.style.opacity = clamp(p * 1.6);
      parts_.ph.style.filter = S.cut ? 'drop-shadow(0 0 12px rgba(255,255,255,.5)) drop-shadow(0 0 40px rgba(255,255,255,.18))' : 'contrast(1.05) saturate(.92)'; }
    parts_.b.forEach((e, i) => {
      const t0 = B(0.9 + i * 0.45), q = eo3(seg(t, t0, t0 + B(0.45))), sgn = i ? 1 : -1;
      const spin = e._k === 'seal' ? ` rotateY(${(1 - q) * 80}deg)` : ` rotate(${sgn * (1 - q) * 30 + sgn * -6}deg)`;
      moveBy(e, sgn * (1 - q) * 420, -(1 - q) * 380, spin + ' scale(.78)'); e.style.opacity = clamp(q * 2); e.style.filter = e._k === 'seal' ? GLOW_G : GLOW;
    });
    if (parts_.kick) trackIn(parts_.kick, t, B(1.8));
    if (parts_.name) trackIn(parts_.name, t, B(2.3), 0.55, GLOW_L);
    if (parts_.role) trackIn(parts_.role, t, B(2.6));
  },
  emblem(t) {
    voidCam(t, { truck: 52 });
    const p = eo3(seg(t, B(0.15), B(0.55)));
    moveBy(parts_.em, 0, (1 - p) * 560, ' scale(1.35)'); parts_.em.style.opacity = clamp(p * 2.2);
    parts_.em.style.filter = S.emblem === 'seal' || S.emblem === 'badge' ? GLOW : GLOW_G;
    parts_.lines.forEach((e, i) => trackIn(e, t, B(0.7 + i * 0.26), 0.55, e._lem ? GLOW_L : GLOW));
  },
  money(t) {
    voidCam(t, { truck: 56 });
    trackIn(parts_.val, t, B(0.25), 0.6, GLOW_L);
    if (parts_.unit) trackIn(parts_.unit, t, B(0.6), 0.55, GLOW_L);
    if (parts_.sub) trackIn(parts_.sub, t, B(1.0));
    parts_.ic.forEach((e, i) => { const q = eo3(seg(t, B(1.3 + i * 0.4), B(1.7 + i * 0.4))); moveBy(e, 0, (1 - q) * 480); e.style.opacity = clamp(q * 2.2); e.style.filter = GLOW; });
  },
  fallen(t) {
    voidCam(t, { truck: 10, push: 0.02, exitY: -700, exitPush: 0.45 });
    const turn = SS(t, B(1.35), B(1.85));
    parts_.men.forEach((e, i) => {
      const q = eo3(seg(t, B(0.15 + i * 0.12), B(0.6 + i * 0.12)));
      moveBy(e, 0, (1 - q) * 520, ' scale(1.75)'); e.style.opacity = clamp(q * 2);
      const v = Math.round(255 * (1 - turn) + 8 * turn);
      e.querySelectorAll('path,ellipse').forEach(p => p.setAttribute('fill', `rgb(${v},${v},${v})`));
      e.style.filter = turn < 0.98 ? `drop-shadow(0 0 ${12 * (1 - turn)}px rgba(255,255,255,${(.55 * (1 - turn)).toFixed(2)}))` : 'none';
    });
    if (parts_.flagSrc) { parts_.flag.style.opacity = turn; if (turn > 0) waveFlag(parts_.flag, parts_.flagSrc, t, 0.34); }
    const w = eo3(seg(t, B(2.0), B(2.45))), s = 1.06 - 0.06 * SS(t, B(2.0), B(3.6));
    parts_.word.style.opacity = w; moveBy(parts_.word, 0, 0, ` scale(${s})`);
    parts_.word.style.filter = `drop-shadow(0 0 14px rgba(0,0,0,.6))` + (w < 1 ? ` blur(${(1 - w) * 6}px)` : '');
    if (parts_.note) trackIn(parts_.note, t, B(2.6), 0.55, GLOW_L);
  },
  hedcut(t) {
    voidCam(t, { truck: 30, push: 0.014, enterY: 560 });
    if (parts_.card) { const p = eo3(seg(t, B(0.05), B(0.62))); moveBy(parts_.card, 0, -(1 - p) * 420); parts_.card.style.opacity = clamp(p * 2);
      parts_.card.style.filter = 'drop-shadow(0 0 16px rgba(255,255,255,.35)) drop-shadow(0 0 50px rgba(255,255,255,.14))'; }
    trackIn(parts_.name, t, B(0.75), 0.55, GLOW_L);
    if (parts_.role) trackIn(parts_.role, t, B(1.2));
    if (parts_.icon) { const q = eo3(seg(t, B(1.4), B(1.8))); moveBy(parts_.icon, 0, (1 - q) * 300); parts_.icon.style.opacity = clamp(q * 2); parts_.icon.style.filter = GLOW; }
  },
  icons(t) {
    voidCam(t, { truck: 64 });
    parts_.ic.forEach((e, i) => { const t0 = B(0.2 + i * 0.55), q = eo3(seg(t, t0, t0 + B(0.38))); moveBy(e, 0, (1 - q) * 520); e.style.opacity = clamp(q * 2.2); e.style.filter = GLOW; });
    parts_.lab.forEach((e, i) => { if (e) trackIn(e, t, B(0.55 + i * 0.55)); });
    const ph0 = B(0.6 + parts_.ic.length * 0.5);
    parts_.ph.forEach((e, i) => { const q = SS(t, ph0 + i * B(0.2), ph0 + i * B(0.2) + B(0.75)); moveBy(e, (1 - q) * 900, 0); e.style.opacity = clamp(q * 3);
      e.style.letterSpacing = lerp(0.12, -0.035, q) + 'em'; e.style.filter = GLOW_L; });
  },
};

// ═══ out of the void ═════════════════════════════════════════════════════════════════════════════════════════════════
function footStage(src, o = {}) {
  ground.style.display = 'none';
  if (S.alpha) {           // an overlay over the moving footage (kits.render sc.alpha -> .mov with alpha): words only
    document.body.style.background = 'transparent'; document.documentElement.style.background = 'transparent';
    return;
  }
  document.body.style.background = '#000';
  parts_.foot = el('div', `position:absolute;left:-40px;top:-22px;width:2000px;height:1124px;background:${src ? `url(${src}) center/cover no-repeat` : '#0b0b0b'};
    transform-origin:50% 50%;filter:${o.filter || 'brightness(.86) contrast(1.06) saturate(.86)'}`);
  vig.style.background = 'radial-gradient(ellipse 80% 75% at 50% 50%, rgba(0,0,0,0) 55%, rgba(0,0,0,.45) 100%)';
}
function footCam(t, amt = 0.035) {
  if (!parts_.foot) return;
  const s = 1 + amt * SM(t / Math.max(1, D));
  parts_.foot.style.transform = `scale(${s})`;
}
Object.assign(BUILD, {
  beat() {
    ground.style.display = 'none'; document.body.style.background = '#000';
    const ws = arr(S.say).map(low).filter(Boolean);
    parts_.mode = S.mode === 'build' ? 'build' : 'swap';
    parts_.times = wordTimes(ws.length + 1, 0.12);
    if (parts_.mode === 'build') {
      const line = el('div', `position:absolute;left:${Number(S.x) || 560}px;top:500px;white-space:nowrap;font-family:${FS};font-weight:700;font-size:48px;letter-spacing:-0.03em;color:${C.ink}`);
      parts_.spans = ws.map((w, i) => {
        const isKey = S.key && low(S.key) === w;
        const s = el('span', `display:inline-block;margin-right:.26em;opacity:0;${isKey ? `background:${C.box};color:#111;padding:0 .14em;transform:translateY(.62em);` : ''}`, line);
        s.textContent = w; return s;
      });
    } else {
      parts_.spans = ws.map(w => { const s = el('div', `position:absolute;left:960px;top:540px;transform:translate(-50%,-50%);white-space:nowrap;font-family:${FS};font-weight:700;font-size:50px;letter-spacing:-0.03em;color:${C.ink};opacity:0`); s.textContent = w; return s; });
    }
    if (S.sub) { parts_.sub = el('div', `position:absolute;left:960px;top:470px;transform:translate(-50%,-50%);white-space:nowrap;font-family:${FS};font-weight:700;font-size:54px;letter-spacing:-0.03em;color:${C.ink};opacity:0`); parts_.sub.textContent = low(S.sub); }
    if (S.payoff) {
      parts_.pay = el('div', `position:absolute;left:960px;top:${S.sub ? 580 : 540}px;white-space:nowrap;font-family:${FS};font-weight:800;font-style:oblique 10deg;
        font-size:${Number(S.size) || 160}px;letter-spacing:-0.045em;line-height:1;padding:.06em .12em;color:${S.lemon ? C.lemon : C.ink};opacity:0`);
      parts_.pay.textContent = low(S.payoff);
    }
    parts_.flash = el('div', 'position:absolute;inset:0;background:#CFCFCF;opacity:0');
    parts_.flashOn = S.flash === true || (S.flash !== false && !!S.payoff);   // the grey flash belongs to a payoff cut
    if (parts_.pay) scene.appendChild(parts_.pay);
  },
  bar() {
    footStage(S.frame || S.ground, { filter: 'brightness(.8) contrast(1.05) saturate(.8)' });
    const y = Math.round((Number(S.bar_y) || 0.36) * H);
    parts_.bar = el('div', `position:absolute;left:0;top:${y}px;width:1920px;height:84px;background:rgba(12,12,12,.97);opacity:0`);
    const ws = arr(S.say).map(low).filter(Boolean);
    parts_.times = wordTimes(ws.length, Number(S.start) || 0.2).map((x, i) => Array.isArray(S.beat_at) ? x : B(0.2) + i * Math.max(0.42, (D - 0.6 - B(0.2)) / Math.max(1, ws.length)));
    parts_.ws = ws.map(w => { const s = el('div', `position:absolute;left:960px;top:${y + 42}px;transform:translate(-50%,-50%);white-space:nowrap;font-family:${FS};font-weight:700;font-size:56px;letter-spacing:-0.035em;color:${C.ink};opacity:0`); s.textContent = w; return s; });
  },
  onfootage() {
    footStage(S.frame || S.ground);
    const L = arr(S.lines).map(l => typeof l === 'string' ? { t: l } : (l || {})).slice(0, 3);
    const P0 = { tl: [150, 170, 0], tr: [1770, 170, 1], c: [960, 470, 0.5], bl: [150, 760, 0], br: [1770, 760, 1] }[S.place] || [960, 470, 0.5];
    const box = el('div', `position:absolute;left:${P0[0]}px;top:${P0[1]}px;transform:translate(${-P0[2] * 100}%,0);font-family:${FS};font-weight:700;color:${C.ink};letter-spacing:-0.035em;line-height:1.08;text-align:${P0[2] === 1 ? 'right' : P0[2] === 0 ? 'left' : 'center'}`);
    parts_.box = box; parts_.spans = [];
    L.forEach((l, li) => {
      const big = !!l.big, it = l.italic != null ? !!l.italic : li > 0;
      const row = el('div', `white-space:nowrap;font-size:${big ? 132 : 54}px;${big ? 'font-weight:800;line-height:1;' : ''}${it ? 'font-style:oblique 10deg;' : ''}
        ${li > 0 && !big && P0[2] === 0 ? 'padding-left:120px;' : ''}${li > 0 && !big && P0[2] === 0.5 ? 'padding-left:180px;' : ''}${big && l.lemon !== false ? `color:${C.lemon};` : ''}`, box);
      low(l.t).split(/\s+/).filter(Boolean).forEach(w => {
        const isKey = S.key && low(S.key) === w;
        const s = el('span', `display:inline-block;margin-right:.24em;opacity:0;${isKey ? `background:${C.box};color:#111;padding:0 .12em;` : ''}`, row);
        s.textContent = w; s._big = big; parts_.spans.push(s);
      });
    });
    parts_.times = wordTimes(parts_.spans.length, Number(S.start) || 0.25);
  },
  glitch() {
    ground.style.display = 'none'; document.body.style.background = '#000';
    parts_.cv = el('canvas', 'position:absolute;left:0;top:0;width:1920px;height:1080px'); parts_.cv.width = W; parts_.cv.height = H;
    parts_.ph = arr(S.phrases).map(low).filter(Boolean).slice(0, 3);
    if (!parts_.ph.length) parts_.ph = [low(S.text || '')];
  },
  typewriter() {
    ground.style.display = 'none'; document.body.style.background = '#EFEEEA';
    parts_.cam = el('div', 'position:absolute;inset:0;transform-origin:60% 55%');
    el('div', 'position:absolute;inset:0;background:radial-gradient(ellipse 70% 60% at 60% 40%, #FBFAF8 0%, #ECEAE6 60%, #D9D6D0 100%)', parts_.cam);
    el('div', 'position:absolute;inset:0;opacity:.35;background:repeating-linear-gradient(0deg,rgba(120,110,100,.05) 0 1px,transparent 1px 3px),repeating-linear-gradient(90deg,rgba(120,110,100,.04) 0 1px,transparent 1px 4px)', parts_.cam);
    parts_.strip = el('div', `position:absolute;left:0;top:420px;white-space:nowrap;font-family:${FT};font-size:250px;line-height:1;color:#1C1A1A`, parts_.cam);
    const tx = str(S.text || '').toUpperCase();
    parts_.chars = [...tx].map((ch, i) => {
      const s = el('span', `display:inline-block;opacity:0;transform:translateY(${(hsh(i, 3) - 0.5) * 8}px) rotate(${(hsh(i, 4) - 0.5) * 2.4}deg);filter:blur(.6px)`, parts_.strip);
      s.textContent = ch === ' ' ? ' ' : ch; s._sp = ch === ' '; return s;
    });
    // ribbon + type guide + the row of typebar heads, out of focus at the bottom of the macro
    el('div', 'position:absolute;left:-40px;top:842px;width:2000px;height:280px;background:#1F1B19;box-shadow:0 -6px 18px rgba(0,0,0,.35)', parts_.cam);
    el('div', 'position:absolute;left:-40px;top:842px;width:2000px;height:280px;opacity:.5;background:repeating-linear-gradient(90deg,#2C2622 0 3px,#1A1715 3px 6px),repeating-linear-gradient(0deg,rgba(0,0,0,.4) 0 2px,transparent 2px 5px);mix-blend-mode:screen', parts_.cam);
    parts_.heads = el('div', 'position:absolute;left:0;top:760px;width:4000px;height:200px;filter:blur(2.5px)', parts_.cam);
    for (let i = 0; i < 16; i++) el('div', `position:absolute;left:${i * 250 + (hsh(i, 9) - 0.5) * 30}px;top:${20 + hsh(i, 8) * 30}px;width:104px;height:150px;border-radius:18px 18px 8px 8px;
      border:22px solid #8F84AE;border-bottom:none;background:linear-gradient(180deg,rgba(255,255,255,.18),rgba(0,0,0,0));box-shadow:inset 0 6px 10px rgba(255,255,255,.25)`, parts_.heads);
    parts_.bar = el('div', `position:absolute;left:0;top:0;width:300px;height:1300px;border-radius:40px;opacity:0;
      background:linear-gradient(90deg,#5E5478 0%,#A79BD0 45%,#6B6088 100%);filter:blur(16px)`, parts_.cam);
    if (S.sub) { parts_.sub = el('div', `position:absolute;left:1180px;top:280px;transform:translate(-50%,0);white-space:nowrap;font-family:${FS};font-weight:800;font-style:oblique 10deg;font-size:62px;letter-spacing:-0.035em;color:#141414;opacity:0`, parts_.cam);
      parts_.sub.textContent = low(S.sub); }
    const n = parts_.chars.length, cps = Number(S.cps) || 0.15;
    const t0 = B(0.35);
    parts_.hit = parts_.chars.map((c, i) => t0 + B(i * cps));
    parts_.end = t0 + B(n * cps);
  },
  tv() {
    ground.style.display = 'none'; document.body.style.background = '#DAD7D5';
    parts_.cam = el('div', 'position:absolute;inset:0;transform-origin:44% 46%');
    el('div', 'position:absolute;inset:0;background:radial-gradient(ellipse 60% 55% at 46% 38%, #F2F0EF 0%, #E2DFDE 55%, #C9C5C3 100%)', parts_.cam);
    el('div', 'position:absolute;left:0;top:930px;width:1920px;height:150px;background:linear-gradient(180deg,#D5D1CF 0%,#C2BDBA 100%);box-shadow:0 -1px 0 rgba(255,255,255,.6)', parts_.cam);
    const tv = el('div', 'position:absolute;left:330px;top:150px;width:1180px;height:780px;border-radius:34px;background:linear-gradient(180deg,#D3343B 0%,#B5222A 55%,#8E1820 100%);box-shadow:0 30px 50px rgba(0,0,0,.28), inset 0 3px 0 rgba(255,255,255,.35), inset 0 -8px 16px rgba(0,0,0,.25)', parts_.cam);
    el('div', 'position:absolute;left:30px;top:30px;width:1120px;height:690px;border-radius:24px;background:linear-gradient(180deg,#1A1A1A,#0C0C0C)', tv);
    const scr = el('div', 'position:absolute;left:62px;top:62px;width:800px;height:626px;border-radius:70px/90px;overflow:hidden;background:#111;box-shadow:inset 0 0 40px rgba(0,0,0,.9)', tv);
    parts_.scr = scr;
    const srcs = [S.photo, S.frame].filter(Boolean);
    parts_.pics = srcs.slice(0, 2).map(src => photoDiv(scr, 800, 626, src, { css: 'left:0;top:0;filter:grayscale(.85) contrast(1.15) brightness(1.05)' }));
    parts_.snow = el('canvas', 'position:absolute;left:0;top:0;width:800px;height:626px;opacity:.0', scr); parts_.snow.width = 200; parts_.snow.height = 156;
    el('div', 'position:absolute;inset:0;background:repeating-linear-gradient(0deg,rgba(0,0,0,.22) 0 2px,transparent 2px 4px);pointer-events:none', scr);
    el('div', 'position:absolute;inset:0;background:radial-gradient(ellipse 70% 65% at 50% 50%,rgba(0,0,0,0) 55%,rgba(0,0,0,.6) 100%),linear-gradient(135deg,rgba(255,255,255,.16) 0%,rgba(255,255,255,0) 38%)', scr);
    const side = el('div', 'position:absolute;left:900px;top:62px;width:220px;height:626px', tv);
    [110, 300].forEach(y => el('div', `position:absolute;left:50px;top:${y - 60}px;width:120px;height:120px;border-radius:50%;
      background:radial-gradient(circle at 38% 34%,#F4F4F4 0%,#A9A9A9 45%,#4A4A4A 100%);box-shadow:0 4px 10px rgba(0,0,0,.6), inset 0 0 0 10px rgba(0,0,0,.25)`, side));
    el('div', 'position:absolute;left:40px;top:410px;width:140px;height:190px;border-radius:8px;background:repeating-linear-gradient(90deg,#0A0A0A 0 7px,#262626 7px 14px)', side);
    el('div', 'position:absolute;left:60px;top:760px;width:1060px;height:30px;border-radius:0 0 12px 12px;background:#2A2A2A', tv);
  },
});
Object.assign(FRAME, {
  beat(t) {
    const tm = parts_.times, n = parts_.spans.length;
    if (parts_.mode === 'build') parts_.spans.forEach((s, i) => { s.style.opacity = t >= tm[i] ? 1 : 0; });
    else parts_.spans.forEach((s, i) => { s.style.opacity = t >= tm[i] && (i === n - 1 ? t < tm[n] : t < tm[i + 1]) ? 1 : 0; if (i === n - 1 && !parts_.pay) s.style.opacity = t >= tm[i] ? 1 : 0; });
    const pt = n ? tm[n] : B(0.15);
    if (parts_.sub) { const q = eo3(seg(t, B(0.12), B(0.4))); parts_.sub.style.opacity = q; }
    if (parts_.pay) {
      const q = eo3(seg(t, pt, pt + B(0.3))), s = 1.05 - 0.05 * SS(t, pt, pt + B(1.6));
      parts_.pay.style.opacity = q;
      parts_.pay.style.transform = `translate(-50%,-50%) scale(${s})`;
      const fl = parts_.flashOn ? seg(t, D - 0.1, D - 0.03) : 0;
      parts_.pay.style.filter = (S.lemon ? GLOW_L : GLOW) + (fl > 0 ? ` blur(${fl * 4}px)` : (q < 1 ? ` blur(${(1 - q) * 5}px)` : ''));
    }
    parts_.flash.style.opacity = parts_.flashOn && t >= D - 0.1 ? 1 : 0;
  },
  bar(t) {
    footCam(t, 0.04);
    parts_.bar.style.opacity = t >= B(0.1) ? 1 : 0;
    const tm = parts_.times, n = parts_.ws.length;
    parts_.ws.forEach((s, i) => { s.style.opacity = t >= tm[i] && (i === n - 1 || t < tm[i + 1]) ? 1 : 0; });
  },
  onfootage(t) {
    footCam(t, 0.035);
    const out = seg(t, D - 0.55, D - 0.05);
    parts_.spans.forEach((s, i) => { s.style.opacity = t >= parts_.times[i] ? 1 - out * 0.85 : 0; });
    parts_.box.style.filter = SHADE + (out > 0 ? ` blur(${out * 10}px)` : '');
  },
  glitch(t) {
    const cv = parts_.cv, x = cv.getContext('2d'), f = Math.floor(t * 30);
    const ph = parts_.ph, seg_ = (D - 0.5) / ph.length, k = Math.min(ph.length - 1, Math.floor(t / seg_)), local = t - k * seg_;
    const calm = t > D - 0.55;
    const burst = calm ? 0 : (local < 0.45 || local > seg_ - 0.35) ? 1 : (hsh(f, 1) < 0.22 ? 0.6 : 0.15);
    x.fillStyle = '#000'; x.fillRect(0, 0, W, H);
    if (!calm) {
      const black = hsh(f, 2) < 0.08 && burst < 1;
      if (!black) {
        const rows = 10 + Math.floor(hsh(f, 3) * 26 * burst);
        for (let r = 0; r < rows; r++) {
          const y = Math.floor(hsh(f, 10 + r) * H), h = 2 + Math.floor(hsh(f, 40 + r) * 16);
          let xx = Math.floor(hsh(f, 70 + r) * 400) - 200;
          while (xx < W) { const w = 4 + Math.floor(hsh(f * 7 + r, xx) * 70); if (hsh(r, xx + f) < 0.55) { const v = 160 + Math.floor(hsh(xx, r) * 95); x.fillStyle = `rgb(${v},${v},${v})`; x.fillRect(xx, y, w, h); } xx += w + Math.floor(hsh(xx, f) * 40); }
        }
        if (burst > 0.5 && hsh(f, 5) < 0.75) {
          const by = 300 + Math.floor(hsh(f, 6) * 200), bh = 150 + Math.floor(hsh(f, 7) * 120);
          let bx = 0; while (bx < W) { const w = 3 + Math.floor(hsh(bx, f) * 40); if (hsh(f, bx) < 0.5) { x.fillStyle = hsh(bx, 3) < 0.7 ? '#F2F2F2' : '#8A8A8A'; x.fillRect(bx, by, w, bh); } bx += w; }
        }
      }
    }
    // the phrase: white, centred, sliced by the breakup
    x.font = `700 58px ${FS}`; x.textAlign = 'center'; x.textBaseline = 'middle';
    const txt = ph[k] || '';
    const vis = calm || hsh(f, 11) > 0.12 * burst;
    if (vis) {
      if (burst > 0.5 && !calm) {
        for (let s = 0; s < 6; s++) { const y0 = 500 + s * 14, dx = (hsh(f, 20 + s) - 0.5) * 60 * burst;
          x.save(); x.beginPath(); x.rect(0, y0, W, 14); x.clip(); x.fillStyle = '#F4F4F4'; x.fillText(txt, 960 + dx, 540); x.restore(); }
      } else { x.fillStyle = '#F4F4F4'; x.fillText(txt, 960, 540); }
    }
  },
  typewriter(t) {
    const hit = parts_.hit, n = hit.length;
    let shown = 0; for (let i = 0; i < n; i++) if (t >= hit[i]) shown = i + 1;
    parts_.chars.forEach((c, i) => { c.style.opacity = i < shown ? (0.8 + 0.18 * hsh(i, 6)) : 0; });
    // the carriage: the strip moves so the next letter lands at x 1180; it steps (eased 0.1 s) after each strike
    const pos = i => { if (i <= 0) return 0; const c = parts_.chars[Math.min(n, i) - 1]; return c.offsetLeft + c.offsetWidth; };
    let x0 = pos(shown);
    if (shown > 0 && shown <= n) { const q = SS(t, hit[shown - 1], hit[shown - 1] + 0.1); x0 = lerp(pos(shown - 1), pos(shown), q); }
    parts_.strip.style.transform = `translateX(${1180 - x0}px)`;
    parts_.heads.style.transform = `translateX(${(-x0 * 0.35) % 250}px)`;
    // a typebar sweeping up through the frame just before each letter
    let b = 0;
    for (let i = 0; i < n; i++) { if (parts_.chars[i]._sp) continue; const d = t - (hit[i] - 0.07); if (d > 0 && d < 0.1) b = Math.max(b, Math.sin(Math.PI * d / 0.1)); }
    parts_.bar.style.opacity = b * 0.92; parts_.bar.style.transform = `translate(1030px,${lerp(1100, -60, b)}px) rotate(${-8 + b * 8}deg)`;
    if (parts_.sub) { const q = eo3(seg(t, parts_.end + B(0.2), parts_.end + B(0.6))); parts_.sub.style.opacity = q; }
    parts_.cam.style.transform = `scale(${1 + 0.025 * SM(t / D)}) translateX(${-14 * t}px)`;
  },
  tv(t) {
    parts_.cam.style.transform = `scale(${1 + 0.04 * SM(t / D)})`;
    const pics = parts_.pics, sn = parts_.snow;
    const t1 = B(0.35), t2 = B(Math.max(2.2, D * 0.55 / K));
    if (pics[0]) { const q = eo3(seg(t, t1, t1 + 0.35)); pics[0].style.transform = `translateX(${(q - 1) * 800}px) scale(${1.04 + 0.03 * SM(t / D)})`; pics[0].style.filter = `grayscale(.85) contrast(1.15) brightness(1.05)${q < 1 ? ` blur(${(1 - q) * 12}px)` : ''}`; }
    if (pics[1]) { const q = eo3(seg(t, t2, t2 + 0.35)); pics[1].style.transform = `translateX(${(q - 1) * 800}px)`; pics[1].style.filter = `grayscale(.85) contrast(1.15) brightness(1.05)${q < 1 ? ` blur(${(1 - q) * 12}px)` : ''}`; }
    const showSnow = t < t1 + 0.1 || !pics.length;
    sn.style.opacity = showSnow ? 0.9 : 0;
    if (showSnow) { const x = sn.getContext('2d'), im = x.createImageData(200, 156), f = Math.floor(t * 30);
      for (let i = 0; i < im.data.length; i += 4) { const v = Math.floor(hsh(i, f) * 230); im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 255; } x.putImageData(im, 0, 0); }
  },
});

function build() {
  const b = BUILD[S.type];
  if (!b) throw new Error('gen_mole: unknown type ' + S.type);
  b();
}
function frame(t) {
  const f = FRAME[S.type];
  if (f) f(Math.max(0, t));
  if (isVoid && t > OUT + 0.3 && S.exit === 'fade') scene.style.opacity = clamp((D - t) / 0.15);
}
