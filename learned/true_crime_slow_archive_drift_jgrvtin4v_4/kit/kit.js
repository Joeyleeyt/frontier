/* gen_d_b_cooper_the_hij_67fc — SLOW ARCHIVE DRIFT (learned)
   Film: "D.B. Cooper: The Hijacker Who Jumped and Vanished"

   Learned technique (no reference branding): patient archival stills breathe under a slow push; one bold outlined
   fact-label sits locked bottom-center; the film opens once on a thin-line title card swept by a single cold blue lens
   flare; evidence is weighed in docked side-by-side frames (independent parallax zooms) instead of cuts; documents
   slide in as typewritten index cards with an inked stamp; the route lives on one midnight map whose line draws on,
   pulses once at the jump and continues dashed — the plane flew on without him; the ransom counts up once, then holds.
   Nothing snaps: every move is linear-slow or smoothstep, every change a dissolve through the dark ground.

   Types: cold_title · evidence_label · docked_compari · case_file_stam · route_drift · ledger_count
   Fonts: SAD Thin (Oswald), SAD Label (Anton), SAD Type / SAD TypeB (Courier Prime), SAD Cond (Roboto Condensed).
   Every animated property is computed from t alone; every random value is drawn in build() via rnd(). */

const C = {
  ground: P.ground || '#1A1C29', ink: P.ink || '#FFFFFF', accent: P.accent || '#FFD700',
  accent2: P.accent2 || '#4A90E2', muted: P.muted || '#2E3142', paper: P.paper || '#F5F0E1',
  ocean: P.ocean || '#11131D', land: P.land || '#232638', stampInk: P.stamp_ink || '#2F63B0',
};
const FH = "'SAD Thin','Oswald','Arial Narrow',sans-serif";
const FL = "'SAD Label','Anton','Impact',sans-serif";
const FT = "'SAD Type','Courier Prime','Courier New',monospace";
const FTB = "'SAD TypeB','SAD Type','Courier Prime','Courier New',monospace";
const FC = "'SAD Cond','Roboto Condensed','Arial Narrow',sans-serif";
const NOM = { cold_title: 7.0, evidence_label: 7.0, docked_compari: 8.0, case_file_stam: 5.0, route_drift: 8.0, ledger_count: 6.0 };
const DD = Math.max(0.5, Number(D) || NOM[S.type] || 7);
const XO = Math.min(DD, Math.max(0, isFinite(Number(OUT)) ? Number(OUT) : DD - 0.45));
const K = clamp(DD / (NOM[S.type] || DD), 0.4, 1);        // a scene cut short plays its beats faster, never skips them
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };   // smoothstep: peak speed 1.5x the average
const SS = (t, a, b) => (b <= a ? (t >= b ? 1 : 0) : SM(seg(t, a, b)));
const str = s => (s == null ? '' : String(s)).trim();
const UP = s => { try { return str(s).toLocaleUpperCase(S.lang || undefined); } catch (_) { return str(s).toUpperCase(); } };
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const num = (v, d) => { const n = Number(v); return (v === '' || v == null || !isFinite(n)) ? d : n; };
const VIG = 'radial-gradient(ellipse 72% 66% at 50% 46%, rgba(0,0,0,0) 48%, rgba(8,9,14,.62) 100%)';
const GRADE = 'grayscale(.42) saturate(.72) contrast(1.08) brightness(.9)';

function hsh(n, m) {
  let h = (Math.imul(n | 0, 374761393) + Math.imul((m || 0) | 0, 668265263) + Math.imul((S.seed || 11) | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296;
}
function el(tag, css, parent, text) {
  const e = document.createElement(tag);
  if (css) e.style.cssText = css;
  if (text != null) e.textContent = text;
  (parent || scene).appendChild(e);
  return e;
}
function rgba(hex, a) {
  let h = str(hex).replace('#', '');
  if (h.length === 3) h = h.split('').map(c => c + c).join('');
  const n = parseInt((h + '000000').slice(0, 6), 16) || 0;
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
function outline(w, col) {
  const s = [];
  for (let i = 0; i < 16; i++) { const a = i / 16 * Math.PI * 2; s.push(`${(Math.cos(a) * w).toFixed(2)}px ${(Math.sin(a) * w).toFixed(2)}px 0 ${col}`); }
  return s.join(',') + ',0 3px 14px rgba(0,0,0,.55)';
}
const waits = [], fitJobs = [];
function pre(src) {
  if (!src) return;
  const im = new Image(); im.src = src;
  waits.push(im.decode ? im.decode().catch(() => {}) : Promise.resolve());
}
function doFit(e, maxW, big, small) {
  let fs = big; e.style.fontSize = fs + 'px';
  let guard = 0;
  while (fs > small && e.scrollWidth > maxW && guard++ < 80) { fs = Math.max(small, fs - 1.5); e.style.fontSize = fs + 'px'; }
  return fs;
}
function fitLine(e, maxW, big, small, after) {           // measured shrink-to-fit, re-run once fonts are ready
  const job = () => { const fs = doFit(e, maxW, big, small); if (after) after(fs); };
  fitJobs.push(job); job();
}
function lenFont(s, base, min, per) { const n = str(s).length; return n <= per ? base : Math.max(min, Math.round(base * Math.sqrt(per / n))); }
function money(v, dec) {
  try { if (typeof fmt === 'function') return fmt(v, dec); } catch (_) {}
  return Number(v).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}
function base() {
  document.body.style.background = C.ground;
  ground.style.display = 'none';
  vig.style.background = VIG;
  try { if (typeof grain === 'function') grain(0.05); } catch (_) {}
}
function focusOpts(o) {
  const f = arr(S.focus);
  o.fx = num(f[0], 0.38 + rnd() * 0.24); o.fy = num(f[1], 0.34 + rnd() * 0.16);
  if (o.dx == null) o.dx = (rnd() - 0.5) * 1.6;
  if (o.dy == null) o.dy = (rnd() - 0.5) * 0.8;
  return o;
}

// ── archival photo: cold-steel grade, blue-black tint, slow constant push ──────────────────────────────────────────
function photoBox(parent, src, x, y, w, h, o) {
  o = o || {};
  const box = el('div', `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;overflow:hidden;background:${C.ground}`, parent);
  const fx = clamp(num(o.fx, 0.5), 0.15, 0.85) * 100, fy = clamp(num(o.fy, 0.42), 0.15, 0.85) * 100;
  const img = el('div', `position:absolute;left:0;top:0;width:${w}px;height:${h}px;background:url("${src}") ${o.pos || 'center 38%'}/cover no-repeat;filter:${o.filter || GRADE};transform-origin:${fx}% ${fy}%`, box);
  el('div', `position:absolute;inset:0;background:linear-gradient(180deg,${rgba(C.ground, 0.16)},${rgba(C.ground, 0.42)});mix-blend-mode:multiply`, box);
  el('div', `position:absolute;inset:0;background:${rgba(C.accent2, 0.09)};mix-blend-mode:soft-light`, box);
  return { box, img, rate: num(o.rate, 0.004), s0: num(o.s0, 1.018), dx: num(o.dx, 0), dy: num(o.dy, 0) };
}
function pushPhoto(ph, t) {
  if (!ph) return;
  const s = ph.s0 + ph.rate * t;
  ph.img.style.transform = `translate(${(ph.dx * t).toFixed(2)}px,${(ph.dy * t).toFixed(2)}px) scale(${s.toFixed(5)})`;
}
// designed ground when no image arrives: dark filing grid, specks
function archiveGround(parent) {
  const g = el('div', `position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:50% 45%;background:radial-gradient(ellipse 80% 70% at 50% 42%, ${C.muted} 0%, ${C.ground} 62%, #0E0F17 100%)`, parent);
  const cv = el('canvas', 'position:absolute;left:0;top:0;width:1920px;height:1080px;opacity:.6', g);
  cv.width = W; cv.height = H;
  const x = cv.getContext('2d');
  x.strokeStyle = rgba(C.accent2, 0.07); x.lineWidth = 1;
  for (let i = 0; i <= W; i += 64) { x.beginPath(); x.moveTo(i + 0.5, 0); x.lineTo(i + 0.5, H); x.stroke(); }
  for (let j = 0; j <= H; j += 64) { x.beginPath(); x.moveTo(0, j + 0.5); x.lineTo(W, j + 0.5); x.stroke(); }
  for (let i = 0; i < 1100; i++) { x.fillStyle = `rgba(255,255,255,${(rnd() * 0.06).toFixed(3)})`; x.fillRect(rnd() * W, rnd() * H, 1, 1); }
  return g;
}
// film dust + projector flicker, re-seeded 12x per second from t
function dustLayer(parent, amt) {
  const cv = el('canvas', 'position:absolute;left:0;top:0;width:1920px;height:1080px;pointer-events:none;mix-blend-mode:screen', parent);
  cv.width = W; cv.height = H;
  const sp = [];
  for (let i = 0; i < 110; i++) sp.push({ x: rnd() * W, y: rnd() * H, r: 0.6 + rnd() * 1.8, a: 0.12 + rnd() * 0.3, hair: rnd() < 0.08, ang: rnd() * Math.PI * 2 });
  const flick = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;background:#fff;opacity:0;pointer-events:none;mix-blend-mode:overlay', parent);
  parts.dust = { ctx: cv.getContext('2d'), sp, flick, amt: num(amt, 1) };
}
function dustFrame(t) {
  const d = parts.dust; if (!d) return;
  const k = Math.floor(t * 12), x = d.ctx;
  x.clearRect(0, 0, W, H);
  x.fillStyle = '#E8EEF8'; x.strokeStyle = '#E8EEF8';
  d.sp.forEach((p, i) => {
    if (hsh(i, k) < 0.84) return;
    x.globalAlpha = p.a * d.amt;
    if (p.hair) {
      x.lineWidth = 0.8; x.beginPath(); x.moveTo(p.x, p.y);
      x.quadraticCurveTo(p.x + 14 * Math.cos(p.ang), p.y + 10, p.x + 22 * Math.cos(p.ang + 0.6), p.y + 22 * Math.sin(p.ang + 0.6)); x.stroke();
    } else { x.beginPath(); x.arc(p.x, p.y, p.r, 0, Math.PI * 2); x.fill(); }
  });
  const k6 = Math.floor(t * 6);
  if (hsh(901, k6) > 0.88) { x.globalAlpha = 0.1 * d.amt; x.fillRect(hsh(902, k6) * W, 0, 1, H); }
  x.globalAlpha = 1;
  d.flick.style.opacity = (0.035 * hsh(903, k) * d.amt).toFixed(3);
}
function bottomPad(parent, top, a) {
  return el('div', `position:absolute;left:0;top:${top}px;width:1920px;height:${1010 - top}px;pointer-events:none;
    background:linear-gradient(180deg,rgba(8,9,14,0) 0%,rgba(8,9,14,${(a * 0.55).toFixed(2)}) 42%,rgba(8,9,14,${a}) 80%,rgba(8,9,14,${(a * 0.6).toFixed(2)}) 100%)`, parent);
}
function cornerMarks(parent, w, h, inset, len) {
  const g = el('div', `position:absolute;left:0;top:0;width:${w}px;height:${h}px;pointer-events:none;opacity:0`, parent);
  const c = 'rgba(255,255,255,.7)';
  [[0, 0, 1, 1], [1, 0, -1, 1], [0, 1, 1, -1], [1, 1, -1, -1]].forEach(([ax, ay, sx, sy]) => {
    const x0 = ax ? w - inset : inset, y0 = ay ? h - inset : inset;
    el('div', `position:absolute;left:${sx > 0 ? x0 : x0 - len}px;top:${y0 - 0.5}px;width:${len}px;height:1px;background:${c}`, g);
    el('div', `position:absolute;left:${x0 - 0.5}px;top:${sy > 0 ? y0 : y0 - len}px;width:1px;height:${len}px;background:${c}`, g);
  });
  return g;
}
function topTag(text) {
  const e = el('div', `position:absolute;left:96px;top:84px;white-space:nowrap;font-family:${FTB};font-weight:700;font-size:18px;letter-spacing:.24em;
    color:rgba(255,255,255,.78);padding:6px 14px 6px 14px;border-left:3px solid ${C.accent};background:rgba(10,11,18,.5);opacity:0`, scene, UP(text));
  fitLine(e, 900, 18, 12);
  return e;
}

// ── map data: coarse Pacific Northwest (lat, lon) ──────────────────────────────────────────────────────────────────
const LAND = [[40.5, -124.3], [41.0, -124.2], [42.0, -124.25], [42.8, -124.52], [43.4, -124.35], [44.0, -124.12], [44.6, -124.07],
  [45.2, -123.97], [45.9, -123.96], [46.25, -124.03], [46.7, -124.1], [47.2, -124.22], [47.8, -124.5], [48.2, -124.72],
  [48.38, -124.65], [48.45, -123.2], [48.6, -122.7], [49.4, -122.9], [51.0, -123.0], [51.0, -113.0], [40.5, -113.0]];
const VI = [[48.32, -123.45], [48.55, -124.45], [49.0, -125.6], [49.6, -126.6], [50.6, -128.4], [51.0, -127.5], [50.2, -125.0], [49.4, -124.1], [48.7, -123.35]];
const SOUND = [[48.42, -122.75], [48.15, -122.6], [47.95, -122.4], [47.75, -122.38], [47.55, -122.36], [47.35, -122.33], [47.25, -122.45],
  [47.1, -122.8], [47.15, -122.95], [47.35, -122.7], [47.55, -122.55], [47.75, -122.6], [47.9, -122.7], [48.1, -122.8], [48.15, -123.0],
  [48.1, -123.6], [48.2, -124.6], [48.42, -124.72], [48.46, -123.2]];
const COLUMBIA = [[46.25, -124.0], [46.2, -123.4], [46.1, -122.95], [45.65, -122.75], [45.6, -122.3], [45.7, -121.5], [45.7, -120.5], [46.0, -119.0], [46.6, -119.2]];
const WILLAMETTE = [[45.65, -122.77], [45.5, -122.67], [45.0, -123.0], [44.5, -123.15], [44.0, -123.0]];
const LEWIS = [[45.86, -122.72], [45.93, -122.55], [45.96, -122.4], [46.07, -122.2]];
const PEAKS = [[46.85, -121.76], [46.19, -122.19], [45.37, -121.7], [46.2, -121.49], [44.67, -121.8], [48.78, -121.81]];

// ═══ builds ═════════════════════════════════════════════════════════════════════════════════════════════════════════
const BUILD = {
  cold_title() {
    document.body.style.background = C.ground;
    vig.style.background = VIG;
    try { if (typeof grain === 'function') grain(0.05); } catch (_) {}
    if (S.ground) {
      pre(S.ground);
      ground.style.filter = 'grayscale(1) contrast(1.12) brightness(.9)';
      ground.style.transformOrigin = '50% 45%'; ground.style.opacity = '0';
      parts.gh = true;
    } else {
      ground.style.background = `radial-gradient(ellipse 70% 60% at 50% 45%, ${C.muted} 0%, ${C.ground} 60%, #0C0D14 100%)`;
    }
    const T = UP(S.title || S.name || S.value), KI = UP(S.kicker || S.date), SU = UP(S.sub || S.subtitle);
    const lay = (parent, sheen) => {
      const o = {};
      if (T) {
        const wrap = el('div', 'position:absolute;left:0;top:480px;width:1920px;text-align:center;transform:translateY(-50%)', parent);
        o.t = el('span', `display:inline-block;white-space:nowrap;font-family:${FH};font-weight:300;font-size:120px;line-height:1.1;
          letter-spacing:.18em;padding-left:.18em;color:${sheen ? '#EAF4FF' : C.ink};
          ${sheen ? `text-shadow:0 0 16px ${rgba(C.accent2, 0.95)},0 0 46px ${rgba(C.accent2, 0.6)}` : 'text-shadow:0 2px 24px rgba(0,0,0,.45)'}`, wrap, T);
      }
      o.r = el('div', `position:absolute;left:660px;top:566px;width:600px;height:${sheen ? 2 : 1}px;transform-origin:50% 50%;
        background:${sheen ? '#CFE5FF' : 'rgba(255,255,255,.75)'};${sheen ? `box-shadow:0 0 12px ${C.accent2}` : ''}`, parent);
      return o;
    };
    parts.blk = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:960px 480px;opacity:0', scene);
    parts.main = lay(parts.blk, false);
    if (KI) {
      parts.kick = el('div', `position:absolute;left:0;top:352px;width:1920px;text-align:center;opacity:0`, parts.blk);
      const k = el('span', `display:inline-block;white-space:nowrap;font-family:${FT};font-size:22px;letter-spacing:.42em;padding-left:.42em;color:${rgba('#9CC3EE', 0.92)}`, parts.kick, KI);
      fitLine(k, 1400, 22, 14);
    }
    if (SU) {
      parts.sub = el('div', `position:absolute;left:0;top:592px;width:1920px;text-align:center;opacity:0`, parts.blk);
      const s = el('span', `display:inline-block;white-space:nowrap;font-family:${FH};font-weight:300;font-size:30px;letter-spacing:.32em;padding-left:.32em;color:rgba(255,255,255,.74)`, parts.sub, SU);
      fitLine(s, 1500, 30, 18);
    }
    parts.sh = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:960px 480px;opacity:0;-webkit-mask-repeat:no-repeat;mask-repeat:no-repeat;-webkit-mask-size:1920px 1080px;mask-size:1920px 1080px', scene);
    parts.shine = lay(parts.sh, true);
    if (parts.main.t) fitLine(parts.main.t, 1640, 120, 60, fs => { if (parts.shine.t) parts.shine.t.style.fontSize = fs + 'px'; });
    // the flare: anamorphic streak, haze, core, mirrored lens ghosts
    const F = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;mix-blend-mode:screen;pointer-events:none;opacity:0', scene);
    parts.flare = F;
    parts.haze = el('div', `position:absolute;left:0;top:445px;width:2000px;height:70px;filter:blur(10px);
      background:linear-gradient(90deg,transparent 0%,${rgba(C.accent2, 0.0)} 15%,${rgba(C.accent2, 0.32)} 46%,${rgba('#BFE0FF', 0.5)} 50%,${rgba(C.accent2, 0.32)} 54%,transparent 85%)`, F);
    parts.streak = el('div', `position:absolute;left:0;top:478px;width:2600px;height:4px;filter:blur(1px);
      background:linear-gradient(90deg,transparent 0%,${rgba(C.accent2, 0.15)} 20%,${rgba(C.accent2, 0.7)} 46%,#E6F3FF 50%,${rgba(C.accent2, 0.7)} 54%,${rgba(C.accent2, 0.15)} 80%,transparent 100%)`, F);
    parts.core = el('div', `position:absolute;left:0;top:370px;width:220px;height:220px;border-radius:50%;
      background:radial-gradient(circle,#FFFFFF 0%,${rgba('#CFE6FF', 0.9)} 10%,${rgba(C.accent2, 0.45)} 32%,transparent 70%)`, F);
    parts.ghosts = [{ k: 0.45, s: 90, a: 0.22, off: 18 }, { k: 0.9, s: 46, a: 0.3, off: -10 }, { k: 1.35, s: 150, a: 0.12, off: 34 }, { k: -0.4, s: 70, a: 0.18, off: -22 }]
      .map(g => {
        g.e = el('div', `position:absolute;left:0;top:0;width:${g.s}px;height:${g.s}px;border-radius:50%;
          border:1px solid ${rgba('#9CC8FF', (g.a * 0.9).toFixed(2))};
          background:radial-gradient(circle,${rgba(C.accent2, (g.a * 0.5).toFixed(2))} 0%,${rgba(C.accent2, g.a)} 58%,transparent 72%)`, F);
        return g;
      });
  },

  evidence_label() {
    base();
    const src = S.photo || S.frame || S.ground || '';
    if (src) { pre(src); parts.ph = photoBox(scene, src, 0, 0, W, H, focusOpts({ rate: 0.0042 })); dustLayer(scene, 1); }
    else { parts.ag = archiveGround(scene); dustLayer(scene, 0.7); }
    const lab = str(S.label || S.value || S.title || S.name), det = str(S.detail || S.date || S.place), cred = str(S.credit);
    if (src) {
      bottomPad(scene, 700, 0.74);
      const box = el('div', `position:absolute;left:0;width:1920px;bottom:${1080 - 934}px;display:flex;flex-direction:column;align-items:center;gap:6px;opacity:0`, scene);
      if (lab) { const e = el('div', `display:inline-block;white-space:nowrap;font-family:${FL};font-weight:400;font-size:52px;line-height:1.1;letter-spacing:.02em;color:${C.accent};text-shadow:${outline(2, '#000')}`, box, UP(lab)); fitLine(e, 1100, 52, 28); }
      if (det) { const e = el('div', `display:inline-block;white-space:nowrap;font-family:${FL};font-weight:400;font-size:26px;line-height:1.1;letter-spacing:.14em;padding-left:.14em;color:${C.ink};text-shadow:${outline(1.5, '#000')}`, box, UP(det)); fitLine(e, 900, 26, 17); }
      if (cred) { const e = el('div', `display:inline-block;white-space:nowrap;font-family:${FT};font-size:15px;line-height:1.2;letter-spacing:.08em;color:rgba(255,255,255,.58);text-shadow:0 1px 4px #000`, box, cred); fitLine(e, 900, 15, 11); }
      parts.lab = box;
    } else {
      const box = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;opacity:0', scene);
      const hero = lab || det || cred;
      if (hero) {
        const w1 = el('div', 'position:absolute;left:0;top:452px;width:1920px;text-align:center;transform:translateY(-50%)', box);
        const e = el('span', `display:inline-block;white-space:nowrap;font-family:${FL};font-weight:400;font-size:92px;line-height:1.1;letter-spacing:.03em;color:${C.accent};text-shadow:${outline(3, '#000')}`, w1, UP(hero));
        fitLine(e, 1500, 92, 44);
      }
      el('div', `position:absolute;left:810px;top:530px;width:300px;height:1px;background:${rgba(C.accent2, 0.8)}`, box);
      const sub = lab ? det : '';
      if (sub) {
        const w2 = el('div', 'position:absolute;left:0;top:560px;width:1920px;text-align:center', box);
        const e = el('span', `display:inline-block;white-space:nowrap;font-family:${FT};font-size:34px;letter-spacing:.2em;padding-left:.2em;color:rgba(255,255,255,.86)`, w2, UP(sub));
        fitLine(e, 1400, 34, 18);
      }
      parts.lab = box;
    }
    if (str(S.tag)) parts.tag = topTag(S.tag);
  },

  docked_compari() {
    base();
    const A = S.photo || S.frame || '', Bs = (S.photo && S.frame) ? S.frame : '';
    const trio = str(S.layout).toLowerCase() === 'trio';
    const labels = arr(S.labels).map(str);
    const lbl = [str(S.left_label) || labels[0] || '', str(S.right_label) || labels[1] || '', labels[2] || str(S.note_label) || ''];
    const notes = [str(S.left_note), str(S.right_note), str(S.note)];
    const geo = trio ? [[0, 0, 1279, 1080], [1281, 0, 639, 539], [1281, 541, 639, 539]] : [[0, 0, 959, 1080], [961, 0, 959, 1080]];
    const srcs = trio ? [A, Bs, ''] : [A, Bs];
    const rates = [0.003, 0.005, 0.004], dxs = [-0.6, 0.6, -0.4], dys = [-0.3, 0.2, 0.3];
    parts.panels = geo.map((g, i) => {
      const [x, y, w, h] = g;
      const pw = el('div', `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;overflow:hidden;opacity:0`, scene);
      const P_ = { pw, ph: null, chip: null, marks: null };
      if (srcs[i]) {
        pre(srcs[i]);
        P_.ph = photoBox(pw, srcs[i], 0, 0, w, h, focusOpts({ rate: rates[i], dx: dxs[i], dy: dys[i], s0: 1.02 }));
        P_.marks = cornerMarks(pw, w, h, 26, 30);
        if (lbl[i]) {
          P_.chip = el('div', `position:absolute;left:40px;top:${y === 0 ? 72 : 40}px;white-space:nowrap;font-family:${FTB};font-weight:700;font-size:18px;
            letter-spacing:.16em;color:#fff;padding:9px 18px;border-left:4px solid ${C.accent};background:rgba(10,11,18,.72);opacity:0`, pw, UP(lbl[i]));
          fitLine(P_.chip, w - 120, 24, 14);
        }
      } else {
        // a typed panel: the fact laid out in type, never an empty frame
        el('div', `position:absolute;inset:0;background:radial-gradient(ellipse 90% 80% at 50% 45%, ${C.muted} 0%, ${C.ground} 70%, #0E0F17 100%)`, pw);
        const grid = el('div', `position:absolute;inset:0;opacity:.5;background-image:linear-gradient(${rgba(C.accent2, 0.08)} 1px,transparent 1px),linear-gradient(90deg,${rgba(C.accent2, 0.08)} 1px,transparent 1px);background-size:48px 48px`, pw);
        grid.style.backgroundPosition = `${Math.floor(rnd() * 48)}px ${Math.floor(rnd() * 48)}px`;
        const hero = lbl[i] || notes[i] || (i === 1 ? lbl[0] : '');
        const note = lbl[i] ? notes[i] : '';
        const cy = h / 2 - (note ? 30 : 0);
        if (hero) {
          const wr = el('div', `position:absolute;left:0;top:${cy}px;width:${w}px;text-align:center;transform:translateY(-50%)`, pw);
          const e = el('span', `display:inline-block;white-space:nowrap;font-family:${FH};font-weight:300;font-size:64px;line-height:1.1;letter-spacing:.12em;padding-left:.12em;color:${C.ink}`, wr, UP(hero));
          fitLine(e, w - 120, 64, 26);
          el('div', `position:absolute;left:${w / 2 - 90}px;top:${cy + 50}px;width:180px;height:1px;background:${rgba(C.accent2, 0.8)}`, pw);
        } else {
          el('div', `position:absolute;left:${w / 2 - 70}px;top:${h / 2 - 50}px;width:140px;height:100px;border:1px solid rgba(255,255,255,.35);border-radius:3px`, pw);
          el('div', `position:absolute;left:${w / 2 - 70}px;top:${h / 2 - 66}px;width:56px;height:16px;border:1px solid rgba(255,255,255,.35);border-bottom:none;border-radius:3px 3px 0 0`, pw);
        }
        if (note) {
          el('div', `position:absolute;left:70px;top:${cy + 76}px;width:${w - 140}px;text-align:center;font-family:${FT};font-size:${lenFont(note, 26, 17, 40)}px;line-height:1.35;color:rgba(255,255,255,.82);
            display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden`, pw, note);
        }
      }
      return P_;
    });
    if (trio) {
      parts.divs = [el('div', 'position:absolute;left:1279px;top:0;width:2px;height:1080px;background:#fff;transform-origin:50% 50%;transform:scaleY(0)', scene),
                    el('div', 'position:absolute;left:1281px;top:539px;width:639px;height:2px;background:#fff;transform-origin:0 50%;transform:scaleX(0)', scene)];
    } else {
      parts.divs = [el('div', 'position:absolute;left:959px;top:0;width:2px;height:1080px;background:#fff;transform-origin:50% 50%;transform:scaleY(0)', scene)];
    }
    dustLayer(scene, 0.8);
    const cap = str(S.caption);
    if (cap) {
      bottomPad(scene, 690, 0.8);
      parts.cap = el('div', `position:absolute;left:140px;width:1640px;bottom:${1080 - 934}px;text-align:center;font-family:${FC};font-weight:400;
        font-size:${lenFont(cap, 32, 24, 90)}px;line-height:1.28;color:#fff;text-shadow:0 2px 8px rgba(0,0,0,.85),0 0 2px #000;
        display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;opacity:0`, scene, cap);
    }
  },

  case_file_stam() {
    base();
    const src = S.photo || S.frame || S.ground || '';
    if (src) { pre(src); parts.ph = photoBox(scene, src, 0, 0, W, H, focusOpts({ rate: 0.0045, filter: GRADE + ' brightness(.86)' })); }
    else parts.ag = archiveGround(scene);
    dustLayer(scene, 0.9);
    el('div', 'position:absolute;left:900px;top:380px;width:1020px;height:620px;background:radial-gradient(ellipse 60% 60% at 70% 60%, rgba(8,9,14,.45), rgba(8,9,14,0) 70%);pointer-events:none', scene);
    const CW = 560, CH = 346;
    parts.card = el('div', `position:absolute;left:1280px;top:520px;width:${CW}px;height:${CH}px;transform:translateX(640px)`, scene);
    const inner = el('div', `position:absolute;left:0;top:0;width:${CW}px;height:${CH}px;transform:rotate(${(-0.6 - rnd() * 1.0).toFixed(2)}deg);
      box-shadow:0 18px 40px ${rgba(C.ground, 0.9)},0 3px 8px rgba(0,0,0,.5);overflow:hidden`, parts.card);
    const pc = document.createElement('canvas'); pc.width = CW; pc.height = CH;
    pc.style.cssText = `position:absolute;left:0;top:0;width:${CW}px;height:${CH}px`;
    inner.appendChild(pc);
    const x = pc.getContext('2d');
    x.fillStyle = C.paper; x.fillRect(0, 0, CW, CH);
    const gr = x.createRadialGradient(CW * 0.45, CH * 0.4, 10, CW * 0.5, CH * 0.5, CW * 0.75);
    gr.addColorStop(0, 'rgba(255,255,255,.18)'); gr.addColorStop(1, 'rgba(120,100,60,.18)');
    x.fillStyle = gr; x.fillRect(0, 0, CW, CH);
    for (let i = 0; i < 1400; i++) { x.fillStyle = `rgba(90,75,50,${(rnd() * 0.06).toFixed(3)})`; x.fillRect(rnd() * CW, rnd() * CH, 1 + rnd() * 2, 1); }
    for (let i = 0; i < 60; i++) {
      x.strokeStyle = `rgba(110,95,70,${(0.03 + rnd() * 0.05).toFixed(3)})`; x.lineWidth = 0.6;
      const a = rnd() * CW, b = rnd() * CH; x.beginPath(); x.moveTo(a, b); x.lineTo(a + (rnd() - 0.5) * 30, b + (rnd() - 0.5) * 8); x.stroke();
    }
    x.strokeStyle = rgba(C.accent2, 0.55); x.lineWidth = 1.4; x.beginPath(); x.moveTo(0, 50.5); x.lineTo(CW, 50.5); x.stroke();
    x.strokeStyle = rgba(C.accent2, 0.2); x.lineWidth = 1;
    for (let y = 142; y < CH - 6; y += 30) { x.beginPath(); x.moveTo(0, y + 0.5); x.lineTo(CW, y + 0.5); x.stroke(); }
    const head = str(S.heading || S.label), val = str(S.value || S.number), ls = arr(S.lines).map(str).filter(Boolean).slice(0, 3);
    if (head) { const e = el('div', `position:absolute;left:24px;top:19px;white-space:nowrap;font-family:${FTB};font-weight:700;font-size:15px;letter-spacing:.22em;color:#3A3A3A`, inner, UP(head)); fitLine(e, CW - 48, 15, 10); }
    if (val) { const e = el('div', `position:absolute;left:24px;top:58px;white-space:nowrap;font-family:${FTB};font-weight:700;font-size:40px;line-height:1.1;letter-spacing:.06em;color:#111`, inner, UP(val)); fitLine(e, CW - 48, 40, 20); }
    parts.lines = ls.map((s, i) => {
      const e = el('div', `position:absolute;left:24px;top:${112 + i * 30}px;white-space:nowrap;font-family:${FT};font-size:20px;line-height:30px;letter-spacing:.04em;color:#1A1A1A`, inner, UP(s));
      fitLine(e, CW - 48, 20, 12);
      return { e, full: UP(s) };
    });
    parts.lines.forEach(l => { l.e.textContent = ''; });
    const st = str(S.stamp);
    if (st) {
      const mc = document.createElement('canvas'); mc.width = 320; mc.height = 90;
      const m = mc.getContext('2d'); m.fillStyle = '#fff'; m.fillRect(0, 0, 320, 90);
      for (let i = 0; i < 520; i++) m.clearRect(rnd() * 320, rnd() * 90, 1 + rnd() * 3, 1 + rnd() * 2);
      for (let i = 0; i < 6; i++) { m.globalAlpha = 0.6; m.clearRect(rnd() * 320, 0, 2 + rnd() * 5, 90); }
      const mu = mc.toDataURL();
      parts.stamp = el('div', `position:absolute;right:20px;bottom:18px;white-space:nowrap;font-family:${FTB};font-weight:700;font-size:26px;letter-spacing:.14em;padding:4px 12px 4px 16px;
        color:${C.stampInk};border:3px solid ${C.stampInk};border-radius:4px;mix-blend-mode:multiply;opacity:0;
        -webkit-mask-image:url(${mu});mask-image:url(${mu});-webkit-mask-size:100% 100%;mask-size:100% 100%`, inner, UP(st));
      fitLine(parts.stamp, 240, 26, 14);
      parts.stampRot = -(6 + rnd() * 5);
    }
  },

  route_drift() {
    base();
    const def = [{ lat: 45.59, lon: -122.6 }, { lat: 47.45, lon: -122.31 }, { lat: 45.95, lon: -122.55, jump: true }];
    let pts = arr(S.points).map(p => (p && typeof p === 'object')
      ? { name: str(p.name), note: str(p.note), lat: num(p.lat, NaN), lon: num(p.lon, NaN), jump: !!p.jump, off: !!p.offmap } : null)
      .filter(p => p && isFinite(p.lat) && isFinite(p.lon) && Math.abs(p.lat) <= 90 && Math.abs(p.lon) <= 180);
    if (pts.length < 2) pts = def.map(p => Object.assign({ name: '', note: '', off: false, jump: false }, p));
    pts = pts.slice(0, 8);
    let fr = pts.filter(p => !p.off); if (!fr.length) fr = pts;
    const la0 = Math.min(...fr.map(p => p.lat)), la1 = Math.max(...fr.map(p => p.lat));
    const lo0 = Math.min(...fr.map(p => p.lon)), lo1 = Math.max(...fr.map(p => p.lon));
    const latC = (la0 + la1) / 2, lonC = (lo0 + lo1) / 2, kx = Math.cos(latC * Math.PI / 180);
    const bw = Math.max(0.02, (lo1 - lo0) * kx), bh = Math.max(0.02, la1 - la0);
    const s = clamp(Math.min(1240 / bw, 520 / bh), 30, 2600);
    const PX = (lat, lon) => [960 + (lon - lonC) * kx * s, 490 - (lat - latC) * s];
    const OX = 260, OY = 220, CW = 2440, CH = 1520;
    parts.world = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:960px 490px', scene);
    const mc = el('canvas', `position:absolute;left:${-OX}px;top:${-OY}px;width:${CW}px;height:${CH}px`, parts.world);
    mc.width = CW; mc.height = CH;
    const x = mc.getContext('2d');
    const P2 = (lat, lon) => { const q = PX(lat, lon); return [q[0] + OX, q[1] + OY]; };
    const poly = list => { const p = new Path2D(); list.forEach((q, i) => { const [a, b] = P2(q[0], q[1]); if (i) p.lineTo(a, b); else p.moveTo(a, b); }); p.closePath(); return p; };
    const pline = list => { const p = new Path2D(); list.forEach((q, i) => { const [a, b] = P2(q[0], q[1]); if (i) p.lineTo(a, b); else p.moveTo(a, b); }); return p; };
    x.fillStyle = C.ocean; x.fillRect(0, 0, CW, CH);
    const land = poly(LAND), isl = poly(VI), snd = poly(SOUND);
    x.fillStyle = C.land; x.fill(land); x.fill(isl);
    x.fillStyle = C.ocean; x.fill(snd);
    for (let i = 0; i < 2600; i++) {
      const px = rnd() * CW, py = rnd() * CH;
      if ((x.isPointInPath(land, px, py) || x.isPointInPath(isl, px, py)) && !x.isPointInPath(snd, px, py)) {
        x.fillStyle = `rgba(200,215,240,${(0.03 + rnd() * 0.05).toFixed(3)})`; x.fillRect(px, py, 1.2, 1.2);
      }
    }
    x.strokeStyle = rgba(C.accent2, 0.08); x.lineWidth = 1;
    for (let la = 38; la <= 53; la += 0.5) { const a = P2(la, -132), b = P2(la, -108); x.beginPath(); x.moveTo(a[0], a[1]); x.lineTo(b[0], b[1]); x.stroke(); }
    for (let lo = -132; lo <= -108; lo += 0.5) { const a = P2(38, lo), b = P2(53, lo); x.beginPath(); x.moveTo(a[0], a[1]); x.lineTo(b[0], b[1]); x.stroke(); }
    x.save(); x.translate(-7, 0); x.strokeStyle = rgba(C.accent2, 0.1); x.lineWidth = 1; x.stroke(land); x.restore();
    x.strokeStyle = 'rgba(205,220,245,.26)'; x.lineWidth = 1.6; x.lineJoin = 'round';
    x.stroke(land); x.stroke(isl); x.stroke(snd);
    x.strokeStyle = rgba(C.accent2, 0.34); x.lineCap = 'round';
    x.lineWidth = 2.4; x.stroke(pline(COLUMBIA));
    x.lineWidth = 1.4; x.stroke(pline(WILLAMETTE)); x.stroke(pline(LEWIS));
    x.strokeStyle = 'rgba(220,230,250,.2)'; x.lineWidth = 1.2;
    PEAKS.forEach(q => { const [a, b] = P2(q[0], q[1]); x.beginPath(); x.moveTo(a - 9, b + 6); x.lineTo(a, b - 9); x.lineTo(a + 9, b + 6); x.stroke(); });
    // the route, sampled along gentle arcs
    const sp = pts.map(p => PX(p.lat, p.lon));
    const samples = [], segStart = [0]; let L = 0;
    for (let i = 0; i < sp.length - 1; i++) {
      const [ax, ay] = sp[i], [bx, by] = sp[i + 1];
      const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy) || 1;
      const bend = (hsh(i, 77) < 0.5 ? -1 : 1) * 0.07 * len;
      const cx = (ax + bx) / 2 - dy / len * bend, cy = (ay + by) / 2 + dx / len * bend;
      let px = ax, py = ay;
      for (let j = 0; j <= 60; j++) {
        const u = j / 60;
        const qx = (1 - u) * (1 - u) * ax + 2 * (1 - u) * u * cx + u * u * bx, qy = (1 - u) * (1 - u) * ay + 2 * (1 - u) * u * cy + u * u * by;
        if (j > 0) L += Math.hypot(qx - px, qy - py);
        if (!(j === 0 && i > 0)) samples.push({ x: qx, y: qy, L, seg: i });
        px = qx; py = qy;
      }
      segStart.push(L);
    }
    const rc = el('canvas', `position:absolute;left:${-OX}px;top:${-OY}px;width:${CW}px;height:${CH}px`, parts.world);
    rc.width = CW; rc.height = CH;
    const jump = pts.findIndex(p => p.jump);
    parts.route = { ctx: rc.getContext('2d'), s: samples, L: L || 1, ox: OX, oy: OY, cw: CW, ch: CH, jump };
    // waypoints
    const inRect = q => q.x > 70 && q.x < 1850 && q.y > 90 && q.y < 860;
    parts.wps = [];
    pts.forEach((p, i) => {
      let [px, py] = sp[i], dot = true;
      const f = segStart[i] / (L || 1);
      if (!inRect({ x: px, y: py })) {
        dot = false;
        const prev = samples.filter(q => q.seg === i - 1 && inRect(q));
        if (!prev.length || !p.name) return;
        const q = prev[prev.length - 1]; px = q.x; py = q.y;
      }
      const g = el('div', `position:absolute;left:${px}px;top:${py}px;width:0;height:0;opacity:0`, parts.world);
      if (dot) el('div', `position:absolute;left:-8px;top:-8px;width:16px;height:16px;border-radius:50%;background:${C.accent};
        box-shadow:0 0 0 2px rgba(0,0,0,.7),0 0 16px ${rgba(C.accent, 0.75)}`, g);
      if (p.name || p.note) {
        const right = px < 1450;
        const lb = el('div', `position:absolute;top:0;${right ? 'left:22px' : 'right:22px'};transform:translateY(-50%);text-align:${right ? 'left' : 'right'};white-space:nowrap`, g);
        if (p.name) { const n = el('div', `font-family:${FL};font-weight:400;font-size:40px;line-height:1.05;letter-spacing:.04em;color:#fff;text-shadow:${outline(2, '#000')}`, lb, UP(p.name)); fitLine(n, 460, 40, 22); }
        if (p.note) { const n = el('div', `font-family:${FT};font-size:21px;line-height:1.4;letter-spacing:.06em;color:rgba(230,238,250,.86);text-shadow:0 1px 4px #000`, lb, p.note); fitLine(n, 460, 21, 13); }
      }
      parts.wps.push({ g, f: dot ? f : Math.max(0, (segStart[i] - 1) / (L || 1)) });
    });
    // jump: one pulse, the search zone, a breath of near-silence
    parts.tj = -1;
    if (jump >= 0 && inRect({ x: sp[jump][0], y: sp[jump][1] })) {
      const fj = segStart[jump] / (L || 1);
      for (let k = 0; k <= Math.ceil(DD * 30); k++) { const tt = k / 30; if (SS(tt, B(0.6), B(3.6)) >= fj - 1e-4) { parts.tj = tt; break; } }
      const [jx, jy] = sp[jump];
      parts.ring = el('div', `position:absolute;left:${jx - 10}px;top:${jy - 10}px;width:20px;height:20px;border-radius:50%;border:2px solid ${C.accent};opacity:0`, parts.world);
      const zk = num(S.zone_km, 0);
      if (zk > 0) {
        const r = clamp(zk / 111 * s, 20, 400);
        parts.zone = el('div', `position:absolute;left:${jx - r}px;top:${jy - r}px;width:${2 * r}px;height:${2 * r}px;border-radius:50%;
          border:1.5px dashed ${rgba(C.accent, 0.6)};background:radial-gradient(circle,${rgba(C.accent, 0.08)} 0%,${rgba(C.accent, 0.0)} 70%);opacity:0`, parts.world);
      }
    }
    parts.dip = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;background:#08090E;opacity:0;pointer-events:none', scene);
    const hd = str(S.heading || S.title);
    if (hd) {
      parts.hd = el('div', 'position:absolute;left:110px;top:92px;opacity:0', scene);
      const e = el('div', `white-space:nowrap;font-family:${FTB};font-weight:700;font-size:22px;letter-spacing:.25em;color:${rgba('#9CC3EE', 0.95)}`, parts.hd, UP(hd));
      fitLine(e, 1100, 22, 14);
      el('div', `margin-top:12px;width:160px;height:1px;background:${rgba(C.accent2, 0.8)}`, parts.hd);
    }
  },

  ledger_count() {
    base();
    const src = S.photo || S.frame || S.ground || '';
    if (src) { pre(src); parts.ph = photoBox(scene, src, 0, 0, W, H, focusOpts({ rate: 0.0045 })); }
    else parts.ag = archiveGround(scene);
    dustLayer(scene, 0.9);
    bottomPad(scene, 620, 0.8);
    const raw = str(S.value);
    let pre_ = S.prefix != null ? str(S.prefix) : ((raw.match(/^[^\d\-.]+/) || [''])[0].trim());
    const suf = S.suffix != null ? str(S.suffix) : (S.unit != null ? ' ' + str(S.unit) : '');
    const to = num(raw.replace(/[^0-9.\-]/g, ''), 0), from = num(S.from, 0);
    const dec = clamp(Math.round(num(S.decimals, 0)), 0, 3);
    parts.cnt = { from, to, dec, pre: pre_, suf };
    const blk = el('div', `position:absolute;left:610px;width:700px;bottom:${1080 - 934}px;display:flex;flex-direction:column;align-items:center;gap:8px;opacity:0`, scene);
    parts.blk = blk;
    const lab = str(S.label);
    if (lab) {
      const row = el('div', 'display:flex;align-items:center;width:700px;gap:18px', blk);
      el('div', 'flex:1;height:1px;background:rgba(255,255,255,.38)', row);
      const e = el('div', `white-space:nowrap;font-family:${FTB};font-weight:700;font-size:18px;letter-spacing:.28em;padding-left:.28em;color:rgba(255,255,255,.88);text-shadow:0 1px 4px #000`, row, UP(lab));
      fitLine(e, 560, 18, 12);
      el('div', 'flex:1;height:1px;background:rgba(255,255,255,.38)', row);
    }
    parts.num = el('div', `display:inline-block;white-space:nowrap;font-family:${FL};font-weight:400;font-size:88px;line-height:1.05;letter-spacing:.02em;color:${C.accent};text-shadow:${outline(2, '#000')}`, blk,
      pre_ + money(to, dec) + suf);
    fitLine(parts.num, 760, 88, 46);
    const tally = el('div', 'position:relative;width:700px;height:14px', blk);
    el('div', 'position:absolute;left:0;top:7px;width:700px;height:1px;background:rgba(255,255,255,.3)', tally);
    parts.fill = el('div', `position:absolute;left:0;top:6px;width:700px;height:3px;background:${C.accent};transform-origin:0 50%;transform:scaleX(0);box-shadow:0 0 8px ${rgba(C.accent, 0.6)}`, tally);
    parts.ticks = [];
    for (let i = 0; i <= 20; i++) parts.ticks.push(el('div', `position:absolute;left:${i * 35 - (i === 20 ? 1 : 0)}px;top:${i % 5 ? 3 : 0}px;width:1px;height:${i % 5 ? 8 : 14}px;background:rgba(255,255,255,.35)`, tally));
    const sub = str(S.sub);
    if (sub) { const e = el('div', `display:inline-block;white-space:nowrap;font-family:${FL};font-weight:400;font-size:24px;line-height:1.1;letter-spacing:.14em;padding-left:.14em;color:#fff;text-shadow:${outline(1.5, '#000')}`, blk, UP(sub)); fitLine(e, 700, 24, 15); }
  },
};

// ═══ frames ═════════════════════════════════════════════════════════════════════════════════════════════════════════
function photoEnvelope(t) { return SS(t, 0, B(0.45)) * (1 - 0.6 * SS(t, XO, DD)); }
function labelEnvelope(t) { return SS(t, B(0.3), B(0.6)) * (1 - SS(t, Math.max(B(0.6), XO - 0.3), XO)); }
function stillGround(t) {
  if (parts.ph) { pushPhoto(parts.ph, t); parts.ph.box.style.opacity = photoEnvelope(t).toFixed(3); }
  if (parts.ag) { parts.ag.style.transform = `scale(${(1.02 + 0.003 * t).toFixed(5)})`; parts.ag.style.opacity = photoEnvelope(t).toFixed(3); }
}

const FRAME = {
  cold_title(t) {
    const up = SS(t, 0, B(1.5)), ex = 1 - SS(t, XO, DD);
    const sc = `scale(${(1 + 0.018 * SM(t / DD)).toFixed(5)})`;
    parts.blk.style.opacity = (up * ex).toFixed(3);
    parts.blk.style.transform = sc; parts.sh.style.transform = sc;
    if (parts.gh) {
      ground.style.opacity = (0.34 * SS(t, 0, B(2.0)) * (1 - 0.7 * (1 - ex))).toFixed(3);
      ground.style.transform = `scale(${(1.04 + 0.03 * SM(t / DD)).toFixed(5)})`;
    }
    const rs = SS(t, B(0.6), B(1.9));
    parts.main.r.style.transform = `scaleX(${rs.toFixed(4)})`;
    parts.shine.r.style.transform = `scaleX(${rs.toFixed(4)})`;
    if (parts.kick) parts.kick.style.opacity = SS(t, B(0.3), B(1.4)).toFixed(3);
    if (parts.sub) parts.sub.style.opacity = SS(t, B(2.3), B(3.3)).toFixed(3);
    const p = seg(t, B(1.0), B(2.5));
    if (p <= 0 || p >= 1) { parts.flare.style.opacity = '0'; parts.sh.style.opacity = '0'; return; }
    const fx = lerp(-280, 2200, SM(p)), env = Math.sin(Math.PI * p);
    parts.flare.style.opacity = (env * ex).toFixed(3);
    parts.streak.style.transform = `translateX(${(fx - 1300).toFixed(1)}px)`;
    parts.haze.style.transform = `translateX(${(fx - 1000).toFixed(1)}px)`;
    parts.core.style.transform = `translateX(${(fx - 110).toFixed(1)}px) scale(${(0.8 + 0.3 * env).toFixed(3)})`;
    parts.ghosts.forEach(g => {
      const gx = 960 + (960 - fx) * g.k, gy = 480 + g.off * (fx - 960) / 960;
      g.e.style.transform = `translate(${(gx - g.s / 2).toFixed(1)}px,${(gy - g.s / 2).toFixed(1)}px)`;
    });
    const m = `linear-gradient(90deg, transparent ${(fx - 260).toFixed(0)}px, #000 ${fx.toFixed(0)}px, transparent ${(fx + 260).toFixed(0)}px)`;
    parts.sh.style.webkitMaskImage = m; parts.sh.style.maskImage = m;
    parts.sh.style.opacity = (env * up * ex).toFixed(3);
  },

  evidence_label(t) {
    stillGround(t);
    if (parts.lab) parts.lab.style.opacity = labelEnvelope(t).toFixed(3);
    if (parts.tag) parts.tag.style.opacity = (0.9 * labelEnvelope(t)).toFixed(3);
  },

  docked_compari(t) {
    const ex = 1 - 0.6 * SS(t, XO, DD);
    (parts.panels || []).forEach((P_, i) => {
      P_.pw.style.opacity = (SS(t, B(0.15 * i), B(0.15 * i + 0.7)) * ex).toFixed(3);
      pushPhoto(P_.ph, t);
      const lo = SS(t, B(0.7 + 0.15 * i), B(1.2 + 0.15 * i)) * (1 - SS(t, Math.max(B(1.3), XO - 0.3), XO));
      if (P_.chip) P_.chip.style.opacity = lo.toFixed(3);
      if (P_.marks) P_.marks.style.opacity = (0.8 * lo).toFixed(3);
    });
    (parts.divs || []).forEach((d, i) => {
      const q = SS(t, B(0.2 + 0.25 * i), B(1.1 + 0.25 * i));
      d.style.transform = i === 0 ? `scaleY(${q.toFixed(4)})` : `scaleX(${q.toFixed(4)})`;
      d.style.opacity = ex.toFixed(3);
    });
    if (parts.cap) parts.cap.style.opacity = (SS(t, B(0.9), B(1.4)) * (1 - SS(t, Math.max(B(1.4), XO - 0.3), XO))).toFixed(3);
  },

  case_file_stam(t) {
    stillGround(t);
    const inP = SS(t, B(0.2), B(0.8)), outP = SS(t, Math.max(B(0.8), XO - 0.3), DD);
    parts.card.style.transform = `translateX(${((1 - inP) * 640 + outP * 640).toFixed(1)}px)`;
    const t0 = B(1.0), cps = 32 / K;
    let n = Math.max(0, Math.floor((t - t0) * cps));
    let cur = -1;
    (parts.lines || []).forEach((l, i) => {
      const k = Math.min(l.full.length, n); n -= k;
      if (k < l.full.length && cur < 0 && t >= t0) cur = i;
      l.e.textContent = l.full.slice(0, k) + (cur === i && Math.floor(t * 4) % 2 === 0 ? '_' : '');
    });
    if (parts.stamp) {
      const q = clamp((t - B(2.3)) / 0.16);
      parts.stamp.style.opacity = (0.86 * q).toFixed(3);
      parts.stamp.style.transform = `rotate(${parts.stampRot.toFixed(2)}deg) scale(${(1.16 - 0.16 * eo3(q)).toFixed(4)})`;
    }
  },

  route_drift(t) {
    const inn = SS(t, 0, B(0.6)), ex = 1 - SS(t, XO, DD);
    scene.style.opacity = (inn * ex).toFixed(3);
    parts.world.style.transform = `translate(${(-4.2 * t).toFixed(2)}px,${(-4.2 * t).toFixed(2)}px) scale(${(1 + 0.03 * SM(t / DD)).toFixed(5)})`;
    const p = SS(t, B(0.6), B(3.6));
    routeDraw(p);
    const R = parts.route;
    (parts.wps || []).forEach(w => { w.g.style.opacity = clamp((p - w.f) * R.L / 70 + (p > 0 && w.f === 0 ? 1 : 0)).toFixed(3); });
    if (parts.tj >= 0) {
      const q = clamp((t - parts.tj) / 1.4);
      if (parts.ring) {
        parts.ring.style.opacity = (q > 0 && q < 1 ? 0.9 * (1 - eo3(q)) : 0).toFixed(3);
        parts.ring.style.transform = `scale(${(1 + 8 * eo3(q)).toFixed(3)})`;
      }
      if (parts.zone) {
        const z = SS(t, parts.tj + 0.5, parts.tj + 1.8);
        parts.zone.style.opacity = z.toFixed(3);
        parts.zone.style.transform = `scale(${(0.92 + 0.08 * z).toFixed(4)})`;
      }
      const dip = SS(t, parts.tj - 0.2, parts.tj + 0.4) * (1 - SS(t, parts.tj + 1.2, parts.tj + 2.4));
      parts.dip.style.opacity = (0.22 * dip).toFixed(3);
    }
    if (parts.hd) parts.hd.style.opacity = SS(t, B(0.3), B(1.0)).toFixed(3);
  },

  ledger_count(t) {
    stillGround(t);
    const C_ = parts.cnt;
    parts.blk.style.opacity = (SS(t, B(0.2), B(0.6)) * (1 - SS(t, Math.max(B(0.6), XO - 0.3), XO))).toFixed(3);
    const p = SS(t, B(0.45), B(2.45));
    let v = C_.from + (C_.to - C_.from) * p;
    v = C_.dec ? Number(v.toFixed(C_.dec)) : Math.round(v);
    parts.num.textContent = C_.pre + money(v, C_.dec) + C_.suf;
    parts.fill.style.transform = `scaleX(${p.toFixed(4)})`;
    parts.ticks.forEach((tk, i) => { tk.style.background = (i / 20) <= p + 1e-6 && p > 0 ? C.accent : 'rgba(255,255,255,.35)'; });
  },
};

function routeDraw(p) {
  const R = parts.route; if (!R) return;
  const x = R.ctx; x.clearRect(0, 0, R.cw, R.ch);
  if (p <= 0) return;
  const tgt = p * R.L, vis = [];
  for (let k = 0; k < R.s.length; k++) {
    const q = R.s[k];
    if (q.L <= tgt) { vis.push(q); continue; }
    const pr = R.s[k - 1];
    if (pr) { const u = (tgt - pr.L) / Math.max(1e-6, q.L - pr.L); vis.push({ x: lerp(pr.x, q.x, u), y: lerp(pr.y, q.y, u), L: tgt, seg: q.seg }); }
    break;
  }
  if (vis.length < 2) return;
  const runs = []; let cur = null;
  for (let k = 1; k < vis.length; k++) {
    const d = R.jump >= 0 && vis[k].seg >= R.jump;
    if (!cur || cur.d !== d) { cur = { d, pts: [vis[k - 1]] }; runs.push(cur); }
    cur.pts.push(vis[k]);
  }
  x.lineCap = 'round'; x.lineJoin = 'round'; x.strokeStyle = C.accent2;
  runs.forEach(r => {
    const path = new Path2D();
    r.pts.forEach((q, i) => { if (i) path.lineTo(q.x + R.ox, q.y + R.oy); else path.moveTo(q.x + R.ox, q.y + R.oy); });
    x.setLineDash(r.d ? [12, 12] : []);
    x.globalAlpha = r.d ? 0.1 : 0.22; x.lineWidth = 12; x.shadowColor = C.accent2; x.shadowBlur = 24; x.stroke(path);
    x.shadowBlur = 0; x.globalAlpha = r.d ? 0.72 : 1; x.lineWidth = r.d ? 2.4 : 3.2; x.stroke(path);
  });
  x.setLineDash([]); x.globalAlpha = 1;
  if (p < 1) {
    const h = vis[vis.length - 1], hx = h.x + R.ox, hy = h.y + R.oy;
    const g = x.createRadialGradient(hx, hy, 0, hx, hy, 22);
    g.addColorStop(0, 'rgba(234,243,255,.9)'); g.addColorStop(0.3, rgba(C.accent2, 0.5)); g.addColorStop(1, rgba(C.accent2, 0));
    x.fillStyle = g; x.beginPath(); x.arc(hx, hy, 22, 0, Math.PI * 2); x.fill();
    x.fillStyle = '#EAF3FF'; x.beginPath(); x.arc(hx, hy, 4, 0, Math.PI * 2); x.fill();
  }
}

// ═══ contract ═══════════════════════════════════════════════════════════════════════════════════════════════════════
const TYPE = BUILD[S.type] ? S.type : 'evidence_label';
function build() {
  BUILD[TYPE]();
  const fr = (document.fonts && document.fonts.ready) ? document.fonts.ready.catch(() => {}) : Promise.resolve();
  window.__wait = Promise.all(waits.concat([fr])).then(() => { fitJobs.forEach(j => { try { j(); } catch (_) {} }); });
}
function frame(t) {
  t = clamp(Number(t) || 0, 0, DD);
  FRAME[TYPE](t);
  dustFrame(t);
}
