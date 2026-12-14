// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · draft.js (P1) — the composer model
//
// Everything the classic page (ui.html) decides before POST /api/run, ported 1:1: the three studios and the
// channel per studio (fr.tab, fr.ch, fr.ch.<tab>), ✨ AI Style (fr.auto, auto_style only for channels that offer
// it), the feature switches (fr.feat2.<style>, offeredOf, featOn, featPayload), the presenter (fr.avpick.<style>,
// fr.avcount.<style>, seconds ≤ 30; HeyGen by default), the character (fr.char.<style>), the product (fr.product, fr.plugs), the voice
// (GET /api/voice; own voiceover = byo_audio, never remembered), the length (fr.min), extra (fr.extra), the
// estimate (updateEstimate's formula and constants), the farm rules (fr.farm, farmBlocked, farmOn) and both
// payloads field by field — plus Studio's own: thumb_ref ("Match a thumbnail"), brand profiles, the language
// (fs.draft.lang: '' = Auto, each title its own; POST /api/studio/lang says what each title will be made in) and the
// Quality dial (fr.quality.<style>: 1-10, 7 = every gate and round as before; quality.py on the server).
//
// State lives in `draft` (read it, never write it); change it through set() and the setters below. Every change
// emits bus 'draft' {keys:[…]}.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { api, ApiError, bus, ls, clamp, debounce } from './core.js';
import { getChannels, getBrands, poll } from './data.js';
import { voSplit, voBare, mmss, titleCase, wordCount, splitLabel } from './composer/util.js';
import * as V6 from './v6/estimates.js';                       // engine v6: measured render time
import { countRefs, refsSeconds } from './refcount.js';        // references in the extra instructions
import { refRates, loadRefStyles } from './composer/refs.js';

// ── constants (classic copy) ──────────────────────────────────────────────────────────────────
export const TABS = ['production', 'avatar', '3d'];
export const STUDIOS = [
  { key: 'production', label: 'Frontier Production', short: 'Production', icon: 'film',
    line: 'Documentaries and edited videos: real footage, maps, headlines, graphics.' },
  { key: 'avatar', label: 'AI Avatar', short: 'AI Avatar', icon: 'avatar',
    line: 'A real-looking presenter speaks to camera, on screen between the pictures.' },
  { key: '3d', label: 'Frontier 3D', short: '3D', icon: 'cube',
    line: 'Whole videos in real-time 3D on your graphics card: a 3D documentary, or a 3D video game.' },
];
export const AI_LINE = 'Designs every video’s own look from its title: it learns the look from a viral video in your niche, '
  + 'follows your extra instructions like a prompt, picks light leaks, old TVs or maps where they fit — '
  + 'with real footage matched to every sentence.';
export const AI_SHORT = 'A new look for every title, learned from a viral video in your niche.';
export const LENS = [5, 10, 20, 30];
export const CHAR_GENERIC = 'THE MAIN CHARACTER is the person from the reference image, and they are in EVERY frame — '
  + 'the same face, hair, skin, build and clothes, drawn exactly this way.\n'
  + 'In a close-up they are still there — their hand and sleeve holding the phone, their shoulder in the foreground.\n'
  + 'Anyone else who returns in the story keeps the same face, hair and clothes every time.';
const STEPS = ['script', 'voiceover', 'images', 'pexels', 'video'];
const OUT_DEFAULT = { subs: true, thumb: false, thumbn: 2, desc: true, chapters: 8, sources: false, sourcesn: 5 };
// the presenter until /api/avatars answers: HeyGen Avatar III (0.14 credits a second × $0.048), and /api/run's clamp
const AV_PER_S = 0.0068, AV_MAX = 30;
// avatar.py's planner constants (TAIL_S, MIN_GAP_S, MAX_COUNT) — avPlan() is avatar.presenter_plan() in JS
const AV_TAIL_S = 20, AV_GAP_S = 10, AV_COUNT_MAX = 60;
export const AV_NO_SERVICE = 'Connect HeyGen in Models & Keys (or add WAVESPEED_API_KEY for Pruna).';

// the removed budget slider left whole-channel tick states behind (fr.feat.* / fr.budget.*): gone, once (classic)
try { Object.keys(localStorage).filter(k => /^fr\.(feat|budget)\./.test(k)).forEach(k => localStorage.removeItem(k)); } catch { /* storage blocked */ }

// ── the catalogue (from /api/channels) ────────────────────────────────────────────────────────
const C = {
  loaded: false, channels: [], byName: {}, features: [],
  caps: { base: {}, features: {} },
  prices: { voice: { per_min: 0, note: '' }, features: {}, picture: 0.01, flat: {} },
  quality: null,                                       // GET /api/channels "quality" (quality.studio_info)
};

function sanitizeOut(o) {
  const n = (v, lo, hi, d) => { const x = Math.round(+v); return Number.isFinite(x) ? clamp(x, lo, hi) : d; };
  o = o && typeof o === 'object' ? o : {};
  return {
    subs: o.subs === undefined ? OUT_DEFAULT.subs : !!o.subs,
    thumb: o.thumb === undefined ? OUT_DEFAULT.thumb : !!o.thumb,
    thumbn: n(o.thumbn, 1, 4, OUT_DEFAULT.thumbn),
    desc: o.desc === undefined ? OUT_DEFAULT.desc : !!o.desc,
    chapters: n(o.chapters, 0, 20, OUT_DEFAULT.chapters),
    sources: o.sources === undefined ? OUT_DEFAULT.sources : !!o.sources,
    sourcesn: n(o.sourcesn, 3, 10, OUT_DEFAULT.sourcesn),
  };
}
const minOf = v => { const x = Math.round(+v); return Number.isFinite(x) && x > 0 ? clamp(x, 1, 60) : 10; };

// ── state ─────────────────────────────────────────────────────────────────────────────────────
export const draft = {
  ready: false,
  tab: (() => { const t = ls.raw('fr.tab', 'production'); return TABS.includes(t) ? t : 'production'; })(),
  style: null,
  auto: ls.raw('fr.auto') !== '0',                     // ✨ AI Style: anything but '0' = on (classic)
  title: ls.raw('fs.draft.title', '') || '',
  script: ls.raw('fs.draft.script', '') || '',
  extra: ls.raw('fr.extra', '') || '',
  minutes: minOf(ls.raw('fr.min', '10')),
  // voice: VO = GET /api/voice?style=; the own recording is never remembered across page loads (classic)
  voMode: 'ai', byo: null, vo: null, voLoading: false, voError: null,
  // presenter
  avatars: [], avFit: '', avPerS: AV_PER_S, avMax: AV_MAX, avatarId: '', avSecs: 8, avCount: 1, avLoaded: false,
  // who draws the presenter (/api/avatars: provider, provider_label, connected, fallback, why) and the style's rhythm
  avProv: null, avPace: { perMin: 0, windowS: 0, layouts: ['full'] },
  // character (channels whose style has look.character)
  chars: [], charPick: '', charText: '', charTouched: false,
  // product (AI AVATAR only)
  products: [], productsLoaded: false, product: ls.raw('fr.product', '') || '', plugs: ls.raw('fr.plugs', '1') || '1',
  // output switches (Options); "Redo everything" is never remembered
  out: sanitizeOut(ls.get('fs.out', null)), force: false,
  thumbRef: ls.get('fs.draft.thumbRef', null),
  // brand profile (Studio): the last applied one, and its voice still to be set when sending
  brand: ls.raw('fs.brand', '') || '', brandObj: null, brandVoice: ls.get('fs.brandVoice', null),
  // cloud render
  cloud: !!ls.raw('fr.farm', ''), farm: null,
  // cloud finish on Modal (Burst): footage and graphics here, the final render on ~50 Modal machines
  modal: !ls.raw('fr.farm', '') && !!ls.raw('fr.modal', ''), burst: null,
  // the language (one per video — the title's): '' = Auto, else a code you picked. It belongs to the title, so it goes
  // after Send like the title does. langInfo = POST /api/studio/lang's answer for the current titles, style and script
  lang: ls.raw('fs.draft.lang', '') || '', langInfo: null, langs: [],
};

function emit(keys) { bus.emit('draft', { keys: Array.isArray(keys) ? keys : [keys] }); }

// ── channels and studios ──────────────────────────────────────────────────────────────────────
const tabsOf = c => ((c.tabs && c.tabs.length) ? c.tabs : [c.tab || 'production']);
/** the channels of a studio, in catalogue order (classic tabChannels) */
export function channels(tab = draft.tab) { return C.channels.filter(c => tabsOf(c).includes(tab)); }
export function allChannels() { return C.channels; }
/** the current channel row (or a named one), or null */
export function channel(name = draft.style) { return (name && C.byName[name]) || null; }
/** {features, caps, prices, byName, loaded} (read-only) */
export function catalog() { return C; }
export function isAI() { const c = channel(); return !!(c && c.auto_style && draft.auto); }
export function studio() { return draft.tab; }
export function studioOf(t = draft.tab) { return STUDIOS.find(s => s.key === t) || STUDIOS[0]; }
/** the studio a style lives in, preferring the current one */
export function studioFor(name) {
  const c = C.byName[name];
  if (!c) return draft.tab;
  const t = tabsOf(c);
  return t.includes(draft.tab) ? draft.tab : (t.includes(c.tab) ? c.tab : t[0]);
}

function absorb(ch) {
  if (!ch) return;
  C.channels = ch.channels || [];
  C.byName = ch.byName || Object.fromEntries(C.channels.map(c => [c.name, c]));
  C.features = ch.features || [];
  C.caps = ch.caps || { base: {}, features: {} };
  C.prices = { voice: { per_min: 0, note: '' }, features: {}, picture: 0.01, flat: {}, ...(ch.prices || {}) };
  C.quality = ch.quality && Array.isArray(ch.quality.tiers) && ch.quality.tiers.length ? ch.quality : null;
  C.loaded = true;
}

/** classic renderChannels: restore this studio's pick, else ✨ AI Style's channel, else the first */
function renderChannels() {
  const list = channels();
  if (!list.length) { draft.style = null; emit(['style']); return; }
  const saved = ls.raw('fr.ch.' + draft.tab) || ls.raw('fr.ch') || '';
  const first = list.find(c => c.auto_style) || list[0];
  pickChannel(list.some(c => c.name === saved) ? saved : first.name);
}

/** classic pickChannel */
function pickChannel(n) {
  const list = channels();
  if (!list.some(c => c.name === n)) n = list[0] ? list[0].name : null;
  draft.style = n;
  if (n) { ls.setRaw('fr.ch', n); ls.setRaw('fr.ch.' + draft.tab, n); }
  draft.auto = ls.raw('fr.auto') !== '0';
  const c = channel();
  if (c && c.character) {
    const saved = ls.raw('fr.char.' + c.name, '') || '';
    pickChar(draft.chars.some(k => k.rel === saved) ? saved : (c.character_image || ''), !draft.charTouched);
  }
  draft.avLoaded = false;
  loadAvatars();
  refreshVoice();
  _detectLang();                      // a style of another language changes what Auto falls back on
  if (draft.tab === 'avatar') loadProducts();
  emit(['style', 'auto', 'features', 'character', 'avatar', 'voice']);
}

/** switch studio (classic setTab): each studio remembers its own channel */
export function setStudio(t) {
  if (!TABS.includes(t)) return;
  if (t === draft.tab && (draft.style || !C.loaded)) return;
  draft.tab = t;
  ls.setRaw('fr.tab', t);
  if (C.loaded) renderChannels();
  if (t === 'avatar') loadProducts();
  emit(['tab']);
}

/**
 * pick a style (the library / palette / rail). auto: true = ✨ AI Style, false = its plain look, undefined =
 * leave fr.auto alone (classic libPick). A style outside the current studio switches to a studio it lives in.
 */
export function setStyle(name, { auto, studio: inStudio } = {}) {
  if (!C.loaded) { ready().then(() => setStyle(name, { auto, studio: inStudio })).catch(() => {}); return false; }
  const c = C.byName[name];
  if (!c) return false;
  ls.setRaw('fs.onb.style', '1');
  const t = inStudio && tabsOf(c).includes(inStudio) ? inStudio : studioFor(name);
  if (t !== draft.tab) { draft.tab = t; ls.setRaw('fr.tab', t); }
  if (c.auto_style && auto !== undefined) { draft.auto = !!auto; ls.setRaw('fr.auto', auto ? '1' : '0'); }
  pickChannel(name);
  emit(['tab']);
  return true;
}

// ── features ("What goes into this video") ────────────────────────────────────────────────────
function featState() {
  const st = draft.style ? ls.get('fr.feat2.' + draft.style, {}) : {};
  return st && typeof st === 'object' ? st : {};
}
/** classic offeredOf: an explicit [] means none; 3D only where a channel names it; no presenter under PRODUCTION */
function offeredOf(c, tab = draft.tab) {
  const f = (c || {}).features || {};
  const o = f.offered || C.features.filter(x => !x.explicit).map(x => x.key);
  return tab === 'production' ? o.filter(k => k !== 'avatar') : o;
}
/** classic featOn: not offered → off; a missing key always wins → off; your tick; else the channel's default */
export function featOn(k) {
  const c = channel() || {}, f = c.features || {};
  const offered = offeredOf(c);
  if (!offered.includes(k)) return false;
  if (!(C.caps.features[k] || { ok: true }).ok) return false;
  const st = featState();
  return k in st ? !!st[k] : (k === 'threed' ? false : (f.on || offered).includes(k));   // v6: 3D is an option, never a default
}
export function setFeat(k, on) {
  if (!draft.style) return;
  const st = featState();
  st[k] = !!on;
  ls.set('fr.feat2.' + draft.style, st);
  emit(['features']);
}
/** the price tag a switch shows (classic drawFeatures) */
function featTag(key, c) {
  const pr = (C.prices.features || {})[key] || {};
  const perMin = key === 'ai_images' ? (c.pictures_per_min || 2.5) * (C.prices.picture || 0.01) : (pr.per_min || 0);
  const flat = key === 'avatar' ? (draft.avPerS || ((C.prices.flat || {}).avatar || {}).per_second || 0)
    : ((C.prices.flat || {})[key] || {}).per_second || 0;
  const plan = key === 'avatar' ? avPlan() : null;
  const tag = flat > 0 && plan ? `${plan.paced ? '≈' : plan.appearances > 1 ? 'up to ≈' : '≈'} $${(flat * plan.seconds).toFixed(2)} ${plan.paced || plan.appearances > 1 ? 'a video' : 'once'}`
    : flat > 0 ? `≈ $${(flat * avSecs()).toFixed(2)} once`
    : perMin > 0.0005 ? `≈ $${perMin < 0.1 ? perMin.toFixed(3) : perMin.toFixed(2)}/min` : 'free';
  return { perMin, flat, tag, note: pr.note || '' };
}
/** the switches this channel offers: [{key,label,hint,on,ok,why,per_min,tag,note,parent,child,explicit,blocked,blockedWhy}] */
export function offeredFeatures() {
  const c = channel() || {};
  const offered = offeredOf(c);
  const aiOff = offered.includes('ai_images') && !featOn('ai_images');
  return C.features.filter(x => offered.includes(x.key)).map(x => {
    const cap = C.caps.features[x.key] || { ok: true };
    const t = featTag(x.key, c);
    const blocked = x.key === 'depth' && aiOff;              // depth pop needs AI pictures to lift a subject from
    return {
      key: x.key, label: x.label || x.key, hint: x.hint || '',
      on: featOn(x.key) && !blocked, ok: !!cap.ok, why: cap.ok ? '' : (cap.why || ''),
      per_min: t.perMin, flat: t.flat, note: t.note,
      tag: x.key === 'threed' ? [t.tag, V6.threedTag(c.name, estimate().minutes)].filter(Boolean).join(' · ') : t.tag,
      parent: x.parent || null, child: !!(x.parent && offered.includes(x.parent)), explicit: !!x.explicit,
      blocked, blockedWhy: blocked ? 'Needs AI images — turn them on first.' : '',
    };
  });
}
/** classic featPayload: EVERY feature key, depth forced off when the channel offers AI images and they are off */
export function featPayload() {
  const out = {};
  const raw = ((channel() || {}).features || {}).offered || [];
  C.features.forEach(x => {
    out[x.key] = featOn(x.key) && !(x.key === 'depth' && raw.includes('ai_images') && !featOn('ai_images'));
  });
  return out;
}

// ── the voice ─────────────────────────────────────────────────────────────────────────────────
let _voSeq = 0;
/** GET /api/voice?style= for the current style (drops answers for a style that is no longer current) */
export async function refreshVoice() {
  const ch = draft.style, seq = ++_voSeq;
  if (!ch) { draft.vo = null; draft.voLoading = false; emit(['voice']); return null; }
  draft.voLoading = true;
  let d = null, err = null;
  try { d = await api('/api/voice?style=' + encodeURIComponent(ch)); } catch (e) { err = e; }
  if (seq !== _voSeq || ch !== draft.style) return null;
  draft.vo = d;
  draft.voError = err ? (err.message || String(err)) : null;
  draft.voLoading = false;
  emit(['voice']);
  return d;
}
function voProv(k) { return ((draft.vo && draft.vo.providers) || []).find(p => p.key === k) || { key: k, label: k || '—', ok: false }; }
function voCur() { return draft.vo ? (draft.vo.pick || draft.vo.default) : null; }
function voMeta(v) {
  return [v.gender === 'female' ? 'woman' : v.gender === 'male' ? 'man' : '', v.accent, v.age].filter(Boolean).join(' · ');
}
/** what the speaking service charges a minute (classic voicePerMin; a brand voice still to be set counts as its own) */
export function voicePerMin() {
  if (draft.voMode === 'own') return 0;
  if (draft.brandVoice && draft.vo) {
    const bp = voProv(draft.brandVoice.provider);
    if (bp.ok) return bp.per_min || 0;
  }
  const p = draft.vo ? voProv(draft.vo.speaking || (voCur() || {}).provider) : null;
  return p && p.ok ? (p.per_min || 0) : ((C.prices.voice || {}).per_min || 0);
}
/** everything the voice pill and the voice line need */
export function voiceInfo() {
  if (draft.voMode === 'own') {
    const b = draft.byo;
    return { mode: 'own', label: b ? 'My voiceover' : 'My voiceover', name: b ? b.name : '', seconds: b ? b.seconds : 0,
      sub: b ? `${mmss(b.seconds)} — the video is this long` : 'Upload a recording first', missing: !b };
  }
  const providers = (draft.vo && draft.vo.providers) || [];
  const noKey = !!draft.vo && !providers.some(p => p.ok);
  if (draft.brandVoice) {
    const bv = draft.brandVoice, [nm, what] = voSplit(bv.voice_name || bv.voice_id);
    const brandName = draft.brandObj ? draft.brandObj.name : 'your brand';
    return { mode: 'ai', pending: true, label: nm || 'Brand voice', name: bv.voice_name || bv.voice_id, what,
      provider: voProv(bv.provider).label, sub: `From ${brandName} — kept for this style when you send`, noKey };
  }
  if (!draft.vo) return { mode: 'ai', loading: draft.voLoading, error: draft.voError, label: draft.voLoading ? 'Voice…' : 'Voice', sub: draft.voError || '' };
  const cur = voCur();
  if (!cur) return { mode: 'ai', none: true, label: 'Pick a voice', sub: 'This channel names no voice — pick one.', noKey };
  const [nm, what] = voSplit(cur.name), prov = voProv(cur.provider);
  const swap = draft.vo.speaking && draft.vo.speaking !== cur.provider
    ? `no ${prov.label} key here, ${voProv(draft.vo.speaking).label} reads it` : '';
  return { mode: 'ai', label: nm, name: cur.name, what, provider: prov.label, picked: !!draft.vo.pick, meta: voMeta(cur),
    swap, preview: cur.preview || '', gender: cur.gender || '', language: draft.vo.language_name || '', noKey,
    sub: [prov.label, draft.vo.pick ? 'your pick for this channel' : 'this channel’s own voice', voMeta(cur)].filter(Boolean).join(' · ') + (swap ? ` — ${swap}` : '') };
}
/** 'ai' | 'own' (classic VO_MODE). The recording stays in memory while you switch back and forth. */
export function setVoiceMode(m) {
  m = m === 'own' ? 'own' : 'ai';
  if (draft.voMode === m) return;
  draft.voMode = m;
  emit(['voice', 'voMode']);
}
/** your own recording {id, name, seconds, at} (null = remove it). Never remembered across page loads. */
export function setOwnVoiceover(byo) {
  if (byo && byo.id) { draft.byo = { id: byo.id, name: byo.name || byo.id, seconds: +byo.seconds || 0, at: byo.at || '' }; draft.voMode = 'own'; }
  else draft.byo = null;
  emit(['voice', 'voMode', 'byo']);
}
/** a voice was picked somewhere (picker, Voices page): it replaces a brand voice still to be set */
export function voicePicked(resp) {
  if (draft.brandVoice) { draft.brandVoice = null; ls.del('fs.brandVoice'); }
  draft.voMode = 'ai';
  if (resp && Array.isArray(resp.providers) && ('default' in resp || 'pick' in resp)) {
    _voSeq++;
    draft.vo = resp; draft.voError = null; draft.voLoading = false;
    emit(['voice', 'voMode']);
  } else {
    emit(['voMode']);
    refreshVoice();
  }
  loadAvatars();                // a woman's voice now? the presenters that suit it come first (classic voPick)
}

// ── the presenter ─────────────────────────────────────────────────────────────────────────────
let _avSeq = 0;
async function loadAvatars() {
  const ch = draft.style, seq = ++_avSeq;
  try {
    const d = await api('/api/avatars?style=' + encodeURIComponent(ch || ''));
    if (seq !== _avSeq) return;
    draft.avatars = Array.isArray(d.avatars) ? d.avatars : [];
    draft.avFit = d.gender || '';
    absorbProvider(d);
    // seconds.max is the run payload's own clamp (app.py), so the slider never offers what the server cuts
    draft.avMax = Math.min(AV_MAX, +(d.seconds || {}).max || AV_MAX);
  } catch {
    if (seq !== _avSeq) return;
    draft.avatars = [];
    absorbProvider({});
  }
  draft.avLoaded = true;
  avRestore();
  emit(['avatar', 'features']);
}
/** /api/avatars' provider fields, else the price table's resolved presenter (features.prices().flat.avatar) */
function absorbProvider(d) {
  const flat = (C.prices.flat || {}).avatar || {};
  const resolved = !!d && d.connected !== undefined;            // a server that resolves the provider per style
  // an older server names the style's own service (or HeyGen): a named other service is kept, HeyGen is whatever
  // the price table resolved with the keys and the sign-in on this computer
  const asked = String((d && d.provider) || '');
  const own = !resolved && !!asked && asked !== 'heygen';
  const provider = resolved ? String(d.provider || '') : own ? asked : String(flat.provider ?? 'heygen');
  draft.avProv = {
    provider,
    label: (resolved && d.provider_label) || (provider === (flat.provider || '') && flat.label) || AV_LABEL[provider] || provider,
    connected: resolved ? !!d.connected : !!flat.connected,
    fallback: resolved ? !!d.fallback : !own && !!flat.fallback,
    why: (resolved && d.why) || '',
  };
  draft.avPerS = +((resolved || own) && d.per_second) || +flat.per_second || +(d && d.per_second) || AV_PER_S;
  draft.avPace = { perMin: Math.max(0, +(d && d.per_min) || 0), windowS: Math.max(0, +(d && d.window_s) || 0),
    layouts: d && Array.isArray(d.layouts) && d.layouts.length ? d.layouts.map(String) : ['full'] };
}
const AV_LABEL = { heygen: 'HeyGen', pruna: 'Pruna Avatar 720p', 'kling-standard': 'Kling Avatar Standard', 'kling-pro': 'Kling Avatar Pro' };
/** one line: who draws the presenter and on what money */
function providerLine(pv) {
  if (!pv || !pv.provider) return 'No presenter service yet — connect HeyGen';
  if (pv.provider === 'heygen') return `${pv.label || 'HeyGen'} · your HeyGen plan’s credits`;   // Avatar III or IV (Models & Keys)
  const short = String(pv.label || pv.provider).split(' ')[0];
  return pv.fallback ? `${short} fallback · HeyGen not connected` : String(pv.label || pv.provider);
}
function avFavs() { const f = ls.get('fr.avfav', []); return Array.isArray(f) ? f : []; }
/** the presenters in the order a new pick defaults to (classic avVisible with its opening tab) */
function avDefaultRows() {
  const fav = avFavs();
  const want = draft.tab === 'avatar' ? '' : draft.avFit;
  const rows = draft.avatars.filter(a => !want || a.gender === want);
  return rows.slice().sort((a, b) => (fav.includes(b.id) ? 1 : 0) - (fav.includes(a.id) ? 1 : 0));
}
function avRestore() {
  const ch = draft.style || '';
  draft.avCount = clamp(+(ls.raw('fr.avcount.' + ch) || 1) || 1, 1, 6);
  draft.avSecs = clamp(+(ls.raw('fs.avsec.' + ch) || 8) || 8, 1, draft.avMax);
  let pick = ls.raw('fr.avpick.' + ch, '') || '';
  if (!pick || !draft.avatars.some(a => a.id === pick)) {
    const rows = avDefaultRows();
    pick = rows.length ? rows[0].id : '';
  }
  draft.avatarId = pick;
}
/** the intro: 1 … min(server max, 30), default 8 */
export function avSecs() { return clamp(+draft.avSecs || 8, 1, draft.avMax || AV_MAX); }
/** the length the estimate prices: your recording, your script at the style's pace, else the Length pill */
function videoMinutes(minutes) {
  if (minutes != null && Number.isFinite(+minutes)) return Math.max(0, +minutes);
  const c = channel() || {}, script = String(draft.script || '').trim();
  if (draft.voMode === 'own' && draft.byo) return Math.max(0.3, draft.byo.seconds / 60);
  if (script) return Math.max(0.3, script.split(/\s+/).length / (c.wpm || 140));
  return draft.minutes;
}
// Python's round(): halves go to the even neighbour, so the count matches avatar.windows_for_pace exactly
const roundHalfEven = x => { const f = Math.floor(x), d = x - f; return d > 0.5 ? f + 1 : d < 0.5 ? f : (f % 2 ? f + 1 : f); };
/**
 * {seconds, appearances, paced, minutes}: how much presenter a video of `minutes` gets — avatar.presenter_plan().
 * A presenter-led style (per_min) is on screen per_min seconds of every minute, at least the intro, never in the last
 * 20 s, in windows of window_s: the Appearances choice does not apply there. Any other style: the intro × appearances.
 */
export function avPlan(minutes) {
  const m = videoMinutes(minutes), intro = avSecs(), total = m * 60;
  const pm = +(draft.avPace || {}).perMin || 0;
  if (pm > 0) {
    const win = Math.max(1, +draft.avPace.windowS || intro);
    const secs = Math.min(Math.max(intro, pm * total / 60), Math.max(intro, total - AV_TAIL_S));
    const fit = 1 + Math.max(0, Math.floor((total - AV_TAIL_S - intro) / (win + AV_GAP_S)));
    const paced = Math.max(1, Math.min(AV_COUNT_MAX, roundHalfEven(total / 60 * pm / win)));
    return { seconds: Math.round(secs * 10) / 10, appearances: Math.max(1, Math.min(paced, fit)), paced: true, minutes: m };
  }
  const n = clamp(+draft.avCount || 1, 1, AV_COUNT_MAX);
  return { seconds: intro * n, appearances: n, paced: false, minutes: m };
}
/** what the presenter adds to this video: presenter seconds × the resolved service's price, only when it is on */
export function avUsd(minutes) { return featOn('avatar') ? avPlan(minutes).seconds * (draft.avPerS || AV_PER_S) : 0; }
/** {id, seconds, count} → saved per style (fr.avpick, fr.avcount, fs.avsec) */
export function setAvatar({ id, seconds, count } = {}) {
  const ch = draft.style || '';
  if (id !== undefined) { draft.avatarId = String(id || ''); if (ch) ls.setRaw('fr.avpick.' + ch, draft.avatarId); }
  if (seconds !== undefined && seconds !== null) { draft.avSecs = clamp(Math.round(+seconds) || 8, 1, draft.avMax || AV_MAX); if (ch) ls.setRaw('fs.avsec.' + ch, String(draft.avSecs)); }
  if (count !== undefined && count !== null) { draft.avCount = clamp(Math.round(+count) || 1, 1, 6); if (ch) ls.setRaw('fr.avcount.' + ch, String(draft.avCount)); }
  emit(['avatar', 'features']);
}
/** what the presenter card and Options show */
export function avatarInfo() {
  const c = channel() || {};
  const a = draft.avatars.find(x => x.id === draft.avatarId) || null;
  const cap = C.caps.features.avatar || { ok: true };
  const offered = offeredOf(c).includes('avatar');
  const s = avSecs(), per = draft.avPerS || AV_PER_S, plan = avPlan(), pv = draft.avProv || {};
  return {
    id: draft.avatarId, name: a ? titleCase(a.id) : (draft.avatarId ? titleCase(draft.avatarId) : ''), persona: a ? a.persona || '' : '',
    gender: a ? a.gender || '' : '', image: draft.avatarId ? `/api/studio/avatar/${encodeURIComponent(draft.avatarId)}.jpg?w=240` : '',
    imageFull: draft.avatarId ? `/api/avatars/${encodeURIComponent(draft.avatarId)}.png` : '',
    seconds: s, count: draft.avCount, perS: per, max: draft.avMax,
    usd: plan.seconds * per, introUsd: s * per,
    // per_min styles (WORKSHOP): the slider is the intro and the appearances follow the style's pace (read-only)
    paced: plan.paced, appearances: plan.appearances, presenterSeconds: plan.seconds, minutes: plan.minutes,
    perMin: (draft.avPace || {}).perMin || 0, windowS: (draft.avPace || {}).windowS || 0, layouts: (draft.avPace || {}).layouts || ['full'],
    provider: pv.provider || '', providerLabel: pv.label || '', providerLine: providerLine(pv), connected: !!pv.connected,
    fallback: !!pv.fallback,
    // one short line for cards: what is missing, or how often the presenter is on
    need: cap.ok ? '' : 'Connect HeyGen in Models & Keys',
    summary: plan.paced ? `≈ ${plan.appearances} appearances` : (draft.avCount > 1 ? `${draft.avCount}×` : 'intro'),
    on: featOn('avatar'), offered, ok: !!cap.ok, why: cap.ok ? '' : (String(cap.why || '').replace(/^API missing — /, '') || AV_NO_SERVICE),
    loaded: draft.avLoaded, fit: draft.avFit,
  };
}

// ── the character ─────────────────────────────────────────────────────────────────────────────
async function loadChars() {
  try { draft.chars = (await api('/api/characters')).characters || []; } catch { draft.chars = []; }
  return draft.chars;
}
/** classic pickChar: the words follow the picture unless you wrote your own */
function pickChar(rel, fillWords) {
  const c = channel() || {};
  draft.charPick = rel || '';
  if (fillWords) {
    const x = draft.chars.find(k => k.rel === rel) || {};
    draft.charText = rel === c.character_image ? (c.character || '') : (x.text || CHAR_GENERIC);
    draft.charTouched = rel !== c.character_image;
  }
  if (c.name) ls.setRaw('fr.char.' + c.name, draft.charPick);
}
/** from the character picker: {rel, text?} — a new upload is fetched into the list first */
export async function setCharacter(pick) {
  if (!pick) return;
  const rel = String(pick.rel || pick.image || pick.character_image || '');
  const text = pick.text !== undefined ? pick.text : pick.character;
  if (rel && !draft.chars.some(k => k.rel === rel)) await loadChars();
  if (rel) pickChar(rel, text === undefined);
  if (text !== undefined) { draft.charText = String(text || ''); draft.charTouched = pick.touched !== undefined ? !!pick.touched : true; }
  emit(['character']);
}
export function setCharText(text) { draft.charText = String(text || ''); draft.charTouched = true; emit(['character']); }
/** back to the channel's own character and words */
export function resetCharacter() {
  const c = channel();
  if (!c) return;
  draft.charTouched = false;
  pickChar(c.character_image || '', true);
  emit(['character']);
}
export function usesCharacter() { return !!(channel() || {}).character; }
export function characterInfo() {
  const c = channel() || {};
  if (!c.character) return { uses: false };
  const x = draft.chars.find(k => k.rel === draft.charPick) || null;
  const own = draft.charPick === (c.character_image || '');
  const file = String(draft.charPick || '').split('/').pop();
  return { uses: true, rel: draft.charPick, own, text: draft.charText,
    src: x ? x.src : (file ? `/charimg/${encodeURIComponent(file)}` : ''),
    label: own ? 'This channel’s character' : (x ? x.label : titleCase(file.replace(/\.\w+$/, ''))) };
}

// ── the product (AI AVATAR) ───────────────────────────────────────────────────────────────────
let _prodP = null;
/** GET /api/products into draft.products; force = a fresh request even while an older one is still out */
export function loadProducts(force = false) {
  if (_prodP && !force) return _prodP;
  const p = (async () => {
    let list;
    try { const d = await api('/api/products'); list = d.products || []; } catch { list = []; }
    if (_prodP !== p) return draft.products;           // a newer request (forced) answers instead
    draft.products = list;
    draft.productsLoaded = true;
    // a stored pick that is no longer ready is dropped (in memory, as the classic page does)
    if (draft.product && !draft.products.some(x => x.slug === draft.product && x.ready)) draft.product = '';
    emit(['product']);
    return draft.products;
  })();
  _prodP = p;
  p.finally(() => { setTimeout(() => { if (_prodP === p) _prodP = null; }, 0); });
  return p;
}
/** classic productPayload: only the AI AVATAR studio sells a product */
export function productPayload() {
  return draft.tab === 'avatar' && draft.product
    ? { offer: draft.product, offer_plugs: parseInt(draft.plugs, 10) || 1 } : { offer: '', offer_plugs: 0 };
}
/** slug ('' = no product) or {slug, plugs} */
export function setProduct(v, plugs) {
  const slug = typeof v === 'object' && v ? String(v.slug || '') : String(v || '');
  const pl = typeof v === 'object' && v && v.plugs !== undefined ? v.plugs : plugs;
  draft.product = slug;
  ls.setRaw('fr.product', slug);
  if (pl !== undefined && pl !== null && +pl > 0) { draft.plugs = String(clamp(+pl, 1, 2)); ls.setRaw('fr.plugs', draft.plugs); }
  if (slug && !draft.products.some(p => p.slug === slug)) loadProducts();
  emit(['product']);
}
export function productInfo() {
  if (draft.tab !== 'avatar' || !draft.product) return null;
  const p = draft.products.find(x => x.slug === draft.product);
  return { slug: draft.product, title: p ? p.title : draft.product, plugs: parseInt(draft.plugs, 10) || 1, ready: p ? !!p.ready : null, price: p ? p.price : '' };
}

// ── cloud render (classic farmBlocked / farmOn) ───────────────────────────────────────────────
export function farmBlocked() {
  try { return featOn('threed') || draft.style === 'folio' || draft.voMode === 'own'; } catch { return false; }
}
export function farmBlockReason() {
  if (draft.voMode === 'own') return 'Your own voiceover is a file on this computer, so it renders here';
  if (featOn('threed')) return '3D renders on this computer’s graphics card — the farm has none';
  if (draft.style === 'folio') return 'FOLIO draws every shot through the Claude Code signed in here';
  return '';
}
export function farmReady() { return !!(draft.farm && draft.farm.ready); }
export function farmOn() { return draft.cloud && farmReady() && !farmBlocked(); }
export function setCloud(on) {
  draft.cloud = !!on;
  ls.setRaw('fr.farm', on ? '1' : '');
  if (on && draft.modal) { draft.modal = false; ls.setRaw('fr.modal', ''); emit(['modal']); }
  if (on) poll.farmNow();
  emit(['cloud']);
}

// ── cloud finish on Modal (Burst, README-BURST.md) ───────────────────────────────────────────
// The video is made here up to its final render; segments + final pass then run on ~50 Modal machines and the
// finished file comes back (POST /api/run with burst_cloud). GET /api/burst = {ready, why[], cap_usd}.
export function modalReady() { return !!(draft.burst && draft.burst.ready); }
export function modalOn() { return !farmOn() && draft.modal && modalReady(); }
export function modalWhyNot() {
  if (!draft.burst) return '';
  return draft.burst.ready ? '' : String((draft.burst.why || [])[0] || 'Modal isn’t set up yet');
}
export function setModal(on) {
  draft.modal = !!on;
  ls.setRaw('fr.modal', on ? '1' : '');
  if (on && draft.cloud) { draft.cloud = false; ls.setRaw('fr.farm', ''); emit(['cloud']); }
  if (on) loadBurst();
  emit(['modal']);
}
let burstInflight = null;
export function loadBurst() {
  if (burstInflight) return burstInflight;
  burstInflight = api('/api/burst')
    .then(b => { draft.burst = b || null; emit(['burst']); return b; })
    .catch(e => { draft.burst = { ready: false, why: [`Frontier did not answer about Modal (${(e && e.message) || e})`] }; emit(['burst']); })
    .finally(() => { burstInflight = null; });
  return burstInflight;
}
bus.on('farm', f => { draft.farm = f || null; emit(['farm']); });
bus.on('farm-error', () => { if (!draft.farm) { draft.farm = { ready: false, why: 'The render farm did not answer.' }; emit(['farm']); } });

// ── titles, script, length ────────────────────────────────────────────────────────────────────
export function titleLines() { return String(draft.title || '').split('\n').map(t => t.trim()).filter(Boolean); }
const _saveTitle = debounce(() => ls.setRaw('fs.draft.title', draft.title), 250);
const _saveScript = debounce(() => ls.setRaw('fs.draft.script', draft.script), 400);
/** classic scriptMode: what sets the length — 'voiceover' | 'script' | 'length' */
export function lengthSource() {
  if (draft.voMode === 'own' && draft.byo) return 'voiceover';
  if (String(draft.script || '').trim()) return 'script';
  return 'length';
}

// ── the language (one per video: the title's; langs.py on the server) ───────────────────────────────────────────────
let _langSeq = 0;
/** POST /api/studio/lang for the titles, style and script as they are now → draft.langInfo (drops stale answers) */
export async function detectLanguage() {
  const seq = ++_langSeq;
  const body = {
    title: String(draft.title || ''), style: draft.style || '', script: String(draft.script || '').slice(0, 6000),
    language: draft.lang || 'auto', list: !draft.langs.length,
  };
  let d = null;
  try { d = await api('/api/studio/lang', { body }); } catch { d = null; }
  if (seq !== _langSeq) return null;
  draft.langInfo = d;
  if (d && Array.isArray(d.languages) && d.languages.length) draft.langs = d.languages;
  emit(['lang']);
  return d;
}
const _detectLang = debounce(() => { detectLanguage(); }, 300);
/** '' / 'auto' = Auto (each title its own), else a language code ('pl') */
export function setLanguage(code) {
  const c = String(code || '').trim().toLowerCase();
  draft.lang = c === 'auto' ? '' : c;
  if (draft.lang) ls.setRaw('fs.draft.lang', draft.lang); else ls.del('fs.draft.lang');
  emit(['lang']);
  _detectLang.cancel();
  detectLanguage();
}
/** the languages to choose from [{code, name, native, tier, tier_label}] (from the first answer) */
export function languages() { return draft.langs; }
const _langRow = code => draft.langs.find(l => l.code === code) || null;
/**
 * what the Language pill and its popover show: {label, tip, auto, pick, finals:[…], titles:[…], style, script,
 * scriptWins, guess, voice, warn}. finals = the languages the titles will be made in (one per distinct language).
 */
export function languageInfo() {
  const d = draft.langInfo || {};
  const titles = Array.isArray(d.titles) ? d.titles : [];
  const style = d.style || null, pick = draft.lang ? (_langRow(draft.lang) || { code: draft.lang, native: draft.lang.toUpperCase(), name: draft.lang }) : null;
  const finals = [];
  for (const t of titles) if (t.final && !finals.some(f => f.name === t.final.name)) finals.push(t.final);
  const nat = r => (r && (r.native || r.name)) || '';
  const scriptWins = !!(pick && d.script && d.script.code && d.script.code !== pick.code);
  const guess = !pick && titles.length > 0 && titles.every(t => t.final && t.final.source === 'style')
    && titles.some(t => t.detected && t.detected.code && t.detected.code !== (t.final || {}).code);
  let label, tip;
  if (pick && !scriptWins) {
    label = nat(pick);
    tip = `Language: ${nat(pick)} — your pick for this video\nThe script, the voice, the captions and every word on screen`;
  } else if (scriptWins) {
    label = nat(d.script);
    tip = `Your script reads ${nat(d.script)} — the video will be ${nat(d.script)}`;
  } else if (!titles.length) {
    label = 'Auto';
    tip = `Auto — the language of the title${style ? `\nWith no title yet: ${nat(style)}, the style’s own` : ''}`;
  } else if (finals.length > 1) {
    label = `Auto · ${finals.length} languages`;
    tip = `Auto — each title in its own language:\n${titles.map(t => `${nat(t.final)} · ${t.title}`).join('\n')}`;
  } else {
    const f = finals[0] || style || {};
    const unsure = f.source === 'style' || f.source === 'default';
    label = `Auto · ${nat(f)}${unsure ? '?' : ''}`;
    tip = f.source === 'script' ? `Auto — ${nat(f)}, the language of your script`
      : unsure ? `Auto — the title does not say clearly, so ${nat(f)}: the style’s own language`
      : `Auto — ${nat(f)}, the language of the title`;
  }
  const v = d.voice || null;
  const warn = v && v.native === false ? v.why.replace(/^narrator:\s*/, '') : '';
  if (v && v.why && v.native !== false) tip += `\n${v.why.replace(/^narrator:\s*/, '')}`;
  if (warn) tip += `\n${warn}`;
  return { label, tip, auto: !pick, pick, finals, titles, style, script: d.script || null, scriptWins, guess, voice: v,
    warn, loaded: !!draft.langInfo };
}

// ── the Quality dial (quality.py: one table on the server, GET /api/channels "quality") ─────────────────────────────
// 1-10 per video, remembered per channel (fr.quality.<style>); 7 = High, every gate and review round as Frontier made
// videos before the dial. Each tier's line and its time multiplier come from the server, built from what a render
// there really reads (quality.effects) — ROUGH estimates that scale the render-time estimate. Until the server has
// answered (or when it has no dial, or the dial is off) the pill is hidden and no level is sent: the server decides.
export const QUALITY_DEFAULT = 7;
const QUALITY_TIERS = [               // quality.py's tiers (levels only) until /api/channels answers
  { key: 'fast', label: 'Fast', lo: 1, hi: 3, time_mult: 1, line: '' },
  { key: 'balanced', label: 'Balanced', lo: 4, hi: 6, time_mult: 1, line: '' },
  { key: 'high', label: 'High', lo: 7, hi: 8, time_mult: 1, line: '' },
  { key: 'insane', label: 'Insane', lo: 9, hi: 10, time_mult: 1, line: '' },
];
const qOf = (v, d = QUALITY_DEFAULT) => {
  const x = Math.round(+v);
  return v !== '' && v !== null && v !== undefined && Number.isFinite(x) && x >= 1 ? Math.min(x, 10) : d;
};
/** {on, loaded, default, tiers:[{key, label, lo, hi, line, time_mult, same_as_high}]} — the server's table (default =
 * the server's own level), else the built-in levels with the dial shown off */
export function qualityInfo() {
  const q = C.quality;
  return { on: q ? q.on !== false : false, loaded: !!q, default: qOf(q && q.default), tiers: (q && q.tiers) || QUALITY_TIERS };
}
/** this video's level 1-10: the channel's remembered pick, else the server's default (7); the dial off → the default */
export function qualityLevel() {
  const info = qualityInfo();
  if (!info.on) return info.default;
  return qOf(draft.style ? ls.raw('fr.quality.' + draft.style, '') : '', info.default);
}
/** the level a payload sends: this video's level while the dial is on, else none (the server decides, as before) */
function qualityPick() { return qualityInfo().on ? qualityLevel() : undefined; }
/** the tier row of a level (the current one by default) */
export function qualityTier(n = qualityLevel()) {
  const lv = qOf(n), tiers = qualityInfo().tiers;
  return tiers.find(t => lv >= t.lo && lv <= t.hi) || tiers.find(t => t.key === 'high') || tiers[0];
}
/** the rough render-time multiplier of a level (1 = today's render) */
export function qualityMult(n = qualityLevel()) {
  if (!qualityInfo().on) return 1;
  const m = +(qualityTier(n) || {}).time_mult;
  return Number.isFinite(m) && m > 0 ? m : 1;
}
/** pick a level for this channel (remembered: the next video in this channel starts there) */
export function setQuality(n) {
  if (!draft.style) return;
  ls.setRaw('fr.quality.' + draft.style, String(qOf(n)));
  emit(['quality']);
}

// ── the estimate (classic updateEstimate, same formula and constants) ─────────────────────────
function moneyText(usd) { return usd < 0.1 ? 'under $0.10' : `≈ $${usd < 10 ? usd.toFixed(2) : Math.round(usd)}`; }
/**
 * {usd, perMin, renderMin, minutes, parts:[{key,label,usd}], top, gemini, source, words, wpm, money,
 * refs:{videos, photos, styles, min}, quality:{level, tier, label, mult}}. renderMin includes refs.min: Frontier
 * watches each video and photo the extra instructions link before it starts (refcount.js, at the server's rates once
 * GET /api/refs/styles has answered). The render (not the references) is scaled by the Quality dial's rough
 * multiplier (opts.quality prices another level: the Quality popover). opts.minutes prices another length (the length
 * popover), unless a script or a recording sets it.
 */
export function estimate(opts = {}) {
  const c = channel() || {};
  const script = String(draft.script || '').trim();
  const own = draft.voMode === 'own' && draft.byo;
  const words = script ? script.split(/\s+/).length : 0;
  const wpm = c.wpm || 140;
  let minutes, source;
  if (own) { minutes = Math.max(0.3, draft.byo.seconds / 60); source = 'voiceover'; }
  else if (script) { minutes = Math.max(0.3, words / wpm); source = 'script'; }
  else { minutes = opts.minutes != null ? +opts.minutes : draft.minutes; source = 'length'; }
  const pic = C.prices.picture || 0.01;
  const featPer = k => (k === 'ai_images' ? (c.pictures_per_min || 2.5) * pic : ((((C.prices.features || {})[k]) || {}).per_min || 0));
  const rawOffered = (c.features && c.features.offered) || [];
  const voPer = voicePerMin();
  let perMin = voPer;
  const parts = [];
  C.features.forEach(x => {
    if (!featOn(x.key)) return;
    if (x.key === 'depth' && !featOn('ai_images') && rawOffered.includes('ai_images')) return;
    const per = featPer(x.key);
    perMin += per;
    if (per > 0) parts.push({ key: x.key, label: x.label || x.key, usd: per * minutes });
  });
  // a story channel draws its pictures whatever the switches say
  if (!rawOffered.includes('ai_images') && c.pictures_per_min > 3) {
    const story = c.pictures_per_min * pic;
    perMin += story;
    parts.push({ key: 'story', label: 'Story pictures', usd: story * minutes });
  }
  const av = avUsd(minutes);
  const usd = perMin * minutes + av;
  if (voPer) parts.push({ key: 'voice', label: 'Voice', usd: voPer * minutes });
  if (av > 0) parts.push({ key: 'presenter', label: 'Presenter', usd: av });
  parts.sort((a, b) => b.usd - a.usd);
  const top = parts.filter(p => p.key !== 'story').slice(0, 3).filter(p => p.usd >= 0.05);
  const ytPer = (((C.prices.features || {}).youtube) || {}).per_min || 0;
  const gemini = featOn('youtube') && ytPer >= 0.05 ? Math.max(0.1, usd - (ytPer - 0.01) * minutes) : null;
  const render = V6.renderMin(c.name, minutes, featOn('threed'));   // v6: measured on this computer (null: not loaded)
  const rc = countRefs(draft.extra), refS = refsSeconds(draft.extra, refRates() || undefined);
  const refs = { videos: rc.videos, photos: rc.photos, styles: rc.styles, min: refS > 0 ? Math.max(1, Math.round(refS / 60)) : 0 };
  // the Quality dial: today's render (measured at level 7) x the tier's rough multiplier
  const ql = opts.quality != null ? qOf(opts.quality) : qualityLevel(), qt = qualityTier(ql), qm = qualityMult(ql);
  const base = render ? render.mid : Math.max(4, Math.round(minutes * (c.render_x || 1.6)));
  return { usd, perMin, renderMin: Math.max(1, Math.round(base * qm)) + refs.min, minutes, parts, top, gemini,
    render, style: c.name, threed: featOn('threed'), refs,
    quality: { level: ql, tier: qt.key, label: qt.label, mult: qm },
    source, words, wpm, money: moneyText(usd) };
}

// ── validation ────────────────────────────────────────────────────────────────────────────────
/**
 * the base services still missing ([{key, why}], caps.base with ok:false). The voice counts as set up when
 * GET /api/voice names a service whose key is in .env — caps.base.voice leaves ElevenLabs out, yet the engine
 * speaks with it (make_video._voice_provider). opts.own: your own recording needs no voice service. (extra export)
 */
export function missingBase({ own = false } = {}) {
  const voiceKey = !!(draft.vo && Array.isArray(draft.vo.providers) && draft.vo.providers.some(p => p && p.ok));
  return Object.entries(C.caps.base || {})
    .filter(([k, v]) => v && v.ok === false && !(k === 'voice' && (own || voiceKey)))
    .map(([key, v]) => ({ key, why: v.why || '' }));
}
/**
 * {block:[{key,text,fix?}], warn:[…]} — fix = {label, href} or {label, action} (Home runs the action).
 * 'title' is in block but Home only shows it after a send was tried.
 */
/** what a pasted script is missing for its channel (styles.catalogue script_marks): {heads, clips} — "## " chapter
 *  lines for a channel that reads them, "[[clip: …]]" lines for one that plays interviews — or null. The home page
 *  offers the formatter (composer/scriptfmt.js) before the video starts. Not with your own voiceover. */
export function missingMarks() {
  const c = channel(), s = String(draft.script || ''), m = (c && c.script_marks) || {};
  if (!c || m.unsupported || draft.voMode === 'own' || s.trim().split(/\s+/).length < 40) return null;
  const heads = !!m.heads && !/^[ \t]*#{1,3}[ \t]*\S/m.test(s);
  const clips = !!m.clips && !/\[\[\s*clip\s*:/i.test(s);
  return heads || clips ? { heads, clips, cards: !!m.cards } : null;
}
export function needsHeadings() { return !!missingMarks(); }
/** the script box holds one Google Docs link instead of the script (2026-11-23: it was taken as the script) */
export function isDocLink(text) { return /^https?:\/\/docs\.google\.com\/document\/(?:u\/\d+\/)?d\/[A-Za-z0-9_-]{20,}\S*$/.test(String(text || '').trim()); }

export function validate() {
  const block = [], warn = [];
  if (!C.loaded) { block.push({ key: 'loading', text: 'Loading the styles…' }); return { block, warn }; }
  const titles = titleLines(), c = channel(), own = draft.voMode === 'own';
  if (!titles.length) block.push({ key: 'title', text: 'Give it a title first.' });
  if (!c) {
    block.push(channels().length
      ? { key: 'style', text: 'Pick a channel first.', fix: { label: 'Pick a style', action: 'style' } }
      : { key: 'style', text: 'No styles in this studio yet — open this folder in Claude Code and describe the channel you want; it writes the style file for you.' });
  }
  if (!own && isDocLink(draft.script)) {
    block.push({ key: 'script-link', text: 'The script box holds a Google Docs link, not the script.', fix: { label: 'Read the script from the doc', action: 'readdoc' } });
  }
  if (own && !draft.byo) block.push({ key: 'byo', text: 'Upload your voiceover first — or switch to an AI voice.', fix: { label: 'Upload a recording', action: 'own' } });
  if (own && titles.length > 1) block.push({ key: 'byo-one', text: 'Your own voiceover belongs to one video — give it one title.' });
  for (const m of missingBase({ own })) {
    block.push({ key: 'base-' + m.key, text: m.why || `${titleCase(m.key)} is not set up yet.`, fix: { label: 'Fix in Models & Keys', href: '#/models' } });
  }
  if (c) {
    const av = avatarInfo();
    if (av.offered && !av.ok && (draft.tab === 'avatar' || (featState().avatar === true))) {
      warn.push({ key: 'avatar-keys', text: `${av.why} This video starts without a presenter.`, fix: { label: 'Fix in Models & Keys', href: '#/models' } });
    } else if (av.on && av.loaded && !av.id) {
      warn.push({ key: 'avatar-none', text: 'No presenter to pick — add portraits to assets/avatars, or turn the presenter off.', fix: { label: 'Options', action: 'options' } });
    }
    if (draft.tab === 'avatar' && draft.product && draft.productsLoaded) {
      const p = draft.products.find(x => x.slug === draft.product);
      if (p && !p.ready) warn.push({ key: 'product', text: `“${p.title}” isn’t ready to sell yet (${p.state}).` });
    }
  }
  const mm = missingMarks();
  if (mm) {
    const what = [mm.heads ? `no “##” chapter headings (so no chapter ${mm.cards ? 'cards' : 'headings or music changes'})` : '',
      mm.clips ? 'no “[[clip: …]]” lines (so no real interview clips)' : ''].filter(Boolean).join(' and ');
    warn.push({ key: 'script-headings', text: `This script has ${what}. Frontier can add them for you — you check them before the video starts.`,
      fix: { label: mm.heads ? 'Add the chapter headings' : 'Add the interview clips', action: 'format' } });
  }
  const cm = (c && c.script_marks) || {};
  if (cm.unsupported && String(draft.script || '').trim()) {
    warn.push({ key: 'script-unsupported', text: `${String(c.label || '').split(' — ')[0]} builds each video around interview answers it finds while planning — a pasted script can’t carry them. Leave the script empty and let Frontier write it.` });
  }
  if (draft.thumbRef && !draft.out.thumb) warn.push({ key: 'thumb-off', text: 'The thumbnail reference is only used when Thumbnails is on.', fix: { label: 'Turn thumbnails on', action: 'thumb-on' } });
  if (draft.cloud) {
    if (farmBlocked()) warn.push({ key: 'farm-blocked', text: `${farmBlockReason()} — this one renders on this computer.` });
    else if (draft.farm && !draft.farm.ready) warn.push({ key: 'farm-setup', text: `Cloud render isn’t set up yet${draft.farm.why ? ` (${draft.farm.why})` : ''} — this one renders on this computer.`, fix: { label: 'Set it up', href: '#/cloud' } });
    else if (farmOn() && draft.thumbRef) warn.push({ key: 'thumb-farm', text: 'The render farm ignores the thumbnail reference — its thumbnails are made without it.' });
    if (farmOn() && featOn('avatar') && (draft.avProv || {}).provider === 'heygen') warn.push({ key: 'avatar-farm', text: 'Cloud renders draw the presenter with Pruna (WaveSpeed) or Kling (kie.ai) — HeyGen works on this computer only.' });
  }
  if (draft.modal && !draft.cloud && draft.burst && !draft.burst.ready) {
    warn.push({ key: 'modal-setup', text: `Cloud finish (Modal) isn’t set up yet (${modalWhyNot()}) — this one finishes on this computer.`, fix: { label: 'Set it up', href: '#/cloud' } });
  }
  return { block, warn };
}

// ── payloads (field by field, as the classic page sends them) ─────────────────────────────────
/** classic autoStyle(): the switch only for a channel that offers it; undefined (not sent) for any other */
function autoStyle() { return (channel() || {}).auto_style ? !!draft.auto : undefined; }

/** POST /api/run */
export function runPayload() {
  const own = draft.voMode === 'own';
  const steps = STEPS.slice();
  if (draft.out.thumb) steps.push('thumbnail');
  const av = featOn('avatar');
  const c = channel() || {};
  const p = {
    title: String(draft.title || '').trim(),
    minutes: own && draft.byo ? Math.max(1, Math.round(draft.byo.seconds / 60)) : draft.minutes,
    style: draft.style,
    steps,
    byo_audio: own && draft.byo ? draft.byo.id : '',
    auto_style: autoStyle(),
    features: featPayload(),
    avatar_id: av ? draft.avatarId : '',
    avatar_s: av ? avSecs() : 0,
    // a presenter-led style's pace decides its appearances (avatar.plan_windows takes the larger of the two)
    avatar_count: av && !avPlan().paced ? draft.avCount : 1,
    ...productPayload(),
    script: String(draft.script || '').trim(),
    extra: String(draft.extra || '').trim(),
    burn_subs: !!draft.out.subs,
    force: !!draft.force,
    thumb_count: +draft.out.thumbn || 2,
    // the character box only exists for channels built on a recurring character
    character: c.character ? String(draft.charText || '').trim() : '',
    character_image: c.character ? draft.charPick : '',
    desc: !!draft.out.desc,
    chapters: draft.out.desc ? (+draft.out.chapters || 0) : 0,
    sources: (draft.out.desc && draft.out.sources) ? (+draft.out.sourcesn || 0) : 0,
    // the video's language: your pick, or 'auto' — the server gives each title its own (langs.resolve)
    language: draft.lang || 'auto',
    // the Quality dial: 1-10 (Fast 1-3 · Balanced 4-6 · High 7-8 · Insane 9-10), this channel's pick; none while off
    quality: qualityPick(),
  };
  if (p.auto_style === undefined) delete p.auto_style;
  if (p.quality === undefined) delete p.quality;
  if (draft.thumbRef && draft.thumbRef.id) p.thumb_ref = draft.thumbRef.id;
  if (modalOn()) p.burst_cloud = true;              // the final render on Modal (README-BURST.md)
  return p;
}

/** POST /api/farm/queue — the classic farmQueue fields (no steps, byo_audio, offer, character_image, desc …) */
export function farmPayload() {
  const av = featOn('avatar');
  const c = channel() || {};
  const p = {
    title: String(draft.title || '').trim(),
    minutes: draft.minutes,
    style: draft.style,
    auto_style: autoStyle(),
    features: featPayload(),
    avatar_id: av ? draft.avatarId : '',
    avatar_s: av ? avSecs() : 0,
    // a presenter-led style's pace decides its appearances (avatar.plan_windows takes the larger of the two)
    avatar_count: av && !avPlan().paced ? draft.avCount : 1,
    script: String(draft.script || '').trim(),
    extra: String(draft.extra || '').trim(),
    burn_subs: !!draft.out.subs,
    force: !!draft.force,
    thumb: !!draft.out.thumb,
    thumb_count: +draft.out.thumbn || 2,
    character: c.character ? String(draft.charText || '').trim() : '',
    language: draft.lang || 'auto',
    quality: qualityPick(),
  };
  if (p.auto_style === undefined) delete p.auto_style;
  if (p.quality === undefined) delete p.quality;
  return p;
}

// ── brand profiles ────────────────────────────────────────────────────────────────────────────
function sentence(label, text) {
  const t = String(text || '').trim();
  if (!t) return '';
  return `${label}: ${t}${/[.!?…:]$/.test(t) ? '' : '.'}`;
}
/** a brand's persona as the extra instructions the script writer reads */
export function personaExtra(b) {
  if (!b) return '';
  const p = b.persona || {};
  return [
    sentence('Channel', b.channel_name), sentence('Niche', b.niche), sentence('Audience', b.audience),
    sentence('Tone', p.tone), sentence('Always', p.rules_always), sentence('Never', p.rules_never),
    sentence('Language', b.language_note), String(p.notes || '').trim(),
  ].filter(Boolean).join('\n').slice(0, 4000);
}
/** the studio a brand's style opens in: AI AVATAR when the brand sells a product (only there is it sold), a studio
 *  with the presenter when it names one (the current studio when that one already has it), else studioFor()'s pick */
function brandStudio(b, c) {
  const tabs = tabsOf(c);
  const presenterIn = t => t !== 'production' && tabs.includes(t) && offeredOf(c, t).includes('avatar');
  if (b.offer && b.offer.slug && tabs.includes('avatar')) return 'avatar';
  if (b.avatar && b.avatar.id) {
    const cur = studioFor(c.name);
    return presenterIn(cur) ? cur : ['avatar', '3d'].find(presenterIn);
  }
  return undefined;
}
/**
 * apply a brand profile to the draft (null = "No brand"). Its voice is set for the style right before
 * sending (POST /api/voice/pick) — picks are per style. Returns the list of what changed (only what the next
 * video really gets). The product and the persona a previous brand left behind go when this one has none.
 */
export function applyBrand(b) {
  if (!b) {
    draft.brand = ''; draft.brandObj = null; draft.brandVoice = null;
    ls.del('fs.brand'); ls.del('fs.brandVoice');
    emit(['brand', 'voice']);
    return [];
  }
  const did = [];
  // what the brand applied before set (fs.brandSet), so a brand without a product / persona can take it back
  const prevObj = draft.brandObj;
  const prevSet = ls.get('fs.brandSet', null)
    || (prevObj ? { product: (prevObj.offer && prevObj.offer.slug) || '', extra: personaExtra(prevObj) } : {});
  const nowSet = { product: '', extra: '' };
  draft.brand = b.id || ''; draft.brandObj = b;
  ls.setRaw('fs.brand', draft.brand);
  if (b.style && C.byName[b.style]) {
    const c = C.byName[b.style];
    setStyle(b.style, { auto: b.auto_style === null || b.auto_style === undefined ? undefined : !!b.auto_style, studio: brandStudio(b, c) });
    did.push(c.auto_style && draft.auto ? '✨ AI Style' : splitLabel(c.label || c.name)[0]);
  }
  if (b.minutes) { draft.minutes = minOf(b.minutes); ls.setRaw('fr.min', String(draft.minutes)); did.push(`${draft.minutes} min`); }
  if (b.features && typeof b.features === 'object' && Object.keys(b.features).length && draft.style) {
    ls.set('fr.feat2.' + draft.style, { ...featState(), ...b.features });
  }
  if (b.outputs && typeof b.outputs === 'object') { draft.out = sanitizeOut({ ...draft.out, ...b.outputs }); ls.set('fs.out', draft.out); }
  if (b.avatar && b.avatar.id) {
    setAvatar({ id: b.avatar.id, seconds: b.avatar.seconds, count: b.avatar.count });
    // naming a presenter means one opens the video (as picking one does), unless the brand's own switches say no
    const ownSwitch = b.features && typeof b.features === 'object' && 'avatar' in b.features;
    if (!ownSwitch && offeredOf(channel()).includes('avatar') && !featOn('avatar')) setFeat('avatar', true);
    if (featOn('avatar')) did.push(`presenter ${titleCase(b.avatar.id)}`);
  }
  if (b.offer && b.offer.slug) {
    setProduct(b.offer.slug, b.offer.plugs || 1);
    nowSet.product = String(b.offer.slug);
    if (productPayload().offer === nowSet.product) did.push('product');
  } else if (prevSet.product && draft.product === prevSet.product) {
    const selling = !!productPayload().offer;
    setProduct('');
    if (selling) did.push('no product');
  }
  if (b.character && (b.character.image || b.character.text) && usesCharacter()) {
    if (b.character.image) { draft.charPick = b.character.image; if (draft.style) ls.setRaw('fr.char.' + draft.style, b.character.image); }
    if (b.character.text) { draft.charText = b.character.text; draft.charTouched = true; }
    did.push('character');
  }
  const extra = personaExtra(b);
  if (extra) { draft.extra = extra; ls.setRaw('fr.extra', extra); nowSet.extra = extra; did.push('script persona'); }
  else if (prevSet.extra && String(draft.extra || '').trim() === String(prevSet.extra).trim()) {
    draft.extra = ''; ls.setRaw('fr.extra', ''); did.push('no script persona');
  }
  ls.set('fs.brandSet', nowSet);
  if (b.voice && (b.voice.voice_id || b.voice.provider)) {
    draft.brandVoice = { provider: b.voice.provider || '', voice_id: b.voice.voice_id || '', voice_name: b.voice.voice_name || b.voice.voice_id || '', gender: b.voice.gender || '' };
    ls.set('fs.brandVoice', draft.brandVoice);
    draft.voMode = 'ai';
    did.push(`voice ${voSplit(draft.brandVoice.voice_name)[0]}`);
  } else { draft.brandVoice = null; ls.del('fs.brandVoice'); }
  emit(['brand', 'style', 'minutes', 'features', 'out', 'avatar', 'product', 'character', 'extra', 'voice']);
  return did;
}
function resolveBrand(list) {
  const b = (list || []).find(x => x.id === draft.brand) || null;
  if (draft.brand && !b) { draft.brand = ''; draft.brandObj = null; draft.brandVoice = null; ls.del('fs.brand'); ls.del('fs.brandVoice'); }
  else draft.brandObj = b;
  emit(['brand']);
}
bus.on('brands', d => resolveBrand((d && d.brands) || []));

/** the brand's voice, set for the current style right before sending */
async function applyBrandVoice() {
  const bv = draft.brandVoice;
  if (!bv || draft.voMode === 'own' || !draft.style) return null;
  if (!draft.vo) await refreshVoice();
  const cur = voCur();
  if (cur && cur.provider === bv.provider && voBare(cur.id) === voBare(bv.voice_id)) return null;
  let r;
  try {
    r = await api('/api/voice/pick', { body: { style: draft.style, provider: bv.provider, voice_id: bv.voice_id, voice_name: bv.voice_name || bv.voice_id, gender: bv.gender || '' } });
  } catch (e) {
    throw new ApiError(`The brand’s voice could not be set: ${e.message}`, { status: e.status || 0, data: { ...(e.data || {}), key: 'brand-voice' } });
  }
  _voSeq++;
  draft.vo = r; draft.voError = null;
  emit(['voice']);
  return { name: voSplit(bv.voice_name || bv.voice_id)[0], style: draft.style };
}

// ── submit ────────────────────────────────────────────────────────────────────────────────────
let _inflight = null;
/**
 * validate → (brand voice) → POST /api/run, or POST /api/farm/queue when Cloud render is on and allowed.
 * → {queued:[{slug,title}], cloud, problems, voice}. Throws ApiError with the server's own message.
 */
export function submit() {
  if (_inflight) return _inflight;
  _inflight = (async () => {
    const v = validate();
    if (v.block.length) throw new ApiError(v.block[0].text, { status: 0, data: { client: true, key: v.block[0].key } });
    if (draft.tab === 'avatar' && draft.product && !draft.productsLoaded) await loadProducts();
    const voice = await applyBrandVoice();
    const cloud = farmOn();
    const style = draft.style;
    let queued = [], problems = [];
    if (cloud) {
      const r = await api('/api/farm/queue', { body: farmPayload() });
      queued = Array.isArray(r.queued) ? r.queued : [];
      problems = Array.isArray(r.problems) ? r.problems : [];
      poll.farmNow();
      if (!queued.length) throw new ApiError(problems.length ? problems.join(' · ') : 'Nothing was added to the cloud queue.', { status: 200, data: r });
    } else {
      const r = await api('/api/run', { body: runPayload() });
      queued = Array.isArray(r.queued) ? r.queued : [];
      // 6.0.2: what the start check warned about (a stop comes back as the error itself, with its fix)
      problems = (Array.isArray(r.preflight) ? r.preflight : []).filter((x) => x && x.level === 'warn')
        .map((x) => x.text + (x.fix ? ` — ${x.fix}` : ''));
    }
    // remember which style each new job uses (the queue rows do not say)
    const sent = ls.get('fs.sent', {}) || {};
    const now = Date.now();
    for (const q of queued) sent[q.slug] = { style, at: now, cloud };
    const keep = Object.entries(sent).sort((a, b) => (b[1].at || 0) - (a[1].at || 0)).slice(0, 60);
    ls.set('fs.sent', Object.fromEntries(keep));
    ls.setRaw('fs.onb.sent', '1');
    // what belongs to this one video goes — its language too (it is the title's); the rest (style, voice, length,
    // brand…) stays for the next
    draft.title = ''; draft.script = ''; draft.thumbRef = null; draft.lang = '';
    _saveTitle.cancel(); _saveScript.cancel();
    ls.del('fs.draft.title'); ls.del('fs.draft.script'); ls.del('fs.draft.thumbRef'); ls.del('fs.draft.lang');
    if (draft.voMode === 'own') { draft.byo = null; draft.voMode = 'ai'; }
    _detectLang();
    emit(['title', 'script', 'thumbRef', 'voice', 'voMode', 'byo', 'sent', 'lang']);
    poll.now();
    return { queued, cloud, problems, voice };
  })();
  const p = _inflight;
  p.finally(() => { if (_inflight === p) _inflight = null; }).catch(() => {});
  return p;
}
export function submitting() { return !!_inflight; }

// ── set(patch): the one way to change simple fields ───────────────────────────────────────────
/** merges, persists (classic fr.* keys / fs.* for Studio's own), emits bus 'draft' */
export function set(patch = {}) {
  const keys = [];
  for (const [k, v] of Object.entries(patch || {})) {
    switch (k) {
      case 'title': draft.title = String(v ?? ''); _saveTitle(); _detectLang(); keys.push('title'); break;
      case 'script': draft.script = String(v ?? ''); _saveScript(); _detectLang(); keys.push('script'); break;
      case 'lang': setLanguage(v); break;
      case 'extra': draft.extra = String(v ?? ''); ls.setRaw('fr.extra', draft.extra); keys.push('extra'); break;
      case 'minutes': draft.minutes = minOf(v); ls.setRaw('fr.min', String(draft.minutes)); keys.push('minutes'); break;
      case 'quality': setQuality(v); break;
      case 'tab': setStudio(v); break;
      case 'style': setStyle(v, { auto: patch.auto }); break;
      case 'auto':
        if (!('style' in patch)) { draft.auto = !!v; ls.setRaw('fr.auto', v ? '1' : '0'); keys.push('auto'); }
        break;
      case 'out': draft.out = sanitizeOut({ ...draft.out, ...(v || {}) }); ls.set('fs.out', draft.out); keys.push('out'); break;
      case 'force': draft.force = !!v; keys.push('force'); break;
      case 'thumbRef':
        draft.thumbRef = v && v.id ? v : null;
        if (draft.thumbRef) ls.set('fs.draft.thumbRef', draft.thumbRef); else ls.del('fs.draft.thumbRef');
        keys.push('thumbRef');
        break;
      case 'cloud': setCloud(v); break;
      case 'voMode': setVoiceMode(v); break;
      case 'byo': setOwnVoiceover(v); break;
      case 'avatar': setAvatar(v || {}); break;
      case 'product': setProduct(v); break;
      case 'plugs': if (+v > 0) { draft.plugs = String(clamp(+v, 1, 2)); ls.setRaw('fr.plugs', draft.plugs); keys.push('product'); } break;
      case 'charText': setCharText(v); break;
      case 'character': setCharacter(v); break;
      case 'brand': applyBrand(v); break;
      default: break;
    }
  }
  if (keys.length) emit(keys);
}

// ── boot ──────────────────────────────────────────────────────────────────────────────────────
let _ready = null;
/** load the catalogue, the characters and the first channel once; Home awaits it */
export function ready() {
  if (_ready) return _ready;
  _ready = (async () => {
    const [ch] = await Promise.all([getChannels(), loadChars()]);
    absorb(ch);
    renderChannels();
    if (draft.tab === 'avatar') loadProducts();
    getBrands().then(d => resolveBrand(d.brands)).catch(() => {});
    if (refsSeconds(draft.extra) > 0) loadRefStyles();        // links or photos in the extra: price them at the server's rates
    if (!poll.farm()) poll.farmNow(); else draft.farm = poll.farm();
    loadBurst();                                                // is Modal set up (the Where-it-renders choice)
    draft.ready = true;
    emit(['ready']);
    return draft;
  })();
  _ready.catch(() => { _ready = null; });
  return _ready;
}

// a refreshed catalogue (a style file edited in Claude Code shows up on refresh)
bus.on('channels', ch => {
  if (!draft.ready) return;                // the first load is ready()'s own
  absorb(ch);
  if (!draft.style || !channels().some(c => c.name === draft.style)) renderChannels();
  emit(['channels', 'features']);
  refreshProvider();                       // a HeyGen sign-in or a key changed: who draws the presenter may too
});
// Who draws the presenter (and its price) follows the HeyGen sign-in and the keys, which change while the page stays
// open (Models & Keys). Only the provider fields are taken again — the face, seconds and count stay as they are.
let _provSeq = 0;
async function refreshProvider() {
  const ch = draft.style, seq = ++_provSeq;
  if (!draft.avLoaded) return;             // loadAvatars() has not answered yet: it brings the same fields
  try {
    const d = await api('/api/avatars?style=' + encodeURIComponent(ch || ''));
    if (seq !== _provSeq || ch !== draft.style) return;
    absorbProvider(d);
    draft.avMax = Math.min(AV_MAX, +(d.seconds || {}).max || AV_MAX);
  } catch { return; }
  emit(['avatar', 'features']);
}
// the palette, the Styles / Voices / AI Avatars pages
bus.on('pick-style', p => {
  if (!p) return;
  if (typeof p === 'string') setStyle(p);
  else if (p.style || p.name) setStyle(p.style || p.name, { auto: p.auto });
});
bus.on('pick-voice', p => {
  if (p && p.style && p.style !== draft.style) return;
  if (p && p.mode === 'own') { if (p.byo && p.byo.id) setOwnVoiceover(p.byo); return; }
  voicePicked(p && (p.data && p.data.providers ? p.data : (p.voice || p.resp || p)));
});
bus.on('pick-character', p => {
  if (!p || (p.style && p.style !== draft.style)) return;
  setCharacter(p);
});
bus.on('pick-avatar', p => {
  if (!p) return;
  if (p.style && p.style !== draft.style) return;
  setAvatar({ id: p.id, seconds: p.seconds, count: p.count });
  if (offeredOf(channel()).includes('avatar') && !featOn('avatar')) setFeat('avatar', true);
});
// the Products page and the offer generator pick what AI Avatar videos sell ({slug, plugs}; slug '' = nothing).
// products.js has already saved fr.product / fr.plugs, so only memory follows here (no write: a stored pick that
// is not ready yet keeps its key, as on the classic page).
bus.on('pick-product', p => {
  const slug = p && p.slug !== undefined && p.slug !== null ? String(p.slug) : (ls.raw('fr.product', '') || '');
  const pl = p && +p.plugs > 0 ? String(clamp(+p.plugs, 1, 2)) : (ls.raw('fr.plugs', '1') === '2' ? '2' : '1');
  if (slug === draft.product && pl === draft.plugs) return;
  draft.product = slug;
  draft.plugs = pl;
  // a product built or given its domain a moment ago is not ready in the list we hold: ask again
  if (slug && !draft.products.some(x => x.slug === slug && x.ready)) loadProducts(true);
  emit(['product']);
});
// the Products page reloaded the library (a domain saved, an offer built): take the fresher list
bus.on('products', d => {
  if (!d || !Array.isArray(d.products) || d.error) return;
  draft.products = d.products;
  draft.productsLoaded = true;
  const stored = ls.raw('fr.product', '') || '';
  const ready = !stored || d.products.some(x => x.slug === stored && x.ready);
  draft.product = ready ? stored : '';
  emit(['product']);
});
