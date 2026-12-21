/* copy_ageless — AGELESS (copied): red-and-black typewriter template cards for a voice-led listicle biography.
   Types: chapter_title · quote_card · keyword_caption · paper_grid_collage · timeline_bar · label_chip_split ·
          wave_line_ground · blur_fill_band · bullet_list · pill_list · red_number_tiles · numbered_tile_carousel
   Every text on screen comes from S fields; every property is a function of t. */
const C = {
  ground: P.ground || '#0A0808', ink: P.ink || '#EDEBE9', red: P.accent || '#E02124', red2: P.accent2 || '#BF0026',
  paper: P.accent3 || '#F3EFE8', muted: P.muted || '#83817C',
};
const F = {
  mono: "'AG Mono','Courier Prime','Courier New',monospace", type: "'AG Type','Special Elite','Courier New',monospace",
  cond: "'AG Cond','Oswald',Impact,sans-serif", script: "'AG Script','Caveat',cursive",
  serif: "'AG Serif','Lora',Georgia,serif", label: "'AG Label','Bebas Neue',Impact,sans-serif",
  geo: "'AG Geo','Montserrat',Arial,sans-serif", geoL: "'AG GeoL','AG Geo','Montserrat',Arial,sans-serif",
  geoB: "'AG GeoB','AG Geo','Montserrat',Arial,sans-serif", ghost: "'AG Ghost','Archivo Black',Arial,sans-serif",
};
const NOM = { chapter_title: 5.5, quote_card: 6.5, keyword_caption: 4.8, paper_grid_collage: 5.0, timeline_bar: 5.0,
  label_chip_split: 4.2, wave_line_ground: 4.5, blur_fill_band: 4.5, bullet_list: 5.0, red_number_tiles: 6.0,
  numbered_tile_carousel: 8.2, pill_list: 8.0 };
const K = Math.min(1, D / (NOM[S.type] || D));
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };
const SS = (t, a, b) => SM(seg(t, a, b));
const str = s => String(s == null ? '' : s).trim();
const arr = v => Array.isArray(v) ? v.map(str).filter(Boolean) : (str(v) ? [str(v)] : []);
const IMGS = [];
function el(tag, css, parent) {
  const e = document.createElement(tag); if (css) e.style.cssText = css; (parent || scene).appendChild(e); return e;
}
function tx(tag, css, parent, text) { const e = el(tag, css, parent); e.textContent = str(text); return e; }
function img(src, css, parent) {
  const i = el('img', css, parent); i.src = src; IMGS.push(i); return i;
}
function svgEl(w, h, inner, css, parent) {
  const d = el('div', `position:absolute;left:0;top:0;width:${w}px;height:${h}px;${css || ''}`, parent);
  d.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="overflow:visible;display:block">${inner}</svg>`;
  return d;
}
// split text into char spans; *word* marks the keyword (red)
function chars(parent, text, hiColor) {
  const out = []; let hi = false;
  for (const ch of str(text)) {
    if (ch === '*') { hi = !hi; continue; }
    const s = document.createElement('span'); s.textContent = ch; s.style.whiteSpace = ch === ' ' ? 'normal' : 'pre';
    if (hi && hiColor) s.style.color = hiColor;
    s.style.display = 'inline-block'; if (ch === ' ') s.style.width = '0.26em';
    parent.appendChild(s); out.push(s);
  }
  return out;
}
// shrink a wrapped block until it fits maxH (fonts may still load: approximate, safe)
function shrink(e, size, min, maxH) {
  let s = size; e.style.fontSize = s + 'px';
  while (e.scrollHeight > maxH && s > min) { s -= 2; e.style.fontSize = s + 'px'; }
  return s;
}
// static black wave contour lines, faded in the centre
function waveGround(parent) {
  let p = '';
  for (let k = 0; k < 52; k++) {
    let d = '';
    for (let x = -40; x <= 1960; x += 30) {
      const y = -520 + k * 28 + x * 0.32 + 26 * Math.sin(x / 165 + k * 0.11);
      d += (x === -40 ? 'M' : 'L') + x + ' ' + y.toFixed(1) + ' ';
    }
    p += `<path d="${d}" fill="none" stroke="${k % 2 ? '#3A3A3A' : '#474747'}" stroke-width="2.6"/>`;
  }
  const g = svgEl(1920, 1080, p, 'background:#010102;', parent);
  g.style.webkitMaskImage = g.style.maskImage = 'radial-gradient(ellipse 38% 75% at 50% 50%, rgba(0,0,0,.15) 30%, #000 85%)';
  return g;
}
function crumple(parent, base) {
  const d = el('div', `position:absolute;inset:0;background:${base}`, parent);
  let g = '';
  for (let i = 0; i < 26; i++) {
    const x = Math.round(rnd() * 100), y = Math.round(rnd() * 100), r = 8 + Math.round(rnd() * 22);
    const dark = rnd() < 0.55;
    g += `radial-gradient(ellipse ${r}% ${Math.round(r * (0.4 + rnd()))}% at ${x}% ${y}%, ${dark ? 'rgba(0,0,0,.045)' : 'rgba(255,255,255,.5)'}, rgba(0,0,0,0) 70%),`;
  }
  const o = el('div', `position:absolute;inset:0;background:${g.slice(0, -1)}`, parent);
  return d;
}
// glitch entry (blue scanline tear), optional on any card: S.enter = "glitch"
function glitchBuild() {
  if (S.enter !== 'glitch') return;
  const box = el('div', 'position:absolute;inset:0;z-index:50;pointer-events:none');
  parts.gl = [];
  for (let f = 0; f < 3; f++) {
    const l = el('div', 'position:absolute;inset:0;display:none', box);
    for (let i = 0; i < 9; i++) {
      const y = Math.round(rnd() * 1040), h = 8 + Math.round(rnd() * 70), x = Math.round(rnd() * 900);
      const c = rnd() < 0.5 ? '#4A5FE0' : (rnd() < 0.5 ? '#38D6F0' : '#C83A6A');
      el('div', `position:absolute;left:${x}px;top:${y}px;width:${600 + Math.round(rnd() * 1100)}px;height:${h}px;background:${c};opacity:.75;mix-blend-mode:screen`, l);
    }
    parts.gl.push(l);
  }
}
function glitchFrame(t) {
  if (!parts.gl) return 1;
  const f = Math.floor(t * 30);
  parts.gl.forEach((l, i) => { l.style.display = f === i ? 'block' : 'none'; });
  return lerp(0.35, 1, seg(t, 0.1, 0.5));
}
function fitLine(e, maxW, big, small) { if (typeof fit === 'function') return fit(e, maxW, big, small); e.style.fontSize = big + 'px'; }

/* ── chapter_title ─────────────────────────────────────────────────────────────────────────────────────────────── */
function bChapter() {
  document.body.style.background = '#000';
  ground.style.background = 'linear-gradient(180deg,#000000 0%,#2a0303 100%)';
  const g = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:50% 52%');
  parts.g = g;
  const num = str(S.number);
  if (num) {
    const n = tx('div', `position:absolute;left:0;top:40px;width:1920px;text-align:center;font-family:${F.ghost};
      font-size:500px;line-height:1;color:transparent;-webkit-text-stroke:3px rgba(165,160,160,.62);padding-top:30px;`, g, num);
    n.style.webkitMaskImage = n.style.maskImage = 'linear-gradient(180deg,#000 25%,rgba(0,0,0,.35) 55%,rgba(0,0,0,0) 72%)';
    parts.num = n;
  }
  const title = str(S.title);
  const n = Math.max(1, [...title].length);
  const fs = Math.max(84, Math.min(200, 1720 / (n * 0.68)));
  const tl = el('div', `position:absolute;left:0;width:1920px;top:${540 - fs * 0.82}px;text-align:center;white-space:nowrap;
    font-family:${F.mono};font-weight:700;font-size:${fs}px;line-height:1;letter-spacing:0.08em;color:#F2F0EE;`, g);
  parts.letters = chars(tl, title);
  parts.letters.forEach(s => { s.style.opacity = 0; if (s.textContent === ' ') s.style.width = '0.6em'; });
  const order = parts.letters.map((_, i) => i);
  for (let i = order.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [order[i], order[j]] = [order[j], order[i]]; }
  parts.rank = []; order.forEach((li, r) => { parts.rank[li] = r; });
  parts.rule = el('div', `position:absolute;left:283px;top:604px;width:1355px;height:5px;background:${C.red};transform-origin:50% 50%;overflow:hidden`, g);
  parts.glint = el('div', 'position:absolute;top:0;left:0;width:220px;height:5px;background:linear-gradient(90deg,rgba(255,255,255,0),#fff,rgba(255,255,255,0))', parts.rule);
  const sub = str(S.subtitle);
  if (sub) {
    parts.sub = tx('div', `position:absolute;left:210px;width:1500px;top:676px;text-align:center;font-family:${F.type};
      font-size:78px;line-height:1.12;color:#C8282D;`, g, sub);
    shrink(parts.sub, 78, 46, 190);
  }
}
function fChapter(t) {
  const n = parts.letters.length;
  parts.letters.forEach((s, i) => {
    const a = B(0.12) + (parts.rank[i] / Math.max(1, n)) * B(0.82);
    s.style.opacity = seg(t, a, a + B(0.1));
  });
  if (parts.num) parts.num.style.opacity = 0.85 * seg(t, B(0.3), B(0.9));
  parts.rule.style.transform = `scaleX(${eo3(seg(t, B(0.8), B(1.3)))})`;
  const gp = seg(t, B(1.3), B(1.6));
  parts.glint.style.transform = `translateX(${lerp(-240, 1380, gp)}px)`;
  parts.glint.style.opacity = gp > 0 && gp < 1 ? 1 : 0;
  if (parts.sub) {
    const w = seg(t, B(0.9), B(1.3));
    parts.sub.style.webkitMaskImage = parts.sub.style.maskImage =
      `linear-gradient(90deg,#000 ${w * 120 - 20}%,rgba(0,0,0,0) ${w * 120}%)`;
  }
  const s = 1 - 0.05 * SS(t, 0, B(0.95)) + 0.14 * SS(t, B(0.95), B(2.6));
  parts.g.style.transform = `scale(${s})`;
}

/* ── quote_card ────────────────────────────────────────────────────────────────────────────────────────────────── */
function bQuote() {
  document.body.style.background = '#000';
  ground.style.background = '#000';
  const has = !!(S.cut || S.photo);
  if (S.cut) {
    // the reference: the star CUT OUT (hard edge, full colour, no box), standing at the right edge and bleeding off the
    // bottom — full figure or head-and-shoulders, whatever the photo is (2026-12-14, frames 1:18 / 1:30 / 2:20)
    const box = el('div', 'position:absolute;right:40px;bottom:0;width:820px;height:900px;transform-origin:85% 100%');
    img(S.cut, 'position:absolute;inset:0;width:100%;height:100%;object-fit:contain;object-position:100% 100%', box);
    parts.photo = box; parts.cutMove = true;
  } else if (S.photo) {
    const box = el('div', 'position:absolute;left:1300px;top:240px;width:700px;height:840px;overflow:hidden;transform-origin:70% 100%');
    img(S.photo, 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:50% 20%', box);
    parts.photo = box;
  }
  const W0 = has ? 860 : 1300;
  const q = tx('div', `position:absolute;left:115px;top:0;width:${W0}px;font-family:${F.serif};font-weight:400;
    font-size:58px;line-height:1.27;color:#E6E6E6;`, scene, '"' + str(S.quote) + '"');
  const fs = shrink(q, 58, 38, 5 * 58 * 1.27 + 6);
  const h = Math.min(q.scrollHeight, 5 * fs * 1.27 + 6);
  const top = Math.max(250, Math.round(470 - h / 2));
  q.style.top = top + 'px'; q.style.color = '#F2F2F2';
  parts.q = q;
  // the small red attribution under the quote, typed on ~1 s later ("– RINGO STARR, AARP" in the reference)
  const who = str(S.who);
  parts.who = who ? tx('div', `position:absolute;left:118px;top:${top + h + 30}px;font-family:${F.label};font-size:30px;
    letter-spacing:0.04em;color:#D0262B;white-space:nowrap`, scene, '') : null;
  parts.whoText = who ? '– ' + who.toUpperCase() : '';
}
function fQuote(t) {
  if (parts.photo && parts.cutMove) {
    const p = SS(t, 0, D);
    parts.photo.style.transform = `scale(${lerp(1.0, 1.06, p)})`;
    parts.photo.style.opacity = seg(t, 0, B(0.35));
  } else if (parts.photo) { const p = SS(t, B(0.5), B(4.5)); parts.photo.style.transform = `translateY(${lerp(120, 0, p)}px) scale(${lerp(0.8, 1.12, p)})`; }
  if (parts.q) parts.q.style.transform = `translateX(${-1.5 * t}px)`;
  parts.q.style.opacity = seg(t, 0, B(0.6));
  if (parts.who) {
    const n = Math.round(seg(t, B(0.75), B(1.45)) * [...parts.whoText].length);
    parts.who.textContent = [...parts.whoText].slice(0, n).join('');
  }
}

/* ── keyword_caption ───────────────────────────────────────────────────────────────────────────────────────────── */
function bKeyword() {
  const grid = el('div', `position:absolute;inset:0;background-image:linear-gradient(rgba(255,255,255,.10) 1px,transparent 1px),
    linear-gradient(90deg,rgba(255,255,255,.10) 1px,transparent 1px);background-size:22px 22px;`);
  grid.style.webkitMaskImage = grid.style.maskImage = 'radial-gradient(ellipse 48% 42% at 12% 92%,#000 30%,rgba(0,0,0,0) 100%)';
  parts.dim = el('div', 'position:absolute;inset:0;background:rgba(8,4,18,.45)');
  scene.insertBefore(parts.dim, scene.firstChild);
  const row = el('div', 'position:absolute;left:110px;top:800px;height:90px;display:flex;align-items:center;white-space:nowrap');
  const kw = str(S.keyword);
  if (kw) {
    // the reference (0:04 "blame broccoli", 4:00 "Consistency beats novelty."): the key word in italics inside a
    // filled red box, the rest of the line in white bold condensed type beside it
    const box = el('div', `position:relative;height:84px;display:flex;align-items:center;padding:0 18px 4px;margin-right:16px;
      overflow:hidden;background:#C4161C;box-shadow:0 3px 14px rgba(0,0,0,.35)`, row);
    tx('div', `font-family:${F.serif};font-style:italic;font-weight:600;font-size:58px;line-height:1;color:#FFECEC`, box, kw);
    parts.box = box;
  }
  const line = el('div', `font-family:${F.cond};font-weight:700;font-size:60px;line-height:1;color:#FFFFFF;
    text-shadow:0 2px 10px rgba(0,0,0,.6);white-space:nowrap`, row);
  parts.ch = chars(line, S.line);
  parts.row = row;
  // keep inside 1780 px
  requestFit(row, 1780);
}
function requestFit(row, maxW) {
  const w = row.scrollWidth; if (w > maxW) { row.style.transformOrigin = '0 50%'; row.style.transform = `scale(${maxW / w})`; }
}
function fKeyword(t) {
  let t0 = B(0.2);
  if (parts.box) {
    const p = eo3(seg(t, B(0.2), B(0.65)));
    parts.box.style.clipPath = `inset(0 ${100 - p * 100}% 0 0)`;
    t0 = B(0.7);
  }
  const p = seg(t, t0, t0 + 0.3);
  parts.ch.forEach(s => { s.style.opacity = p; });
  parts.row.style.translate = `${-4 * t}px 0`;
  if (parts.dim) parts.dim.style.background = `rgba(${Math.round(lerp(30, 0, seg(t, 0, 1)))},${Math.round(lerp(10, 0, seg(t, 0, 1)))},${Math.round(lerp(50, 0, seg(t, 0, 1)))},.45)`;
}

/* ── paper_grid_collage ────────────────────────────────────────────────────────────────────────────────────────── */
let MID = 0;
function dashedBox(w, h, parent) {
  const id = 'dm' + (MID++);
  const d = svgEl(w + 8, h + 8, `<defs><mask id="${id}" maskUnits="userSpaceOnUse" x="-10" y="-10" width="${w + 28}" height="${h + 28}">
      <rect x="4" y="4" width="${w}" height="${h}" fill="none" stroke="#fff" stroke-width="10" pathLength="1000" stroke-dasharray="0 1000" class="mk"/></mask></defs>
    <rect x="4" y="4" width="${w}" height="${h}" fill="none" stroke="#B03C3E" stroke-width="4" stroke-dasharray="15 9" mask="url(#${id})"/>`,
    'left:-4px;top:-4px;', parent);
  return d.querySelector('.mk');
}
function framed(x, y, w, h) {
  const wr = el('div', `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;transform-origin:50% 50%`);
  const inn = el('div', 'position:absolute;inset:0;overflow:hidden', wr);
  return { wr, inn };
}
function bCollage() {
  ground.style.background = C.paper;
  const pap = el('div', `position:absolute;inset:0;background:${C.paper}`);
  crumple(pap, C.paper);
  el('div', `position:absolute;inset:0;background-image:linear-gradient(rgba(58,58,58,.8) 2px,transparent 2px),
    linear-gradient(90deg,rgba(58,58,58,.8) 2px,transparent 2px);background-size:68px 68px;background-position:-2px -2px`, pap);
  const srcA = S.frame || S.ground;
  const A = framed(37, 218, 881, 642);
  if (srcA) img(srcA, 'width:100%;height:100%;object-fit:cover', A.inn); else A.inn.style.background = '#2a2a2a';
  parts.a = A.wr; parts.ma = dashedBox(881, 642, A.wr);
  const Bx = framed(1162, 172, 548, 733);
  const lb = str(S.label_b);
  if (S.photo) img(S.photo, 'width:100%;height:100%;object-fit:cover;object-position:50% 25%', Bx.inn);
  else if (lb) {
    Bx.inn.style.background = '#FBF8F2';
    const l = tx('div', `position:absolute;left:30px;right:30px;top:50%;transform:translateY(-50%);text-align:center;
      font-family:${F.type};font-size:80px;line-height:1.1;color:#B03C3E`, Bx.inn, lb);
    shrink(l, 80, 40, 640);
  } else if (srcA) img(srcA, 'width:100%;height:100%;object-fit:cover;object-position:85% 50%;filter:grayscale(1)', Bx.inn);
  else Bx.inn.style.background = '#2a2a2a';
  parts.b = Bx.wr; parts.mb = dashedBox(548, 733, Bx.wr);
  parts.tB = B(Number(S.second_at) > 0 ? Math.min(Number(S.second_at), 2.5) : 1.2);
}
function fCollage(t) {
  const pa = eo3(seg(t, 0, B(0.9)));
  parts.a.style.transform = `scale(${lerp(1.3, 1, pa)})`;
  parts.ma.setAttribute('stroke-dasharray', `${seg(t, B(0.05), B(0.9)) * 1000} 1000`);
  const pb = eo3(seg(t, parts.tB, parts.tB + B(0.5)));
  parts.b.style.opacity = t < parts.tB ? 0 : lerp(0.5, 1, pb);
  parts.b.style.transform = `translateX(${(1 - pb) * 40}px) scale(${lerp(1.2, 1, pb)})`;
  parts.mb.setAttribute('stroke-dasharray', `${seg(t, parts.tB, parts.tB + B(0.6)) * 1000} 1000`);
}

/* ── timeline_bar ──────────────────────────────────────────────────────────────────────────────────────────────── */
function bTimeline() {
  ground.style.background = '#F2F2F2';
  crumple(scene, '#F2F2F2');
  el('div', `position:absolute;inset:0;background-image:radial-gradient(circle,rgba(40,40,40,.85) 1.7px,transparent 2.3px);
    background-size:32px 32px;background-position:6px 10px`);
  const yr = parseInt(str(S.year), 10);
  const ruler = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px');
  parts.ruler = ruler;
  el('div', 'position:absolute;left:-400px;top:632px;width:2720px;height:6px;background:#0D0D0D', scene).style.zIndex = 1;
  parts.years = [];
  if (isFinite(yr)) {
    const from = isFinite(parseInt(S.from, 10)) ? parseInt(S.from, 10) : yr - 4;
    parts.shift = Math.max(-8, Math.min(12, yr - from)) * 275;
    for (let k = -12; k <= 16; k++) {
      const x = 960 + k * 275;
      el('div', `position:absolute;left:${x - 1.5}px;top:598px;width:3px;height:36px;background:#0D0D0D`, ruler);
      el('div', `position:absolute;left:${x + 137.5 - 1.5}px;top:598px;width:3px;height:36px;background:#0D0D0D`, ruler);
      const y = tx('div', `position:absolute;left:${x - 140}px;width:280px;top:662px;text-align:center;font-family:${F.geoL};
        font-weight:300;font-size:50px;line-height:1;color:#8A8A8A`, ruler, String(yr + k));
      if (k === 0) parts.act = y;
    }
  } else {
    parts.shift = 0;
    for (let k = -8; k <= 8; k++) el('div', `position:absolute;left:${960 + k * 137.5 - 1.5}px;top:598px;width:3px;height:36px;background:#0D0D0D`, ruler);
    parts.act = tx('div', `position:absolute;left:460px;width:1000px;top:662px;text-align:center;font-family:${F.geo};font-weight:400;font-size:50px;color:#111`, scene, S.year);
  }
  if (S.cut) {
    // the reference: the star's head and shoulders CUT OUT in colour, sitting on the pill (frame 5:00)
    const ph = el('div', 'position:absolute;left:760px;top:90px;width:400px;height:420px');
    img(S.cut, 'width:100%;height:100%;object-fit:contain;object-position:50% 100%', ph);
    parts.ph = ph;
  } else if (S.photo) {
    const ph = el('div', 'position:absolute;left:880px;top:118px;width:360px;height:400px;overflow:hidden');
    img(S.photo, 'width:100%;height:100%;object-fit:cover;object-position:50% 18%;filter:grayscale(1) contrast(1.08)', ph);
    ph.style.webkitMaskImage = ph.style.maskImage = 'radial-gradient(ellipse 50% 62% at 50% 40%,#000 62%,rgba(0,0,0,0) 100%)';
    parts.ph = ph;
  }
  const lab = str(S.label);
  if (lab) {
    const pill = el('div', `position:absolute;left:960px;top:484px;height:55px;border-radius:28px;background:${C.red2};
      transform-origin:50% 50%;display:flex;align-items:center;justify-content:center;padding:0 34px;white-space:nowrap;overflow:hidden;z-index:2`);
    const l = tx('div', `font-family:${F.geoB};font-weight:800;font-size:29px;letter-spacing:0.01em;color:#3A0010;text-transform:uppercase`, pill, lab);
    const w = Math.min(760, Math.max(300, pill.scrollWidth));
    pill.style.width = w + 'px'; pill.style.left = (960 - w / 2) + 'px';
    if (pill.scrollWidth > w) l.style.fontSize = Math.max(18, 31 * (w - 60) / (pill.scrollWidth - 60)) + 'px';
    parts.pill = pill; parts.pillL = l; parts.pillW = w;
  }
  parts.mk = el('div', `position:absolute;left:926px;top:771px;width:68px;height:68px;background:${C.red2};
    border-radius:4px 4px 22px 4px;transform-origin:50% 50%`);
}
function fTimeline(t) {
  const sp = SS(t, B(0.1), B(1.15));
  const v = Math.abs(SS(t + 0.02, B(0.1), B(1.15)) - SS(t - 0.02, B(0.1), B(1.15)));
  parts.ruler.style.transform = `translateX(${(1 - sp) * parts.shift}px)`;
  parts.ruler.style.filter = v > 0.005 ? `blur(${Math.min(5, v * 60)}px)` : 'none';
  if (parts.act) parts.act.style.color = sp > 0.92 ? '#111' : '#8A8A8A';
  const mp = seg(t, B(1.15), B(1.3));
  parts.mk.style.transform = `rotate(45deg) scale(${mp})`;
  if (parts.pill) {
    const p = seg(t, B(1.2), B(1.8));
    const w = p < 0.33 ? 55 * (p / 0.33) : lerp(55, parts.pillW, eo3((p - 0.33) / 0.67));
    const h = p < 0.33 ? lerp(6, 55, p / 0.33) : 55;
    parts.pill.style.transform = `scale(${w / parts.pillW},${h / 55})`;
    parts.pill.style.opacity = p > 0 ? 1 : 0;
    parts.pillL.style.opacity = seg(p, 0.6, 1);
  }
  if (parts.ph) parts.ph.style.opacity = seg(t, B(1.3), B(1.8));
}

/* ── label_chip_split ──────────────────────────────────────────────────────────────────────────────────────────── */
function chip(x, text) {
  const b = el('div', `position:absolute;left:${x}px;top:331px;width:417px;height:417px;box-sizing:border-box;
    background:rgba(0,0,0,.78);border:2px solid #D4D4D0;border-radius:6px;display:flex;align-items:center;justify-content:center`);
  const l = tx('div', `width:370px;text-align:center;font-family:${F.mono};font-weight:700;font-size:64px;line-height:1.16;
    color:#F4F4F2;text-transform:uppercase;letter-spacing:0.01em;overflow-wrap:break-word`, b, text);
  let fs = shrink(l, 64, 30, 330);
  // the longest word decides too: "WASHINGTON" and "ABSORPTION" were broken over two lines (2026-12-15)
  const pr = el('span', `position:absolute;visibility:hidden;white-space:nowrap;font-family:${F.mono};font-weight:700;text-transform:uppercase;letter-spacing:0.01em`);
  const wide = z => { pr.style.fontSize = z + 'px'; let m = 0; for (const w of str(text).split(/\s+/)) { pr.textContent = w; m = Math.max(m, pr.offsetWidth); } return m; };
  while (fs > 26 && wide(fs) > 366) fs -= 2;
  l.style.fontSize = fs + 'px'; pr.remove();
  return { b, l };
}
function bChips() {
  const fr = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;overflow:hidden');
  scene.insertBefore(fr, scene.firstChild);
  if (S.frame || S.ground) parts.fim = img(S.frame || S.ground, 'position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover;transform-origin:50% 45%', fr);
  parts.c1 = chip(272, S.left);
  parts.line = svgEl(1920, 1080, `<line x1="689" y1="540" x2="1231" y2="540" stroke="#fff" stroke-width="2.4" stroke-dasharray="8 6"/>`);
  parts.line.style.clipPath = 'inset(0 100% 0 0)';
  parts.c2 = chip(1231, S.right);
}
function fChips(t) {
  if (parts.fim) parts.fim.style.transform = `scale(${1 + 0.01 * t})`;
  const a = eo3(seg(t, B(0.13), B(0.6)));
  parts.c1.b.style.opacity = t < B(0.13) ? 0 : clamp(a * 2);
  parts.c1.b.style.transform = `translateX(${(1 - a) * 50}px)`;
  const lp = seg(t, B(0.6), B(0.9));
  parts.line.style.clipPath = `inset(0 ${100 - lerp(35.9, 64.1, lp)}% 0 0)`;
  parts.line.style.opacity = lp > 0 ? 1 : 0;
  const b = eo3(seg(t, B(0.85), B(1.25)));
  parts.c2.b.style.opacity = b;
  parts.c2.b.style.transform = `translateX(${(1 - b) * 60}px)`;
  parts.c2.l.style.filter = b < 1 ? `blur(${(1 - b) * 9}px)` : 'none';
}

/* ── wave_line_ground (non-16:9 source on the wave ground) ─────────────────────────────────────────────────────── */
function bWave() {
  ground.style.background = '#050505';
  let p = '';
  for (let k = -4; k < 140; k++) {
    let d = '';
    for (let x = -200; x <= 2120; x += 20) {
      const y = k * 24 + 42 * Math.sin((x / 360) * Math.PI * 2);
      d += (x === -200 ? 'M' : 'L') + x + ' ' + y.toFixed(1) + ' ';
    }
    p += `<path d="${d}" fill="none" stroke="#9a9a9a" stroke-width="2.4"/>`;
  }
  parts.wv = svgEl(1920, 1080, p, 'opacity:.4;');
  parts.wv.style.webkitMaskImage = parts.wv.style.maskImage = 'linear-gradient(90deg,#000 0%,rgba(0,0,0,.35) 40%,rgba(0,0,0,.35) 60%,#000 100%)';
  const asp = str(S.aspect) || '4:3';
  const w = asp === '9:16' ? 608 : asp === 'portrait' ? 720 : asp === '1:1' ? 900 : 900;
  const box = el('div', `position:absolute;left:${960 - w / 2}px;top:0;width:${w}px;height:1080px;overflow:hidden;background:#000`);
  const src = S.frame || S.ground;
  if (src) parts.im = img(src, 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transform-origin:50% 45%', box);
}
function fWave(t) {
  if (parts.im) parts.im.style.transform = `scale(${1 + 0.012 * t})`;
  if (parts.wv) parts.wv.firstChild.style.transform = `translateX(${-(t * 30) % 360}px)`;
}

/* ── blur_fill_band ────────────────────────────────────────────────────────────────────────────────────────────── */
function bBand() {
  const h = str(S.band) === 'wide' ? 600 : str(S.band) === 'tall' ? 900 : 760;
  const box = el('div', `position:absolute;left:0;top:${540 - h / 2}px;width:1920px;height:${h}px;overflow:hidden`);
  const src = S.frame || S.ground;
  if (src) parts.im = img(src, 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transform-origin:50% 50%', box);
}
function fBand(t) { if (parts.im) parts.im.style.transform = `scale(${1 + 0.008 * t})`; }

/* ── bullet_list ───────────────────────────────────────────────────────────────────────────────────────────────── */
function bBullets() {
  const items = arr(S.items).slice(0, 4);
  parts.items = [];
  if (str(S.layout) === 'panel' && S.frame) {
    parts.panel = true;
    const ph = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px');
    img(S.frame, 'width:100%;height:100%;object-fit:cover', ph);
    parts.ph = ph;
    const pn = el('div', `position:absolute;left:1018px;top:0;width:902px;height:1080px;background:#111111;border-left:4px solid #F2F2F2;
      background-image:linear-gradient(rgba(255,255,255,.045) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.045) 1px,transparent 1px);background-size:40px 40px`);
    parts.pn = pn;
    const ti = str(S.title);
    const col = el('div', 'position:absolute;left:56px;top:0;width:780px', pn);
    if (ti) { const T = tx('div', `font-family:${F.type};font-size:100px;line-height:1.02;color:#F4F4F4;text-shadow:0 0 7px rgba(255,255,255,.55);margin-bottom:34px`, col, ti); shrink(T, 100, 56, 220); parts.T = T; }
    items.forEach(s => {
      const r = el('div', `position:relative;padding-left:22px;font-family:${F.serif};font-size:58px;line-height:1.24;color:#EEE;margin-bottom:6px`, col);
      el('div', `position:absolute;left:0;top:14px;width:7px;height:7px;background:${C.red}`, r);
      r.appendChild(document.createTextNode(s));
      parts.items.push({ r });
    });
    col.style.top = Math.max(80, 540 - col.scrollHeight / 2) + 'px';
    return;
  }
  ground.style.background = '#0E0E0E';
  const dk = el('div', 'position:absolute;inset:0;background:#0E0E0E');
  if (S.frame) { const st = img(S.frame, 'position:absolute;inset:0;width:1920px;height:1080px;object-fit:cover;opacity:.06;filter:grayscale(1)', dk); }
  const n = items.length;
  items.forEach((s, i) => {
    const y = 540 + (i - (n - 1) / 2) * 120;
    const d = el('div', `position:absolute;left:500px;top:${y - 10}px;width:20px;height:20px;border-radius:50%;background:#C0392B`);
    const l = tx('div', `position:absolute;left:550px;top:${y - 40}px;height:80px;line-height:80px;white-space:nowrap;font-family:${F.serif};
      font-weight:400;font-size:64px;color:#FFFFFF`, scene, s);
    if (l.scrollWidth > 1300) { l.style.transformOrigin = '0 50%'; l.style.transform = `scale(${1300 / l.scrollWidth})`; }
    parts.items.push({ d, l });
  });
}
function fBullets(t) {
  if (parts.panel) {
    const p = eo3(seg(t, 0, B(0.6)));
    parts.pn.style.transform = `translateX(${(1 - p) * 902}px)`;
    parts.ph.style.transform = `translateX(${-451 * p}px)`;
    if (parts.T) parts.T.style.opacity = seg(t, B(0.45), B(0.75));
    parts.items.forEach((o, i) => { o.r.style.opacity = seg(t, B(0.8 + i * 0.3), B(1.0 + i * 0.3)); });
    return;
  }
  parts.items.forEach((o, i) => {
    const a = B(0.3 + i * 0.5), p = seg(t, a, a + 0.25);
    const op = p * lerp(0.45, 0.85, seg(t, a + 0.25, a + 1.0));
    o.d.style.opacity = p; o.l.style.opacity = op;
    const ty = `translateY(${(1 - eo3(p)) * 8}px)`;
    o.d.style.transform = ty;
    o.l.style.transform = (o.l.style.transform || '').replace(/translateY\([^)]*\)/, '') + ' ' + ty;
  });
}

/* ── pill_list ─────────────────────────────────────────────────────────────────────────────────────────────────────
   the boss's steps list (2026-12-15): black frame, glowing dark pills stacked in the centre — a red ring with the
   two-digit number, a red icon, the step in white Oswald. Each pill opens on the second its step is spoken
   (S.item_at, kits.py item_sync_types). The whole stack is one size, measured: a long step never wraps or is cut. */
function bPills() {
  document.body.style.background = '#000';
  ground.style.background = '#000'; ground.style.backgroundImage = 'none';
  const items = arr(S.items).slice(0, 6), n = Math.max(1, items.length);
  const ic = Array.isArray(S.icon_paths) ? S.icon_paths : [];
  const ph = n <= 3 ? 158 : n === 4 ? 144 : n === 5 ? 130 : 116, gap = Math.round(ph * 0.17);
  const ring = ph - 28, ico = Math.round(ph * 0.42), tX = 14 + ring + 24 + Math.round(ico * 1.25) + 30;
  const wrap = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px');
  parts.wrap = wrap; parts.pills = [];
  // one font size for every pill, from the widest step (the room: 1600 px of the frame)
  const probe = el('div', `position:absolute;left:-9999px;top:0;white-space:nowrap;font-family:${F.cond};font-weight:700`);
  let fs = Math.round(ph * 0.43), wide = 0;
  const widest = z => { probe.style.fontSize = z + 'px'; let m = 0; for (const s of items) { probe.textContent = s; m = Math.max(m, probe.offsetWidth); } return m; };
  while ((wide = widest(fs)) > 1600 - tX - 70 && fs > 30) fs -= 2;
  probe.remove();
  const pw = Math.max(Math.round(ph * 6.3), tX + wide + 70), x0 = Math.round(960 - pw / 2);
  const top = Math.round(540 - (n * ph + (n - 1) * gap) / 2);
  const names = arr(S.icons);
  items.forEach((s, i) => {
    // the empty slot that waits for its step: the frame is never one lonely pill on black
    const slot = el('div', `position:absolute;left:${x0}px;top:${top + i * (ph + gap)}px;width:${pw}px;height:${ph}px;border-radius:${ph / 2}px;
      border:2px solid rgba(255,255,255,.26);background:rgba(255,255,255,.05)`, wrap);
    tx('div', `position:absolute;left:12px;top:12px;width:${ring}px;height:${ring}px;border-radius:50%;border:${Math.round(ph * 0.045)}px solid rgba(255,42,54,.5);
      display:flex;align-items:center;justify-content:center;font-family:${F.cond};font-weight:700;font-size:${Math.round(ph * 0.31)}px;line-height:1;color:rgba(255,255,255,.5)`, slot, String(i + 1).padStart(2, '0'));
    const row = el('div', `position:absolute;left:${x0}px;top:${top + i * (ph + gap)}px;width:${pw}px;height:${ph}px`, wrap);
    const halo = el('div', `position:absolute;left:${-ph * 0.75}px;top:${-ph * 0.75}px;width:${ph * 2.5}px;height:${ph * 2.5}px;
      background:radial-gradient(circle,rgba(255,30,44,.42) 0%,rgba(255,30,44,.16) 34%,rgba(255,30,44,0) 68%)`, row);
    const cap = el('div', `position:absolute;left:0;top:0;height:${ph}px;width:${pw}px;border-radius:${ph / 2}px;overflow:hidden;
      border:2px solid rgba(255,255,255,.27);background:linear-gradient(180deg,#262626 0%,#131313 42%,#050505 100%)`, row);
    const inner = el('div', `position:absolute;left:-2px;top:-2px;width:${pw}px;height:${ph}px`, cap);
    el('div', `position:absolute;inset:0;background:linear-gradient(90deg,rgba(120,0,8,.5) 0%,rgba(60,0,4,.18) 16%,rgba(0,0,0,0) 34%)`, inner);
    const shine = el('div', `position:absolute;top:0;width:${ph * 2.2}px;height:${ph}px;transform:skewX(-20deg);
      background:linear-gradient(90deg,rgba(255,255,255,0),rgba(255,255,255,.16),rgba(255,255,255,0))`, inner);
    const r = ring / 2 - 6, C2 = 2 * Math.PI * r;
    const rg = el('div', `position:absolute;left:14px;top:14px;width:${ring}px;height:${ring}px`, inner);
    rg.innerHTML = `<svg width="${ring}" height="${ring}" viewBox="0 0 ${ring} ${ring}" style="overflow:visible;display:block">
      <circle cx="${ring / 2}" cy="${ring / 2}" r="${r}" fill="#0B0B0B"/>
      <circle class="arc" cx="${ring / 2}" cy="${ring / 2}" r="${r}" fill="none" stroke="#FF2A36" stroke-width="${Math.round(ph * 0.062)}"
        stroke-dasharray="${C2}" stroke-dashoffset="${C2}" transform="rotate(-90 ${ring / 2} ${ring / 2})" style="filter:drop-shadow(0 0 9px rgba(255,42,54,.75))"/></svg>`;
    const num = tx('div', `position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-family:${F.cond};
      font-weight:700;font-size:${Math.round(ph * 0.31)}px;line-height:1;color:#FFF;text-shadow:0 0 10px rgba(255,255,255,.45)`, rg, String(i + 1).padStart(2, '0'));
    const ib = el('div', `position:absolute;left:${14 + ring + 24}px;top:${(ph - ico) / 2}px;width:${Math.round(ico * 1.25)}px;height:${ico}px;
      display:flex;align-items:center;justify-content:center;filter:drop-shadow(0 0 9px rgba(255,42,54,.6))`, inner);
    const p = ic[i];
    if (p && p.d) ib.innerHTML = `<svg viewBox="${p.vb || '0 0 512 512'}" width="${Math.round(ico * 1.25)}" height="${ico}" style="display:block;overflow:visible"><path d="${p.d}" fill="#FF2A36"${/^(check|plus|xmark|minus)?$/.test(names[i] || '') ? ' stroke="#FF2A36" stroke-width="46" stroke-linejoin="round"' : ''}/></svg>`;
    const T = tx('div', `position:absolute;left:${tX}px;top:0;height:${ph}px;line-height:${ph - 4}px;white-space:nowrap;font-family:${F.cond};
      font-weight:700;font-size:${fs}px;color:#FFFFFF;text-shadow:0 0 12px rgba(255,255,255,.38),0 2px 3px rgba(0,0,0,.8)`, inner, s);
    parts.pills.push({ row, slot, halo, cap, shine, rg, arc: rg.querySelector('.arc'), C2, num, ib, T });
  });
  // the seconds the pills open: on their words when heard, else evenly; never so late that the last is not read
  const said = Array.isArray(S.item_at) && S.item_at.length >= n ? S.item_at.map(Number) : null;
  const end = Math.max(0.6, D - 1.7), step = Math.min(0.95, (end - 0.25) / Math.max(1, n - 1));
  let at = items.map((_, i) => said ? said[i] : 0.25 + i * step);
  if (n > 1 && at[n - 1] > end) at = at.map(a => 0.1 + (a - at[0]) * (end - 0.1) / Math.max(0.1, at[n - 1] - at[0]));
  parts.at = at; parts.ph = ph; parts.pw = pw;
}
function fPills(t) {
  const { ph, pw, at } = parts;
  parts.pills.forEach((o, i) => {
    const a = at[i], u = t - a;
    // there from the first frame: the timeline may bring the list early and hold that frame (3 s of black, 2026-12-15)
    const gi = eo3(seg(t, 0, 0.45 + i * 0.07));
    o.slot.style.opacity = lerp(0.8, 1, gi) * (1 - seg(u, 0.1, 0.5)); o.slot.style.transform = `translateX(${(1 - gi) * -30}px)`;
    o.row.style.visibility = u < 0 ? 'hidden' : 'visible';
    if (u < 0) return;
    const pop = seg(u, 0, 0.3), open = eo5(seg(u, 0.14, 0.72));
    o.cap.style.width = lerp(ph, pw, open) + 'px';
    o.row.style.opacity = clamp(u / 0.12);
    o.rg.style.transform = `scale(${lerp(0.4, 1, eback(pop))})`;
    o.arc.setAttribute('stroke-dashoffset', String(o.C2 * (1 - eio3(seg(u, 0.04, 0.5)))));
    const ip = seg(u, 0.3, 0.62);
    o.ib.style.opacity = clamp(ip * 3); o.ib.style.transform = `scale(${lerp(0.2, 1, eback(ip))}) rotate(${(1 - eo3(ip)) * -35}deg)`;
    const tp = eo3(seg(u, 0.36, 0.78));
    o.T.style.opacity = tp; o.T.style.clipPath = `inset(-20px ${(1 - tp) * 100}% -20px 0)`;
    o.shine.style.left = lerp(-ph * 2.6, pw + ph, seg(u, 0.5, 1.25)) + 'px';
    // the newest pill burns brightest, then settles into a slow breath
    const hot = 1 - eo3(seg(u, 0.25, 1.5)), br = 0.5 + 0.08 * Math.sin(t * 2.1 + i * 0.9);
    o.halo.style.opacity = clamp(u / 0.18) * Math.min(1, br + hot * 0.5);
    o.cap.style.boxShadow = hot > 0.01 ? `0 0 ${Math.round(34 * hot)}px rgba(255,42,54,${(0.5 * hot).toFixed(2)})` : 'none';
  });
}

/* ── red_number_tiles ──────────────────────────────────────────────────────────────────────────────────────────── */
function bTiles() {
  document.body.style.background = '#000';
  ground.style.background = '#F9F4F1';
  svgEl(1920, 1080, `<path d="M-100 880 C 520 860, 760 760, 980 520 S 1400 120, 2050 110" fill="none" stroke="#F0EBE6" stroke-width="250" stroke-linecap="round"/>`);
  const items = arr(S.items).slice(0, 3);
  const n = Math.max(1, items.length);
  const L3 = [
    { x: 958, rot: 0, tx: 1000, ty: 170, tw: 640, below: false, hook: 'M792 437 Q700 436 702 340' },
    { x: 1432, rot: -2, tx: 1525, ty: 725, tw: 660, below: true, hook: 'M1588 590 Q1700 584 1703 688' },
    { x: 455, rot: 2.5, tx: 388, ty: 730, tw: 640, below: true, hook: 'M288 576 Q178 562 180 684' },
  ];
  const L2 = [
    // two captions 880 px apart, 620 wide each: they never meet (2026-12-14: 700-wide captions 520 px apart overlapped)
    { x: 700, rot: 1.5, tx: 520, ty: 730, tw: 620, below: true, hook: 'M540 576 Q430 562 432 684' },
    { x: 1220, rot: -1.5, tx: 1400, ty: 730, tw: 620, below: true, hook: 'M1380 590 Q1490 584 1492 688' },
  ];
  const lay = n === 3 ? L3 : n === 2 ? L2 : [L3[0]];
  parts.tiles = [];
  const hooks = svgEl(1920, 1080, lay.map((o, i) => `<path class="hk${i}" d="${o.hook}" fill="none" stroke="#E0252B" stroke-width="6.5" stroke-linecap="round" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1"/>`).join(''));
  items.forEach((s, i) => {
    const o = lay[i];
    const wr = el('div', `position:absolute;left:${o.x - 145}px;top:${535 - 140}px;width:290px;height:268px;transform-origin:50% 60%`);
    el('div', 'position:absolute;left:0;top:28px;width:290px;height:240px;border-radius:24px;background:#890B0D', wr);
    const face = el('div', `position:absolute;left:0;top:0;width:290px;height:240px;border-radius:24px;
      background:linear-gradient(180deg,#F0403E 0%,#EC3634 60%,#DD2C2B 100%);box-shadow:inset 0 -6px 10px rgba(120,0,0,.25);
      display:flex;align-items:center;justify-content:center`, wr);
    tx('div', `font-family:${F.cond};font-weight:700;font-size:172px;line-height:1;color:#FFFFFF;
      text-shadow:0 0 6px rgba(255,255,255,.9),0 0 18px rgba(255,255,255,.55);margin-top:-8px`, face, String(i + 1).padStart(2, '0'));
    const T = el('div', `position:absolute;left:${o.tx - o.tw / 2}px;width:${o.tw}px;text-align:center;font-family:${F.cond};
      font-weight:700;font-size:66px;line-height:1.14;color:#373531;`);
    const cs = chars(T, s, '#EC3634');
    cs.forEach(c => { c.style.display = 'inline'; c.style.width = ''; });
    shrink(T, 66, 40, 170);
    const h = Math.min(T.scrollHeight, 170);
    T.style.top = (o.below ? o.ty : o.ty + 150 - h) + 'px';
    parts.tiles.push({ wr, rot: o.rot, cs, hk: hooks.querySelector('.hk' + i) });
  });
  parts.order = n === 3 ? [0, 0.5, 1.0] : n === 2 ? [0, 0.5] : [0];
}
function fTiles(t) {
  parts.tiles.forEach((o, i) => {
    const a = B(0.2 + parts.order[i]);
    const p1 = seg(t, a, a + 0.2), p2 = seg(t, a + 0.2, a + 0.4);
    const s = t < a ? 0.4 : p1 < 1 ? lerp(0.4, 1.1, eo3(p1)) : lerp(1.1, 1, eio3(p2));
    const r = eo3(seg(t, a, a + 0.45));
    o.wr.style.opacity = clamp(p1 * 3);
    o.wr.style.transform = `translateY(${(1 - r) * 30}px) rotate(${o.rot}deg) scale(${s})`;
    const tt = a + 0.3, cps = 60 / Math.max(K, 0.6);
    o.cs.forEach((c, j) => { c.style.opacity = t >= tt + j / cps ? 1 : 0; });
    if (o.hk) o.hk.setAttribute('stroke-dashoffset', String(1 - eo3(seg(t, a + 0.25, a + 0.75))));
  });
}

/* ── numbered_tile_carousel ────────────────────────────────────────────────────────────────────────────────────── */
function bCarousel() {
  document.body.style.background = '#000';
  ground.style.background = '#000';
  let p = '';
  const bend = (dx, dy) => [960 + dx * (1 - 0.07 * (dy / 560) ** 2), 540 + dy * (1 - 0.1 * (dx / 980) ** 2)];
  for (let gx = -12; gx <= 12; gx++) {
    let d = ''; for (let gy = -700; gy <= 700; gy += 50) { const q = bend(gx * 105, gy); d += (gy === -700 ? 'M' : 'L') + q[0].toFixed(1) + ' ' + q[1].toFixed(1) + ' '; }
    p += `<path d="${d}"/>`;
  }
  for (let gy = -7; gy <= 7; gy++) {
    let d = ''; for (let gx = -1300; gx <= 1300; gx += 50) { const q = bend(gx, gy * 105 + 20); d += (gx === -1300 ? 'M' : 'L') + q[0].toFixed(1) + ' ' + q[1].toFixed(1) + ' '; }
    p += `<path d="${d}"/>`;
  }
  parts.grid = svgEl(1920, 1080, `<g fill="none" stroke="rgba(255,255,255,.45)" stroke-width="2.2">${p}</g>`);
  el('div', 'position:absolute;inset:0;background:radial-gradient(ellipse 62% 60% at 50% 50%,rgba(0,0,0,0) 35%,rgba(0,0,0,.92) 100%)');
  const items = arr(S.items).slice(0, 6);
  const n = Math.max(1, items.length);
  parts.n = n;
  const world = el('div', 'position:absolute;left:0;top:0;width:0;height:0');
  parts.world = world; parts.cards = [];
  (items.length ? items : ['']).forEach((s, i) => {
    const c = el('div', `position:absolute;left:${i * 870 - 404}px;top:-235px;width:808px;height:470px;box-sizing:border-box;
      background:#FFFFFF;border:20px solid #D32D2D;display:flex;align-items:center;justify-content:center`, world);
    const pics = Array.isArray(S.item_photos) ? S.item_photos : [];
    if (pics[i]) {
      // the reference: each card is a product photo of the item on white, no words (frames 0:23-0:31)
      img(pics[i], 'position:absolute;left:24px;top:18px;width:720px;height:394px;object-fit:contain;object-position:50% 55%', c);
    } else {
      const l = tx('div', `font-family:${F.cond};font-weight:700;font-size:110px;line-height:1.05;color:#1C1A1A;text-align:center;width:700px`, c, s);
      shrink(l, 110, 48, 380);
    }
    tx('div', `position:absolute;left:50%;bottom:-74px;transform:translateX(-50%);background:#B41C1B;padding:2px 14px 4px;
      font-family:${F.cond};font-weight:700;font-size:52px;line-height:1.05;color:#fff`, c, '#' + (i + 1));
    parts.cards.push(c);
  });
}
function fCarousel(t) {
  const last = (parts.n - 1) * 870;
  const t1 = B(1.6), t2 = Math.max(t1 + 0.5, D - B(1.4)), t3 = D - 0.15;
  const cx = lerp(last, 0, eio3(seg(t, t1, t2)));
  const s = lerp(1.35, 1, SS(t, 0, B(1.07))) * lerp(1, 2.6, SS(t, t2, t3));
  parts.world.style.transform = `translate(960px,540px) scale(${s}) translateX(${-cx}px)`;
  const v = Math.abs(eio3(seg(t + 0.02, t1, t2)) - eio3(seg(t - 0.02, t1, t2))) * Math.max(last, 1);
  parts.cards.forEach((c, i) => {
    const dist = Math.abs(i * 870 - cx) / 870;
    const b = Math.min(8, dist * 7) + Math.min(6, v / 12);
    c.style.filter = b > 0.3 ? `blur(${b.toFixed(1)}px)` : 'none';
  });
  parts.grid.style.transform = `translateX(${(cx * 0.3) % 105}px) scale(${s > 1 ? 1 + (s - 1) * 0.4 : 1})`;
}

/* ── dispatch ──────────────────────────────────────────────────────────────────────────────────────────────────── */
const DIP = { chapter_title: 1, quote_card: 1, red_number_tiles: 1, pill_list: 1, paper_grid_collage: 0, timeline_bar: 0 };
const TYPES = {
  chapter_title: [bChapter, fChapter], quote_card: [bQuote, fQuote], keyword_caption: [bKeyword, fKeyword],
  paper_grid_collage: [bCollage, fCollage], timeline_bar: [bTimeline, fTimeline], label_chip_split: [bChips, fChips],
  wave_line_ground: [bWave, fWave], blur_fill_band: [bBand, fBand], bullet_list: [bBullets, fBullets],
  red_number_tiles: [bTiles, fTiles], pill_list: [bPills, fPills], numbered_tile_carousel: [bCarousel, fCarousel],
};
// The engine's own chapter card (cinema, look.cinema.chapter_cards; kit.json "types" has "chapter") arrives as
// {type: "chapter", n, kicker, title}: the "## " heading of the script. "Number one: Eggs — Fresh From Her Own Hens"
// (or "Food number one. Eggs") becomes the reference's card — hollow numeral 1, typed "Eggs", red subtitle (2026-12-14).
const WORDNUM = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11,
  twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19, twenty: 20 };
function asChapter() {
  let head = str(S.title).replace(/^#+\s*/, ''), num = '', sub = str(S.subtitle);
  const m = head.match(/^(?:rule|step|tip|(?:[A-Za-z]+\s+)?number)\s+([A-Za-z]+|\d+)\s*[:.,\-–—]?\s*(.*)$/i);
  if (m) { num = /^\d+$/.test(m[1]) ? m[1] : String(WORDNUM[m[1].toLowerCase()] || ''); head = m[2] || head; }
  if (!num) {
    const k = str(S.kicker).match(/(\d+)|\b([A-Za-z]+)\s*$/);
    if (k) num = k[1] || String(WORDNUM[(k[2] || '').toLowerCase()] || '');
  }
  const parts2 = head.split(/\s+[–—|]\s+|\s+-\s+/);
  if (parts2.length > 1 && !sub) { head = parts2[0]; sub = parts2.slice(1).join(' '); }
  S.title = head.replace(/[.\s]+$/, ''); S.subtitle = sub; S.number = num || str(S.n);
  S.type = 'chapter_title';
}
function build() {
  if (S.type === 'chapter') asChapter();
  const k = TYPES[S.type] || TYPES.chapter_title;
  vig.style.display = 'none';
  k[0]();
  glitchBuild();
  window.__wait = Promise.all(IMGS.map(i => (i.decode ? i.decode().catch(() => {}) : Promise.resolve())));
}
function frame(t) {
  const k = TYPES[S.type] || TYPES.chapter_title;
  k[1](t);
  let o = glitchFrame(t);
  if (DIP[S.type]) o *= (S.type === 'pill_list' ? 1 : clamp(t / 0.33)) * (1 - seg(t, OUT, D));
  scene.style.opacity = o;
  if (DIP[S.type]) ground.style.opacity = clamp(t / 0.33) * (1 - seg(t, OUT, D));
}

