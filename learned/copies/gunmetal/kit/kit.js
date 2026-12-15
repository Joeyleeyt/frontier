/* copy_gunmetal — GUNMETAL (copied): a brisk narrated evidence file.
   Devices copied from the study: crimson/charcoal split circles, red-framed photo on crumpled paper, two chips with a
   dashed link, word-synced typewriter pull-text on the black wavy-line ground, Didone chapter title with red bar,
   typed keyword on footage, clip over blurred copy, film dust/scratch/gate hair, document scan push, neon-red HUD
   frame, two photos on graph paper, 4:3 window on wavy ground, crimson typewriter heading, inset with white chip,
   white line chart on black, year counter on a hairline, cut-out on wavy ground.
   Every visible word comes from S fields. Everything is a function of t. */
const C = {
  black: '#000000', ground: P.ground || '#090908', ink: P.ink || '#F0EFEC', type: '#F0EEE8',
  crimson: P.accent || '#8A2433', red: P.accent2 || '#D22D2D', stroke: '#D71E22', charcoal: P.muted || '#3A3A3A',
  neon: P.bad || '#BF0027', neonF: '#C8001F', paper: '#DADAD7', graph: '#F2EFE6', gridline: '#939296',
  dash: '#B03030', stencil: '#BE2A30', hair: '#C8A070', leak: P.accent3 || '#C38755',
};
const FT = "'GM Type','Special Elite','Courier New',monospace";
const FD = "'GM Didone','Playfair Display',Georgia,serif";
const FC = "'GM Cond','Oswald','Arial Narrow',sans-serif";
const FH = "'GM Hud','Poppins',Arial,sans-serif";
const FN = "'GM Num','Inter',Arial,sans-serif";
const FB = "'GM Sans','Inter',Arial,sans-serif";
const FG = "'GM Serif','EB Garamond',Georgia,serif";
const GLOW = '0 0 7px rgba(255,255,255,.42), 0 0 2px rgba(255,255,255,.5)';
const NOM = { split_circle_card: 5.0, paper_photo_card: 5.2, label_chip_pair: 5.0, typewriter_pull_text: 6.0,
  chapter_title_bar: 3.4, typed_keyword_label: 3.4, blur_fill_frame: 4.0, contour_line_ground: 4.0,
  film_texture_overlay: 3.6, archive_scan_full: 4.6, red_hud_alert: 4.4, graph_paper_photo_board: 5.2,
  window_on_contour: 4.0, red_stencil_heading: 5.0, framed_inset_chip: 5.0, data_chart_minimal: 7.0,
  year_scramble_counter: 3.6, cutout_on_contour: 4.4 };
const K = Math.min(1, D / (NOM[S.type] || D));
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };
const str = s => String(s == null ? '' : s).trim();
const up = s => str(s).toLocaleUpperCase(S.lang || undefined);
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const num = (v, d) => { const n = Number(v); return isFinite(n) ? n : d; };
const F = t => Math.floor(t * 30 + 1e-6);
function hsh(n, m = 0) {
  let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((S.seed || 7) | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296;
}
function el(tag, css, parent, html) {
  const e = document.createElement(tag); if (css) e.style.cssText = css; if (html != null) e.innerHTML = html;
  (parent || scene).appendChild(e); return e;
}
const WAIT = [];
function need(src) {
  if (!src) return;
  WAIT.push(new Promise(res => { const i = new Image(); i.onload = i.onerror = () => res(); i.src = src; if (i.decode) i.decode().then(res, res); }));
}
const FRAME_SRC = S.frame || S.ground || '';
function pic(parent, w, h, src, css) {
  need(src);
  return el('div', `position:absolute;width:${w}px;height:${h}px;background:url(${src}) center/cover no-repeat;${css || ''}`, parent);
}
function canvas(w, h, parent, css) {
  const c = el('canvas', `position:absolute;left:0;top:0;width:${w}px;height:${h}px;${css || ''}`, parent);
  c.width = w; c.height = h; return c;
}
// ── designed grounds ─────────────────────────────────────────────────────────────────────────────────────────────────
function contourGround(parent) {
  ground.style.display = 'none'; document.body.style.background = '#000';
  const c = canvas(W, H, parent || scene); const x = c.getContext('2d');
  x.fillStyle = '#000'; x.fillRect(0, 0, W, H);
  x.strokeStyle = '#3d3d3d'; x.lineWidth = 3; x.lineCap = 'round';
  for (let c0 = -140; c0 < H + 160; c0 += 25) {
    x.beginPath();
    for (let px = -10; px <= W + 10; px += 8) {
      const py = c0 + 46 * Math.sin(px / 175 + c0 / 230) + 22 * Math.sin(px / 92 - c0 / 310 + 1.3) + 0.05 * px;
      px < 0 ? x.moveTo(px, py) : x.lineTo(px, py);
    }
    x.stroke();
  }
  const g = x.createRadialGradient(W / 2, H / 2, 120, W / 2, H / 2, 1050);
  g.addColorStop(0, 'rgba(0,0,0,.95)'); g.addColorStop(0.5, 'rgba(0,0,0,.62)'); g.addColorStop(1, 'rgba(0,0,0,0)');
  x.fillStyle = g; x.fillRect(0, 0, W, H);
  return c;
}
const PAPER = 'data:image/jpeg;base64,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KSkpaO1FJRRSE0w0lNoooHBp1FAqaNc1YA49KaevFJmiiiilooooo+lFIeKid6iPNJRRRSU8U6iinAU4LTgKcBTwOKUClxUlHailpDTDSGkNJ3paKKTvS/SikFApaSiiikJpppppO9JRS470lGOaKSlHWpY6lopD0pp5paBS0dqYaSlFO/Wjp2o6nnrR3oo6CikpDSUo604U4dKfSU1jxURphpKKcop1JS0lHaijrRRSUd6KKKKAKMUYoxRRRSge1LilpGpnekoIpCPSkNJRRSHFFFFLmlzR2pDSUtJRR0ooNNPNN/CmmkooNA604dKKcik1ZRcCnmmmkooFGaKKKKKWik7Ux24qBjSUUUUlLSrTxTsUoHNOApwFPApQKUUtLT8UUtFI3SmGkNJQaKM0Uh60tHeij8aKDSUUfSkpppppv40UUUtJRRQOvWpo6kpCaTNJSjNLRSHpTKWilpaKO9FFFFIRxTTSinD3p4pw6UhqNjUZpppKBTxS0lHWiiiiijpSUUlFFLRSikNFHWilApRS0U1qbSUUUmKQikoopKKKKUdKXtQelNNFFANFFITSGmmm0ho60UopfpQOasRLUw6UGmmkooooopaSilzRTGOKgY5ptFFJR/KlopyipAOKcBT9tOApQKdRSijFLUlFFJSGmE0lFFFFFJSmgUUUUUUnaikNNNMNFJS0UlFFJTlqZKdSGko70valoprGkoNA9aUUtFJS0UUnWg4xQRSCnCnilppNRtTCab3opRTqU0lFFFFLSfWikNH40lFFApwoxQRSUYpwo6UtJRTTSUlLSUfSikIptFIfWko70tGcUtLSGkpKKKWkpCab7UECk2ijFGKKMd6ljXNWFGBS0GmGjtRRR2oooopaSkJGKgdsmmUUGikpaUUoFPUVIo6U8LTsUoFLRiilpRR2qSiikP0prUyiiiiiiijFFBooo7UUlFIaaabkUhooozRSUtJSqOeKnXpQTSGiinUUUyikpfelpaKKKPrR3ooFFJinCnjpQTTGqNjTDSUU4UuDmiiiiilopKKSiikopRnFLRS0mO9Lij27UZoooNMNJR2opaKSigimkUlNzRRR9KdRS9TTTSUUUUhpDSgUho70maQ0U5Bk1ZjXAp/aikNNP1opKKXOKKPSjvRRQTULt2qM0UnSiil7UAU4CnYp4FSoKdilAope9FHeiloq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';
function paperCanvas(parent, base, k) {
  need(PAPER);
  const dark = /^#[0-7]/.test(base || '');
  return el('div', `position:absolute;left:-40px;top:-30px;width:2000px;height:1140px;background:url(${PAPER}) center/cover no-repeat;
    transform:translate(${[0, 10, -8][k % 3]}px,${[0, -7, 9][k % 3]}px);filter:${dark ? 'brightness(.38)' : 'contrast(1.12)'}`, parent);
}
function paperBoil(parent, base) {
  ground.style.display = 'none';
  return [0, 1, 2].map(k => paperCanvas(parent, base, k));
}
function boil(list, t) { const k = Math.floor(F(t) / 12) % list.length; list.forEach((c, i) => { c.style.opacity = i === k ? 1 : 0; }); }
function graphGround(parent) {
  ground.style.display = 'none';
  const g = el('div', `position:absolute;left:-40px;top:-40px;width:${W + 80}px;height:${H + 80}px;background-color:${C.graph};
    background-image:linear-gradient(90deg,${C.gridline} 0 2px,transparent 2px),linear-gradient(0deg,${C.gridline} 0 2px,transparent 2px);
    background-size:63px 63px;background-position:20px 4px`, parent);
  el('div', 'position:absolute;inset:0;background:radial-gradient(ellipse 70% 60% at 50% 50%,rgba(255,255,255,.12),rgba(90,80,60,.10))', g);
  return g;
}
function footage(parent, filter, extra) {
  ground.style.display = 'none';
  return pic(parent || scene, W, H, FRAME_SRC, `left:0;top:0;filter:${filter || 'none'};transform-origin:50% 50%;${extra || ''}`);
}
function blurCopy(parent, filter) {
  ground.style.display = 'none';
  return pic(parent || scene, W + 240, H + 140, FRAME_SRC, `left:-120px;top:-70px;filter:${filter || 'blur(50px) brightness(.5) saturate(.8)'}`);
}
function camLayer(parent) { return el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:50% 50%`, parent); }
function push(e, t, rate, ox, oy) { e.style.transform = `scale(${1 + rate * t})` + (ox || oy ? ` translate(${(ox || 0) * t}px,${(oy || 0) * t}px)` : ''); }
// film dust / scratch / gate hair, redrawn at 24 fps from t alone
function dustLayer(parent) { return canvas(W, H, parent || scene, 'pointer-events:none'); }
function drawDust(c, t, strong) {
  const x = c.getContext('2d'), f = Math.floor(t * 24); x.clearRect(0, 0, W, H);
  const n = strong ? 14 : 7;
  for (let i = 0; i < n; i++) {
    const px = hsh(f, i * 3) * W, py = hsh(f, i * 3 + 1) * H, r = 0.8 + hsh(f, i * 3 + 2) * 2.6;
    x.fillStyle = `rgba(255,255,255,${0.35 + hsh(f, i + 90) * 0.45})`; x.beginPath(); x.arc(px, py, r, 0, 7); x.fill();
  }
  if (hsh(f, 200) < 0.5) { const fx = hsh(f, 201) * W, fy = hsh(f, 202) * H; x.strokeStyle = 'rgba(240,240,230,.45)'; x.lineWidth = 1.2;
    x.beginPath(); x.moveTo(fx, fy); x.quadraticCurveTo(fx + 14, fy + 6, fx + 10 + hsh(f, 203) * 20, fy + 18); x.stroke(); }
  const sx = 1700 + (hsh(f, 300) - 0.5) * 10;
  x.strokeStyle = `rgba(235,235,225,${0.18 + hsh(f, 301) * 0.25})`; x.lineWidth = 1.5;
  x.beginPath(); x.moveTo(sx, 0); x.lineTo(sx + 3, H); x.stroke();
  x.strokeStyle = 'rgba(200,160,112,.85)'; x.lineWidth = 2;
  x.beginPath(); x.moveTo(318, 470); x.quadraticCurveTo(320, 410, 260, 412); x.lineTo(176, 414);
  x.quadraticCurveTo(140, 416, 142, 470); x.lineTo(144, 640); x.quadraticCurveTo(146, 680, 190, 679); x.lineTo(232, 678); x.stroke();
}
// typing helper (no cursor: the reference's labels type in clean)
function typeIn(e, s, t, t0, cps) { const n = Math.max(0, Math.floor((t - t0) * cps)); e.textContent = s.slice(0, Math.min(s.length, n)); return n >= s.length; }
function wordTimes(n, t0, cad) {
  const ba = Array.isArray(S.beat_at) ? S.beat_at.map(Number).filter(v => isFinite(v)) : [];
  const out = []; for (let i = 0; i < n; i++) out.push(ba[i] != null ? ba[i] : B(t0 + i * cad)); return out;
}
// a single line of type shrunk to fit a width
function fitText(e, maxW, big, small) {
  const w0 = e.style.width, d0 = e.style.display; e.style.width = 'auto'; if (e.tagName === 'SPAN') e.style.display = 'inline-block';
  let s = big; e.style.fontSize = s + 'px';
  while (e.getBoundingClientRect().width > maxW && s > small) { s -= 2; e.style.fontSize = s + 'px'; }
  e._w = e.getBoundingClientRect().width; e.style.width = w0; e.style.display = d0; return s;
}
function fitBox(e, maxW, maxH, big, small) { let s = big; e.style.fontSize = s + 'px'; while ((e.scrollWidth > maxW || e.scrollHeight > maxH) && s > small) { s -= 2; e.style.fontSize = s + 'px'; } return s; }
function vignette(a) { vig.style.background = `radial-gradient(ellipse 72% 70% at 50% 50%, rgba(0,0,0,0) 55%, rgba(0,0,0,${a}) 100%)`; }
function noiseGround(parent, base) {
  ground.style.display = 'none';
  const c = canvas(960, 540, parent, `width:${W}px;height:${H}px`); const x = c.getContext('2d');
  x.fillStyle = base; x.fillRect(0, 0, 960, 540);
  const id = x.getImageData(0, 0, 960, 540), d = id.data;
  for (let i = 0; i < d.length; i += 4) { const n = (rnd() - 0.5) * 22; d[i] += n; d[i + 1] += n; d[i + 2] += n; }
  x.putImageData(id, 0, 0);
  const g = x.createRadialGradient(480, 270, 80, 480, 270, 560);
  g.addColorStop(0, 'rgba(255,255,255,.04)'); g.addColorStop(1, 'rgba(0,0,0,.55)'); x.fillStyle = g; x.fillRect(0, 0, 960, 540);
  return c;
}
function textEl(parent, css, s) { const e = el('div', `position:absolute;white-space:nowrap;${css}`, parent); e.textContent = s; return e; }
const pts = v => arr(v).map(p => Array.isArray(p) ? { label: str(p[0]), value: num(p[1], 0) } : { label: str(p && p.label), value: num(p && p.value, 0) });
function niceMax(m) { if (m <= 0) return 1; const e = Math.pow(10, Math.floor(Math.log10(m))); for (const k of [1, 2, 2.5, 5, 10]) if (k * e >= m) return k * e; return 10 * e; }

// ═══ build ══════════════════════════════════════════════════════════════════════════════════════════════════════════
const BUILD = {
  split_circle_card() {
    ground.style.display = 'none'; document.body.style.background = '#000';
    parts.paper = paperBoil(scene, '#555555');
    parts.L = el('div', `position:absolute;left:0;top:0;width:960px;height:${H}px;background:${C.crimson}`);
    parts.R = el('div', `position:absolute;left:960px;top:0;width:960px;height:${H}px;background:${C.charcoal}`);
    const IP = arr(S.item_photos);
    const circ = (cx, src, txt, crop, obj) => {
      const c = el('div', `position:absolute;left:${cx - 275}px;top:265px;width:550px;height:550px;border-radius:50%;overflow:hidden;
        background:#1C1C1C;box-shadow:0 12px 30px rgba(0,0,0,.45);transform-origin:50% 50%`);
      if (obj) { need(obj); c.style.background = '#E6E5E0'; c._in = el('div', `position:absolute;left:45px;top:45px;width:460px;height:460px;background:url(${obj}) center/contain no-repeat;filter:grayscale(1) contrast(1.1)`, c); }
      else if (src) c._in = pic(c, 550, 550, src, `left:0;top:0;filter:grayscale(1) contrast(1.12);transform-origin:50% 45%;${crop || ''}`);
      else { const tx = el('div', `position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;
          padding:70px;box-sizing:border-box;font-family:${FT};color:${C.type};text-shadow:${GLOW};line-height:1.12`, c);
        tx.textContent = up(txt); fitBox(tx, 550, 550, 60, 28); }
      return c;
    };
    const fr = S.frame || S.ground || '';
    parts.cL = circ(480, IP.length && str(S.a) ? null : (fr || null), S.a, '', IP[0]);
    let rs = S.photo || null, crop = '';
    if (!IP[1] && !rs && !str(S.b) && fr) { rs = fr; crop = 'background-size:260%;background-position:70% 40%'; }
    parts.cR = circ(1440, rs, S.b, crop, IP[1]);
  },
  paper_photo_card() {
    parts.paper = paperBoil(scene, '#e4e4e1');
    parts.card = camLayer();
    const src = S.photo || S.frame || S.ground || '';
    const lab = up(S.label || S.name || S.subject);
    if (src) {
      parts.ph = el('div', 'position:absolute;left:640px;top:150px;width:640px;height:640px;box-sizing:border-box;border:6px solid #9C4527;background:#ddd;box-shadow:0 16px 44px rgba(0,0,0,.28);transform-origin:50% 50%', parts.card);
      pic(parts.ph, 628, 628, src, 'left:0;top:0;filter:grayscale(1) contrast(1.08);background-position:center 28%');
    }
    parts.lab = lab;
    parts.chip = el('div', `position:absolute;left:960px;top:${src ? 826 : 480}px;transform:translateX(-50%);padding:${src ? '9px 22px 11px' : '16px 36px 20px'};
      background:#F6F1E7;color:#15110D;font-family:${FD};font-weight:800;font-size:${src ? 36 : 72}px;line-height:1.1;letter-spacing:.02em;white-space:nowrap;
      box-shadow:0 3px 10px rgba(0,0,0,.18)`, parts.card);
  },
  label_chip_pair() {
    parts.cam = camLayer(); footage(parts.cam, 'contrast(1.04)');
    const chip = (txt) => {
      const c = el('div', `position:absolute;top:331px;width:418px;height:418px;box-sizing:border-box;border:2px solid #fff;border-radius:5px;
        background:rgba(8,8,8,.7);display:flex;align-items:center;justify-content:center`);
      const tx = el('div', `width:360px;text-align:center;font-family:${FT};color:#fff;line-height:1.14;text-shadow:${GLOW}`, c);
      tx.textContent = up(txt); fitBox(tx, 360, 360, 64, 24); return c;
    };
    parts.A = chip(S.a); parts.Bc = chip(S.b); parts.Bc.style.left = '1231px';
    parts.dash = el('div', 'position:absolute;left:689px;top:539px;width:542px;height:2px;overflow:hidden', scene,
      '<div style="width:542px;height:2px;background:repeating-linear-gradient(90deg,#fff 0 8px,transparent 8px 13px)"></div>');
    vignette(0.35);
  },
  typewriter_pull_text() {
    contourGround();
    parts.layer = camLayer();
    const box = el('div', `position:absolute;left:230px;top:0;width:1460px;text-align:center;font-family:${FT};font-size:78px;line-height:1.75;color:${C.type}`, parts.layer);
    const words = str(S.text || S.quote || S.line).split(/\s+/).filter(Boolean);
    parts.w = words.map(w => { const s = el('span', 'display:inline-block;opacity:0;white-space:pre', box); s.textContent = w; box.appendChild(document.createTextNode(' ')); return s; });
    fitBox(box, 1460, 690, 78, 44);
    box.style.top = Math.round(520 - box.scrollHeight / 2) + 'px';
    const n = Math.max(1, words.length), cad = Math.min(0.42, Math.max(0.12, (D - 1.3) / n));
    parts.wt = wordTimes(n, 0.35, cad);
    parts.blk = el('div', 'position:absolute;inset:0;background:#000');
  },
  chapter_title_bar() {
    parts.cam = camLayer(); footage(parts.cam, 'grayscale(1) contrast(1.12) brightness(.62)');
    const t = textEl(scene, `left:0;top:0;font-family:${FD};font-weight:700;color:#F4F2EE;line-height:1;
      text-shadow:0 5px 22px rgba(0,0,0,.65);transform-origin:50% 60%`, str(S.title || S.chapter));
    const fs = fitText(t, 1560, 190, 84);
    const tw = Math.min(1600, t.scrollWidth), x0 = Math.round((W - tw) / 2), base = 580;
    t.style.left = x0 + 'px'; t.style.top = Math.round(base - 0.95 * fs) + 'px'; parts.t = t;
    parts.bar = el('div', `position:absolute;left:${x0}px;top:${base + Math.round(fs * 0.2)}px;width:${tw}px;height:${Math.max(16, Math.round(fs * 0.17))}px;
      background:#C81E2E;box-shadow:0 4px 14px rgba(0,0,0,.35);transform-origin:0 50%;transform:scaleX(0)`);
    vignette(0.45);
  },
  typed_keyword_label() {
    parts.cam = camLayer(); footage(parts.cam, 'brightness(.86)');
    const top = S.pos === 'top';
    parts.s = up(S.label || S.keyword);
    parts.lab = textEl(scene, `left:0;width:${W}px;text-align:center;top:${top ? 196 : 500}px;font-family:${FT};color:#fff;text-shadow:${GLOW},0 2px 8px rgba(0,0,0,.6);line-height:1.1`, parts.s);
    fitText(parts.lab, 1500, 62, 34); parts.lab.textContent = '';
    if (S.sub) { parts.ss = str(S.sub);
      parts.sub = textEl(scene, `left:0;width:${W}px;text-align:center;top:${top ? 270 : 580}px;font-family:${FT};color:#E8E6E0;text-shadow:${GLOW},0 2px 6px rgba(0,0,0,.6)`, parts.ss);
      fitText(parts.sub, 1300, 36, 22); parts.sub.textContent = ''; }
    if (S.tick) parts.tick = el('div', `position:absolute;left:959px;top:0;width:1px;height:${top ? 180 : 484}px;background:rgba(255,255,255,.85);transform-origin:50% 0`);
    vignette(0.3);
  },
  blur_fill_frame() {
    ground.style.display = 'none';
    pic(scene, W * 1.6, H * 1.6, FRAME_SRC, `left:${-W * 0.3}px;top:${-H * 0.3}px;filter:blur(28px) brightness(.7)`);
    parts.win = el('div', 'position:absolute;left:240px;top:135px;width:1440px;height:810px;overflow:hidden;box-shadow:0 0 30px rgba(0,0,0,.35)');
    parts.in = pic(parts.win, 1440, 810, FRAME_SRC, 'left:0;top:0;transform-origin:50% 50%');
    el('div', 'position:absolute;left:60px;top:400px;width:120px;height:180px;border:2px solid rgba(201,163,106,.3);border-radius:22px');
  },
  contour_line_ground() {
    contourGround(); parts.layer = camLayer();
    parts.ch = arr(S.lines).length ? arr(S.lines).map(str) : [str(S.text)];
    parts.el = parts.ch.map(s => { const e = el('div', `position:absolute;left:260px;width:1400px;top:0;text-align:center;font-family:${FT};font-size:48px;line-height:1.45;
      color:#fff;text-shadow:0 2px 6px rgba(0,0,0,.8),${GLOW};opacity:0`, parts.layer); e.textContent = s; fitBox(e, 1400, 150, 48, 30);
      e.style.top = Math.round(530 - e.scrollHeight / 2) + 'px'; return e; });
  },
  film_texture_overlay() {
    parts.cam = camLayer(); footage(parts.cam, 'contrast(1.06) saturate(.8) brightness(.96)');
    parts.dust = dustLayer(); vignette(0.45);
    if (S.label) { parts.s = up(S.label); parts.lab = textEl(scene, `left:0;width:${W}px;text-align:center;top:500px;font-family:${FT};color:#fff;text-shadow:${GLOW},0 2px 8px rgba(0,0,0,.6)`, parts.s);
      fitText(parts.lab, 1500, 60, 34); parts.lab.textContent = ''; }
  },
  archive_scan_full() {
    parts.cam = camLayer(); footage(parts.cam, 'contrast(1.12) saturate(1.1) sepia(.25)');
    el('div', 'position:absolute;inset:0;mix-blend-mode:screen;opacity:.35;background:linear-gradient(115deg,#FFB347 0%,rgba(226,85,43,.6) 30%,transparent 60%)');
    vignette(0.45);
  },
  red_hud_alert() {
    ground.style.display = 'none';
    el('div', `position:absolute;inset:0;background:radial-gradient(ellipse 50% 40% at 30% 35%,rgba(60,10,14,.55),transparent 70%),
      radial-gradient(ellipse 45% 40% at 75% 70%,rgba(40,8,30,.5),transparent 70%),#090201`);
    el('div', 'position:absolute;inset:0;background-image:radial-gradient(circle,rgba(150,10,25,.35) 1.4px,transparent 1.8px);background-size:12px 12px');
    parts.g0 = el('div', `position:absolute;left:0;top:-44px;width:${W}px;height:${H}px`);
    parts.g = el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:50% 45%`, parts.g0);
    const pl = el('div', 'position:absolute;left:312px;top:150px;width:1295px;height:640px;border-radius:22px;overflow:hidden;background:#F3F1F1', parts.g);
    pic(pl, 1295, 640, FRAME_SRC, 'left:0;top:0;filter:brightness(1.04)');
    el('div', '', pl, `<svg width="1295" height="640" style="position:absolute;left:0;top:0;opacity:.5" fill="none" stroke="#E0303A" stroke-width="1">
      <path d="M110 30 H280 L292 40 H560"/><rect x="34" y="82" width="46" height="4"/><rect x="34" y="94" width="30" height="4"/><rect x="34" y="106" width="40" height="4"/>
      <path d="M1180 108 H1260 M1200 120 H1260 M1220 132 H1260"/><path d="M1240 300 V420"/>
      <path d="M40 560 l14 -8 l14 8 v16 l-14 8 l-14 -8 z M68 560 l14 -8 l14 8 v16 l-14 8 l-14 -8 z M54 584 l14 -8 l14 8 v16 l-14 8 l-14 -8 z"/>
      <path d="M1180 570 l14 -8 l14 8 v16 l-14 8 l-14 -8 z M1208 570 l14 -8 l14 8 v16 l-14 8 l-14 -8 z"/></svg>`);
    const glow = 'filter:drop-shadow(0 0 6px #FF1030) drop-shadow(0 0 18px rgba(200,0,31,.75))';
    el('div', `position:absolute;left:0;top:0;${glow}`, parts.g, `<svg width="${W}" height="${H}" fill="none" stroke="${C.neonF}" stroke-linejoin="round">
      <path stroke-width="5" d="M300 116 H560 L590 92 H720 L740 112 H1180 L1200 92 H1330 L1360 116 H1620 Q1648 116 1648 144 V430 L1664 450 V620 L1648 640 V796 Q1648 824 1620 824 H1360 L1330 848 H590 L560 824 H300 Q272 824 272 796 V640 L256 620 V450 L272 430 V144 Q272 116 300 116 Z"/>
      <path stroke-width="2.5" opacity=".9" d="M286 136 Q286 130 292 130 H1628 Q1634 130 1634 136 V804 Q1634 810 1628 810 H292 Q286 810 286 804 Z"/>
      <path stroke-width="3" d="M600 80 H700 M1220 80 H1320"/></svg>`);
    parts.s = up(S.caption || S.label);
    parts.cap = textEl(scene, `left:0;width:${W}px;text-align:center;top:838px;font-family:${FH};font-weight:800;color:${C.neon};line-height:1;
      text-shadow:0 0 10px rgba(191,0,39,.85),0 0 22px rgba(191,0,39,.4)`, parts.s);
    fitText(parts.cap, 1600, 86, 44); parts.cap.textContent = '';
  },
  graph_paper_photo_board() {
    parts.cam = camLayer(); graphGround(parts.cam);
    const dashBox = (w, h) => `<svg width="${w}" height="${h}" style="position:absolute;left:0;top:0;overflow:visible"><rect x="0" y="0" width="${w}" height="${h}" fill="none" stroke="${C.dash}" stroke-width="4" stroke-dasharray="12 7"/></svg>`;
    parts.p1 = el('div', 'position:absolute;left:38px;top:220px;width:880px;height:640px;transform-origin:50% 50%', parts.cam);
    const GP = arr(S.item_photos), gobj = (p, w, h, o) => { need(o); p.style.background = '#FBFAF6';
      el('div', `position:absolute;left:30px;top:30px;width:${w - 60}px;height:${h - 60}px;background:url(${o}) center/contain no-repeat;filter:grayscale(1) contrast(1.12)`, p); };
    if (GP[0]) gobj(parts.p1, 880, 640, GP[0]); else pic(parts.p1, 880, 640, FRAME_SRC, 'left:0;top:0;filter:grayscale(1) contrast(1.1)'); parts.p1.insertAdjacentHTML('beforeend', dashBox(880, 640));
    parts.p2 = el('div', 'position:absolute;left:1165px;top:172px;width:545px;height:730px;transform-origin:50% 50%;opacity:0', parts.cam);
    if (GP[1]) gobj(parts.p2, 545, 730, GP[1]);
    else if (S.photo) pic(parts.p2, 545, 730, S.photo, 'left:0;top:0;filter:grayscale(1) contrast(1.1);background-position:center 25%');
    else if (str(S.b)) { const n = el('div', `position:absolute;inset:0;background:#FBFAF6;display:flex;align-items:center;justify-content:center;text-align:center;
        padding:50px;box-sizing:border-box;font-family:${FT};color:#151515;line-height:1.2`, parts.p2); n.textContent = up(S.b); fitBox(n, 545, 730, 64, 30); }
    else pic(parts.p2, 545, 730, FRAME_SRC, 'left:0;top:0;filter:grayscale(1) contrast(1.15);background-size:300%;background-position:75% 45%');
    parts.p2.insertAdjacentHTML('beforeend', dashBox(545, 730));
    parts.at = num(S.second_at, B(1.4));
  },
  window_on_contour() {
    contourGround();
    const port = S.shape === 'portrait';
    parts.win = el('div', port ? 'position:absolute;left:680px;top:40px;width:560px;height:1000px;overflow:hidden'
      : 'position:absolute;left:315px;top:55px;width:1290px;height:970px;overflow:hidden');
    parts.in = pic(parts.win, port ? 560 : 1290, port ? 1000 : 970, FRAME_SRC, 'left:0;top:0;transform-origin:50% 50%');
    if (S.leak) parts.leak = el('div', `position:absolute;inset:0;mix-blend-mode:screen;background:radial-gradient(ellipse 40% 60% at 0% 40%,${C.leak} 0%,rgba(210,110,40,.5) 35%,transparent 75%)`, parts.win);
  },
  red_stencil_heading() {
    const objs = arr(S.item_photos).filter(Boolean).slice(0, 3);
    noiseGround(scene, objs.length ? '#0B0E0C' : '#121212'); document.body.style.background = '#0B0E0C';
    if (objs.length) {
      el('div', 'position:absolute;inset:0;background:radial-gradient(ellipse 60% 62% at 50% 42%,rgba(40,50,44,.35) 0%,rgba(0,0,0,.72) 100%)');
      parts.obj = el('div', 'position:absolute;left:210px;top:110px;width:1500px;height:600px;display:flex;align-items:center;justify-content:center;gap:50px;transform-origin:50% 50%');
      objs.forEach(o => { need(o); el('div', `flex:1 1 0;height:100%;background:url(${o}) center/contain no-repeat;filter:saturate(.72) contrast(1.08) brightness(.95) drop-shadow(0 22px 26px rgba(0,0,0,.6))`, parts.obj); });
    } else parts.obj = pic(scene, 1100, 560, FRAME_SRC, `left:410px;top:150px;filter:saturate(.7) contrast(1.05);transform-origin:50% 50%;
      -webkit-mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000 55%,transparent 100%);mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000 55%,transparent 100%)`);
    parts.hs = up(S.heading);
    parts.h = textEl(scene, `left:0;width:${W}px;text-align:center;top:752px;font-family:${FT};color:${C.stencil};line-height:1;letter-spacing:.02em`, parts.hs);
    fitText(parts.h, 1700, 80, 40); parts.h.textContent = '';
    parts.ss = str(S.sub);
    if (parts.ss) {
      parts.sw = el('div', `position:absolute;left:0;top:852px;width:${W}px;text-align:center`);
      parts.sub = el('span', `display:inline-block;white-space:nowrap;background:#757575;color:#000;font-family:${FG};padding:2px 12px 6px;line-height:1.1`, parts.sw);
      parts.sub.textContent = parts.ss; fitText(parts.sub, 1640, 50, 28); parts.sub.textContent = ''; parts.sub.style.opacity = 0;
    }
  },
  framed_inset_chip() {
    blurCopy(scene, 'blur(28px) brightness(1.3) saturate(.5) contrast(.78)');
    el('div', 'position:absolute;inset:0;background:rgba(255,250,250,.25);box-shadow:inset 0 0 200px 60px rgba(70,30,30,.55)');
    parts.box = el('div', 'position:absolute;left:537px;top:148px;width:845px;height:650px;overflow:hidden;box-shadow:0 12px 40px rgba(0,0,0,.45);transform-origin:50% 50%');
    parts.in = pic(parts.box, 845, 650, FRAME_SRC, 'left:0;top:0;transform-origin:50% 50%');
    parts.s = str(S.label);
    parts.chip = el('div', `position:absolute;left:537px;top:830px;height:80px;line-height:80px;padding:0 22px;background:#fff;color:#0E0E0E;
      font-family:${S.font === 'type' ? FT : FB};font-weight:700;white-space:nowrap;box-shadow:0 6px 18px rgba(0,0,0,.25)`);
    parts.chip.textContent = parts.s; fitText(parts.chip, 1300, 56, 30); parts.chip.textContent = ''; parts.chip.style.opacity = 0;
  },
  data_chart_minimal() {
    ground.style.display = 'none'; document.body.style.background = '#000'; el('div', 'position:absolute;inset:0;background:#000');
    parts.g = el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:50% 50%`);
    const ps = pts(S.points).slice(0, 8); parts.ps = ps;
    const unit = str(S.unit), x0 = 320, x1 = 1680, y0 = 850, y1 = 150;
    const mx = num(S.max, niceMax(Math.max(1, ...ps.map(p => p.value)) * 1.05));
    const X = i => ps.length < 2 ? (x0 + x1) / 2 : x0 + 130 + i * (x1 - x0 - 260) / (ps.length - 1);
    const Y = v => y0 - (v / mx) * (y0 - y1 - 30);
    let grid = '', ticks = '';
    const nk = (mx / 10) % 1 === 0 || mx <= 1 ? 10 : 5;
    for (let k = 0; k <= nk; k++) { const v = mx * k / nk, y = Y(v);
      grid += `<line x1="${x0}" y1="${y}" x2="${x1}" y2="${y}" stroke="#3A3A3A" stroke-width="1" stroke-dasharray="4 4"/>`;
      ticks += `<text x="${x0 - 10}" y="${y + 7}" text-anchor="end" font-family="${FT}" font-size="21" fill="#DADADA">${esc(fmt(v, v % 1 ? 1 : 0) + unit)}</text>`; }
    ps.forEach((p, i) => { grid += `<line x1="${X(i)}" y1="${y1}" x2="${X(i)}" y2="${y0}" stroke="#3A3A3A" stroke-width="1" stroke-dasharray="4 4"/>`;
      ticks += `<text x="${X(i)}" y="${y0 + 26}" text-anchor="middle" font-family="${FT}" font-size="22" fill="#DADADA">${esc(p.label)}</text>`; });
    const line = ps.map((p, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(p.value).toFixed(1)}`).join(' ');
    let len = 0; ps.forEach((p, i) => { if (i) len += Math.hypot(X(i) - X(i - 1), Y(p.value) - Y(ps[i - 1].value)); }); parts.len = len;
    parts.cum = ps.map((p, i) => { let l = 0; for (let j = 1; j <= i; j++) l += Math.hypot(X(j) - X(j - 1), Y(ps[j].value) - Y(ps[j - 1].value)); return l; });
    const dots = ps.map((p, i) => `<g class="dt" opacity="0"><circle cx="${X(i)}" cy="${Y(p.value)}" r="6" fill="#fff" stroke="#000" stroke-width="1.5"/>
      <text x="${X(i)}" y="${Y(p.value) - 20}" text-anchor="middle" font-family="${FN}" font-weight="600" font-size="19" fill="#fff">${esc(fmt(p.value, p.value % 1 ? 1 : 0) + unit)}</text></g>`).join('');
    parts.svg = el('div', 'position:absolute;left:0;top:0', parts.g, `<svg width="${W}" height="${H}">
      <g class="gr" opacity="0">${grid}${ticks}</g>
      <path class="ax" d="M${x0} ${y1 - 10} V${y0} H${x1}" fill="none" stroke="#fff" stroke-width="3" stroke-dasharray="${y0 - y1 + 10 + x1 - x0}" stroke-dashoffset="${y0 - y1 + 10 + x1 - x0}"/>
      <path class="ln" d="${line}" fill="none" stroke="#fff" stroke-width="3" stroke-dasharray="${len + 1}" stroke-dashoffset="${len + 1}"/>${dots}</svg>`);
    parts.ax = parts.svg.querySelector('.ax'); parts.axL = y0 - y1 + 10 + x1 - x0;
    parts.gr = parts.svg.querySelector('.gr'); parts.ln = parts.svg.querySelector('.ln'); parts.dt = [...parts.svg.querySelectorAll('.dt')];
    parts.title = textEl(parts.g, `left:0;width:${W}px;text-align:center;top:46px;font-family:${FT};color:#fff;text-shadow:${GLOW};line-height:1`, str(S.title));
    fitText(parts.title, 1500, 76, 40);
    if (S.x_label) { parts.xl = textEl(parts.g, `left:0;width:${W}px;text-align:center;top:896px;font-family:${FT};font-size:36px;color:#fff;opacity:0`, str(S.x_label)); }
    if (S.y_label) { parts.yl = textEl(parts.g, `left:212px;top:${(y0 + y1) / 2}px;font-family:${FT};font-size:36px;color:#fff;opacity:0;transform:translate(-50%,-50%) rotate(-90deg)`, str(S.y_label)); }
  },
  year_scramble_counter() {
    parts.cam = camLayer(); footage(parts.cam, 'brightness(.6) saturate(.85)'); vignette(0.65);
    parts.line = el('div', 'position:absolute;left:460px;top:489px;width:1000px;height:2px;background:linear-gradient(90deg,transparent,rgba(255,255,255,.9) 30%,rgba(255,255,255,.9) 70%,transparent);transform-origin:50% 50%');
    parts.dot = el('div', 'position:absolute;left:942px;top:472px;width:36px;height:36px;border-radius:50%;background:#fff;box-shadow:0 0 0 4px rgba(20,20,20,.55),0 0 0 6px rgba(255,255,255,.75),0 0 14px rgba(255,255,255,.5)');
    parts.yr = textEl(scene, `left:0;width:${W}px;text-align:center;top:540px;font-family:${FN};font-weight:600;font-size:56px;color:#fff;line-height:1;text-shadow:0 2px 8px rgba(0,0,0,.6)`, '');
    parts.to = parseInt(str(S.year), 10); parts.from = num(S.from, 2025);
  },
  span_timeline() {
    ground.style.display = 'none'; document.body.style.background = '#0D0C0B';
    parts.cam = el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:50% 50%`);
    el('div', `position:absolute;left:-300px;top:-300px;width:${W + 600}px;height:${H + 600}px;background:
      repeating-linear-gradient(0deg,rgba(255,255,255,.07) 0 2px,transparent 2px 96px),repeating-linear-gradient(90deg,rgba(255,255,255,.07) 0 2px,transparent 2px 96px),#0D0C0B`, parts.cam);
    const y = 600, x0 = 360, x1 = 1560; parts.x0 = x0; parts.x1 = x1;
    const a = parseInt(str(S.from), 10), b = parseInt(str(S.to), 10), yrs = Math.abs(b - a);
    parts.line = el('div', `position:absolute;left:${x0}px;top:${y - 1}px;width:${x1 - x0}px;height:3px;background:rgba(255,255,255,.75);transform-origin:0 50%`, parts.cam);
    const n = isFinite(yrs) && yrs > 1 ? Math.min(12, yrs) : 4; parts.dots = [];
    for (let i = 0; i <= n; i++) parts.dots.push(el('div', `position:absolute;left:${lerp(x0, x1, i / n) - 8}px;top:${y - 8}px;width:16px;height:16px;border-radius:50%;background:${C.leak}`, parts.cam));
    const end = (x, yr, lab, col) => { const g = el('div', `position:absolute;left:${x - 300}px;top:${y - 104}px;width:600px;text-align:center`, parts.cam);
      const c = el('div', `display:inline-block;background:#fff;color:#111;font-family:${FD};font-weight:800;font-size:44px;line-height:1;padding:12px 22px 15px`, g); c.textContent = str(yr);
      const l = el('div', `position:absolute;left:30px;width:540px;top:134px;font-family:${FD};font-weight:700;font-size:40px;line-height:1.12;color:${col};text-shadow:0 0 18px ${col}55`, g); l.textContent = str(lab) === str(yr) ? '' : up(lab); fitBox(l, 540, 150, 40, 26); return g; };
    parts.eA = end(x0, S.from, S.from_label, '#F0A33A'); parts.eB = end(x1, S.to, S.to_label, '#D8542A');
    parts.sp = el('div', `position:absolute;left:0;width:${W}px;top:330px;text-align:center;font-family:${FD};font-weight:700;font-size:104px;line-height:1;color:#F4F1EA`, parts.cam);
    parts.sp.textContent = up(S.span) || (isFinite(yrs) ? yrs + ' YEARS' : ''); vignette(0.55);
  },
  cutout_on_contour() {
    contourGround(); parts.layer = camLayer();
    const src = S.photo || S.frame || S.ground || '';
    if (S.cut) {
      need(S.cut);
      parts.ph = el('div', `position:absolute;left:460px;top:60px;width:1000px;height:1020px;background:url(${S.cut}) center bottom/contain no-repeat;
        filter:sepia(.7) grayscale(.3) contrast(1.15) brightness(1.02)`, parts.layer);
    } else if (src) parts.ph = pic(parts.layer, 650, 940, src, `left:635px;top:40px;filter:sepia(.75) grayscale(.25) contrast(1.15) brightness(.95);background-position:center 20%;
      -webkit-mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000 94%,transparent 99%);mask-image:radial-gradient(ellipse 50% 50% at 50% 50%,#000 94%,transparent 99%)`);
    if (S.note) { parts.s = str(S.note);
      parts.note = textEl(parts.layer, `left:0;width:${W}px;text-align:center;top:${src ? 840 : 500}px;font-family:${FT};color:#fff;text-shadow:${GLOW},0 2px 6px rgba(0,0,0,.8)`, parts.s);
      fitText(parts.note, 1400, src ? 34 : 60, 22); parts.note.textContent = ''; }
  },
};

// ═══ frame ══════════════════════════════════════════════════════════════════════════════════════════════════════════
const FRAMES = {
  split_circle_card(t) {
    boil(parts.paper, t);
    parts.paper.forEach(c => { if (t > 0.4) c.style.opacity = 0; });
    const pL = eo3(seg(t, 0, 8 / 30)), pR = eo3(seg(t, 2 / 30, 10 / 30));
    parts.L.style.clipPath = `inset(0 0 ${((1 - pL) * 100).toFixed(2)}% 0)`;
    parts.R.style.clipPath = `inset(${((1 - pR) * 100).toFixed(2)}% 0 0 0)`;
    const a = eo3(seg(t, 0.12, 0.12 + 10 / 30));
    parts.cL.style.transform = `scale(${lerp(0.4, 1, a)})`; parts.cL.style.opacity = clamp(a * 4);
    const bt = num(S.second_at, B(1.4)), p = seg(t, bt - 0.6, bt);
    const s = p < 0.66 ? lerp(0.1, 1.05, eo3(p / 0.66)) : lerp(1.05, 1, SM((p - 0.66) / 0.34));
    parts.cR.style.transform = `scale(${s})`; parts.cR.style.opacity = p > 0 ? clamp(p * 6) : 0;
    [parts.cL, parts.cR].forEach(c => { if (c._in) c._in.style.transform = `scale(${1.04 + 0.015 * t})`; });
  },
  paper_photo_card(t) {
    boil(parts.paper, t);
    parts.card.style.transform = `scale(${1 + 0.008 * t})`;
    if (parts.ph) { const p = eo3(seg(t, 0, 0.45)); parts.ph.style.transform = `scale(${lerp(1.16, 1, p)})`;
      parts.ph.style.opacity = clamp(p * 3); }
    const done = typeIn(parts.chip, parts.lab, t, B(0.5), 12 * Math.max(1, 1 / K));
    parts.chip.style.opacity = parts.chip.textContent ? 1 : 0;
  },
  label_chip_pair(t) {
    push(parts.cam, t, 0.015);
    const pa = eo3(seg(t, 0.05, 0.05 + 12 / 30));
    parts.A.style.left = lerp(751, 271, pa) + 'px';
    const pd = seg(t, B(0.55), B(0.55) + 8 / 30); parts.dash.style.width = (542 * pd).toFixed(1) + 'px';
    const bt = num(S.second_at, B(0.9)), pb = eo3(seg(t, bt, bt + 8 / 30));
    parts.Bc.style.opacity = pb; parts.Bc.style.filter = pb < 1 ? `blur(${(1 - pb) * 6}px)` : 'none';
  },
  typewriter_pull_text(t) {
    parts.layer.style.transform = `scale(${1 + 0.01 * t})`;
    parts.blk.style.opacity = Math.max(1 - seg(t, 0, 0.35), seg(t, D - 0.35, D));
    parts.w.forEach((w, i) => { const t0 = parts.wt[i];
      if (t < t0) { w.style.opacity = 0; return; }
      const p = eo3(seg(t, t0, t0 + 5 / 30)), c = Math.round(lerp(115, 240, p));
      w.style.opacity = 1; w.style.color = `rgb(${c},${c - 1},${c - 4})`;
      w.style.transform = `translateY(${((1 - p) * 5).toFixed(2)}px)`;
      w.style.textShadow = `0 0 7px rgba(255,255,255,${(0.42 * p).toFixed(3)}), 0 0 2px rgba(255,255,255,${(0.5 * p).toFixed(3)})`; });
  },
  chapter_title_bar(t) {
    push(parts.cam, t, 0.012);
    const p = eo3(seg(t, 0.1, 0.7)); parts.t.style.opacity = p; parts.t.style.transform = `scale(${lerp(0.9, 1, eo3(seg(t, 0.1, 1.6)))})`;
    parts.bar.style.transform = `scaleX(${SM(seg(t, 0.35, 1.2))})`;
  },
  typed_keyword_label(t) {
    push(parts.cam, t, 0.015);
    if (parts.tick) parts.tick.style.transform = `scaleY(${eo3(seg(t, 0, 0.3))})`;
    const done = typeIn(parts.lab, parts.s, t, 0.15, 13 * Math.max(1, 1 / K));
    if (parts.sub) typeIn(parts.sub, parts.ss, t, 0.25 + parts.s.length / (13 * Math.max(1, 1 / K)), 18 * Math.max(1, 1 / K));
  },
  blur_fill_frame(t) { parts.in.style.transform = `scale(${lerp(1, 1.04, seg(t, 0, D))})`; },
  contour_line_ground(t) {
    parts.layer.style.transform = `scale(${1 + 0.01 * t})`;
    const n = parts.el.length, k = Math.min(n - 1, Math.floor((t / Math.max(0.1, D - 0.2)) * n));
    parts.el.forEach((e, i) => { e.style.opacity = i === k && t >= 0.12 ? 1 : 0; });
  },
  film_texture_overlay(t) {
    push(parts.cam, t, 0.015); drawDust(parts.dust, t, true);
    if (parts.lab) typeIn(parts.lab, parts.s, t, 0.25, 13);
  },
  archive_scan_full(t) {
    parts.cam.style.transform = `scale(${lerp(1, 1.08, SM(seg(t, 0, Math.max(2.5, D))))}) translateY(${(-6 * t).toFixed(1)}px)`;
  },
  red_hud_alert(t) {
    parts.g.style.transform = `scale(${1 + 0.01 * t})`;
    const a = eo3(seg(t, 0, B(0.35))), b = eo3(seg(t, B(0.3), B(1.2)));
    const hx = 50 - lerp(0.15, 50, b), hy = 50 - lerp(0, 50, a);
    parts.g.style.clipPath = `inset(${hy.toFixed(2)}% ${hx.toFixed(2)}% ${hy.toFixed(2)}% ${hx.toFixed(2)}%)`;
    parts.g.style.opacity = t < 0.02 ? 0 : 1;
    typeIn(parts.cap, parts.s, t, B(1.0), 20 * Math.max(1, 1 / K));
  },
  graph_paper_photo_board(t) {
    push(parts.cam, t, 0.008);
    const p1 = eo3(seg(t, 0, 0.45)); parts.p1.style.transform = `scale(${lerp(1.12, 1, p1)})`;
    const q = seg(t, parts.at, parts.at + 0.55), e4 = 1 - Math.pow(1 - q, 4);
    parts.p2.style.opacity = clamp(q * 5); parts.p2.style.transform = `scale(${lerp(1.12, 1, e4)})`;
  },
  window_on_contour(t) {
    push(parts.in, t, 0.015);
    if (parts.leak) parts.leak.style.opacity = (0.35 + 0.45 * hsh(Math.floor(t * 12), 77)).toFixed(3);
  },
  red_stencil_heading(t) {
    parts.obj.style.transform = `scale(${lerp(1.06, 1, eo3(seg(t, 0, 0.3))) + 0.01 * t})`;
    const sp = Math.max(1, 1 / K), t1 = B(0.3) + parts.hs.length / (27 * sp);
    typeIn(parts.h, parts.hs, t, B(0.3), 27 * sp);
    if (parts.sub) { typeIn(parts.sub, parts.ss, t, t1 + 0.15, 35 * sp); parts.sub.style.opacity = parts.sub.textContent ? 1 : 0; }
  },
  framed_inset_chip(t) {
    const p = eo3(seg(t, 0, 0.35));
    parts.box.style.transform = `scale(${lerp(0.92, 1, p)})`; parts.box.style.opacity = clamp(p * 2);
    push(parts.in, t, 0.015);
    typeIn(parts.chip, parts.s, t, B(0.6), 16 * Math.max(1, 1 / K)); parts.chip.style.opacity = parts.chip.textContent ? 1 : 0;
  },
  data_chart_minimal(t) {
    const p = eo3(seg(t, 0, B(1.2)));
    parts.g.style.transform = `scale(${lerp(1.25, 1, p) + 0.006 * t})`;
    const ax = eo3(seg(t, 0.1, 0.1 + B(1.2))); parts.ax.setAttribute('stroke-dashoffset', (parts.axL * (1 - ax)).toFixed(1));
    parts.title.style.opacity = seg(t, B(1.4), B(1.4) + 0.4);
    const g = seg(t, B(0.8), B(0.8) + 0.4); parts.gr.setAttribute('opacity', (g * 0.3).toFixed(3));
    if (parts.xl) parts.xl.style.opacity = g; if (parts.yl) parts.yl.style.opacity = g;
    const l = seg(t, B(1.3), B(1.3) + B(1.6)), drawn = parts.len * l;
    parts.ln.setAttribute('stroke-dashoffset', (parts.len + 1 - drawn).toFixed(1));
    parts.dt.forEach((d, i) => d.setAttribute('opacity', t >= B(1.3) && drawn >= parts.cum[i] - 0.5 ? 1 : 0));
  },
  year_scramble_counter(t) {
    push(parts.cam, t, 0.01);
    const a = eo3(seg(t, 0, 0.3)); parts.line.style.opacity = a; parts.line.style.transform = `scaleX(${lerp(0.6, 1, a)})`; parts.dot.style.opacity = a;
    if (!isFinite(parts.to)) { typeIn(parts.yr, str(S.year), t, 0.2, 14); return; }
    const t0 = 0.15, t1 = t0 + B(2.0), p = eo3(seg(t, t0, t1));
    const v = Math.round(lerp(parts.from, parts.to, p)); parts.yr.textContent = String(v);
    const sp = Math.abs(parts.to - parts.from) * (1 - p) * (1 - p) * 3 / Math.max(0.3, t1 - t0) / 30;
    const bl = Math.min(10, sp * 3);
    parts.yr.style.textShadow = bl > 0.4 ? `0 ${bl.toFixed(1)}px ${bl.toFixed(1)}px rgba(255,255,255,.55),0 ${(-bl).toFixed(1)}px ${bl.toFixed(1)}px rgba(255,255,255,.4)` : '0 2px 8px rgba(0,0,0,.6)';
    parts.yr.style.opacity = a;
  },
  span_timeline(t) {
    parts.cam.style.transform = `rotate(1.6deg) scale(${1.06 + 0.012 * t})`;
    const a = eo3(seg(t, 0.1, 0.5)), p = SM(seg(t, B(0.5), B(1.9))), b = eo3(seg(t, B(1.8), B(2.2)));
    parts.eA.style.opacity = a; parts.eA.style.transform = `translateY(${(1 - a) * 18}px)`;
    parts.line.style.transform = `scaleX(${p})`;
    parts.dots.forEach((d, i) => { const at = i / Math.max(1, parts.dots.length - 1); d.style.opacity = p >= at - 0.001 && t > 0.3 ? 1 : 0; });
    parts.eB.style.opacity = b; parts.eB.style.transform = `translateY(${(1 - b) * 18}px)`;
    const c = eo3(seg(t, B(2.0), B(2.5))); parts.sp.style.opacity = c; parts.sp.style.transform = `scale(${lerp(0.92, 1, c)})`;
  },
  cutout_on_contour(t) {
    parts.layer.style.transform = `scale(${1 + 0.01 * t})`;
    if (parts.ph) parts.ph.style.opacity = eo3(seg(t, 0, 0.25));
    if (parts.note) typeIn(parts.note, parts.s, t, B(0.6), 14);
  },
};

// The engine's section cards (cinema puts one on every "## " line) arrive as {type: "chapter", title}: the channel's title
// over a picture. "Chapter 3: The Bill" loses its number — this channel never numbers its sections.
function asTitle() {
  S.title = str(S.title).replace(/^#+\s*/, '').replace(/^chapter\s+\w+\s*[:.\-\u2013\u2014]\s*/i, '').replace(/[.\s]+$/, '');
  S.type = 'chapter_title_bar';
}
function build() {
  if (S.type === 'chapter') asTitle();
  document.body.style.background = '#000';
  vig.style.background = 'none';
  const f = BUILD[S.type] || BUILD.typewriter_pull_text;
  f();
  window.__wait = Promise.all(WAIT.concat(document.fonts && document.fonts.ready ? [document.fonts.ready] : []));
}
function frame(t) {
  const f = FRAMES[S.type] || FRAMES.typewriter_pull_text;
  f(clamp(t, 0, D));
}
