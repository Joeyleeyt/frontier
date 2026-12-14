/* gen_how_leicester_city_b203 — LETTERBOX CAPTION SLAM (learned)
   Film: "How Leicester City Won the Premier League at 5000-1" (2015-16, Leicester · King Power Stadium · London).

   LEARNED, not invented: rebuilt from the edit grammar of a viral football documentary. Technique only, no branding.

   The grammar: real stadium footage and real photos carry the film, and the TYPE is the device. Heavy condensed
   uppercase labels live on hard black bars, yellow slabs and black ribbons, arriving with a mechanical cut-scale snap
   (one frame oversized, then 1.0 — never a drift, never a bounce) and leaving with a cut or a short wipe. Stats are
   big yellow numbers on a dark ribbon, years are stamped slabs, a red ring marks one exact subject for a beat.

   Types (one per signature of the spec, plus a title / chapter card):
     title           black card, single white flash, kinetic Anton stack slammed line by line + yellow slab
     stat_ribbon     the Odds Ribbon: yellow number slammed into a cut black ribbon over blurred footage
     age_pair        two panels side by side (photo | footage), yellow age slabs flush bottom-left, red era chevron
     club_band       full-frame photo, black band wiping in, a yellow crest-shield slot + club name, red rule
     ledger_stamp    archive photo, yellow-outlined ledger box with the year, a typewritten place line, dust + light leak
     quote_word_fil  interview frame, speaker bar, the quote filling yellow word by word, cut at the end of the phrase
     pulse_ring      sharp footage, a red arrow slides 60 px, a red ring snaps on, pulses twice, clears
     huddle_card     letterboxed group photo sliding 40 px, a left-aligned label wiped in with the accent word yellow
     letterbox_slam  cinemascope window on the footage, a two-line yellow Anton stamp in the bar, 1-frame chroma flash

   Every text comes from S; every animated property is a function of t; everything above y = 940. */

const C = {
  ground: P.ground || '#0B0B0D', ink: P.ink || '#FFFFFF', acc: P.accent || '#FFEA00',
  red: P.accent2 || '#E50914', muted: P.muted || '#8A8F98', black: P.black || '#000000',
};
const FH = "'LCS Hero','Anton',Impact,'Arial Narrow',sans-serif";
const FL = "'LCS Label','Barlow Condensed','Arial Narrow',sans-serif";
const FM = "'LCS Mono','Courier Prime','Courier New',monospace";
const NOM = { title: 3.6, stat_ribbon: 3.0, age_pair: 4.0, club_band: 3.0, ledger_stamp: 3.0, quote_word_fil: 4.0,
              pulse_ring: 2.5, huddle_card: 3.5, letterbox_slam: 3.4 };
const TYPE = NOM[S.type] ? S.type : 'title';
const K = Math.min(1, (D || NOM[TYPE]) / NOM[TYPE]);   // a scene cut short plays its beats faster, never skips them
const B = s => s * K;
const FR = 1 / 30;                                         // one frame
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };   // smoothstep (peak 1.5x): every move of the frame
const SS = (t, a, b) => SM(seg(t, a, b));
const str = s => String(s == null ? '' : s).trim();
function up(s) {
  const v = str(s);
  try { return v.toLocaleUpperCase(S.lang || undefined); } catch (e) { return v.toUpperCase(); }
}
const arr = v => Array.isArray(v) ? v.filter(x => x != null && str(x) !== '')
                                  : (v == null || str(v) === '' ? [] : [v]);
const num = (v, d) => { if (v == null || v === '') return d; const n = Number(v); return isFinite(n) ? n : d; };

// hard outline for HTML text (16 directions), used where the type sits on footage
function outline(px, col) {
  col = col || '#000';
  const o = [];
  for (let i = 0; i < 16; i++) {
    const a = i / 16 * Math.PI * 2;
    o.push(`${(Math.cos(a) * px).toFixed(1)}px ${(Math.sin(a) * px).toFixed(1)}px 0 ${col}`);
  }
  return o.join(',');
}
function el(tag, css, parent, txt) {
  const e = document.createElement(tag);
  if (css) e.style.cssText = css;
  if (txt != null) e.textContent = txt;
  (parent || scene).appendChild(e);
  return e;
}
function svgIn(e, w, h, inner) {
  e.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="overflow:visible;display:block">${inner}</svg>`;
  return e;
}
function hsh(n, m) {                                       // seeded, deterministic
  let h = (Math.imul(n | 0, 374761393) + Math.imul(m | 0, 668265263) + Math.imul((S.seed || 7) | 0, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

// ── media + fitting ─────────────────────────────────────────────────────────────────────────────────────────────────
const WAIT = [], FITS = [];
function loadImg(src) {
  return new Promise(res => {
    if (!src) return res();
    const i = new Image();
    i.onload = () => { if (i.decode) i.decode().then(res, res); else res(); };
    i.onerror = () => res();
    i.src = src;
  });
}
function media(parent, src, css, pos) {
  WAIT.push(loadImg(src));
  return el('div', `position:absolute;background-image:url("${src}");background-size:cover;
    background-position:${pos || 'center 35%'};background-repeat:no-repeat;${css || ''}`, parent);
}
// shrink one nowrap line (width:max-content) until it fits; re-run once the fonts are loaded
function fitTo(e, maxW, big, small) {
  const run = () => {
    let s = big, g = 0;
    e.style.fontSize = s + 'px';
    while (Math.max(e.scrollWidth, e.offsetWidth) > maxW && s > small && g++ < 90) {
      s = Math.max(small, s - 2); e.style.fontSize = s + 'px';
    }
    return s;
  };
  FITS.push(run);
  return run();
}
// shrink a wrapping block until it fits a box
function fitBox(e, maxW, maxH, big, small) {
  const run = () => {
    let s = big, g = 0;
    e.style.fontSize = s + 'px';
    while ((e.scrollWidth > maxW + 1 || e.scrollHeight > maxH + 1) && s > small && g++ < 90) {
      s = Math.max(small, s - 2); e.style.fontSize = s + 'px';
    }
  };
  FITS.push(run); run();
}
function finish() {
  const fl = [];
  try {
    if (document.fonts && document.fonts.load) {
      fl.push(document.fonts.load('400 100px "LCS Hero"'), document.fonts.load('600 40px "LCS Label"'),
              document.fonts.load('400 18px "LCS Mono"'));
    }
  } catch (e) { /* no font API: fall back to the first fit */ }
  const fontsDone = Promise.all(fl.map(p => Promise.resolve(p).catch(() => null)))
    .then(() => (document.fonts && document.fonts.ready) ? document.fonts.ready : null)
    .catch(() => null)
    .then(() => { FITS.forEach(f => { try { f(); } catch (e) { /* keep going */ } }); });
  window.__wait = Promise.all(WAIT.concat([fontsDone]));
}

// ── grounds ─────────────────────────────────────────────────────────────────────────────────────────────────────────
function setCard() {
  ground.style.backgroundImage = 'none';
  ground.style.background = C.ground;
  vig.style.display = 'none';
}
function fullBg(src) {                                     // the real footage / photo, sharp, at full frame
  setCard();
  if (!src) return null;
  return media(scene, src, 'left:0;top:0;width:1920px;height:1080px;transform-origin:50% 42%;filter:saturate(1.05) contrast(1.03)');
}
function addGrain(o) { try { grain(o); } catch (e) { /* optional */ } }
function credit() {
  const c = str(S.credit);
  if (!c || TYPE === 'title') return;
  parts.credit = el('div', `position:absolute;right:28px;top:20px;white-space:nowrap;max-width:760px;overflow:hidden;
    text-overflow:ellipsis;text-align:right;font:400 14px/1 ${FM};letter-spacing:.04em;color:${C.muted};opacity:.85`, scene, c);
}

// ── motion vocabulary ───────────────────────────────────────────────────────────────────────────────────────────────
// the slam: one frame oversized, then exactly 1.0 — a hard cut-scale, no settle curve, no bounce
function slam(e, t, t0, from, base) {
  base = base || '';
  if (t < t0) { e.style.opacity = 0; return; }
  e.style.opacity = 1;
  e.style.transform = base + (t < t0 + FR ? ` scale(${from || 1.12})` : ' scale(1)');
}
const exitP = t => eio3(seg(t, OUT, OUT + 0.3));

// ═══ BUILD ═══════════════════════════════════════════════════════════════════════════════════════════════════════════
const BUILD = {
  // ── title / chapter card ──────────────────────────────────────────────────────────────────────────────────────────
  title() {
    setCard();
    ground.style.background = `radial-gradient(ellipse 62% 56% at 50% 44%, #18171B 0%, ${C.ground} 72%)`;
    parts.sweep = el('div', `position:absolute;left:0;top:0;width:700px;height:1080px;
      background:linear-gradient(100deg,rgba(255,234,0,0) 0%,rgba(255,234,0,.055) 50%,rgba(255,234,0,0) 100%)`);
    parts.col = el('div', 'position:absolute;left:0;top:60px;width:1920px;height:840px;display:flex;flex-direction:column;align-items:center;justify-content:center');
    const slab = str(S.slab || S.kicker || S.chapter || '');
    if (slab) {
      parts.slab = el('div', `white-space:nowrap;width:max-content;font:600 40px/1 ${FL};letter-spacing:.14em;color:${C.ground};
        background:${C.acc};padding:12px 26px 10px;margin-bottom:28px;opacity:0;transform-origin:50% 50%`, parts.col, up(slab));
      fitTo(parts.slab, 1400, 40, 22);
    }
    let L = arr(S.lines).slice(0, 3);
    if (!L.length) L = arr(S.title || S.value || S.label || S.subject).slice(0, 1);
    const n = L.length || 1;
    const big = n === 1 ? 300 : n === 2 ? 250 : 200;
    const al = Math.round(num(S.accent_line, n - 1));
    parts.ls = L.map((s, i) => {
      const hot = i === al;
      const e = el('div', `white-space:nowrap;width:max-content;font:400 ${big}px/0.94 ${FH};color:${hot ? C.acc : C.ink};
        -webkit-text-stroke:3px #000;text-shadow:8px 8px 0 ${hot ? C.red : '#000'};opacity:0;transform-origin:50% 60%;
        padding:0 10px`, parts.col, up(s));
      fitTo(e, 1700, big, 64);
      return e;
    });
    parts.rule = el('div', `width:420px;height:8px;background:${C.red};margin-top:30px;clip-path:inset(0 100% 0 0)`, parts.col);
    parts.n = n;
    addGrain(0.05);
    parts.flash = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px;background:#FFFFFF;opacity:0');
  },

  // ── Odds Ribbon ───────────────────────────────────────────────────────────────────────────────────────────────────
  stat_ribbon() {
    vig.style.display = 'none';
    if (!S.ground) ground.style.background = `radial-gradient(ellipse 70% 60% at 50% 45%, #1A1A1F 0%, ${C.ground} 70%)`;
    ground.style.transformOrigin = '50% 50%';
    parts.rib = el('div', 'position:absolute;left:0;top:0;width:1920px;height:1080px');
    // the ribbon: a black band with cut ends, two yellow ticks pinned to its corners
    el('div', `position:absolute;left:346px;top:408px;width:150px;height:7px;background:${C.acc}`, parts.rib);
    el('div', `position:absolute;left:1424px;top:625px;width:150px;height:7px;background:${C.acc}`, parts.rib);
    parts.band = el('div', `position:absolute;left:360px;top:420px;width:1200px;height:200px;background:${C.ground};
      clip-path:polygon(2.5% 0,100% 0,97.5% 100%,0 100%);display:flex;align-items:center;justify-content:center;overflow:hidden`, parts.rib);
    parts.num = el('div', `white-space:nowrap;width:max-content;font:400 260px/200px ${FH};color:${C.acc};
      -webkit-text-stroke:3px #000;margin-top:-0.07em;transform-origin:50% 50%;opacity:0`, parts.band,
      up(S.value != null && str(S.value) !== '' ? S.value : (S.number || '')));
    fitTo(parts.num, 1120, 260, 100);
    const lab = str(S.label || S.sub || '');
    if (lab) {
      parts.lab = el('div', `position:absolute;left:960px;top:644px;transform:translateX(-50%);white-space:nowrap;width:max-content;
        font:600 48px/1 ${FL};letter-spacing:.08em;color:${C.ink};padding-bottom:12px;border-bottom:5px solid ${C.red};
        text-shadow:${outline(2)};clip-path:inset(0 100% 0 0)`, parts.rib, up(lab));
      fitTo(parts.lab, 1160, 48, 26);
    }
  },

  // ── Age Pair Split ────────────────────────────────────────────────────────────────────────────────────────────────
  age_pair() {
    setCard();
    const sides = [
      { src: S.photo || '', age: S.left_age != null ? S.left_age : (S.age_then || ''), name: S.left_name || S.subject || '' },
      { src: S.right_photo || S.ground || '', age: S.right_age != null ? S.right_age : (S.age_now || ''), name: S.right_name || '' },
    ];
    parts.sides = sides.map((o, i) => {
      const x = i ? 1020 : 0;
      const r = {};
      r.box = el('div', `position:absolute;left:${x}px;top:60px;width:900px;height:880px;overflow:hidden;background:#141417;
        clip-path:inset(0 100% 0 0)`);
      if (o.src) {
        r.img = media(r.box, o.src, 'left:0;top:0;width:900px;height:880px;transform-origin:50% 40%;filter:saturate(1.06) contrast(1.04)', 'center 28%');
      } else if (str(o.name)) {                            // no photo: the panel is laid out in type, never empty
        r.big = el('div', `position:absolute;left:50%;top:44%;transform:translate(-50%,-50%);white-space:nowrap;width:max-content;
          font:400 120px/1 ${FH};color:${C.ink};text-shadow:${outline(3)}`, r.box, up(o.name));
        fitTo(r.big, 820, 120, 44);
        el('div', `position:absolute;left:0;top:0;width:900px;height:6px;background:${C.red}`, r.box);
      }
      if (str(o.age)) {
        r.slab = el('div', `position:absolute;left:${x}px;top:856px;width:420px;height:84px;background:${C.acc};
          box-shadow:inset 0 0 0 3px ${C.ink};display:flex;align-items:center;padding-left:26px;box-sizing:border-box;
          overflow:hidden;opacity:0;transform-origin:0 100%`);
        r.num = el('div', `white-space:nowrap;width:max-content;font:400 56px/1 ${FH};color:${C.ground}`, r.slab, up(o.age));
        fitTo(r.num, 370, 56, 26);
      }
      if (o.src && str(o.name)) {
        r.name = el('div', `position:absolute;left:${x + 26}px;top:796px;white-space:nowrap;width:max-content;
          font:600 38px/1 ${FL};letter-spacing:.05em;color:${C.ink};clip-path:inset(0 100% 0 0)`, scene, up(o.name));
        fitTo(r.name, 850, 38, 22);
      }
      return r;
    });
    // the era chevron in the gutter: a red cut pointing from then to now
    parts.chev = svgIn(el('div', 'position:absolute;left:930px;top:460px;width:60px;height:80px;opacity:0;transform-origin:50% 50%'),
      60, 80, `<path d="M14 8 L46 40 L14 72" fill="none" stroke="${C.red}" stroke-width="12" stroke-linejoin="miter"/>`);
    addGrain(0.04);
  },

  // ── Club Ribbon Crest ─────────────────────────────────────────────────────────────────────────────────────────────
  club_band() {
    parts.bg = fullBg(S.photo || S.ground || '');
    addGrain(0.04);
    parts.band = el('div', 'position:absolute;left:0;top:640px;width:1920px;height:156px;clip-path:inset(0 100% 0 0)');
    el('div', `position:absolute;left:0;top:0;width:1920px;height:150px;background:${C.ground}`, parts.band);
    el('div', `position:absolute;left:0;top:150px;width:1920px;height:5px;background:${C.red}`, parts.band);
    let nx = 60;
    const tag = str(S.tag || S.tier || '');
    if (tag) {                                             // the crest slot: a yellow shield holding the club's fact
      parts.crest = el('div', `position:absolute;left:60px;top:15px;width:120px;height:120px;background:${C.acc};
        display:flex;align-items:center;justify-content:center;overflow:hidden;opacity:0;transform-origin:50% 50%;
        clip-path:polygon(0 0,100% 0,100% 72%,50% 100%,0 72%)`, parts.band);
      parts.tag = el('div', `width:104px;text-align:center;font:400 44px/0.92 ${FH};color:${C.ground};margin-top:-16px;
        overflow-wrap:anywhere`, parts.crest, up(tag));
      fitBox(parts.tag, 104, 82, 44, 14);
      nx = 210;
    }
    const nm = up(S.club || S.name || S.subject || '');
    const sub = str(S.place || S.league || '');
    parts.name = el('div', `position:absolute;left:${nx}px;top:${sub ? 30 : 46}px;white-space:nowrap;width:max-content;
      font:600 60px/1 ${FL};letter-spacing:.03em;color:${C.acc}`, parts.band, nm);
    fitTo(parts.name, 1860 - nx, 60, 28);
    if (sub) {
      parts.sub = el('div', `position:absolute;left:${nx + 2}px;top:98px;white-space:nowrap;width:max-content;
        font:600 34px/1 ${FL};letter-spacing:.12em;color:${C.muted}`, parts.band, up(sub));
      fitTo(parts.sub, 1860 - nx, 34, 22);
    }
  },

  // ── Archive Ledger Date ───────────────────────────────────────────────────────────────────────────────────────────
  ledger_stamp() {
    vig.style.display = 'none';
    ground.style.transformOrigin = '50% 50%';
    if (S.photo) {
      ground.style.backgroundImage = 'none'; ground.style.background = C.ground;
      parts.bg = media(scene, S.photo, 'left:0;top:0;width:1920px;height:1080px;transform-origin:50% 40%;filter:sepia(.12) saturate(1.02) contrast(1.05)', 'center 35%');
    } else if (!S.ground) {
      setCard();
    }
    parts.dust = document.createElement('canvas');
    parts.dust.width = W; parts.dust.height = H;
    parts.dust.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;pointer-events:none';
    scene.appendChild(parts.dust);
    addGrain(0.06);
    parts.leak = el('div', `position:absolute;left:0;top:0;width:1920px;height:1080px;mix-blend-mode:screen;opacity:0;
      background:radial-gradient(ellipse 60% 70% at 12% 20%, rgba(255,190,90,.75) 0%, rgba(255,120,40,.32) 40%, rgba(0,0,0,0) 75%)`);
    parts.box = el('div', `position:absolute;left:80px;top:80px;height:220px;min-width:380px;box-sizing:border-box;
      padding:18px 48px 0 46px;background:rgba(11,11,13,.94);border:4px solid ${C.acc};transform-origin:0 0;opacity:0`);
    el('div', `position:absolute;left:0;top:0;width:8px;height:100%;background:${C.red}`, parts.box);
    parts.year = el('div', `white-space:nowrap;width:max-content;font:400 140px/1 ${FH};color:${C.ink};margin-top:-4px`,
      parts.box, up(S.year || S.value || S.date || ''));
    fitTo(parts.year, 1000, 140, 64);
    const yr = str(S.year || S.value);
    const pl = [yr ? str(S.date) : '', str(S.place)].filter(Boolean).join(' · ');
    parts.chars = Array.from(pl);
    parts.place = el('div', `white-space:nowrap;font:400 26px/1 ${FM};letter-spacing:.06em;color:${C.muted};
      margin-top:14px;min-height:18px;max-width:1000px;overflow:hidden`, parts.box);
    parts.pv = el('span', '', parts.place, '');
    parts.ph = el('span', 'color:transparent', parts.place, pl);   // reserves the width: the box never grows while typing
  },

  // ── Word Fill Quote ───────────────────────────────────────────────────────────────────────────────────────────────
  quote_word_fil() {
    parts.bg = fullBg(S.frame || S.ground || '');
    addGrain(0.04);
    parts.shade = el('div', 'position:absolute;left:0;top:700px;width:1920px;height:380px;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.38))');
    parts.col = el('div', 'position:absolute;left:100px;width:1720px;bottom:150px;display:flex;flex-direction:column;align-items:center;gap:14px;opacity:0');
    const who = up(S.speaker || S.subject || '');
    if (who) {
      parts.who = el('div', `white-space:nowrap;width:max-content;font:600 28px/1 ${FL};letter-spacing:.1em;color:${C.ink};
        background:${C.ground};padding:9px 18px 9px 16px;border-left:6px solid ${C.red}`, parts.col, who);
      fitTo(parts.who, 1200, 28, 18);
    }
    let q = str(S.quote || S.text || S.line || '');
    const lang = str(S.lang).slice(0, 2).toLowerCase();
    const QO = /^["“„«'‘»]/, QC = /["”“»'’«]$/;
    const pair = ['cs', 'de', 'sk'].includes(lang) ? ['„', '“'] : lang === 'pl' ? ['„', '”'] : ['“', '”'];
    if (q) q = (QO.test(q) ? '' : pair[0]) + q + (QC.test(q) ? '' : pair[1]);
    parts.line = el('div', `width:max-content;max-width:1720px;text-align:center;font:600 64px/1.12 ${FL};letter-spacing:.02em;white-space:nowrap`, parts.col);
    const ws = up(q).split(/\s+/).filter(Boolean);
    parts.words = ws.map((w, i) => {
      if (i) parts.line.appendChild(document.createTextNode(' '));
      const box = el('span', `position:relative;display:inline-block;white-space:nowrap;min-width:max-content;color:${C.ink};text-shadow:${outline(3)}`, parts.line, w);
      const fill = el('span', `position:absolute;left:0;top:0;width:0;overflow:hidden;white-space:nowrap;color:${C.acc};text-shadow:${outline(3)}`, box, w);
      return { box, fill, n: Array.from(w).length, a: 0, b: 0 };
    });
    const run = () => {
      const ln = parts.line;
      ln.style.whiteSpace = 'nowrap'; ln.style.width = 'max-content';
      let s = 64, g = 0; ln.style.fontSize = s + 'px';
      while (ln.scrollWidth > 1720 && s > 34 && g++ < 40) { s -= 2; ln.style.fontSize = s + 'px'; }
      if (ln.scrollWidth > 1720) { ln.style.whiteSpace = 'normal'; ln.style.width = '1720px'; }
    };
    FITS.push(run); run();
    // word timing: S.beat_at when the engine knows it, else spread by word length over the phrase
    const n = parts.words.length;
    const ts = B(0.15), te = Math.max(ts + 0.4, D - 0.6);
    const ba = Array.isArray(S.beat_at) ? S.beat_at.map(Number).filter(x => isFinite(x)) : [];
    if (ba.length >= n && n) {
      parts.words.forEach((w, i) => { w.a = ba[i]; w.b = i + 1 < n ? Math.max(ba[i] + 0.08, ba[i + 1]) : Math.min(te, ba[i] + 0.45); });
    } else {
      const tot = parts.words.reduce((s, w) => s + w.n + 1, 0) || 1;
      let acc = 0;
      parts.words.forEach(w => { w.a = ts + (te - ts) * acc / tot; acc += w.n + 1; w.b = ts + (te - ts) * acc / tot; });
    }
  },

  // ── Pulse Focus Ring ──────────────────────────────────────────────────────────────────────────────────────────────
  pulse_ring() {
    parts.bg = fullBg(S.frame || S.ground || '');
    addGrain(0.04);
    let x = num(S.x, 0.5), y = num(S.y, 0.45);
    if (x <= 1) x *= W;
    if (y <= 1) y *= H;
    x = clamp(x, 150, 1770); y = clamp(y, 150, 820);
    const dx = x < 330 ? 1 : -1;                           // the arrow's tail side (lower-left by default)
    const dy = y > 620 ? -1 : 1;
    const off = 120 / Math.SQRT2;
    const tipx = x + dx * off, tipy = y + dy * off;
    parts.ang = Math.atan2(-dy, -dx) * 180 / Math.PI;
    parts.spot = el('div', `position:absolute;left:0;top:0;width:1920px;height:1080px;opacity:0;
      background:radial-gradient(circle at ${x}px ${y}px, rgba(0,0,0,0) 0, rgba(0,0,0,0) 125px, rgba(0,0,0,.24) 175px, rgba(0,0,0,.24) 100%)`);
    parts.ring = svgIn(el('div', `position:absolute;left:${x - 130}px;top:${y - 130}px;width:260px;height:260px;opacity:0;transform-origin:50% 50%`),
      260, 260, `<circle cx="130" cy="130" r="110" fill="none" stroke="${C.red}" stroke-width="6"/>
                 <circle cx="130" cy="130" r="106" fill="none" stroke="#FFFFFF" stroke-width="2"/>`);
    parts.arrow = svgIn(el('div', `position:absolute;left:${tipx - 192}px;top:${tipy - 22}px;width:196px;height:44px;transform-origin:192px 22px;opacity:0`),
      196, 44, `<polygon points="0,16 146,16 146,4 192,22 146,40 146,28 0,28" fill="${C.red}" stroke="#FFFFFF" stroke-width="2" stroke-linejoin="miter"/>`);
  },

  // ── Group Card Sweep ──────────────────────────────────────────────────────────────────────────────────────────────
  huddle_card() {
    setCard();
    const src = S.photo || S.ground || '';
    parts.win = el('div', 'position:absolute;left:0;top:120px;width:1920px;height:690px;overflow:hidden;background:#141417');
    if (src) parts.img = media(parts.win, src, 'left:-40px;top:-30px;width:2000px;height:750px;transform-origin:50% 50%;filter:saturate(1.07) contrast(1.04)', 'center 32%');
    else {
      el('div', `position:absolute;left:0;top:0;width:1920px;height:690px;background:radial-gradient(ellipse 60% 70% at 50% 50%, #1B1B20 0%, ${C.ground} 80%)`, parts.win);
    }
    addGrain(0.04);
    parts.tick = el('div', `position:absolute;left:120px;top:826px;width:64px;height:6px;background:${C.acc};opacity:0`);
    const acc = arr(S.accent).map(a => up(a)).join(' ').split(/\s+/).filter(Boolean);
    const words = up(S.label || S.subject || '').split(/\s+/).filter(Boolean);
    parts.lab = el('div', `position:absolute;left:120px;top:842px;white-space:nowrap;width:max-content;
      font:600 72px/1 ${FL};letter-spacing:.03em;color:${C.ink};clip-path:inset(0 100% 0 0)`);
    words.forEach((w, i) => {
      if (i) parts.lab.appendChild(document.createTextNode(' '));
      const bare = w.replace(/[.,;:!?'"“”„«»()]/g, '');
      const hot = acc.length ? acc.includes(bare) || acc.includes(w) : /\d/.test(w);
      el('span', hot ? `color:${C.acc}` : '', parts.lab, w);
    });
    fitTo(parts.lab, 1680, 72, 30);
    const sub = str(S.sub || S.names || '');
    if (sub) {
      parts.sub = el('div', `position:absolute;left:122px;top:908px;white-space:nowrap;width:max-content;
        font:600 30px/1 ${FL};letter-spacing:.12em;color:${C.muted};opacity:0`, scene, up(sub));
      fitTo(parts.sub, 1680, 30, 20);
    }
  },

  // ── Letterbox Stamp ───────────────────────────────────────────────────────────────────────────────────────────────
  letterbox_slam() {
    setCard();
    const src = S.frame || S.ground || S.photo || '';
    parts.win = el('div', 'position:absolute;left:0;top:56px;width:1920px;height:560px;overflow:hidden;background:#141417');
    if (src) {
      const fy = clamp(num(S.focus_y, 0.45), 0, 1);
      const top = -clamp(fy * 1080 - 280, 0, 520);
      parts.img = media(parts.win, src, `left:0;top:${top}px;width:1920px;height:1080px;transform-origin:50% 45%;filter:saturate(1.06) contrast(1.04)`, 'center center');
    }
    addGrain(0.04);
    el('div', `position:absolute;left:0;top:616px;width:1920px;height:4px;background:${C.red}`);
    const kick = str(S.kicker || S.date || '');
    if (kick) {
      parts.kick = el('div', `position:absolute;left:28px;top:16px;white-space:nowrap;width:max-content;
        font:600 24px/1 ${FL};letter-spacing:.14em;color:${C.acc};opacity:0`, scene, up(kick));
      fitTo(parts.kick, 1000, 24, 14);
    }
    let L = arr(S.lines).slice(0, 2);
    if (!L.length) L = [S.line1, S.line2].filter(x => str(x));
    if (!L.length) L = arr(S.title || S.value || S.label).slice(0, 1);
    const big = L.length === 1 ? 160 : 120;
    parts.stack = el('div', 'position:absolute;left:0;top:640px;width:1920px;height:280px;display:flex;flex-direction:column;align-items:center;justify-content:center;opacity:0;transform-origin:50% 50%');
    parts.ls = L.map(s => {
      const e = el('div', `white-space:nowrap;width:max-content;font:400 ${big}px/0.98 ${FH};color:${C.acc};-webkit-text-stroke:2px #000;padding:0 8px`, parts.stack, up(s));
      fitTo(e, 1760, big, 60);
      return e;
    });
  },
};

// ═══ FRAME ═══════════════════════════════════════════════════════════════════════════════════════════════════════════
function drawDust(cv, t) {
  const x = cv.getContext('2d');
  x.clearRect(0, 0, W, H);
  const f = Math.floor(t * 12);                            // archive dust flickers at 12 fps
  for (let i = 0; i < 22; i++) {
    const a = hsh(f, i * 5 + 1), b = hsh(f, i * 5 + 2), c = hsh(f, i * 5 + 3);
    if (c > 0.6) continue;
    x.fillStyle = `rgba(250,244,228,${(0.16 + c * 0.34).toFixed(3)})`;
    x.beginPath(); x.arc(a * W, b * H, 0.8 + c * 2.6, 0, Math.PI * 2); x.fill();
  }
  if (hsh(f, 999) < 0.35) {
    const hx = hsh(f, 1001) * W;
    x.strokeStyle = 'rgba(250,244,228,.22)'; x.lineWidth = 1.2;
    x.beginPath(); x.moveTo(hx, hsh(f, 1002) * H);
    x.quadraticCurveTo(hx + 30, hsh(f, 1003) * H, hx + 12, hsh(f, 1004) * H); x.stroke();
  }
}

const FRAME = {
  title(t) {
    const live = t < OUT + 0.2;
    parts.flash.style.opacity = t < FR ? 0.9 : (t < 2 * FR ? 0.3 : 0);
    parts.sweep.style.transform = `translateX(${-700 + 2620 * clamp(t / Math.max(D, 0.1))}px)`;
    if (parts.slab) { slam(parts.slab, t, 0, 1.1); if (!live) parts.slab.style.opacity = 0; }
    parts.ls.forEach((e, i) => { slam(e, t, B(0.14 + i * 0.2), 1.12); if (!live) e.style.opacity = 0; });
    const r0 = B(0.14 + parts.n * 0.2);
    const p = eo3(seg(t, r0, r0 + B(0.2)));
    parts.rule.style.clipPath = `inset(0 ${(1 - p) * 100}% 0 0)`;
    parts.rule.style.opacity = live ? 1 : 0;
  },

  stat_ribbon(t) {
    ground.style.transform = `scale(${1.06 + 0.01 * t})`;
    slam(parts.num, t, 0, 1.2);
    if (parts.lab) {
      const p = eo3(seg(t, B(0.15), B(0.35)));
      parts.lab.style.clipPath = `inset(0 ${(1 - p) * 100}% 0 0)`;
    }
    const po = exitP(t);
    parts.rib.style.clipPath = `inset(0 ${po * 100}% 0 0)`;   // the whole ribbon wipes out to the left
  },

  age_pair(t) {
    const gone = t >= D - 4 * FR;                          // both panels cut out together
    parts.sides.forEach((r, i) => {
      const a = i ? B(0.3) : 0, b = i ? B(0.5) : B(0.3);
      const p = eo3(seg(t, a, b));
      r.box.style.clipPath = `inset(0 ${(1 - p) * 100}% 0 0)`;
      r.box.style.opacity = gone ? 0 : 1;
      if (r.img) r.img.style.transform = `scale(${1.02 + 0.012 * t})`;
      if (r.slab) { slam(r.slab, t, B(0.5 + i * 0.12), 1.12); if (gone) r.slab.style.opacity = 0; }
      if (r.name) {
        const q = eo3(seg(t, B(0.66 + i * 0.1), B(0.78 + i * 0.1)));
        r.name.style.clipPath = `inset(0 ${(1 - q) * 100}% 0 0)`;
        r.name.style.opacity = gone ? 0 : 1;
      }
    });
    slam(parts.chev, t, B(0.78), 1.2);
    if (gone) parts.chev.style.opacity = 0;
  },

  club_band(t) {
    if (parts.bg) parts.bg.style.transform = `scale(${1.01 + 0.012 * t})`;
    const pin = eo3(seg(t, 0, B(0.25))), pout = exitP(t);
    parts.band.style.clipPath = `inset(0 ${(1 - pin) * 100}% 0 ${pout * 100}%)`;   // in from the left, out to the right
    if (parts.crest) {
      parts.crest.style.opacity = t >= B(0.25) ? 1 : 0;
      parts.crest.style.transform = t < B(0.25) + 3 * FR ? 'scale(.9)' : 'scale(1)';
    }
  },

  ledger_stamp(t) {
    if (parts.bg) parts.bg.style.transform = `scale(${1.02 + 0.012 * t})`;
    else ground.style.transform = `scale(${1.04 + 0.01 * t})`;
    const live = t < Math.min(OUT + 0.25, D - FR);
    slam(parts.box, t, 0, 1.1);
    if (!live) parts.box.style.opacity = 0;
    const ch = parts.chars, n = Math.round(ch.length * clamp(seg(t, B(0.25), B(1.1))));
    parts.pv.textContent = ch.slice(0, n).join('');
    parts.ph.textContent = ch.slice(n).join('');
    parts.leak.style.opacity = 0.85 * (1 - eo3(seg(t, 0, B(0.45))));
    drawDust(parts.dust, t);
  },

  quote_word_fil(t) {
    if (parts.bg) parts.bg.style.transform = `scale(${1.01 + 0.008 * t})`;
    const live = t < OUT;                                  // the line cuts out at the end of the phrase
    parts.col.style.opacity = live && t >= B(0.08) ? 1 : 0;
    parts.words.forEach(w => { w.fill.style.width = (clamp(seg(t, w.a, w.b)) * 100).toFixed(2) + '%'; });
  },

  pulse_ring(t) {
    if (parts.bg) parts.bg.style.transform = `scale(${1.01 + 0.01 * t})`;
    const cut = Math.min(OUT + 0.15, B(2.1));
    const live = t < cut;
    const pa = eo3(seg(t, 0, B(0.35)));
    parts.arrow.style.opacity = live ? 1 : 0;
    parts.arrow.style.transform = `rotate(${parts.ang}deg) translateX(${(-(1 - pa) * 60).toFixed(2)}px)`;
    const r0 = B(0.35);
    const u = clamp(seg(t, B(0.45), B(1.85)));
    const s = 1 + 0.08 * (0.5 - 0.5 * Math.cos(u * Math.PI * 4));   // two pulses, 1.0 -> 1.08 -> 1.0
    parts.ring.style.opacity = live && t >= r0 ? 1 : 0;
    parts.ring.style.transform = `scale(${s.toFixed(4)})`;
    parts.spot.style.opacity = live && t >= r0 ? 1 : 0;
  },

  huddle_card(t) {
    if (parts.img) {
      const p = SS(t, 0, B(0.5));                          // the photo slides 40 px left to right, smooth
      parts.img.style.transform = `translateX(${(p * 40).toFixed(2)}px) scale(${1 + 0.008 * t})`;
    }
    const live = t < OUT;
    const p = eo3(seg(t, B(0.4), B(0.8)));
    parts.lab.style.clipPath = `inset(0 ${(1 - p) * 100}% 0 0)`;
    parts.lab.style.opacity = live ? 1 : 0;
    parts.tick.style.opacity = live && t >= B(0.4) ? 1 : 0;
    if (parts.sub) parts.sub.style.opacity = live && t >= B(0.8) ? 1 : 0;
  },

  letterbox_slam(t) {
    if (parts.img) parts.img.style.transform = `scale(${1.02 + 0.014 * t})`;
    const live = t < OUT;
    if (live) slam(parts.stack, t, 0, 1.12); else parts.stack.style.opacity = 0;
    const fl = B(0.9), flash = t >= fl && t < fl + FR;     // a single one-frame chromatic offset
    parts.ls.forEach(e => {
      e.style.textShadow = flash ? '-7px 0 0 rgba(229,9,20,.9), 7px 0 0 rgba(0,229,255,.8)' : 'none';
    });
    if (parts.kick) parts.kick.style.opacity = live && t >= B(0.12) ? 1 : 0;
  },
};

function build() {
  BUILD[TYPE]();
  credit();
  finish();
}
function frame(t) {
  t = clamp(t, 0, D);
  FRAME[TYPE](t);
}
