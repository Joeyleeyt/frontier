// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/pickers.js (P1)
// The bridge to the pickers other pages own (styles.js, voices.js, avatars.js, products.js, brands.js,
// projects.js). Each is imported only when a click needs it, so a missing or broken module never breaks Home:
// the click says what happened and offers a way on instead.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { ui, router } from '../core.js';
import * as D from '../draft.js';

const WHAT = {
  styles: 'The style library', voices: 'The voice library', avatars: 'The presenter library',
  products: 'The product library', brands: 'The brand editor', projects: 'The project view',
};
const PAGE = { styles: '/styles', voices: '/voices', avatars: '/avatars', products: '/products', brands: '/brands', projects: '/projects' };

/** the named export of pages/<mod>.js, or null (after saying so) */
export async function load(mod, fn, { quiet = false } = {}) {
  try {
    const m = await import(`../pages/${mod}.js`);
    if (typeof m[fn] === 'function') return m[fn];
    throw new Error(`pages/${mod}.js has no ${fn}()`);
  } catch (e) {
    console.warn(`[home] ${mod}.${fn}`, e);
    if (!quiet) {
      ui.toast(`${WHAT[mod] || 'That window'} didn’t open`, {
        kind: 'warn', description: 'It’s still being put together. The classic page has every feature meanwhile.',
        action: { label: 'Open classic', fn: () => { location.href = '/classic'; } },
      });
    }
    return null;
  }
}

function run(fn, args, label) {
  try {
    const r = fn(args);
    if (r && typeof r.catch === 'function') r.catch(e => { console.error(e); ui.toast(`${label} hit a problem`, { kind: 'err', description: e.message || String(e) }); });
    return r;
  } catch (e) {
    console.error(e);
    ui.toast(`${label} hit a problem`, { kind: 'err', description: e.message || String(e) });
    return null;
  }
}

/** the style library as a picker; falls back to a plain menu of this studio's styles */
export async function pickStyle(anchor) {
  const fn = await load('styles', 'openStylePicker', { quiet: true });
  if (fn) {
    return run(fn, {
      tab: D.draft.tab,
      current: { style: D.draft.style, auto: D.isAI() },
      onPick(p) {
        if (!p) return;
        if (typeof p === 'string') D.setStyle(p);
        else D.setStyle(p.style || p.name, { auto: p.auto, studio: p.studio });
      },
    }, 'The style library');
  }
  // fallback: every style of this studio in a menu (✨ AI Style first, then the catalogue order)
  const list = D.channels();
  const ai = list.find(c => c.auto_style);
  const items = [];
  if (ai) items.push({ label: '✨ AI Style', hint: D.AI_SHORT, icon: 'sparkles', checked: D.isAI(), onClick: () => D.setStyle(ai.name, { auto: true }) });
  for (const c of list) {
    const [nm, sub] = String(c.label || c.name).split(' — ');
    items.push({
      label: c.auto_style ? `${nm} · one fixed look` : nm, hint: sub || c.tagline || '', icon: 'styles',
      checked: D.draft.style === c.name && !D.isAI(),
      onClick: () => D.setStyle(c.name, c.auto_style ? { auto: false } : {}),
    });
  }
  items.push('-', { label: 'Open the style library page', icon: 'arrow-up-right', onClick: () => router.go('/styles') });
  return ui.menu(anchor, items, { width: 340 });
}

/** the voice library (mode 'own' opens on "My own voiceover") */
export async function pickVoice(mode = D.draft.voMode) {
  const fn = await load('voices', 'openVoicePicker');
  if (!fn) return null;
  return run(fn, {
    style: D.draft.style, mode, byo: D.draft.byo || undefined,
    onPicked(v, data) { D.voicePicked(data && Array.isArray(data.providers) ? data : v); },
    onOwn(byo) {
      if (byo && byo.id) D.setOwnVoiceover(byo);
      else if (byo === null) D.setVoiceMode('ai');
    },
  }, 'The voice library');
}

/** the presenter library; picking turns the presenter on (switching to AI AVATAR when this channel has none) */
export async function pickAvatar() {
  const info = D.avatarInfo();
  if (!info.offered) {
    D.setStudio('avatar');
    const c = D.channel();
    ui.toast('Studio: AI Avatar', { kind: 'info', timeout: 3000, description: `Presenter videos live here${c ? ` — style ${String(c.label || c.name).split(' — ')[0]}` : ''}.` });
  }
  const fn = await load('avatars', 'openAvatarPicker');
  if (!fn) return null;
  const cur = D.avatarInfo();
  return run(fn, {
    style: D.draft.style, studio: D.draft.tab,
    current: { id: cur.id, seconds: cur.seconds, count: cur.count },
    onPick(p) {
      if (!p) return;
      const id = typeof p === 'string' ? p : p.id;
      D.setAvatar({ id, seconds: p.seconds, count: p.count });
      if (D.avatarInfo().offered && !D.featOn('avatar')) D.setFeat('avatar', true);
    },
  }, 'The presenter library');
}

/** the character picker (channels with a recurring character) */
export async function pickCharacter() {
  const fn = await load('avatars', 'openCharacterPicker');
  if (!fn) return null;
  const ci = D.characterInfo();
  return run(fn, {
    style: D.draft.style,
    current: { rel: ci.rel, image: ci.rel, text: ci.text, touched: D.draft.charTouched },
    onPick(p) {
      if (!p) return;
      D.setCharacter(typeof p === 'string' ? { rel: p } : p);
    },
  }, 'The character picker');
}

/** the product picker (AI AVATAR) */
export async function pickProduct() {
  const fn = await load('products', 'openProductPicker');
  if (!fn) return null;
  return run(fn, {
    current: { slug: D.draft.product, plugs: parseInt(D.draft.plugs, 10) || 1 },
    onPick(p) {
      if (p === null || p === undefined) { D.setProduct(''); return; }
      D.setProduct(p);
    },
  }, 'The product library');
}

/** the brand editor ("Manage brand profiles"); falls back to the Brand Profiles page */
export async function editBrand(id = '', onSaved) {
  const fn = await load('brands', 'openBrandEditor', { quiet: true });
  if (!fn) { router.go(id ? `/brands/${encodeURIComponent(id)}` : '/brands'); return null; }
  return run(fn, { id, onSaved }, 'The brand editor');
}

/** a finished video; falls back to the project page */
export async function openProject(slug) {
  const fn = await load('projects', 'openProject', { quiet: true });
  if (!fn) { router.go(`/projects/${encodeURIComponent(slug)}`); return null; }
  return run(fn, slug, 'The project view');
}

export { PAGE };
