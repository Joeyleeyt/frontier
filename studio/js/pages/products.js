// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/products.js (P5) — Products + the Offer generator
// Ports the classic "Your product" step (loadProducts, renderProducts, prodMore, productPayload's pick) and the
// 💰 Offer generator studio (openStudio) as a page with a step-by-step wizard. Endpoints, unchanged:
//   GET  /api/products                         the catalogue {products:[{slug,title,kind,plug,line,size,price,host,
//                                              presenter,domain,state,ready,cover,mtime}]} | {products:[], error}
//   GET  /api/products/<slug>/cover.jpg        the cover (only when row.cover)
//   POST /api/products/<slug>/domain {domain}  → {ok, domain}
//   POST /api/products/<slug>/reveal           Finder / File Explorer on the PDF
//   GET  /api/products/<slug>/landing-prompt   → {prompt, path} (rewrites the prompt file)
//   GET  /preview/<slug>/                      the landing page, buy buttons stubbed
//   GET  /api/offers/packs                     → {packs:[{name, instructions, ideas}], building}
//   GET  /api/offers/packs/<name>              → {pack}
//   POST /api/offers/pack {instructions, channel, presenter}          one Claude call, 1–2 min   (spends)
//   POST /api/products/ideas {niche, channel, presenter, n}            "More ideas", ~1 min        (spends)
//   POST /api/products/build {idea, channel, niche, presenter, domain, channel_name, pack_file}
//                                              → {slug} | 409 one build at a time               (spends, ~1 h)
//   GET  /api/products/build/<slug>            → {slug, running, code, lines[14]}  polled every 5 s while shown
//   GET  /api/products/<slug>/vsl              the sales video: {on, made, seconds, usd, lines, running, code}
//   POST /api/products/<slug>/vsl {on|make|remake}  switch it on the landing page / make it (~5-10 min, spends)
//   GET  /api/products/<slug>/vsl.mp4          the made video, to watch it here
// Picks keep the classic keys: 'fr.product' (slug or '') and 'fr.plugs' ('1' | '2').
// Exports: default page {id, title, icon, render, update}, openProductPicker({current, onPick}),
//          and extras loadProducts(force), productPick(), setProductPick(slug), setProductPlugs(n).
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, bus, router, ui, fmt, icon, api, ApiError, copyText, platform, notify, kbd } from '../core.js';

const enc = encodeURIComponent;
const BUILD_MS = 5000;
const VERCEL_DOMAINS = 'https://vercel.com/domains';
const vbuy = d => 'https://vercel.com/domains/search?q=' + enc(String(d || '').trim().toLowerCase());
const DOMAIN_RE = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$/;   // the server's own check
const STEPS = [
  { n: 1, label: 'Describe' },
  { n: 2, label: 'Product' },
  { n: 3, label: 'Name' },
  { n: 4, label: 'Domain' },
  { n: 5, label: 'Build' },
];
const MORE_ACTS = new Set(['save-domain', 'pdf', 'lp', 'copy-finish']);

// ── the product library (shared by the page, the picker and the composer) ────────────────────────
const P = { list: null, error: '', at: 0, inflight: null };

/** GET /api/products (cached 15 s; force reloads) → {products, error}. Emits bus 'products'. (extra export) */
export async function loadProducts(force = false) {
  if (!force && P.list && Date.now() - P.at < 15000) return { products: P.list, error: P.error };
  if (P.inflight) return P.inflight;
  const p = (async () => {
    try {
      const d = await api('/api/products');
      P.list = Array.isArray(d.products) ? d.products : [];
      P.error = '';
    } catch (e) {
      // the route answers trouble with 200 + {products:[], error}
      P.list = e && e.data && Array.isArray(e.data.products) ? e.data.products : (P.list || []);
      P.error = (e && e.message) || String(e);
    }
    P.at = Date.now();
    const out = { products: P.list, error: P.error };
    bus.emit('products', out);
    return out;
  })();
  P.inflight = p;
  try { return await p; } finally { if (P.inflight === p) P.inflight = null; }
}

const productRow = slug => (P.list || []).find(p => p.slug === slug) || null;

/** what AI Avatar videos sell: {slug, plugs, stored}. A stored pick that is no longer ready counts as none
 *  (classic loadProducts rule — memory only, the key is kept). (extra export) */
export function productPick() {
  const stored = ls.raw('fr.product', '') || '';
  const plugs = parseInt(ls.raw('fr.plugs', '1'), 10) === 2 ? 2 : 1;
  const ok = !stored || !P.list || P.list.some(p => p.slug === stored && p.ready);
  return { slug: ok ? stored : '', plugs, stored };
}
/** set fr.product (slug or ''); emits bus 'pick-product' {slug, plugs}. (extra export) */
export function setProductPick(slug) {
  ls.setRaw('fr.product', slug || '');
  bus.emit('pick-product', { slug: slug || '', plugs: productPick().plugs });
}
/** set fr.plugs ('1' once, halfway | '2' twice); emits bus 'pick-product'. (extra export) */
export function setProductPlugs(n) {
  ls.setRaw('fr.plugs', String(+n === 2 ? 2 : 1));
  bus.emit('pick-product', { slug: productPick().slug, plugs: +n === 2 ? 2 : 1 });
}

// ── the Offer generator's state (module scope: it survives leaving the page) ────────────────────
const W = {
  booted: false,
  packs: null, packsErr: '', building: '',
  pack: null, packName: '', loadingPack: '',
  idea: 0, name: 0, domain: '', customDomain: '', customErr: '',
  niche: '', channel: '', step: 1,
  thinking: null, err: '', msg: '',
  more: null, moreErr: '', extra: [],
  starting: false, buildErr: '', vsl: false,
  follow: ls.get('fs.offerBuild', null), status: null, statusErr: '', sawRunning: false,
};
if (W.follow && (typeof W.follow !== 'object' || !W.follow.slug)) W.follow = null;

let view = null;   // the mounted page: {root, tab, offs, buildT, tickT, sheet}

// ── small helpers ─────────────────────────────────────────────────────────────────────────────
function presenterPick() {
  // classic sends AV_PICK, the presenter picked in the AI AVATAR studio
  const ch = ls.raw('fr.ch.avatar', '') || ls.raw('fr.ch', '') || '';
  return (ch && ls.raw('fr.avpick.' + ch, '')) || '';
}
function hueOf(s) {
  let x = 0;
  for (const ch of String(s || '')) x = (x * 31 + ch.charCodeAt(0)) >>> 0;
  return 10 + (x % 300);
}
function initials(t) {
  return String(t || '').split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();
}
function coverHTML(p, size = '') {
  return p.cover
    ? `<img class="pr-cover ${size}" src="/api/products/${enc(p.slug)}/cover.jpg" alt="" loading="lazy" decoding="async" data-cover-for="${esc(p.slug)}">`
    : coverPh(p, size);
}
function coverPh(p, size = '') {
  return `<span class="pr-cover pr-cover-ph ${size}" style="--h:${hueOf(p.slug)}" aria-hidden="true">${icon('book', size === 'sm' ? 14 : 20)}<b>${esc(initials(p.title))}</b></span>`;
}
function fixCovers(scope) {
  $$('img[data-cover-for]', scope).forEach(img => {
    const swap = () => {
      const p = productRow(img.dataset.coverFor) || { slug: img.dataset.coverFor, title: '' };
      const size = img.classList.contains('lg') ? 'lg' : img.classList.contains('sm') ? 'sm' : '';
      img.replaceWith(h(coverPh(p, size)));
    };
    if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) swap();
    else img.addEventListener('error', swap, { once: true });
  });
}
const mentionText = p => p.plug === 'page' ? 'Early mention · “page 259 of my book”' : 'Mid-video · number + QR card';
function stateBadge(p) {
  if (p.ready) return `<span class="badge ok">${icon('check', 12)}Ready</span>`;
  if (p.state === 'needs a domain') return `<span class="badge warn">${icon('globe', 12)}Needs a domain</span>`;
  if (/written/.test(p.state || '')) return `<span class="badge warn">${icon('hourglass', 12)}<span class="mono">${esc(p.state)}</span></span>`;
  return `<span class="badge">${esc(p.state || 'new')}</span>`;
}
const hasPdf = p => !!(p && (p.ready || p.state === 'needs a domain'));
const revealPdfLabel = () => platform.isMac ? 'Show the PDF in Finder' : platform.isWindows ? 'Show the PDF in File Explorer' : 'Open the PDF folder';
function callout(kind, title, text, fix = '') {
  const ic = kind === 'err' ? 'alert-circle' : kind === 'warn' ? 'alert' : kind === 'ok' ? 'check-circle' : 'info';
  return `<div class="callout ${kind}" ${kind === 'err' ? 'role="alert"' : ''}>${icon(ic, 18)}<div class="callout-body">${title ? `<b>${esc(title)}</b>` : ''}${text ? `<p>${esc(text)}</p>` : ''}${fix}</div></div>`;
}
function kindLabel(k) {
  const s = String(k || '').replace(/-/g, ' ').trim();
  return s ? s[0].toUpperCase() + s.slice(1) : 'Product';
}
function packWhen(name) {
  const m = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})$/.exec(name || '');
  if (!m) return name || '';
  const d = new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
  const o = { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' };
  if (d.getFullYear() !== new Date().getFullYear()) o.year = 'numeric';
  return d.toLocaleString('en-US', o);
}
function packNameOf(file) {
  const m = /(\d{8}-\d{6})\.json$/.exec(String(file || ''));
  return m ? m[1] : '';
}
function cleanDomain(s) {
  return String(s || '').trim().toLowerCase().replace(/^https?:\/\//, '').split('/')[0].replace(/[^a-z0-9.-]/g, '').slice(0, 60);
}
const allIdeas = () => (W.pack && Array.isArray(W.pack.ideas) ? W.pack.ideas : []).concat(W.extra);
const followRunning = () => !!(W.follow && (!W.status || W.status.running));

/** the classic funnel substitution: every pack domain (or any generic .com/.net/.co/.shop/.store token) → DOMAIN */
function funnelLines() {
  const PK = W.pack || {};
  const doms = (PK.domains || []).map(x => String(x.domain || '').replace(/[.]/g, '\\.')).filter(Boolean);
  const re = new RegExp('\\b(' + doms.concat(['[a-z0-9][a-z0-9-]*\\.(?:com|net|co|shop|store)']).join('|') + ')\\b', 'gi');
  const sub = t => (re && W.domain && typeof t === 'string') ? t.replace(re, W.domain) : t;
  const f0 = PK.funnel || {}, f = {};
  Object.keys(f0).forEach(k => { f[k] = Array.isArray(f0[k]) ? f0[k].map(sub) : sub(f0[k]); });
  return f;
}

function captureFocus(container) {
  const a = document.activeElement;
  if (!a || !container || !container.contains(a) || !a.dataset || !a.dataset.fk) return null;
  let s = null, e = null;
  try { s = a.selectionStart; e = a.selectionEnd; } catch { /* not a text field */ }
  return { fk: a.dataset.fk, s, e };
}
function restoreFocus(container, f) {
  if (!f || !container) return;
  const el = container.querySelector(`[data-fk="${CSS.escape(f.fk)}"]`);
  if (!el || el.disabled) return;
  el.focus({ preventScroll: true });
  if (f.s != null && typeof el.setSelectionRange === 'function') { try { el.setSelectionRange(f.s, f.e); } catch { /* ignore */ } }
}

/** arrow keys / Home / End / Space / Enter inside any [role=radiogroup] of ours */
function radioKeys(e) {
  const r = e.target.closest && e.target.closest('[role=radio]');
  if (!r) return;
  if (e.target !== r) return;                                // a <summary> or link inside a card keeps its keys
  const g = r.closest('[role=radiogroup]');
  if (!g) return;
  const items = $$('[role=radio]', g).filter(x => x.getAttribute('aria-disabled') !== 'true' && !x.disabled);
  const i = items.indexOf(r);
  let j = -1;
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = (i + 1) % items.length;
  else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = (i - 1 + items.length) % items.length;
  else if (e.key === 'Home') j = 0;
  else if (e.key === 'End') j = items.length - 1;
  else if ((e.key === ' ' || e.key === 'Enter') && r.tagName !== 'BUTTON') { e.preventDefault(); r.click(); return; }
  if (j >= 0 && items[j]) { e.preventDefault(); items[j].focus(); items[j].click(); }
}

// ── the sales video (VSL) at the top of the landing page: a switch, Make it, Watch ─────────────────
const fmtSecs = s => s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}` : '';
function vslLine(v) {
  if (v.running) return `Making it… ${esc((v.step || (v.lines || []).slice(-1)[0] || '').slice(0, 120))}`;
  if (v.code != null && v.code !== 0) return `It stopped: ${esc(((v.lines || []).slice(-1)[0] || '').slice(0, 140))}`;
  if (v.made) return v.on ? `On the landing page · ${fmtSecs(v.seconds)}${v.usd ? ` · ~$${v.usd}` : ''}` : `Made (${fmtSecs(v.seconds)}) — not on the page while this is off`;
  return v.on ? 'On — made with the next build' : 'Off · ~2 min, the host sells the book · making it takes ~10–15 min, ~$0.50';
}
function vslHTML(p) {
  const v = p.vsl || {};
  return `<div class="pr-vsl" data-vsl="${esc(p.slug)}"${v.running ? ' data-running="1"' : ''}>
    <label class="switch"><input type="checkbox" data-vsl-on ${v.on ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">Sales video (VSL) on top of the landing page</span></label>
    <p class="field-hint" data-vsl-line>${vslLine(v)}</p>
    <div class="pr-more-acts">
      ${v.made ? `<a class="btn sm" href="/api/products/${enc(p.slug)}/vsl.mp4" target="_blank" rel="noopener">${icon('play', 16)}<span>Watch</span></a>` : ''}
      <button type="button" class="btn sm" data-act="vsl-make"${v.running ? ' disabled' : ''}>${icon('video', 16)}<span>${v.made ? 'Make it again' : 'Make it now'}</span></button>
    </div>
  </div>`;
}
async function vslAction(el, body) {
  const box = el.closest('[data-vsl]');
  const slug = box && box.dataset.vsl;
  if (!slug) return;
  if (body.make) {
    const st = await api(`/api/products/${enc(slug)}/vsl`).catch(() => ({}));
    if (st.made) {
      const again = await ui.confirm({ title: 'Make the sales video again?', text: 'A new script, a new voice and new host shots — about 10–15 minutes and ~$0.50 again.', ok: 'Make it again' });
      if (!again) return;
      body = { remake: true };
    }
  }
  el.disabled = true;
  try {
    const r = await api(`/api/products/${enc(slug)}/vsl`, { body });
    const p = productRow(slug);
    if (p) p.vsl = { on: !!r.on, made: !!r.made };
    box.outerHTML = vslHTML({ slug, vsl: Object.assign({}, r, { running: !!r.running }) });
    const nb = document.querySelector(`.pr-vsl[data-vsl="${CSS.escape(slug)}"]`);
    if (r.started) {
      ui.toast(r.made && !body.make && !body.remake ? 'Updating the landing page' : 'Making the sales video', { kind: 'ok', description: r.made && !body.make && !body.remake ? '' : '10–15 minutes — you can leave this page.' });
      if (nb) followVsl(nb);
    }
  } catch (e) {
    ui.toast(e.message || 'Could not do it', { kind: 'err' });
    if (el.isConnected) { el.disabled = false; if (el.type === 'checkbox') el.checked = !el.checked; }
  }
}
function followVsl(box) {
  const slug = box.dataset.vsl;
  const tick = async () => {
    if (!box.isConnected) return;
    try {
      const v = await api(`/api/products/${enc(slug)}/vsl`);
      const line = $('[data-vsl-line]', box);
      if (line) line.innerHTML = vslLine(v);
      if (v.running) { setTimeout(tick, 4000); return; }
      const p = productRow(slug);
      if (p) p.vsl = { on: !!v.on, made: !!v.made };
      box.outerHTML = vslHTML({ slug, vsl: v });
      if (v.code === 0 && v.made) ui.toast('Sales video ready', { kind: 'ok', description: v.on ? 'It is on top of the landing page.' : '' });
    } catch { setTimeout(tick, 8000); }
  };
  setTimeout(tick, 2500);
}

// ── the classic prodMore: what a product still needs, its domain, PDF, landing page and prompt ───
function moreHTML(p) {
  if (!p) return '';
  const pdf = hasPdf(p);
  const say = p.ready
    ? callout('ok', 'Ready to sell', '', `<p>Sells on <span class="mono">${esc(p.domain)}</span>. The videos’ QR codes and short links point there.</p>`)
    : pdf
      ? callout('warn', `${p.title} needs a domain first`, '', `<p>$11.25/yr on <a href="${VERCEL_DOMAINS}" target="_blank" rel="noopener">Vercel</a> — buy it there and it connects to your landing page by itself.</p>`)
      : callout('info', `${p.title} isn’t finished (${p.state})`, '', `<p>In Claude Code say <span class="mono">“finish the product ${esc(p.slug)}”</span>.</p>`);
  const id = 'pmDom-' + p.slug;
  return `<div class="pr-more" data-slug="${esc(p.slug)}">
    ${say}
    ${pdf ? `
    <div class="field pr-dom-field">
      <label class="field-label" for="${esc(id)}">Domain</label>
      <div class="pr-dom-row">
        <input class="input mono" id="${esc(id)}" data-dom-for="${esc(p.slug)}" placeholder="yourbook.com" value="${esc(p.domain || '')}" autocomplete="off" spellcheck="false" autocapitalize="off" inputmode="url">
        <button type="button" class="btn" data-act="save-domain">${p.domain ? 'Change domain' : 'Save domain'}</button>
      </div>
      <p class="field-hint" data-dom-hint>The videos’ QR codes and short links point here.</p>
    </div>
    ${vslHTML(p)}
    <div class="pr-more-acts">
      <button type="button" class="btn sm" data-act="pdf">${icon('folder-open', 16)}<span>${esc(revealPdfLabel())}</span></button>
      <a class="btn sm" href="/preview/${enc(p.slug)}/" target="_blank" rel="noopener">${icon('external', 16)}<span>Landing page</span></a>
      <button type="button" class="btn sm" data-act="lp">${icon('copy', 16)}<span>Copy landing page prompt</span></button>
    </div>` : `
    <div class="pr-more-acts">
      <button type="button" class="btn sm" data-act="copy-finish">${icon('copy', 16)}<span>Copy “finish the product ${esc(p.slug)}”</span></button>
    </div>`}
  </div>`;
}

/** one handler for every prodMore button, wherever the panel sits (page, sheet, picker) */
async function moreAction(btn, { onSaved } = {}) {
  const act = btn.dataset.act;
  const box = btn.closest('[data-slug]');
  const slug = box && box.dataset.slug;
  if (!slug) return;
  if (act === 'pdf') {
    api(`/api/products/${enc(slug)}/reveal`, { method: 'POST' }).catch(e => ui.toast(e.message || 'Could not open the folder', { kind: 'err' }));
    return;
  }
  if (act === 'copy-finish') { copyText(`finish the product ${slug}`); return; }
  if (act === 'lp') {
    const label = $('span', btn) || btn;
    label.textContent = 'Writing…';
    btn.disabled = true;
    try {
      const r = await api(`/api/products/${enc(slug)}/landing-prompt`);
      if (!r.prompt) throw new ApiError('No prompt yet');
      const ok = await copyText(r.prompt);
      label.textContent = ok ? 'Copied ✓' : 'Could not write it';
    } catch (e) {
      label.textContent = 'Could not write it';
      ui.toast(e.message || 'Could not write the landing page prompt', { kind: 'err' });
    } finally {
      btn.disabled = false;
      setTimeout(() => { if (btn.isConnected) label.textContent = 'Copy landing page prompt'; }, 2600);
    }
    return;
  }
  if (act === 'save-domain') {
    const inp = box.querySelector(`[data-dom-for="${CSS.escape(slug)}"]`);
    const field = inp && inp.closest('.field');
    const hint = field && field.querySelector('[data-dom-hint]');
    const v = (inp && inp.value || '').trim();
    btn.classList.add('loading'); btn.disabled = true;
    try {
      const r = await api(`/api/products/${enc(slug)}/domain`, { body: { domain: v } });
      if (!r.ok) throw new ApiError(r.error || 'Could not save');
      // classic: saving the domain shows AND picks the product
      setProductPick(slug);
      await loadProducts(true);
      ui.toast(`Domain saved · ${r.domain || v}`, { kind: 'ok', description: 'AI Avatar videos sell it now — the QR codes point there.' });
      onSaved && onSaved(slug);
    } catch (e) {
      if (field) field.classList.add('err');
      if (hint) hint.textContent = e.message || 'Could not save';
      if (inp) inp.focus();
    } finally {
      if (btn.isConnected) { btn.classList.remove('loading'); btn.disabled = false; }
    }
  }
}
function wireMore(container, opts) {
  container.addEventListener('click', e => {
    const b = e.target.closest('[data-act]');
    if (b && container.contains(b) && MORE_ACTS.has(b.dataset.act)) moreAction(b, opts);
    if (b && container.contains(b) && b.dataset.act === 'vsl-make') vslAction(b, { make: true });
  });
  container.addEventListener('change', e => {
    if (e.target.matches && e.target.matches('[data-vsl-on]')) vslAction(e.target, { on: e.target.checked });
  });
  // the switch as the server sees it now (a video being made by the CLI, a failed make) — once, then followed
  $$('.pr-vsl[data-vsl]', container).forEach(box => {
    api(`/api/products/${enc(box.dataset.vsl)}/vsl`).then(v => {
      if (!box.isConnected) return;
      box.outerHTML = vslHTML({ slug: box.dataset.vsl, vsl: v });
      const nb = container.querySelector(`.pr-vsl[data-vsl="${CSS.escape(box.dataset.vsl)}"]`);
      if (nb && v.running) followVsl(nb);
    }).catch(() => {});
  });
  container.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.matches && e.target.matches('[data-dom-for]')) {
      e.preventDefault();
      const b = e.target.closest('.pr-more').querySelector('[data-act=save-domain]');
      if (b) moreAction(b, opts);
    }
  });
  container.addEventListener('input', e => {
    if (e.target.matches && e.target.matches('[data-dom-for]')) {
      const f = e.target.closest('.field');
      if (f && f.classList.contains('err')) {
        f.classList.remove('err');
        const hint = f.querySelector('[data-dom-hint]');
        if (hint) hint.textContent = 'The videos’ QR codes and short links point here.';
      }
    }
  });
}

// ── product detail sheet ──────────────────────────────────────────────────────────────────────
function openDetail(slug) {
  const p0 = productRow(slug);
  if (!p0) return null;
  const body = h('<div class="pr-detail"></div>');
  const foot = h('<div class="pr-detail-foot"></div>');
  const fill = () => {
    const p = productRow(slug) || p0;
    const picked = productPick().slug === p.slug;
    body.innerHTML = `
      <div class="pr-detail-top">
        ${coverHTML(p, 'lg')}
        <dl class="pr-facts">
          <div><dt>State</dt><dd>${stateBadge(p)}</dd></div>
          ${p.kind ? `<div><dt>Kind</dt><dd>${esc(p.kind)}</dd></div>` : ''}
          ${p.size ? `<div><dt>Size</dt><dd>${esc(p.size)}</dd></div>` : ''}
          ${p.price ? `<div><dt>Price</dt><dd class="mono">${esc(p.price)}</dd></div>` : ''}
          <div><dt>In a video</dt><dd>${esc(mentionText(p))}</dd></div>
          ${p.host ? `<div><dt>Host</dt><dd>${esc(p.host)}</dd></div>` : ''}
          ${p.domain ? `<div><dt>Domain</dt><dd class="mono">${esc(p.domain)}</dd></div>` : ''}
        </dl>
      </div>
      ${moreHTML(p)}`;
    fixCovers(body);
    foot.innerHTML = p.ready
      ? (picked
        ? `<span class="status ok"><i class="dot"></i>Selling in your AI Avatar videos</span><span class="spacer"></span><button type="button" class="btn ghost" data-act="unpick">Stop selling</button>`
        : `<span class="pr-foot-note">The host mentions it with the cover, price and a QR code.</span><span class="spacer"></span><button type="button" class="btn primary" data-act="pick">${icon('check', 16)}<span>Sell it in my videos</span></button>`)
      : `<span class="pr-foot-note">Only a ready product — PDF and domain — can be sold in a video.</span>`;
  };
  fill();
  const sh = ui.sheet({
    title: p0.title, subtitle: p0.line || mentionText(p0), body, footer: foot, width: 560, className: 'pr-sheet',
    onClose: () => {                                        // the card may have been redrawn meanwhile: focus the new one
      const c = view && $(`.pr-card[data-slug="${CSS.escape(slug)}"]`, view.root);
      if (c) setTimeout(() => { if (c.isConnected && !c.closest('[inert]')) c.focus({ preventScroll: true }); }, 0);
    },
  });
  wireMore(sh.el, { onSaved: () => { fill(); if (view) paintProducts(); } });
  foot.addEventListener('click', e => {
    const b = e.target.closest('[data-act]');
    if (!b) return;
    if (b.dataset.act === 'pick') {
      setProductPick(slug);
      ui.toast(`AI Avatar videos sell “${(productRow(slug) || p0).title}”`, { kind: 'ok' });
    } else if (b.dataset.act === 'unpick') {
      setProductPick('');
      ui.toast('AI Avatar videos sell nothing now', { kind: 'ok' });
    }
    fill();
    if (view) paintProducts();
  });
  return sh;
}

// ── the picker for the composer (AI AVATAR studio) ────────────────────────────────────────────
/**
 * openProductPicker({current, onPick}) → {el, body, close}
 *   current: a slug string or {slug, plugs}; defaults to fr.product / fr.plugs.
 *   onPick({slug, plugs, product}) runs on every change (slug '' = sell nothing). Picks are saved to fr.product /
 *   fr.plugs at once, like the classic step; a product that isn't ready only opens its panel (what is missing).
 */
export function openProductPicker({ current, onPick } = {}) {
  const cur = typeof current === 'string' ? { slug: current } : (current || {});
  const st = {
    pick: cur.slug != null ? String(cur.slug) : (ls.raw('fr.product', '') || ''),
    plugs: String(cur.plugs != null ? cur.plugs : (ls.raw('fr.plugs', '1') || '1')) === '2' ? '2' : '1',
    show: '', loaded: false,
  };
  const body = h(`<div class="pp">
    <div class="pp-list" role="radiogroup" aria-label="Product to sell">${ui.skeleton('row', 3).outerHTML}</div>
    <div class="pp-more"></div>
    <div class="pp-plugs"></div>
    <p class="pr-note">${icon('info', 14)}<span>The host mentions it in the video, with the cover, price and a QR code on screen.</span></p>
    <div class="pp-gen">
      <span class="icon-tile accent">${icon('wand', 18)}</span>
      <div class="pp-gen-text"><b>Offer generator</b><span>Your own product to sell: the PDF, a channel name, a domain and your landing page.</span></div>
      <button type="button" class="btn sm" data-act="gen">Open the offer generator</button>
    </div>
  </div>`);
  const m = ui.modal({
    title: 'Product to sell', subtitle: 'What the video sells — optional. Only AI Avatar videos mention a product.',
    body, footer: '<button type="button" class="btn primary" data-a="done">Done</button>', size: 'lg', className: 'pp-modal',
  });
  const emit = () => {
    try { onPick && onPick({ slug: st.pick, plugs: +st.plugs, product: productRow(st.pick) }); } catch (e) { console.error(e); }
  };
  const draw = () => {
    const list = P.list || [];
    const fk = captureFocus(body);
    const rowHTML = p => {
      const on = (p ? p.slug : '') === st.pick;
      const shown = p && p.slug === st.show && !on;
      if (!p) {
        return `<button type="button" class="pp-row${on ? ' on' : ''}" role="radio" aria-checked="${on}" tabindex="${on ? 0 : -1}" data-slug="" data-fk="pp-none">
          <span class="pp-none" aria-hidden="true">${icon('minus', 18)}</span>
          <span class="pp-text"><b>No product</b><span class="pp-line">The video sells nothing.</span></span>
          <span class="ow-check" aria-hidden="true">${icon('check', 14)}</span></button>`;
      }
      return `<button type="button" class="pp-row${on ? ' on' : ''}${shown ? ' shown' : ''}${p.ready ? '' : ' not-ready'}" role="radio" aria-checked="${on}" tabindex="${on ? 0 : -1}" data-slug="${esc(p.slug)}" data-fk="pp-${esc(p.slug)}">
        ${coverHTML(p, 'sm')}
        <span class="pp-text"><b>${esc(p.title)}</b><span class="pp-line clamp-2">${esc(p.line || '')}</span>
          <span class="pp-meta">${p.size ? `<span>${esc(p.size)}</span>` : ''}${p.price ? `<span class="mono">${esc(p.price)}</span>` : ''}<span data-tip="How the videos mention it">${esc(mentionText(p))}</span>${p.ready ? `<span class="ok">Ready · ${esc(p.domain)}</span>` : `<span class="warn">${esc(p.state)}</span>`}</span></span>
        <span class="ow-check" aria-hidden="true">${icon('check', 14)}</span></button>`;
    };
    const listEl = $('.pp-list', body);
    if (!st.loaded) return;
    listEl.innerHTML = rowHTML(null) + list.map(rowHTML).join('')
      + (P.error ? callout('warn', 'Couldn’t read the product library', P.error) : '')
      + (!list.length && !P.error ? `<p class="pp-empty subtle">No products on this computer yet — the Offer generator makes one in about an hour.</p>` : '');
    if (!listEl.querySelector('[tabindex="0"]')) { const f = listEl.querySelector('[role=radio]'); if (f) f.tabIndex = 0; }
    fixCovers(listEl);
    const shown = productRow(st.show || st.pick);
    $('.pp-more', body).innerHTML = shown ? moreHTML(shown) : '';
    $('.pp-plugs', body).innerHTML = `<span class="field-label" id="ppPlugsL">Mention it</span>
      <div class="seg${st.pick ? '' : ' dim'}" role="radiogroup" aria-labelledby="ppPlugsL">
        <button type="button" role="radio" class="${st.plugs === '1' ? 'on' : ''}" aria-checked="${st.plugs === '1'}" data-plugs="1" data-fk="plugs-1" tabindex="${st.plugs === '1' ? 0 : -1}">Once, halfway</button>
        <button type="button" role="radio" class="${st.plugs === '2' ? 'on' : ''}" aria-checked="${st.plugs === '2'}" data-plugs="2" data-fk="plugs-2" tabindex="${st.plugs === '2' ? 0 : -1}">Twice</button>
      </div>${st.pick ? '' : '<span class="subtle pp-plugs-note">when a product is picked</span>'}`;
    restoreFocus(body, fk);
  };
  wireMore(body, { onSaved: slug => { st.pick = slug; st.show = slug; emit(); draw(); if (view) paintProducts(); } });
  body.addEventListener('click', e => {
    const row = e.target.closest('.pp-row');
    if (row) {
      const slug = row.dataset.slug || '';
      const p = productRow(slug);
      st.show = slug;
      if (p && !p.ready) { draw(); return; }                 // not sellable yet: the panel below says what's missing
      st.pick = slug;
      setProductPick(slug);
      emit();
      draw();
      if (view) paintProducts();
      return;
    }
    const pl = e.target.closest('[data-plugs]');
    if (pl) {
      st.plugs = pl.dataset.plugs === '2' ? '2' : '1';
      setProductPlugs(st.plugs);
      emit();
      draw();
      if (view) paintProducts();
      return;
    }
    const gen = e.target.closest('[data-act=gen]');
    if (gen) { m.close(); openOfferGenerator(); }
  });
  body.addEventListener('keydown', radioKeys);
  m.el.querySelector('[data-a=done]').addEventListener('click', () => m.close());
  loadProducts(true).then(() => {
    st.loaded = true;
    if (st.pick && !(P.list || []).some(p => p.slug === st.pick && p.ready)) st.pick = '';   // classic: not ready → none
    draw();
  });
  return m;
}

function openOfferGenerator({ fresh = false } = {}) {
  if (fresh && !W.thinking) W.step = 1;
  if (router.current().name === 'products' && view) { setTab('offer'); router.replace('/products?tab=offer'); focusStep(); }
  else router.go('/products?tab=offer');
}

// ── offer packs, generation, more ideas ───────────────────────────────────────────────────────
async function loadPacks() {
  try {
    const d = await api('/api/offers/packs');
    W.packs = Array.isArray(d.packs) ? d.packs : [];
    W.building = d.building || '';
    W.packsErr = '';
  } catch (e) {
    const d = (e && e.data) || {};
    W.packs = Array.isArray(d.packs) ? d.packs : (W.packs || []);
    W.building = d.building || '';
    W.packsErr = (e && e.message) || String(e);
  }
  // reopen where they were: a build still running is followed
  if (W.building && (!W.follow || W.follow.slug !== W.building)) {
    startFollow({ slug: W.building, title: (productRow(W.building) || {}).title || W.building });
  }
  return W.packs;
}

function setPack(pack, name = '') {
  W.pack = pack;
  W.packName = name || packNameOf(pack.file);
  W.idea = 0; W.name = 0; W.extra = []; W.moreErr = '';
  W.customDomain = ''; W.customErr = '';
  const free = (pack.domains || []).find(x => x.free);
  W.domain = free ? free.domain : '';
  const asked = pack.asked || {};
  W.niche = asked.instructions || W.niche;                  // classic fills "About your channel" from the pack
  if (!W.channel && asked.channel) W.channel = asked.channel;
  W.buildErr = '';
}

async function showPack(name, { step = 2, focus = true } = {}) {
  if (!name || W.loadingPack) return;
  W.loadingPack = name;
  paintOffer();
  try {
    const d = await api(`/api/offers/packs/${enc(name)}`);
    if (d.pack) {
      setPack(d.pack, name);
      W.msg = 'Pick one, then Build.';
      W.err = '';
      if (step) W.step = step;
    }
  } catch (e) {
    ui.toast(e.message || 'Could not open that offer', { kind: 'err' });
  } finally {
    W.loadingPack = '';
    paintOffer();
    if (step && focus) focusStep();
  }
}

async function generate() {
  if (W.thinking) return;
  const instructions = W.niche.trim(), channel = W.channel.trim();
  if (!instructions && !channel) {
    W.msg = 'Write a few lines about the channel first.';
    paintOffer();
    const t = view && $('#owNiche', view.root);
    if (t) t.focus();
    return;
  }
  W.thinking = { at: Date.now() };
  W.err = ''; W.msg = '';
  paintOffer();
  tickElapsed();
  let ok = false;
  try {
    const d = await api('/api/offers/pack', { body: { instructions, channel, presenter: presenterPick() } });
    if (d.pack) {
      setPack(d.pack);
      W.msg = 'Pick one, then Build.';
      W.step = 2;
      ok = true;
      loadPacks().then(() => paintOffer());
    } else {
      W.err = 'Nothing came back — try again.';
    }
  } catch (e) {
    W.err = e && e.status === 0 ? `Could not reach Claude: ${e.message}` : ((e && e.message) || 'Nothing came back — try again.');
  } finally {
    W.thinking = null;
    const here = view && view.tab === 'offer';
    paintOffer();
    if (here && ok) focusStep();
    if (!here) {                                             // finished while they were elsewhere
      if (ok) {
        notify.done({
          title: 'Your offer is ready', body: (allIdeas()[0] || {}).title || '',
          onClick: () => openOfferGenerator(), actionLabel: 'Open',
        });
      } else {
        ui.toast('The offer didn’t come back', { kind: 'err', description: W.err, action: { label: 'Open', fn: () => openOfferGenerator() } });
      }
    }
  }
}

async function moreIdeas() {
  if (W.more || !W.pack) return;
  const asked = W.pack.asked || {};
  const niche = (W.niche || asked.instructions || '').trim().slice(0, 600);
  const channel = (W.channel || asked.channel || '').trim().slice(0, 300);
  W.more = { at: Date.now() };
  W.moreErr = '';
  paintOffer();
  tickElapsed();
  try {
    const d = await api('/api/products/ideas', { body: { niche, channel, presenter: presenterPick(), n: 5 } });
    const got = (Array.isArray(d.ideas) ? d.ideas : []).filter(x => x && typeof x === 'object' && x.title);
    W.extra = W.extra.concat(got.map(x => ({ ...x, _extra: true })));
    if (got.length) ui.toast(`${fmt.plural(got.length, 'more idea')}`, { kind: 'ok', timeout: 2400 });
    else W.moreErr = 'Nothing came back — try again.';
  } catch (e) {
    W.moreErr = (e && e.message) || 'Nothing came back — try again.';
  } finally {
    W.more = null;
    paintOffer();
  }
}

// ── the build: one at a time, about an hour ───────────────────────────────────────────────────
async function build() {
  const idea = allIdeas()[W.idea];
  const name = ((W.pack && W.pack.names) || [])[W.name] || {};
  if (!idea || W.starting) return;
  if (followRunning()) {
    ui.toast('A product is already being built — one at a time', { kind: 'warn' });
    return;
  }
  const ok = await ui.confirm({
    title: `Build “${idea.title}”?`,
    text: 'About an hour. Claude writes every lesson, the cover and pictures are drawn, then the PDF and your landing page are put together — it uses your Claude and picture credits. One build at a time; you can close this page meanwhile.',
    ok: 'Build it',
  });
  if (!ok || W.starting) return;
  W.starting = true; W.buildErr = '';
  paintOffer();
  const { _extra, ...cleanIdea } = idea;                    // the whole idea object, as the classic sends it
  try {
    const r = await api('/api/products/build', {
      body: {
        idea: cleanIdea, channel: W.channel.trim(), niche: W.niche.trim(), presenter: presenterPick(),
        domain: W.domain, channel_name: name.name || '', pack_file: (W.pack && W.pack.file) || '',
        host: name.gender ? { name: name.name, gender: name.gender, why: name.why || '' } : null,
        vsl: !!W.vsl,
      },
    });
    if (!r.slug) throw new ApiError('Could not start it.');
    startFollow({ slug: r.slug, title: idea.title, domain: W.domain, startedAt: Date.now() });
    ui.toast(`Building “${idea.title}”`, { kind: 'ok', description: 'About an hour. The log is on this page — you can close it meanwhile.' });
    if (r.note) ui.toast('Built without the presenter’s photo', { kind: 'warn', description: r.note });
  } catch (e) {
    W.buildErr = (e && e.message) || 'Could not start it.';
    if (e && e.status === 409) await loadPacks();         // someone else's build is running: follow that one instead
  } finally {
    W.starting = false;
    paintOffer();
    paintProductsBanner();
  }
}

function startFollow(f) {
  W.follow = { slug: f.slug, title: f.title || f.slug, domain: f.domain || '', startedAt: f.startedAt || 0 };
  ls.set('fs.offerBuild', W.follow);
  W.status = null; W.statusErr = ''; W.sawRunning = false;
  if (view) { paintBuildPanel(); paintProductsBanner(); scheduleBuild(0); }
}
function dismissFollow() {
  W.follow = null; W.status = null; W.statusErr = ''; W.sawRunning = false;
  ls.del('fs.offerBuild');
  if (view) { clearTimeout(view.buildT); paintOffer(); paintProductsBanner(); }
}
function scheduleBuild(ms = BUILD_MS) {
  if (!view) return;
  clearTimeout(view.buildT);
  view.buildT = setTimeout(tickBuild, ms);
}
async function tickBuild() {
  const f = W.follow;
  if (!f || !view) return;                                   // the page was left: the build goes on, the polling stops
  let st = null;
  try {
    st = await api(`/api/products/build/${enc(f.slug)}`);
    W.statusErr = '';
  } catch (e) {
    W.statusErr = (e && e.message) || String(e);
  }
  if (W.follow !== f) return;                                // dismissed meanwhile
  if (st) {
    const was = W.status;
    W.status = st;
    if (st.running) W.sawRunning = true;
    else if (W.sawRunning) {                                // it finished while we watched
      W.sawRunning = false;
      await loadProducts(true);
      const t = (productRow(f.slug) || {}).title || f.title;
      if (st.code === 0) notify.done({ title: 'Your product is built', body: t, onClick: () => openOfferGenerator(), actionLabel: 'Open' });
      else ui.toast(`The build stopped — “${t}”`, { kind: 'err', description: 'The log on the Products page says where.', action: { label: 'Open', fn: () => openOfferGenerator() } });
      if (view) paintProducts();
    } else if (!was) {
      await loadProducts(true);                             // classic: the library reloads when a build is over
      if (view) paintProducts();
    }
  }
  if (!view) return;
  paintBuildPanel();
  paintProductsBanner();
  updateTabBusy();
  if (!st || st.running) scheduleBuild(BUILD_MS);
}

// ── painting: tabs ────────────────────────────────────────────────────────────────────────────
const tabOf = route => (route && route.query && (route.query.tab === 'offer' || route.query.tab === 'offers')) ? 'offer' : 'products';

function setTab(t) {
  if (!view) return;
  const changed = view.tab !== t;
  view.tab = t;
  $$('.tabs [role=tab]', view.root).forEach(b => {
    const on = b.dataset.tab === t;
    b.setAttribute('aria-selected', on ? 'true' : 'false');
    b.tabIndex = on ? 0 : -1;
  });
  $('#prPanelProducts', view.root).hidden = t !== 'products';
  $('#prPanelOffer', view.root).hidden = t !== 'offer';
  paintHeadActions();
  if (t === 'offer') { paintOffer(); if (W.follow && !view.buildT) scheduleBuild(0); }
  else if (changed) paintProducts();
}

function updateTabBusy() {
  if (!view) return;
  const busy = $('.pr-tab-busy', view.root);
  if (busy) {
    const on = !!(W.thinking || W.more || followRunning());
    busy.hidden = !on;
    busy.dataset.tip = W.thinking ? 'Generating an offer' : W.more ? 'Finding more ideas' : on ? 'Building a product' : '';
  }
  const c = $('.pr-count', view.root);
  if (c) { c.hidden = !P.list || !P.list.length; c.textContent = P.list ? String(P.list.length) : ''; }
}

function paintHeadActions() {
  const box = view && $('.pr-head-acts', view.root);
  if (!box) return;
  const empty = P.list && !P.list.length;
  box.innerHTML = view.tab === 'products' && !empty
    ? `<button type="button" class="btn primary" data-act="new-offer">${icon('sparkles', 16)}<span>New offer</span></button>`
    : '';
}

// ── painting: Your products ───────────────────────────────────────────────────────────────────
function bannerHTML() {
  const f = W.follow;
  if (!f) return '';
  const st = W.status;
  const t = (productRow(f.slug) || {}).title || f.title || f.slug;
  if (st && !st.running) {
    return st.code === 0
      ? callout('ok', `“${t}” is built`, '', `<p class="fix"><button type="button" class="link" data-act="tab-offer">See what’s next — the PDF, the landing page and its prompt</button></p>`)
      : callout('err', `The build of “${t}” stopped`, '', `<p class="fix"><button type="button" class="link" data-act="tab-offer">Open the log</button></p>`);
  }
  const last = st && st.lines && st.lines.length ? st.lines[st.lines.length - 1] : 'Starting…';
  return `<button type="button" class="card pr-building" data-act="tab-offer">
    <span class="spinner" aria-hidden="true"></span>
    <span class="pr-building-text"><b>Building “${esc(t)}”</b><span class="mono truncate">${esc(last)}</span></span>
    <span class="pr-building-go">Open ${icon('chevron-right', 16)}</span>
  </button>`;
}
function paintProductsBanner() {
  const slot = view && $('.pr-banner-slot', view.root);
  if (slot) slot.innerHTML = bannerHTML();
}

function pickHTML() {
  const list = P.list || [];
  const { slug, plugs, stored } = productPick();
  const p = slug ? productRow(slug) : null;
  const ready = list.filter(x => x.ready);
  const storedRow = !slug && stored ? productRow(stored) : null;
  if (p) {
    return `<section class="card pr-pick on" aria-label="What AI Avatar videos sell">
      <div class="pr-pick-main">
        ${coverHTML(p, 'sm')}
        <div class="pr-pick-text"><span class="overline">AI Avatar videos sell</span><b class="truncate">${esc(p.title)}</b><span class="mono subtle truncate">${esc(p.domain || '')}</span></div>
      </div>
      <div class="pr-pick-plugs">
        <span class="field-label" id="prPlugsL">Mention it</span>
        <div class="seg" role="radiogroup" aria-labelledby="prPlugsL">
          <button type="button" role="radio" class="${plugs === 1 ? 'on' : ''}" aria-checked="${plugs === 1}" tabindex="${plugs === 1 ? 0 : -1}" data-act="plugs" data-plugs="1" data-fk="plugs-1">Once, halfway</button>
          <button type="button" role="radio" class="${plugs === 2 ? 'on' : ''}" aria-checked="${plugs === 2}" tabindex="${plugs === 2 ? 0 : -1}" data-act="plugs" data-plugs="2" data-fk="plugs-2">Twice</button>
        </div>
      </div>
      <div class="pr-pick-acts">
        <button type="button" class="btn sm" data-act="picker" data-fk="picker">Change</button>
        <button type="button" class="btn sm ghost" data-act="unpick" data-fk="unpick">Stop selling</button>
      </div>
    </section>`;
  }
  const why = storedRow ? `“${storedRow.title}” was picked, but it isn’t ready (${storedRow.state}) — a video can’t sell it yet.` : 'AI Avatar videos sell nothing right now.';
  return `<section class="card pr-pick" aria-label="What AI Avatar videos sell">
    <div class="pr-pick-main">
      <span class="icon-tile">${icon('box', 18)}</span>
      <div class="pr-pick-text"><span class="overline">AI Avatar videos sell</span><b>Nothing</b><span class="subtle">${esc(why)}</span></div>
    </div>
    <div class="pr-pick-acts">
      <button type="button" class="btn sm" data-act="picker" data-fk="picker" ${ready.length ? '' : 'disabled data-tip="No product is ready yet — a ready product has its PDF and a domain"'}>${icon('check', 16)}<span>Pick a product</span></button>
    </div>
  </section>`;
}

function cardHTML(p) {
  const picked = productPick().slug === p.slug;
  return `<button type="button" class="card pr-card${picked ? ' selected' : ''}" data-act="detail" data-slug="${esc(p.slug)}" data-fk="card-${esc(p.slug)}">
    ${coverHTML(p)}
    <span class="pr-card-body">
      <span class="pr-card-top">${stateBadge(p)}${picked ? `<span class="badge accent">${icon('check', 12)}Selling</span>` : ''}</span>
      <span class="pr-card-title clamp-2">${esc(p.title)}</span>
      ${p.line ? `<span class="pr-card-line clamp-2">${esc(p.line)}</span>` : ''}
      <span class="pr-card-meta">${p.size ? `<span>${esc(p.size)}</span>` : ''}${p.price ? `<span class="mono">${esc(p.price)}</span>` : ''}</span>
      <span class="pr-card-mention" data-tip="How the videos mention it">${icon('video', 14)}<span class="truncate">${esc(mentionText(p))}</span></span>
      ${p.domain ? `<span class="pr-card-dom mono">${icon('globe', 12)}<span class="truncate">${esc(p.domain)}</span></span>` : ''}
    </span>
  </button>`;
}

const TUTORIAL = `
  <p><b>Your presenter already teaches something — sell the finished version of it.</b> Open this folder in Claude Code
    and say <i>“build a product for my channel”</i>. It makes, in about an hour:</p>
  <ul>
    <li><b>The book</b> — 60 numbered, illustrated lessons in a PDF (what you need, the steps with real numbers, why it
      works, how people ruin it, where it doesn't hold), a problem index and a one-page cheat sheet. Fact-checked.</li>
    <li><b>The page that sells it</b> — a long landing page, terms and refund pages, a Stripe checkout and a download page,
      ready to publish on Vercel. A launch guide PDF walks you through Stripe, Vercel and your domain.</li>
    <li><b>The videos sell it for you</b> — the <b>PITMASTER</b> style (or any style you attach the book to) mentions a real
      lesson halfway through, shows the book and a card with a QR code, and puts the video's own short link first in the
      description, so Stripe shows which video sold each copy.</li>
  </ul>
  <p class="pr-tut-foot"><span class="mono">README-OFFER.md</span> has the commands; <span class="mono">offer/PLAYBOOK.md</span> is how it should look.</p>`;

function paintProducts() {
  if (!view) return;
  const panel = $('#prPanelProducts', view.root);
  updateTabBusy();
  paintHeadActions();
  if (!panel) return;
  const fk = captureFocus(panel);
  const tutOpen = $('.pr-tut', panel) ? $('.pr-tut', panel).open : null;
  const list = P.list;
  let grid;
  if (!list) grid = `<div class="pr-grid" aria-busy="true">${Array.from({ length: 4 }, () => `<div class="card pr-card sk"><span class="skeleton pr-cover"></span><span class="pr-card-body"><span class="skeleton sk-line" style="width:40%"></span><span class="skeleton sk-line title" style="width:80%"></span><span class="skeleton sk-line" style="width:64%"></span></span></div>`).join('')}</div>`;
  else if (!list.length) grid = '<div class="pr-empty-slot"></div>';
  else grid = `<div class="pr-grid">${list.map(cardHTML).join('')}</div>`;
  panel.innerHTML = `
    <div class="pr-banner-slot">${bannerHTML()}</div>
    ${list && list.length ? pickHTML() : ''}
    ${P.error ? callout('warn', 'Couldn’t read the product library', P.error) : ''}
    <section class="pr-sec" aria-labelledby="prListH">
      <div class="section-head">
        <h2 id="prListH">Your products</h2>
        ${list && list.length ? `<span class="subtle">${fmt.plural(list.length, 'product')} made on this computer · ${list.filter(x => x.ready).length} ready to sell</span>` : ''}
        <span class="spacer"></span>
        <button type="button" class="btn sm ghost" data-act="reload" aria-label="Reload the product library">${icon('refresh', 16)}<span>Reload</span></button>
      </div>
      ${grid}
    </section>
    ${list && list.length ? `<section class="card pr-gen">
      <span class="icon-tile accent">${icon('wand', 18)}</span>
      <div class="pr-gen-text"><b>Offer generator</b><span>Your own product to sell: the PDF, a channel name, a domain and your landing page.</span></div>
      <button type="button" class="btn" data-act="new-offer">Open the offer generator</button>
    </section>` : ''}
    <details class="card pr-tut"${(tutOpen ?? (list && !list.length)) ? ' open' : ''}>
      <summary><span class="icon-tile">${icon('book', 18)}</span><span class="pr-tut-title"><b>Sell your own book from your channel</b><span class="subtle">What Frontier makes, and how the videos sell it</span></span>${icon('chevron-down', 18)}</summary>
      <div class="pr-tut-body">${TUTORIAL}</div>
    </details>`;
  const slot = $('.pr-empty-slot', panel);
  if (slot) {
    slot.replaceWith(ui.empty({
      icon: 'book', title: 'No products yet',
      text: 'Describe your channel and the Offer generator gives you a product, a name, a domain and your landing page — then builds the book in about an hour.',
      action: { label: 'Open the offer generator', primary: true, icon: 'wand', fn: () => openOfferGenerator({ fresh: true }) },
    }));
  }
  fixCovers(panel);
  restoreFocus(panel, fk);
}

// ── painting: the Offer generator wizard ──────────────────────────────────────────────────────
function canGo(n) { return n === 1 || !!W.pack; }

function stepperHTML() {
  const ideas = allIdeas();
  const pickOf = n => {
    if (!W.pack) return '';
    if (n === 1) return W.packName ? packWhen(W.packName) : 'Done';
    if (n === 2) return (ideas[W.idea] || {}).title || '';
    if (n === 3) return ((W.pack.names || [])[W.name] || {}).name || '';
    if (n === 4) return W.domain || 'Later';
    return '';
  };
  return `<nav class="ow-steps" aria-label="Offer generator steps"><ol>${STEPS.map(s => {
    const cur = s.n === W.step;
    const done = !!W.pack && s.n < W.step;
    const ok = canGo(s.n);
    const pick = pickOf(s.n);
    return `<li class="ow-st${cur ? ' cur' : ''}${done ? ' done' : ''}">
      <button type="button" data-act="step" data-step="${s.n}" data-fk="st-${s.n}" ${ok ? '' : 'disabled'} ${cur ? 'aria-current="step"' : ''} aria-label="Step ${s.n}: ${s.label}${pick ? ' — ' + esc(pick) : ''}">
        <span class="ow-num" aria-hidden="true">${done ? icon('check', 14) : s.n}</span>
        <span class="ow-st-text"><span class="ow-st-label">${s.label}</span>${pick && !cur ? `<span class="ow-st-pick truncate">${esc(pick)}</span>` : ''}</span>
      </button></li>`;
  }).join('')}</ol>
  <div class="ow-steps-mini" aria-hidden="true"><span>Step ${W.step} of 5 · ${STEPS[W.step - 1].label}</span><div class="progress thin" style="--p:${(W.step / 5).toFixed(2)}"><i></i></div></div>
  </nav>`;
}

function footHTML(n, primaryNext = true) {
  const next = STEPS[n];
  return `<footer class="ow-foot">
    ${n > 1 ? `<button type="button" class="btn ghost" data-act="step" data-step="${n - 1}" data-fk="back">${icon('arrow-left', 16)}<span>Back</span></button>` : ''}
    <span class="spacer"></span>
    ${next ? `<button type="button" class="btn${primaryNext ? ' primary' : ''}" data-act="step" data-step="${n + 1}" data-fk="next" ${canGo(n + 1) ? '' : 'disabled data-tip="Generate an offer first"'}><span>Next: ${next.label}</span>${icon('arrow-right', 16)}</button>` : ''}
  </footer>`;
}

function headHTML(n, title, text) {
  return `<header class="ow-head"><span class="ow-kicker mono">Step ${n} of 5</span><h2 id="owH" tabindex="-1">${title}</h2>${text ? `<p>${text}</p>` : ''}</header>`;
}

function pastHTML() {
  const packs = W.packs;
  if (packs === null) return `<div class="ow-past"><h3 class="ow-sub">Your offers</h3>${ui.skeleton('line', 2).outerHTML}</div>`;
  if (!packs.length) return W.packsErr ? `<p class="subtle ow-past-err">${esc(W.packsErr)}</p>` : '';
  return `<div class="ow-past"><h3 class="ow-sub">Your offers <span class="subtle">· reopen one to pick again</span></h3>
    <div class="ow-past-list">${packs.map(x => {
      const on = x.name === W.packName;
      const ideas = (x.ideas || []).filter(Boolean);
      const busy = W.loadingPack === x.name;
      return `<button type="button" class="ow-pack${on ? ' on' : ''}" data-act="pack" data-name="${esc(x.name)}" data-fk="pack-${esc(x.name)}" aria-pressed="${on}"${busy ? ' aria-busy="true"' : ''} title="${esc(ideas.join(' · '))}">
        <span class="ow-pack-top"><span class="mono">${esc(packWhen(x.name))}</span>${busy ? '<span class="spinner" aria-hidden="true"></span>' : on ? '<span class="badge accent">Open</span>' : ''}</span>
        <span class="ow-pack-text clamp-2">${esc(x.instructions || x.name)}</span>
        ${ideas.length ? `<span class="ow-pack-ideas truncate">${esc(ideas.join(' · '))}</span>` : ''}
      </button>`;
    }).join('')}</div></div>`;
}

function stepDescribe() {
  const th = W.thinking;
  return `${headHTML(1, 'Describe your channel', 'Describe your channel → get a product, a name, a domain and your landing page.')}
    <div class="ow-body">
      <div class="field">
        <label class="field-label" for="owNiche">About your channel</label>
        <textarea id="owNiche" class="textarea" rows="4" data-bind="niche" data-fk="niche" maxlength="3000" placeholder="Mexican grandma cooks family recipes. Viewers want the measurements. Cookbook around $30."${th ? ' readonly' : ''}>${esc(W.niche)}</textarea>
      </div>
      <div class="field">
        <label class="field-label" for="owCh">YouTube link <span class="opt">(optional)</span></label>
        <input id="owCh" class="input" type="url" inputmode="url" autocomplete="off" spellcheck="false" maxlength="300" data-bind="channel" data-fk="channel" placeholder="https://www.youtube.com/@yourchannel" value="${esc(W.channel)}"${th ? ' readonly' : ''}>
      </div>
      <div class="ow-go">
        <button type="button" class="btn primary lg" data-act="generate" data-fk="generate"${th ? ' disabled aria-busy="true"' : ''}>${th ? '<span class="spinner" aria-hidden="true"></span><span>Thinking…</span>' : `${icon('sparkles', 18)}<span>Generate the offer</span>`}</button>
        <span class="ow-msg" role="status">${th
          ? `<span>1–2 min</span><span class="mono" data-elapsed="${th.at}">${fmt.dur((Date.now() - th.at) / 1000)}</span>`
          : W.msg ? `<span>${esc(W.msg)}</span>` : `<span class="subtle">${kbd('mod+enter')} generates</span>`}</span>
      </div>
      <p class="field-hint">One Claude call: three product ideas held against what other AI-avatar channels sell, five channel names, checked .com domains, pricing, the lines for YouTube and a launch plan.${th ? ' You can leave this page — it carries on.' : ''}</p>
      ${W.err ? callout('err', 'The offer didn’t come back', W.err) : ''}
    </div>
    ${pastHTML()}
    ${footHTML(1, false)}`;
}

function ideaCard(it, k) {
  const on = k === W.idea;
  const more = [['Market', it.market], ['Buyers', it.who], ['In a video', it.mention], ['Watch out', it.risk]].filter(([, v]) => v);
  const size = it.size && it.unit ? `${it.size} ${it.unit}s` : it.size ? String(it.size) : '';
  const meta = [size, it.price_usd ? `$${it.price_usd}` : ''].filter(Boolean).join(' · ');
  return `<div class="ow-card ow-idea${on ? ' on' : ''}" role="radio" aria-checked="${on}" tabindex="${on ? 0 : -1}" data-act="idea" data-i="${k}" data-fk="idea-${k}">
    <div class="ow-card-top"><span class="badge">${esc(kindLabel(it.kind))}</span>${it._extra ? '<span class="badge outline">More ideas</span>' : ''}<span class="ow-check" aria-hidden="true">${icon('check', 14)}</span></div>
    <b class="ow-idea-title">${esc(it.title)}</b>
    ${it.promise ? `<p class="ow-idea-promise">${esc(it.promise)}</p>` : ''}
    ${meta ? `<p class="ow-idea-meta mono">${esc(meta)}</p>` : ''}
    ${more.length ? `<details class="ow-idea-more"><summary>More</summary><dl>${more.map(([a, b]) => `<div><dt>${a}</dt><dd>${esc(b)}</dd></div>`).join('')}</dl></details>` : ''}
  </div>`;
}

function stepProduct() {
  const ideas = allIdeas();
  return `${headHTML(2, 'Pick the product', W.pack.positioning ? esc(W.pack.positioning) : 'What your channel sells. “More” holds the market, the buyers and what to watch out for.')}
    <div class="ow-ideas" role="radiogroup" aria-labelledby="owH">${ideas.map(ideaCard).join('')}</div>
    <div class="ow-more-row">
      <button type="button" class="btn sm${W.more ? ' loading' : ''}" data-act="more-ideas" data-fk="more-ideas"${W.more ? ' disabled' : ''}>${icon('sparkles', 16)}<span>More ideas</span></button>
      <span class="subtle">${W.more ? `Thinking… about a minute · <span class="mono" data-elapsed="${W.more.at}">${fmt.dur((Date.now() - W.more.at) / 1000)}</span>` : 'Five more for the same channel — one more Claude call, about a minute.'}</span>
    </div>
    ${W.moreErr ? callout('err', 'No more ideas came back', W.moreErr) : ''}
    ${footHTML(2)}`;
}

function stepName() {
  const names = W.pack.names || [];
  const people = !names.length || names.some(n => n && n.gender);   // packs before 10-11 named brands, not hosts
  return `${headHTML(3, 'Name the channel', people ? 'Named after your host. The product keeps its own name.'
    : 'An older offer — generate it again for your host’s name.')}
    ${names.length ? `<div class="ow-names" role="radiogroup" aria-labelledby="owH">${names.map((n, k) => {
      const on = k === W.name;
      return `<button type="button" class="ow-card ow-name${on ? ' on' : ''}" role="radio" aria-checked="${on}" tabindex="${on ? 0 : -1}" data-act="name" data-n="${k}" data-fk="name-${k}">
        <span class="ow-card-top"><b>${esc(n.name)}</b><span class="ow-check" aria-hidden="true">${icon('check', 14)}</span></span>
        ${n.handle ? `<span class="mono subtle">${esc(n.handle)}</span>` : ''}
        ${n.why ? `<span class="ow-name-why">${esc(n.why)}</span>` : ''}
      </button>`;
    }).join('')}</div>` : `<p class="subtle">No channel names came back in this offer — the build uses the product’s own name.</p>`}
    ${footHTML(3)}`;
}

function stepDomain() {
  const doms = W.pack.domains || [];
  const inPack = doms.some(x => x.domain === W.domain);
  const note = String(W.pack.domain_price || '').trim();
  return `${headHTML(4, 'Pick a domain', '$11.25/yr on Vercel. Buy it there and it connects to your landing page by itself.')}
    <div class="ow-domains" role="radiogroup" aria-labelledby="owH">
      ${doms.map(x => {
        const on = x.domain === W.domain;
        const taken = x.free === false;
        const state = x.free ? `<span class="ow-dom-state ok">${icon('check', 12)}available</span>`
          : taken ? `<span class="ow-dom-state err">${icon('x', 12)}taken</span>` : `<span class="ow-dom-state">${icon('help', 12)}not checked</span>`;
        return `<button type="button" class="ow-dom${on ? ' on' : ''}${taken ? ' taken' : ''}" role="radio" aria-checked="${on}" tabindex="${on ? 0 : -1}" data-act="domain" data-d="${esc(x.domain)}" data-fk="dom-${esc(x.domain)}"${taken ? ' aria-disabled="true" disabled' : ''}>
          <span class="mono ow-dom-name">${esc(x.domain)}</span>${state}</button>`;
      }).join('')}
      <button type="button" class="ow-dom ow-dom-later${!W.domain ? ' on' : ''}" role="radio" aria-checked="${!W.domain}" tabindex="${!W.domain ? 0 : -1}" data-act="domain" data-d="" data-fk="dom-later">
        <span class="ow-dom-name">Decide later</span><span class="ow-dom-state">set it on the product</span></button>
    </div>
    <div class="field ow-custom${W.customErr ? ' err' : ''}">
      <label class="field-label" for="owDom">Or type your own</label>
      <div class="ow-custom-row">
        <input id="owDom" class="input mono" data-bind="customDomain" data-fk="custom" placeholder="yourbook.com" value="${esc(W.customDomain || (!inPack && W.domain ? W.domain : ''))}" autocomplete="off" spellcheck="false" autocapitalize="off" inputmode="url">
        <button type="button" class="btn" data-act="custom-domain" data-fk="custom-use">Use it</button>
      </div>
      <p class="field-hint">${esc(W.customErr || 'A domain you own or will buy — the videos’ QR codes and short links point there.')}</p>
    </div>
    ${W.domain ? `<div class="ow-buy"><a class="btn" href="${esc(vbuy(W.domain))}" target="_blank" rel="noopener">${icon('external', 16)}<span>Buy ${esc(W.domain)} on Vercel</span></a></div>` : ''}
    ${note ? `<p class="field-hint ow-note">${esc(note[0].toUpperCase() + note.slice(1))}.</p>` : ''}
    ${footHTML(4)}`;
}

function copyLine(label, t) {
  if (!t) return '';
  return `<div class="ow-line"><span class="ow-line-label">${esc(label)}</span><p class="ow-line-text">${esc(t)}</p>
    <button type="button" class="btn xs" data-act="copy" data-copy="${esc(t)}" aria-label="Copy the ${esc(label.toLowerCase())}">${icon('copy', 14)}<span>Copy</span></button></div>`;
}

function stepBuild() {
  const ideas = allIdeas();
  const idea = ideas[W.idea] || {};
  const name = (W.pack.names || [])[W.name] || {};
  const f = funnelLines();
  const pr = W.pack.pricing || {};
  const size = idea.size && idea.unit ? `${idea.size} ${idea.unit}s` : '';
  const meta = [size, idea.price_usd ? `$${idea.price_usd}` : ''].filter(Boolean).join(' · ');
  const busy = followRunning();
  const other = busy && W.follow ? ((productRow(W.follow.slug) || {}).title || W.follow.title) : '';
  const similar = (W.pack.similar || []).slice(0, 5);
  return `${headHTML(5, `Build “${esc(idea.title || 'the product')}”`, '~1 hour. You can close this.')}
    <dl class="ow-summary">
      <div><dt>Product</dt><dd><b>${esc(idea.title || '—')}</b>${meta ? `<span class="mono subtle">${esc(meta)}</span>` : ''}</dd><button type="button" class="btn xs ghost" data-act="step" data-step="2">Change</button></div>
      <div><dt>Channel name</dt><dd><b>${esc(name.name || '—')}</b>${name.handle ? `<span class="mono subtle">${esc(name.handle)}</span>` : ''}</dd><button type="button" class="btn xs ghost" data-act="step" data-step="3">Change</button></div>
      <div><dt>Domain</dt><dd>${W.domain ? `<b class="mono">${esc(W.domain)}</b>` : '<span class="subtle">Decide later — set it on the product</span>'}</dd><button type="button" class="btn xs ghost" data-act="step" data-step="4">Change</button></div>
    </dl>
    <h3 class="ow-sub">Copy into YouTube</h3>
    <div class="ow-lines">
      ${copyLine('Description', f.description_first_line)}${copyLine('Pinned comment', f.pinned_comment)}
      ${(f.mention_lines || []).slice(0, 2).map(t => copyLine('Host says', t)).join('')}
    </div>
    <details class="ow-plan">
      <summary>${icon('chart', 16)}<span>Price, market and launch plan</span>${icon('chevron-down', 16)}</summary>
      <div class="ow-plan-body">
        <p>Launch <span class="mono">$${esc(String(pr.launch_usd || ''))}</span> → <span class="mono">$${esc(String(pr.regular_usd || ''))}</span> · ${esc(String(pr.guarantee_days || 14))}-day refund. ${esc(pr.bundle || '')}</p>
        ${similar.length ? `<p><i>Sells already:</i> ${similar.map(x => `${esc(x.product)} (<span class="mono">$${esc(String(x.price || '?'))}</span>)`).join(' · ')}</p>` : ''}
        ${(W.pack.launch || []).length ? `<ol>${W.pack.launch.map(t => `<li>${esc(t)}</li>`).join('')}</ol>` : ''}
      </div>
    </details>
    <label class="switch ow-vsl"><input type="checkbox" data-bind="vsl" data-fk="vsl" ${W.vsl ? 'checked' : ''}><span class="sw-track"></span><span class="sw-label">Sales video (VSL) on top of the landing page <span class="subtle">— ~2 min, the host sells it with the real book on screen · +10–15 min, ~$0.50</span></span></label>
    ${W.buildErr ? callout('err', 'It didn’t start', W.buildErr) : ''}
    <footer class="ow-foot">
      <button type="button" class="btn ghost" data-act="step" data-step="4" data-fk="back">${icon('arrow-left', 16)}<span>Back</span></button>
      <span class="spacer"></span>
      <span class="ow-foot-note">${busy ? `One build at a time — “${esc(other)}” is building` : '~1 hour. You can close this.'}</span>
      <button type="button" class="btn primary${W.starting ? ' loading' : ''}" data-act="build" data-fk="build"${busy || W.starting ? ' disabled' : ''}${busy ? ' data-tip="A product is already being built — one at a time"' : ''}>${icon('rocket', 16)}<span>Build “${esc(idea.title || 'the product')}”</span></button>
    </footer>`;
}

function stepHTML() {
  if (W.step > 1 && !W.pack) W.step = 1;
  if (W.step === 2) return stepProduct();
  if (W.step === 3) return stepName();
  if (W.step === 4) return stepDomain();
  if (W.step === 5) return stepBuild();
  return stepDescribe();
}

function buildPanelHTML() {
  const f = W.follow;
  if (!f) return '';
  const st = W.status;
  const p = productRow(f.slug);
  const title = (p && p.title) || f.title || f.slug;
  const lines = (st && Array.isArray(st.lines)) ? st.lines : [];
  const running = !st || st.running;
  const done = st && !st.running && st.code === 0;
  const dom = (p && p.domain) || f.domain || '';
  let head, extra = '';
  if (!st) {
    head = `<span class="spinner" aria-hidden="true"></span><div class="ow-build-title"><b>Checking “${esc(title)}”…</b><span class="subtle">${W.statusErr ? esc('Couldn’t check the build: ' + W.statusErr) : 'Reading its log.'}</span></div>`;
  } else if (running) {
    head = `<span class="spinner" aria-hidden="true"></span><div class="ow-build-title"><b>Building “${esc(title)}”</b><span class="subtle">About an hour. You can close this page — the build goes on.${f.startedAt ? ` Started ${esc(fmt.ago(f.startedAt / 1000))}.` : ''}</span></div>
      <span class="status run"><i class="dot"></i>Building</span>`;
  } else if (done) {
    head = `<span class="ow-build-ic ok">${icon('check-circle', 22)}</span><div class="ow-build-title"><b>Done ✓ “${esc(title)}”</b><span class="subtle">The PDF, the landing page and its prompt are ready.</span></div>
      <button type="button" class="btn icon ghost sm" data-act="dismiss-build" aria-label="Dismiss">${icon('x', 16)}</button>`;
    extra = `<div class="ow-done" data-slug="${esc(f.slug)}">
      <div class="ow-done-acts">
        <button type="button" class="btn sm" data-act="pdf">${icon('folder-open', 16)}<span>Show the PDF</span></button>
        <a class="btn sm" href="/preview/${enc(f.slug)}/" target="_blank" rel="noopener">${icon('external', 16)}<span>Landing page</span></a>
        <button type="button" class="btn sm" data-act="lp">${icon('copy', 16)}<span>Copy landing page prompt</span></button>
        <button type="button" class="btn sm" data-act="use-built">${icon('check', 16)}<span>Use in my videos</span></button>
        ${p ? `<button type="button" class="btn sm ghost" data-act="detail" data-slug="${esc(f.slug)}">${icon('sliders', 16)}<span>Product details</span></button>` : ''}
      </div>
      <ol class="ow-next">
        <li>Paste the prompt into Claude Code — it builds your page and puts it online (Vercel + Stripe).</li>
        <li>Buy ${dom ? `<a class="link" href="${esc(vbuy(dom))}" target="_blank" rel="noopener">${esc(dom)}</a>` : 'your domain'} on Vercel${dom ? '' : ' — then set it on the product'}.</li>
      </ol>
      <button type="button" class="btn sm ghost" data-act="new-after">${icon('plus', 16)}<span>Start a new offer</span></button>
    </div>`;
  } else {
    head = `<span class="ow-build-ic err">${icon('alert-circle', 22)}</span><div class="ow-build-title"><b>It stopped — “${esc(title)}”</b><span class="subtle">The log above says where.</span></div>
      <button type="button" class="btn icon ghost sm" data-act="dismiss-build" aria-label="Dismiss">${icon('x', 16)}</button>`;
    extra = `<div class="ow-done" data-slug="${esc(f.slug)}">
      ${callout('err', '', '', `<p>It stopped — the log above says where. Ask Claude Code to finish it: <span class="mono">“finish the product ${esc(f.slug)}”</span>.</p>`)}
      <div class="ow-done-acts">
        <button type="button" class="btn sm" data-act="copy-finish">${icon('copy', 16)}<span>Copy “finish the product ${esc(f.slug)}”</span></button>
        <button type="button" class="btn sm" data-act="ask">${icon('terminal', 16)}<span>Ask Claude Code</span></button>
      </div>
    </div>`;
  }
  const logText = lines.length ? lines.join('\n') : (running ? 'Starting… the first lines appear in a moment.' : 'The log is empty.');
  return `<section class="card ow-build${done ? ' done' : st && !running ? ' failed' : ''}" aria-label="Product build" aria-live="polite">
    <header class="ow-build-head">${head}</header>
    <pre class="ow-log" tabindex="0" aria-label="Build log">${esc(logText)}</pre>
    ${extra}
  </section>`;
}
function paintBuildPanel() {
  const slot = view && $('.ow-build-slot', view.root);
  if (!slot) return;
  const html = buildPanelHTML();
  if (html !== slot._html) {                         // redrawn only when the log or the state moved
    const fk = captureFocus(slot);
    const old = $('.ow-log', slot);
    const stuck = !old || old.scrollTop + old.clientHeight >= old.scrollHeight - 30;
    const top = old ? old.scrollTop : 0;
    slot.innerHTML = html;
    slot._html = html;
    const pre = $('.ow-log', slot);
    if (pre) pre.scrollTop = stuck ? pre.scrollHeight : top;   // the log follows its last line unless scrolled up
    restoreFocus(slot, fk);
  }
  const bb = view && $('[data-act=build]', view.root);
  if (bb && view.tab === 'offer' && W.step === 5) {
    const busy = followRunning();
    if (bb.disabled !== (busy || W.starting)) paintOffer();  // the Build button follows "one at a time"
  }
}

function paintOffer() {
  if (!view) return;
  updateTabBusy();
  const panel = $('#prPanelOffer', view.root);
  if (!panel || view.tab !== 'offer') return;
  const fk = captureFocus(panel);
  const bhtml = buildPanelHTML();
  panel.innerHTML = `<div class="ow">
    <div class="ow-build-slot">${bhtml}</div>
    ${stepperHTML()}
    <section class="card ow-panel" aria-labelledby="owH">${stepHTML()}</section>
  </div>`;
  $('.ow-build-slot', panel)._html = bhtml;
  const pre = $('.ow-log', panel);
  if (pre) pre.scrollTop = pre.scrollHeight;
  fixCovers(panel);
  restoreFocus(panel, fk);
}

/** after a step change the user asked for: bring the wizard into view and put focus on the step's heading */
function focusStep() {
  if (!view || view.tab !== 'offer') return;
  requestAnimationFrame(() => {
    if (!view) return;
    const steps = $('.ow-steps', view.root);
    if (steps && steps.getBoundingClientRect().top < 0) steps.scrollIntoView({ block: 'start', behavior: 'smooth' });
    const a = document.activeElement;
    const typing = a && view.root.contains(a) && a.matches('input, textarea');
    const hd = $('#owH', view.root);
    if (hd && !typing && !document.querySelector('.ov')) hd.focus({ preventScroll: true });
  });
}

function goStep(n) {
  n = Math.max(1, Math.min(5, +n || 1));
  if (!canGo(n)) return;
  W.step = n;
  paintOffer();
  const hd = view && $('#owH', view.root);
  if (hd) hd.focus({ preventScroll: true });
  const steps = view && $('.ow-steps', view.root);
  if (steps && steps.getBoundingClientRect().top < 0) steps.scrollIntoView({ block: 'start', behavior: 'smooth' });
}

function tickElapsed() {
  if (!view) return;
  clearInterval(view.tickT);
  view.tickT = setInterval(() => {
    if (!view) return;
    const els = $$('[data-elapsed]', view.root);
    if (!els.length && !W.thinking && !W.more) { clearInterval(view.tickT); view.tickT = 0; return; }
    els.forEach(el => { el.textContent = fmt.dur((Date.now() - +el.dataset.elapsed) / 1000); });
  }, 1000);
}

// ── events ────────────────────────────────────────────────────────────────────────────────────
async function onClick(e) {
  if (!view) return;
  const b = e.target.closest('[data-act], [role=tab]');
  if (!b || !view.root.contains(b)) return;
  if (b.getAttribute('role') === 'tab') { setTab(b.dataset.tab); router.replace(b.dataset.tab === 'offer' ? '/products?tab=offer' : '/products'); return; }
  const act = b.dataset.act;
  if (MORE_ACTS.has(act)) { moreAction(b, { onSaved: () => paintProducts() }); return; }
  switch (act) {
    case 'detail': openDetail(b.dataset.slug); break;
    case 'reload': loadProducts(true).then(() => paintProducts()); break;
    case 'new-offer': openOfferGenerator({ fresh: true }); break;
    case 'tab-offer': openOfferGenerator(); break;
    case 'picker': openProductPicker({ onPick: () => paintProducts() }); break;
    case 'unpick': setProductPick(''); paintProducts(); break;
    case 'plugs': setProductPlugs(b.dataset.plugs); paintProducts(); break;
    case 'generate': generate(); break;
    case 'pack': showPack(b.dataset.name); break;
    case 'step': goStep(b.dataset.step); break;
    case 'idea':
      if (e.target.closest('details')) return;                // clicking inside "More" does not select (classic)
      W.idea = +b.dataset.i || 0; paintOffer(); break;
    case 'name': W.name = +b.dataset.n || 0; paintOffer(); break;
    case 'domain':
      if (b.getAttribute('aria-disabled') === 'true') return; // taken domains can't be picked
      W.domain = b.dataset.d || ''; W.customDomain = ''; W.customErr = ''; paintOffer(); break;
    case 'custom-domain': {
      const v = cleanDomain(W.customDomain);
      if (!DOMAIN_RE.test(v)) { W.customErr = 'That doesn’t look like a domain — e.g. grandmaskitchen.com'; paintOffer(); break; }
      W.domain = v; W.customDomain = v; W.customErr = ''; paintOffer();
      break;
    }
    case 'more-ideas': moreIdeas(); break;
    case 'copy': {
      const ok = await copyText(b.dataset.copy || '');
      const s = $('span', b);
      if (ok && s) { s.textContent = 'Copied'; setTimeout(() => { if (s.isConnected) s.textContent = 'Copy'; }, 1800); }
      break;
    }
    case 'build': build(); break;
    case 'dismiss-build': dismissFollow(); break;
    case 'new-after': dismissFollow(); W.step = 1; paintOffer(); focusStep(); break;
    case 'use-built': {
      const slug = W.follow && W.follow.slug;
      if (!slug) break;
      setProductPick(slug);                                   // classic "Use in this video"
      await loadProducts(true);
      const p = productRow(slug);
      ui.toast(p && p.ready ? `AI Avatar videos sell “${p.title}”` : 'Picked — it needs a domain before a video can sell it', {
        kind: p && p.ready ? 'ok' : 'warn',
        action: p && !p.ready ? { label: 'Set the domain', fn: () => openDetail(slug) } : null,
      });
      setTab('products'); router.replace('/products');
      break;
    }
    case 'ask': {
      const slug = W.follow && W.follow.slug;
      try { const sh = await import('../shell.js'); sh.openAskClaude({ context: `The product build “${slug}” stopped` }); } catch { copyText(`finish the product ${slug}`); }
      break;
    }
    default: break;
  }
}

function onInput(e) {
  const k = e.target.dataset && e.target.dataset.bind;
  if (!k) return;
  W[k] = e.target.type === 'checkbox' ? e.target.checked : e.target.value;
  if (k === 'customDomain' && W.customErr) {
    W.customErr = '';
    const f = e.target.closest('.field');
    if (f) { f.classList.remove('err'); const hint = $('.field-hint', f); if (hint) hint.textContent = 'A domain you own or will buy — the videos’ QR codes and short links point there.'; }
  }
  if (k === 'niche' && W.msg) { W.msg = ''; const m = view && $('.ow-msg', view.root); if (m && !W.thinking) m.innerHTML = `<span class="subtle">${kbd('mod+enter')} generates</span>`; }
}

function onKey(e) {
  if (!view) return;
  if (e.target.closest && e.target.closest('[role=tablist]') && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
    e.preventDefault();
    const t = view.tab === 'offer' ? 'products' : 'offer';
    setTab(t); router.replace(t === 'offer' ? '/products?tab=offer' : '/products');
    const tb = $(`[role=tab][data-tab="${t}"]`, view.root);
    if (tb) tb.focus();
    return;
  }
  if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && e.target.matches && e.target.matches('#owNiche, #owCh')) { e.preventDefault(); generate(); return; }
  if (e.key === 'Enter' && e.target.matches && e.target.matches('#owCh')) { e.preventDefault(); generate(); return; }
  if (e.key === 'Enter' && e.target.matches && e.target.matches('#owDom')) {
    e.preventDefault();
    const b = $('[data-act=custom-domain]', view.root);
    if (b) b.click();
    return;
  }
  radioKeys(e);
}

// ── the page ──────────────────────────────────────────────────────────────────────────────────
export default {
  id: 'products',
  title: 'Products',
  icon: 'box',
  render(root, route) {
    root.innerHTML = `<div class="page products-page">
      <header class="page-head">
        <div class="ph-icon">${icon('box', 20)}</div>
        <div class="ph-text"><h1>Products</h1><p>Sell your own book from your channel. Your AI Avatar host mentions it in the video, with the cover, price and a QR code on screen.</p></div>
        <div class="ph-actions pr-head-acts"></div>
      </header>
      <div class="tabs" role="tablist" aria-label="Products">
        <button type="button" class="tab" role="tab" id="prTabProducts" aria-controls="prPanelProducts" data-tab="products">${icon('book', 16)}<span>Your products</span><span class="count pr-count" hidden></span></button>
        <button type="button" class="tab" role="tab" id="prTabOffer" aria-controls="prPanelOffer" data-tab="offer">${icon('wand', 16)}<span>Offer generator</span><span class="pr-tab-busy" hidden><span class="spinner" aria-hidden="true"></span><span class="sr-only">working</span></span></button>
      </div>
      <div class="pr-panel" role="tabpanel" id="prPanelProducts" aria-labelledby="prTabProducts" tabindex="-1"></div>
      <div class="pr-panel" role="tabpanel" id="prPanelOffer" aria-labelledby="prTabOffer" tabindex="-1" hidden></div>
    </div>`;
    view = { root, tab: null, offs: [], buildT: 0, tickT: 0 };
    root.addEventListener('click', onClick);
    root.addEventListener('input', onInput);
    root.addEventListener('keydown', onKey);
    view.offs.push(bus.on('pick-product', () => { if (view && view.tab === 'products') paintProducts(); }));

    setTab(tabOf(route));
    paintProducts();
    if (W.thinking || W.more) tickElapsed();

    loadProducts(true).then(() => { if (!view) return; paintProducts(); if (view.tab === 'offer') paintOffer(); });
    loadPacks().then(() => {
      if (!view) return;
      // first visit: reopen the newest offer (classic), unless something is already open or being made
      if (!W.booted && !W.pack && !W.thinking && W.packs && W.packs.length) {
        W.booted = true;
        showPack(W.packs[0].name, { step: W.follow ? 0 : 2, focus: false });
      } else {
        W.booted = true;
        paintOffer();
      }
    });
    if (W.follow) scheduleBuild(0);
    if (route && route.query && route.query.p) loadProducts().then(() => { if (view) openDetail(route.query.p); });

    return () => {
      if (!view) return;
      clearTimeout(view.buildT);
      clearInterval(view.tickT);
      view.offs.forEach(off => off());
      root.removeEventListener('click', onClick);
      root.removeEventListener('input', onInput);
      root.removeEventListener('keydown', onKey);
      view = null;
    };
  },
  /** same page, new query: switch the tab without a re-render; ?p=<slug> opens that product */
  update(route) {
    if (!view) return;
    const t = tabOf(route);
    if (t !== view.tab) setTab(t);
    if (route && route.query && route.query.p) loadProducts().then(() => { if (view) openDetail(route.query.p); });
  },
};
