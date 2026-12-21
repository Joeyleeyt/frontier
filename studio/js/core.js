// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · core.js (foundation)
// Helpers, api, router, ui kit, icons, fmt, platform, media, notify. Every page imports from here.
// The exported names and signatures follow SPEC section 3 exactly; extras are marked "extra".
// ═══════════════════════════════════════════════════════════════════════════════════════════════

export const VERSION = '6.1';

// ── DOM helpers ───────────────────────────────────────────────────────────────────────────────
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

/** html string → Element (the first element child). An Element passes straight through. */
export function h(html) {
  if (html instanceof Node) return html;
  const t = document.createElement('template');
  t.innerHTML = String(html ?? '').trim();
  const el = t.content.firstElementChild;
  if (el) return el;
  const span = document.createElement('span');
  span.textContent = t.content.textContent || '';
  return span;
}

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export function esc(s) {
  return s == null ? '' : String(s).replace(/[&<>"']/g, c => ESC[c]);
}

/** put content (Element | html string | array | null) into a container. extra */
export function put(container, content) {
  if (content == null || content === false) return container;
  if (Array.isArray(content)) { content.forEach(c => put(container, c)); return container; }
  if (content instanceof Node) container.append(content);
  else container.insertAdjacentHTML('beforeend', String(content));
  return container;
}

let _uid = 0;
export const uid = (prefix = 'fs') => `${prefix}-${++_uid}`;                       // extra
export const clamp = (n, a, b) => Math.min(b, Math.max(a, n));                     // extra
export const sleep = ms => new Promise(r => setTimeout(r, ms));                     // extra
export const reducedMotion = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches); // extra
export const canHover = () => !!(window.matchMedia && matchMedia('(hover: hover) and (pointer: fine)').matches);   // extra
export const isMobile = () => !!(window.matchMedia && matchMedia('(max-width: 759.98px)').matches);                 // extra

// ── storage (every access wrapped; classic fr.* keys are plain strings → raw/setRaw) ─────────────
export const ls = {
  get(key, fallback = null) {
    try {
      const v = localStorage.getItem(key);
      if (v === null) return fallback;
      return JSON.parse(v);
    } catch { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
  },
  del(key) {
    try { localStorage.removeItem(key); } catch { /* storage blocked */ }
  },
  raw(key, fallback = null) {
    try { const v = localStorage.getItem(key); return v === null ? fallback : v; } catch { return fallback; }
  },
  setRaw(key, str) {
    try { localStorage.setItem(key, String(str ?? '')); return true; } catch { return false; }
  },
};

// ── api ───────────────────────────────────────────────────────────────────────────────────────
export class ApiError extends Error {
  constructor(message, { status = 0, data = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

// ── away: an open tab nobody looks at must not keep the server awake ────────────────────────────────────
// On Fly every request counts as someone using Frontier and wakes a stopped machine, so a forgotten Studio tab kept
// the main machine on for hours with nothing rendering (2026-11-30: 11 of 30 hours in three days). Reads (GET) made
// while the tab is hidden, or after AWAY_MS without a click, key, scroll or touch, wait here until the person is back;
// the same address asked again while waiting shares that one request. Anything the person does goes out at once.
const AWAY_MS = 5 * 60e3;
let _lastInput = Date.now();
const _waiting = new Map();                       // "GET url" → the promise every caller of that address shares
let _wake = null;                                 // resolves the current wait
function _seen() {
  _lastInput = Date.now();
  if (_wake && !document.hidden) { const w = _wake; _wake = null; w(); }
}
try {
  for (const ev of ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart', 'scroll'])
    addEventListener(ev, _seen, { passive: true, capture: true });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) _seen(); });
} catch { /* no window: never away */ }
/** extra: true while the tab is visible and someone used it in the last 5 minutes */
export function present() {
  try { return !document.hidden && Date.now() - _lastInput < AWAY_MS; } catch { return true; }
}
function _back() {
  return new Promise(res => {
    const prev = _wake;
    _wake = () => { if (prev) prev(); res(); };
  });
}
/** p, or an AbortError as soon as this caller's own signal aborts (one caller giving up leaves the others waiting) */
function _own(p, signal) {
  if (!signal) return p;
  if (signal.aborted) return Promise.reject(new DOMException('Aborted', 'AbortError'));
  return Promise.race([p, new Promise((_, rej) =>
    signal.addEventListener('abort', () => rej(new DOMException('Aborted', 'AbortError')), { once: true }))]);
}

/**
 * fetch + parse JSON. opts.body: object → JSON (POST by default), FormData → multipart (POST), string → as is.
 * Throws ApiError when !r.ok OR the JSON has an `error` field (several Frontier routes answer errors with 200).
 * AbortError is rethrown untouched.
 */
export async function api(url, opts = {}) {
  const read = (opts.method || 'GET').toUpperCase() === 'GET' && (opts.body === undefined || opts.body === null);
  if (read && !opts.urgent && !present()) {
    const key = 'GET ' + url;
    let p = _waiting.get(key);
    if (!p) {
      const { signal, ...rest } = opts;               // the shared request is nobody's to cancel
      p = _back().then(() => { _waiting.delete(key); return _api(url, rest); });
      p.catch(() => {});                              // a caller that gave up must not leave an unhandled rejection
      _waiting.set(key, p);
    }
    return _own(p, opts.signal);
  }
  return _api(url, opts);
}

async function _api(url, opts = {}) {
  const headers = { Accept: 'application/json', ...(opts.headers || {}) };
  const init = { method: opts.method || 'GET', headers, signal: opts.signal, cache: 'no-store' };
  const b = opts.body;
  if (b !== undefined && b !== null) {
    if (b instanceof FormData || b instanceof Blob || b instanceof URLSearchParams) init.body = b;
    else if (typeof b === 'string') init.body = b;
    else { init.body = JSON.stringify(b); headers['Content-Type'] = 'application/json'; }
    if (!opts.method) init.method = 'POST';
  }
  let r;
  try {
    r = await fetch(url, init);
  } catch (e) {
    if (e && e.name === 'AbortError') throw e;
    throw new ApiError('Frontier is not answering — is it still running?', { status: 0 });
  }
  let text = '';
  try { text = await r.text(); } catch (e) {
    if (e && e.name === 'AbortError') throw e;
  }
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch {
      throw new ApiError(r.ok ? 'The server answered with something that is not JSON.' : `HTTP ${r.status}`,
        { status: r.status, data: null });
    }
  }
  if (!r.ok || (data && typeof data === 'object' && !Array.isArray(data) && data.error)) {
    const msg = (data && (data.error || data.message)) || `HTTP ${r.status}`;
    throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), { status: r.status, data });
  }
  return data ?? {};
}

// ── bus ───────────────────────────────────────────────────────────────────────────────────────
const _listeners = new Map();
export const bus = {
  on(evt, fn) {
    let set = _listeners.get(evt);
    if (!set) _listeners.set(evt, set = new Set());
    set.add(fn);
    return () => set.delete(fn);
  },
  once(evt, fn) {                                                                  // extra
    const off = bus.on(evt, d => { off(); fn(d); });
    return off;
  },
  emit(evt, data) {
    const set = _listeners.get(evt);
    if (!set) return;
    for (const fn of [...set]) {
      try { fn(data); } catch (e) { console.error(`[bus:${evt}]`, e); }
    }
  },
  has(evt) { return (_listeners.get(evt)?.size || 0) > 0; },                         // extra
};

// ── debounce / throttle ───────────────────────────────────────────────────────────────────────
export function debounce(fn, ms = 200) {
  let t = 0;
  const d = function (...args) { clearTimeout(t); t = setTimeout(() => fn.apply(this, args), ms); };
  d.cancel = () => clearTimeout(t);
  return d;
}
export function throttle(fn, ms = 200) {
  let last = 0, t = 0, lastArgs = null;
  return function (...args) {
    const now = Date.now(), wait = ms - (now - last);
    lastArgs = args;
    if (wait <= 0) { clearTimeout(t); t = 0; last = now; fn.apply(this, args); }
    else if (!t) t = setTimeout(() => { last = Date.now(); t = 0; fn.apply(this, lastArgs); }, wait);
  };
}

// ── platform ──────────────────────────────────────────────────────────────────────────────────
function _guessPlatform() {
  const s = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || navigator.userAgent || '';
  return /mac|iphone|ipad|ipod/i.test(s) ? 'mac' : /win/i.test(s) ? 'windows' : 'linux';
}
export const platform = {
  name: 'linux', isMac: false, isWindows: false, mod: 'Ctrl', fileManager: 'folder',
  revealLabel: 'Open folder',                                                       // extra: "Show in Finder"…
  set(p) {
    p = p === 'mac' || p === 'windows' ? p : (p === 'linux' ? 'linux' : _guessPlatform());
    const changed = p !== platform.name;
    platform.name = p;
    platform.isMac = p === 'mac';
    platform.isWindows = p === 'windows';
    platform.mod = p === 'mac' ? '⌘' : 'Ctrl';
    platform.fileManager = p === 'mac' ? 'Finder' : p === 'windows' ? 'File Explorer' : 'folder';
    platform.revealLabel = p === 'mac' ? 'Show in Finder' : p === 'windows' ? 'Show in File Explorer' : 'Open folder';
    document.documentElement.dataset.platform = p;
    if (changed) bus.emit('platform', p);
  },
  /** 'mod+K' → '⌘K' on Mac, 'Ctrl+K' elsewhere (also shift, alt, enter, esc). extra */
  combo(str) {
    const mac = platform.isMac;
    const map = { mod: mac ? '⌘' : 'Ctrl', shift: mac ? '⇧' : 'Shift', alt: mac ? '⌥' : 'Alt', enter: '↵', esc: 'Esc', ctrl: mac ? '⌃' : 'Ctrl' };
    const parts = String(str).split('+').map(p => map[p.toLowerCase()] || (p.length === 1 ? p.toUpperCase() : p));
    return parts.join(mac ? '' : '+');
  },
};
platform.set(_guessPlatform());

/** <kbd> html for a combo like 'mod+K'. extra */
export function kbd(combo) {
  return `<kbd class="kbd">${esc(platform.combo(combo))}</kbd>`;
}

// ── icons (inline SVG, stroke 1.6, currentColor) ─────────────────────────────────────────────
const F = 'fill="currentColor" stroke="none"';
const ICONS = {
  home: '<path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"/>',
  sparkles: '<path d="M11 3.5l1.7 4.8 4.8 1.7-4.8 1.7L11 16.5l-1.7-4.8L4.5 10l4.8-1.7z"/><path d="M18 14l.8 2.2 2.2.8-2.2.8L18 20l-.8-2.2-2.2-.8 2.2-.8z"/>',
  bulb: '<path d="M9 17.5h6M10 20.5h4"/><path d="M8.6 14.5C7.1 13.3 6 11.5 6 9.4a6 6 0 0 1 12 0c0 2.1-1.1 3.9-2.6 5.1-.6.5-.9 1.2-.9 2v.5h-5v-.5c0-.8-.3-1.5-.9-2z"/>',
  workflow: '<rect x="3.5" y="4" width="7" height="6" rx="1.5"/><rect x="13.5" y="14" width="7" height="6" rx="1.5"/><path d="M10.5 7h3a2.5 2.5 0 0 1 2.5 2.5V14"/>',
  styles: '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.1 0 1.8-.8 1.8-1.8 0-.5-.2-.9-.5-1.2-.3-.4-.5-.8-.5-1.3 0-1 .8-1.8 1.8-1.8H17a3.5 3.5 0 0 0 3.5-3.5c0-4.1-3.8-7.4-8.5-7.4z"/><circle cx="7.6" cy="11.2" r="1.1" ' + F + '/><circle cx="10" cy="7.4" r="1.1" ' + F + '/><circle cx="14.6" cy="7.6" r="1.1" ' + F + '/>',
  avatar: '<rect x="3.5" y="3.5" width="17" height="17" rx="4.5"/><circle cx="12" cy="10" r="3"/><path d="M6.9 18.4a6 6 0 0 1 10.2 0"/>',
  voice: '<path d="M4 10v4M8 6.5v11M12 3.5v17M16 7.5v9M20 10.5v3"/>',
  mic: '<rect x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
  brand: '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="11" r="2.1"/><path d="M5.9 16.2c.6-1.3 1.7-2 3.1-2s2.5.7 3.1 2M14.5 10h3.5M14.5 13.5h3.5"/>',
  model: '<rect x="6" y="6" width="12" height="12" rx="2.5"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2.5"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
  folder: '<path d="M3.5 7a2 2 0 0 1 2-2h3.8l2.2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
  'folder-open': '<path d="M3.5 17V7a2 2 0 0 1 2-2h3.8l2.2 2.5h6a2 2 0 0 1 2 2V11"/><path d="M3.5 17l2.4-5.1A1.6 1.6 0 0 1 7.3 11h13a1 1 0 0 1 .9 1.4l-2.3 5.4a2 2 0 0 1-1.8 1.2H5.5a2 2 0 0 1-2-2z"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  cloud: '<path d="M7 18.5a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 9.5a4.5 4.5 0 0 1-.5 9z"/>',
  box: '<path d="M3.5 8.2 12 4l8.5 4.2v7.6L12 20l-8.5-4.2z"/><path d="M3.5 8.2 12 12.5l8.5-4.3M12 12.5V20"/><path d="M7.8 6.1l8.4 4.3"/>',
  cube: '<path d="M12 2.8l8 4.6v9.2l-8 4.6-8-4.6V7.4z"/><path d="M4 7.4l8 4.6 8-4.6M12 12v9.2"/>',
  wallet: '<path d="M18.5 8V6.5A1.5 1.5 0 0 0 17 5H6.5A2.5 2.5 0 0 0 4 7.5v9A2.5 2.5 0 0 0 6.5 19H19a1.5 1.5 0 0 0 1.5-1.5v-8A1.5 1.5 0 0 0 19 8H6.5A2.5 2.5 0 0 1 4 7.5"/><circle cx="16.2" cy="13.5" r="1.1" ' + F + '/>',
  book: '<path d="M12 6.6c-1.6-1.3-4-2.1-7.5-2.1v13c3.5 0 5.9.8 7.5 2.1 1.6-1.3 4-2.1 7.5-2.1v-13c-3.5 0-5.9.8-7.5 2.1z"/><path d="M12 6.6v13"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  send: '<path d="M12 19V5.5M6 11.5l6-6 6 6"/>',
  'arrow-up': '<path d="M12 19V5.5M6 11.5l6-6 6 6"/>',
  'arrow-down': '<path d="M12 5v13.5M6 12.5l6 6 6-6"/>',
  'arrow-left': '<path d="M19 12H5.5M11.5 6l-6 6 6 6"/>',
  'arrow-right': '<path d="M5 12h13.5M12.5 6l6 6-6 6"/>',
  'arrow-up-right': '<path d="M7 17 17 7M8.5 7H17v8.5"/>',
  'chevron-down': '<path d="M6 9l6 6 6-6"/>',
  'chevron-up': '<path d="M6 15l6-6 6 6"/>',
  'chevron-right': '<path d="M9.5 6l6 6-6 6"/>',
  'chevron-left': '<path d="M14.5 6l-6 6 6 6"/>',
  'chevrons-up-down': '<path d="M8 9.5l4-4 4 4M8 14.5l4 4 4-4"/>',
  x: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  play: '<path d="M7.5 5.3v13.4a.8.8 0 0 0 1.2.7l10.6-6.7a.8.8 0 0 0 0-1.4L8.7 4.6a.8.8 0 0 0-1.2.7z"/>',
  'play-fill': '<path d="M7.5 5.3v13.4a.8.8 0 0 0 1.2.7l10.6-6.7a.8.8 0 0 0 0-1.4L8.7 4.6a.8.8 0 0 0-1.2.7z" ' + F + '/>',
  pause: '<rect x="6.5" y="5" width="3.5" height="14" rx="1"/><rect x="14" y="5" width="3.5" height="14" rx="1"/>',
  'pause-fill': '<rect x="6.5" y="5" width="3.5" height="14" rx="1" ' + F + '/><rect x="14" y="5" width="3.5" height="14" rx="1" ' + F + '/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  'stop-fill': '<rect x="6" y="6" width="12" height="12" rx="2" ' + F + '/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.4-4.4"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  'check-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 12.2l2.4 2.4 4.8-5"/>',
  'x-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M9.5 9.5l5 5M14.5 9.5l-5 5"/>',
  alert: '<path d="M10.3 4.4 3.2 17a2 2 0 0 0 1.7 3h14.2a2 2 0 0 0 1.7-3L13.7 4.4a2 2 0 0 0-3.4 0z"/><path d="M12 9.5v4M12 16.9v.1"/>',
  'alert-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.8v4.6M12 15.9v.1"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 7.9v.1"/>',
  help: '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8 1c0 1.7-2.4 2.1-2.4 3.6M12 16.9v.1"/>',
  refresh: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/>',
  redo: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/>',
  undo: '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4.5v4h4"/>',
  external: '<path d="M14 4.5h5.5V10M19.5 4.5 11 13"/><path d="M18 13.5V18a1.5 1.5 0 0 1-1.5 1.5h-10A1.5 1.5 0 0 1 5 18V8a1.5 1.5 0 0 1 1.5-1.5H11"/>',
  download: '<path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14"/>',
  upload: '<path d="M12 15.5V4.5M7 9l5-5 5 5M5 19.5h14"/>',
  scissors: '<circle cx="6.5" cy="6.5" r="2.5"/><circle cx="6.5" cy="17.5" r="2.5"/><path d="M8.6 8 19 18M8.6 16 19 6"/>',
  trash: '<path d="M4.5 7h15M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M6.5 7l.8 11.6A1.5 1.5 0 0 0 8.8 20h6.4a1.5 1.5 0 0 0 1.5-1.4L17.5 7M10 11v5M14 11v5"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
  heart: '<path d="M12 19.5s-7.5-4.4-7.5-10a4.2 4.2 0 0 1 7.5-2.6 4.2 4.2 0 0 1 7.5 2.6c0 5.6-7.5 10-7.5 10z"/>',
  'heart-fill': '<path d="M12 19.5s-7.5-4.4-7.5-10a4.2 4.2 0 0 1 7.5-2.6 4.2 4.2 0 0 1 7.5 2.6c0 5.6-7.5 10-7.5 10z" ' + F + '/>',
  star: '<path d="M12 3.8l2.5 5.1 5.6.8-4 3.9.9 5.6L12 16.6l-5 2.6.9-5.6-4-3.9 5.6-.8z"/>',
  'star-fill': '<path d="M12 3.8l2.5 5.1 5.6.8-4 3.9.9 5.6L12 16.6l-5 2.6.9-5.6-4-3.9 5.6-.8z" ' + F + '/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.8"/><path d="M20.5 15.5l-4.8-4.8L6 19.5"/>',
  film: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M7.5 4.5v15M16.5 4.5v15M3.5 9h4M3.5 15h4M16.5 9h4M16.5 15h4"/>',
  video: '<rect x="3" y="6" width="13" height="12" rx="2.5"/><path d="M16 10.2l5-3v9.6l-5-3"/>',
  user: '<circle cx="12" cy="8.5" r="3.8"/><path d="M4.8 20a7.2 7.2 0 0 1 14.4 0"/>',
  users: '<circle cx="9" cy="8.5" r="3.3"/><path d="M3 19.5a6 6 0 0 1 12 0M15.5 5.4a3.3 3.3 0 0 1 0 6.2M17.5 13.9a6 6 0 0 1 3.5 5.6"/>',
  layers: '<path d="M12 3.5l9 5-9 5-9-5z"/><path d="M3 13.5l9 5 9-5"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.2 1.2"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.2-1.2"/>',
  more: '<circle cx="5.5" cy="12" r="1.4" ' + F + '/><circle cx="12" cy="12" r="1.4" ' + F + '/><circle cx="18.5" cy="12" r="1.4" ' + F + '/>',
  'more-v': '<circle cx="12" cy="5.5" r="1.4" ' + F + '/><circle cx="12" cy="12" r="1.4" ' + F + '/><circle cx="12" cy="18.5" r="1.4" ' + F + '/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  sidebar: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M10.9 12.1 19.5 3.5M16 7l2.5 2.5M14 9l2 2"/>',
  zap: '<path d="M13 3 5 13.5h6L10.5 21 19 10.5h-6z"/>',
  bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  volume: '<path d="M4.5 9.5h3l4.5-4v13l-4.5-4h-3z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>',
  mute: '<path d="M4.5 9.5h3l4.5-4v13l-4.5-4h-3z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
  grid: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
  list: '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.75" cy="6.5" r="1" ' + F + '/><circle cx="4.75" cy="12" r="1" ' + F + '/><circle cx="4.75" cy="17.5" r="1" ' + F + '/>',
  eye: '<path d="M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  'eye-off': '<path d="M10.6 6A9.8 9.8 0 0 1 12 5.8c6 0 9.5 6.2 9.5 6.2a16 16 0 0 1-2.5 3.2M6.5 7.6A15.6 15.6 0 0 0 2.5 12s3.5 6.2 9.5 6.2a9 9 0 0 0 4.5-1.2M9.9 10a2.8 2.8 0 0 0 4 4M4 4l16 16"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.3 2.4 3.5 5.2 3.5 8.5s-1.2 6.1-3.5 8.5c-2.3-2.4-3.5-5.2-3.5-8.5s1.2-6.1 3.5-8.5z"/>',
  dollar: '<path d="M12 3.5v17M16.4 7.6c-.6-1.4-2.2-2.3-4.4-2.3-2.6 0-4.3 1.3-4.3 3.2 0 4.4 9.1 2.4 9.1 7 0 2-1.9 3.4-4.8 3.4-2.4 0-4.2-1-4.8-2.6"/>',
  wand: '<path d="M4 20 15 9M13.5 7.5l3 3"/><path d="M17.5 3.5v3M16 5h3M20.5 10v2.5M19.25 11.25h2.5M10 3.5v2M9 4.5h2"/>',
  qr: '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2.5v2.5H14zM17.5 17.5H20V20h-2.5zM20 14v1.5M14 20h1.5"/>',
  'list-check': '<path d="M11 6.5h9M11 12h9M11 17.5h9"/><path d="M3.8 6.5l1.4 1.4 2.6-2.6M3.8 12l1.4 1.4 2.6-2.6M3.8 17.5l1.4 1.4 2.6-2.6"/>',
  hourglass: '<path d="M6.5 3.5h11M6.5 20.5h11M7.5 3.5v2.8c0 1.8 1.4 3.3 3 4.7l1.5 1-1.5 1c-1.6 1.4-3 2.9-3 4.7v2.8M16.5 3.5v2.8c0 1.8-1.4 3.3-3 4.7l-1.5 1 1.5 1c1.6 1.4 3 2.9 3 4.7v2.8"/>',
  server: '<rect x="3.5" y="4" width="17" height="7" rx="2"/><rect x="3.5" y="13" width="17" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  terminal: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M7.5 9.5l3 2.5-3 2.5M12.5 15h4"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 13.5a7.7 7.7 0 0 0 0-3l1.8-1.4-1.8-3.1-2.2.8a7.6 7.6 0 0 0-2.6-1.5L14.2 3h-3.6l-.4 2.3a7.6 7.6 0 0 0-2.6 1.5l-2.2-.8-1.8 3.1 1.8 1.4a7.7 7.7 0 0 0 0 3l-1.8 1.4 1.8 3.1 2.2-.8a7.6 7.6 0 0 0 2.6 1.5l.4 2.3h3.6l.4-2.3a7.6 7.6 0 0 0 2.6-1.5l2.2.8 1.8-3.1z"/>',
  command: '<path d="M9 6.5A2.5 2.5 0 1 0 6.5 9H17.5A2.5 2.5 0 1 0 15 6.5v11A2.5 2.5 0 1 0 17.5 15h-11A2.5 2.5 0 1 0 9 17.5z"/>',
  keyboard: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M8 14.5h8"/>',
  edit: '<path d="M4.5 19.5l1-4L15.8 5.2a2 2 0 0 1 2.8 0l.2.2a2 2 0 0 1 0 2.8L8.5 18.5z"/><path d="M13.5 7.5l3 3"/>',
  filter: '<path d="M4 5.5h16l-6.2 7.3v5.4l-3.6 1.8v-7.2z"/>',
  sort: '<path d="M7 4.5v15M3.5 16 7 19.5l3.5-3.5M13 6.5h7.5M13 11h5.5M13 15.5h3.5"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  tag: '<path d="M3.5 12.4V4.9a1.4 1.4 0 0 1 1.4-1.4h7.5l8.1 8.1a1.4 1.4 0 0 1 0 2l-6.6 6.6a1.4 1.4 0 0 1-2 0z"/><circle cx="8" cy="8" r="1.3" ' + F + '/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  chart: '<path d="M4 20h16M7 16.5v-5M12 16.5V6.5M17 16.5v-8"/>',
  wave: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2"/>',
  clapper: '<rect x="3.5" y="10" width="17" height="10" rx="1.5"/><path d="M3.5 10l15.6-4.4 1 3.5M8.4 8.6l2.1 1.4M13.3 7.2l2.1 1.4"/>',
  camera: '<path d="M4 8h3.2l1.8-2.6h6l1.8 2.6H20v11H4z"/><circle cx="12" cy="13.2" r="3.4"/>',
  music: '<path d="M9 18V6.5l10.5-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17" cy="16" r="2.5"/>',
  share: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M8 11.5H6.5A1.5 1.5 0 0 0 5 13v5.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V13a1.5 1.5 0 0 0-1.5-1.5H16"/>',
  receipt: '<path d="M6 3.5h12v17l-2-1.3-2 1.3-2-1.3-2 1.3-2-1.3-2 1.3z"/><path d="M9 8h6M9 11.5h6M9 15h3.5"/>',
  monitor: '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/>',
  map: '<path d="M3.5 6.5 9 4l6 2.5 5.5-2.5v13.5L15 20l-6-2.5-5.5 2.5z"/><path d="M9 4v13.5M15 6.5V20"/>',
  type: '<path d="M5 7V5h14v2M12 5v14M9 19h6"/>',
  captions: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M10.5 10.2a2.3 2.3 0 1 0 0 3.6M17 10.2a2.3 2.3 0 1 0 0 3.6"/>',
  timer: '<circle cx="12" cy="13" r="7.5"/><path d="M12 9v4l2.5 1.5M9.5 2.5h5"/>',
  rocket: '<path d="M12 15.5 8.5 12c1.2-4.4 4-7.6 9.5-8.5-.9 5.5-4.1 8.3-8.5 9.5"/><path d="M8.5 12 5 11.5l2.5-3.5h4M12 15.5l.5 3.5 3.5-2.5v-4"/><path d="M6.5 16c-1.5.5-2.2 2.2-2.5 4 1.8-.3 3.5-1 4-2.5"/>',
  gift: '<rect x="3.5" y="8" width="17" height="4" rx="1"/><path d="M5 12v8h14v-8M12 8v12M12 8c-1.5-3.5-5-4-5-1.8C7 7.6 9 8 12 8zM12 8c1.5-3.5 5-4 5-1.8C17 7.6 15 8 12 8z"/>',
  bookmark: '<path d="M6.5 4.5h11v15.5L12 16.5 6.5 20z"/>',
  grip: '<circle cx="9" cy="6.5" r="1.2" ' + F + '/><circle cx="15" cy="6.5" r="1.2" ' + F + '/><circle cx="9" cy="12" r="1.2" ' + F + '/><circle cx="15" cy="12" r="1.2" ' + F + '/><circle cx="9" cy="17.5" r="1.2" ' + F + '/><circle cx="15" cy="17.5" r="1.2" ' + F + '/>',
  maximize: '<path d="M14.5 4.5h5v5M9.5 19.5h-5v-5M19.5 4.5 13.5 10.5M4.5 19.5l6-6"/>',
  minimize: '<path d="M4.5 9.5h5v-5M19.5 14.5h-5v5M9.5 9.5l-5-5M14.5 14.5l5 5"/>',
  dot: '<circle cx="12" cy="12" r="3.5" ' + F + '/>',
  circle: '<circle cx="12" cy="12" r="8.5"/>',
  hash: '<path d="M5 9h14M5 15h14M10 4l-2 16M16 4l-2 16"/>',
  percent: '<path d="M18.5 5.5l-13 13"/><circle cx="7" cy="7" r="2.3"/><circle cx="17" cy="17" r="2.3"/>',
  mail: '<rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="M4 7l8 6 8-6"/>',
  shield: '<path d="M12 3.5 19.5 6v5.5c0 4.3-3.2 7.9-7.5 9-4.3-1.1-7.5-4.7-7.5-9V6z"/><path d="M9 12l2.2 2.2 4-4.2"/>',
  flag: '<path d="M5.5 20.5v-16M5.5 4.5h11.5l-2 4 2 4H5.5"/>',
  pin: '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
  palette: '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.1 0 1.8-.8 1.8-1.8 0-.5-.2-.9-.5-1.2-.3-.4-.5-.8-.5-1.3 0-1 .8-1.8 1.8-1.8H17a3.5 3.5 0 0 0 3.5-3.5c0-4.1-3.8-7.4-8.5-7.4z"/><circle cx="7.6" cy="11.2" r="1.1" ' + F + '/><circle cx="10" cy="7.4" r="1.1" ' + F + '/><circle cx="14.6" cy="7.6" r="1.1" ' + F + '/>',
};
const _warned = new Set();
/** inline SVG string. icon('play', 16) */
export function icon(name, size = 18) {
  let body = ICONS[name];
  if (!body) {
    if (!_warned.has(name)) { _warned.add(name); console.warn(`[icon] unknown icon "${name}"`); }
    body = ICONS.circle;
  }
  return `<svg class="i i-${esc(name)}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
}
export const ICON_NAMES = Object.keys(ICONS);                                       // extra

/** a tiny progress ring (svg string), p = 0..1. extra */
export function ring(p, size = 16) {
  const r = (size - 3) / 2, c = 2 * Math.PI * r, v = clamp(+p || 0, 0, 1);
  return `<svg class="ring" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true"><circle class="track" cx="${size / 2}" cy="${size / 2}" r="${r}"/><circle class="val" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${(c * (1 - v)).toFixed(2)}"/></svg>`;
}

// ── fmt ───────────────────────────────────────────────────────────────────────────────────────
const _num = v => (v === null || v === undefined || v === '' || !isFinite(+v)) ? null : +v;
export const fmt = {
  /** "$1.24", "$0.08", "<$0.01", "≈ $1.24" with {approx:true}. usd(n, digits?, opts?) or usd(n, opts) */
  usd(n, digits, opts) {
    if (digits && typeof digits === 'object') { opts = digits; digits = undefined; }
    opts = opts || {};
    const v = _num(n);
    if (v === null) return '—';
    let s;
    if (v !== 0 && Math.abs(v) < 0.01 && digits == null) s = '<$0.01';
    else {
      const d = digits ?? (Math.abs(v) >= 1000 ? 0 : 2);
      s = (v < 0 ? '−' : '') + '$' + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
    }
    return opts.approx ? '≈ ' + s : s;
  },
  /** "4:05", "1:02:09" */
  dur(sec) {
    const v = _num(sec);
    if (v === null) return '—';
    const s = Math.max(0, Math.round(v)), hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60), ss = s % 60;
    return hh ? `${hh}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}` : `${mm}:${String(ss).padStart(2, '0')}`;
  },
  /** "10 min", "1 h 20 min", "45 s" */
  mins(m) {
    const v = _num(m);
    if (v === null) return '—';
    if (v > 0 && v < 1) return `${Math.max(1, Math.round(v * 60))} s`;
    const t = Math.round(v), hh = Math.floor(t / 60), mm = t % 60;
    if (!hh) return `${t} min`;
    return mm ? `${hh} h ${mm} min` : `${hh} h`;
  },
  /** "just now", "7 min ago", "7 h ago", "yesterday", "3 days ago", then "Oct 4" (+ year when not this year) */
  ago(ts) {
    let v = _num(ts);
    if (v === null || v <= 0) return '—';
    if (v > 1e12) v = v / 1000;                       // milliseconds by mistake
    const d = Date.now() / 1000 - v;
    if (d < 45) return 'just now';
    if (d < 3600) return `${Math.max(1, Math.round(d / 60))} min ago`;
    if (d < 86400) return `${Math.round(d / 3600)} h ago`;
    const days = Math.floor(d / 86400);
    if (days === 1) return 'yesterday';
    if (days < 7) return `${days} days ago`;
    const dt = new Date(v * 1000), now = new Date();
    const o = { month: 'short', day: 'numeric' };
    if (dt.getFullYear() !== now.getFullYear()) o.year = 'numeric';
    return dt.toLocaleDateString('en-US', o);
  },
  /** "312 MB", "1.04 GB" (1024-based, like the classic page) */
  bytes(n) {
    const v = _num(n);
    if (v === null) return '—';
    const u = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0, x = Math.abs(v);
    while (x >= 1024 && i < u.length - 1) { x /= 1024; i++; }
    const d = i >= 3 ? 2 : 0;
    return `${(v < 0 ? -x : x).toFixed(d)} ${u[i]}`;
  },
  /** "2,672,179" */
  num(n) {
    const v = _num(n);
    if (v === null) return '—';
    return v.toLocaleString('en-US', { maximumFractionDigits: Math.abs(v) >= 100 ? 0 : 2 });
  },
  /** "9,362 cr" */
  credits(n) {
    const v = _num(n);
    if (v === null) return '—';
    return `${Math.round(v).toLocaleString('en-US')} cr`;
  },
  /** "62%" from 0..1. extra */
  pct(p) {
    const v = _num(p);
    return v === null ? '—' : `${Math.round(clamp(v, 0, 1) * 100)}%`;
  },
  /** "1 video" / "3 videos". extra */
  plural(n, one, many) { return `${fmt.num(n)} ${+n === 1 ? one : (many || one + 's')}`; },
};

// ── overlays: one stack for modal / sheet / popover / palette ─────────────────────────────────
const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"]),video[controls],[contenteditable=""],[contenteditable=true]';
const _stack = [];   // {kind, ov, panel, close, closable, prev}
const _overlayRoot = () => document.getElementById('overlays') || document.body;
function _visibleFocusables(root) {
  return $$(FOCUSABLE, root).filter(el => !el.closest('[inert]') && (el.offsetWidth || el.offsetHeight || el.getClientRects().length));
}
function _syncInert() {
  const blocking = _stack.filter(s => s.kind !== 'popover');
  const app = document.getElementById('app');
  if (app) app.inert = blocking.length > 0;
  const topBlocking = blocking[blocking.length - 1];
  for (const s of blocking) s.ov.inert = s !== topBlocking;
}
function _top() { return _stack[_stack.length - 1] || null; }
/** Overlays stack in the order they open, whatever their kind's base layer: the details sheet a style card opens
 *  inside the style picker (a modal), or a menu opened inside a sheet, must sit ABOVE the overlay it came from —
 *  by kind alone a sheet (--z-sheet) lands under a modal (--z-modal) while the modal goes inert. */
function _raise(el, scrim) {
  const own = parseInt(getComputedStyle(el).zIndex, 10) || 0;
  let top = 0;
  for (const s of _stack) {
    if (!s.ov || s.ov === el || !s.ov.isConnected) continue;
    const z = parseInt(s.ov.style.zIndex || getComputedStyle(s.ov).zIndex, 10) || 0;
    if (z > top) top = z;
  }
  if (top < own) return;
  el.style.zIndex = String(top + 2);
  if (scrim) scrim.style.zIndex = String(top + 1);
}

document.addEventListener('keydown', e => {
  const top = _top();
  if (!top) return;
  if (e.key === 'Escape' && !e.defaultPrevented) {
    if (top.closable === false) return;
    e.preventDefault();
    e.stopPropagation();
    top.close();
    return;
  }
  if (e.key === 'Tab' && top.kind !== 'popover') {
    const f = _visibleFocusables(top.panel);
    if (!f.length) { e.preventDefault(); top.panel.focus(); return; }
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && (document.activeElement === first || !top.panel.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (document.activeElement === last || !top.panel.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
  }
}, true);

/**
 * Generic overlay (extra; modal/sheet/palette are built on it).
 * {panel: Element, kind:'modal'|'sheet'|'palette', ovClass, onClose, closable=true, initialFocus, scrimClose=true}
 */
function overlay({ panel, kind = 'modal', ovClass = '', onClose, closable = true, initialFocus, scrimClose = true }) {
  const ov = h(`<div class="ov ${ovClass}" role="presentation"><div class="ov-scrim"></div></div>`);
  ov.append(panel);
  const prev = document.activeElement;
  let closed = false;
  const entry = { kind, ov, panel, closable, prev, close: null };
  const close = (reason) => {
    if (closed) return;
    closed = true;
    const i = _stack.indexOf(entry);
    if (i >= 0) _stack.splice(i, 1);
    _syncInert();
    ov.classList.remove('open');
    ov.classList.add('closing');
    const dur = kind === 'sheet' ? 340 : 220;
    setTimeout(() => ov.remove(), reducedMotion() ? 0 : dur);
    try { onClose && onClose(reason); } catch (err) { console.error(err); }
    if (prev && prev.isConnected && typeof prev.focus === 'function' && !prev.closest('[inert]')) {
      try { prev.focus({ preventScroll: true }); } catch { /* ignore */ }
    }
  };
  entry.close = close;
  if (scrimClose) ov.firstElementChild.addEventListener('click', () => { if (entry.closable !== false) close('scrim'); });
  _overlayRoot().append(ov);
  _raise(ov);
  _stack.push(entry);
  _syncInert();
  requestAnimationFrame(() => requestAnimationFrame(() => ov.classList.add('open')));
  // focus: [autofocus] → initialFocus → first field/button in the body → the panel
  setTimeout(() => {
    if (closed) return;
    let target = (typeof initialFocus === 'function' ? initialFocus() : initialFocus) || panel.querySelector('[autofocus]');
    if (!target) {
      const body = panel.querySelector('.modal-body, .sheet-body') || panel;
      target = _visibleFocusables(body).find(el => !el.classList.contains('ov-close')) || null;
    }
    (target || panel).focus({ preventScroll: true });
  }, 30);
  return { el: panel, ov, close };
}

let _openPop = null;   // the one popover at a time

function _btn(cls, label, iconName, size = 16) {
  return `<button type="button" class="btn icon ghost sm ${cls}" aria-label="${esc(label)}">${icon(iconName, size)}</button>`;
}

export const ui = {
  /** toast(message, {kind, action:{label, fn}, timeout, description}) → {el, close} */
  toast(message, opts = {}) { return _toast(message, opts); },

  /** modal({title, subtitle, body, footer, size, onClose, className}) → {el, body, close} */
  modal({ title, subtitle, body, footer, size = 'md', onClose, className = '', closable = true, initialFocus } = {}) {
    const id = uid('mh');
    const m = h(`<div class="modal ${esc(size)} ${esc(className)}" role="dialog" aria-modal="true" tabindex="-1"></div>`);
    if (title || subtitle) {
      m.setAttribute('aria-labelledby', id);
      m.append(h(`<header class="modal-head"><div class="mh-text">${title ? `<h2 id="${id}">${esc(title)}</h2>` : ''}${subtitle ? `<p>${esc(subtitle)}</p>` : ''}</div>${closable ? _btn('ov-close', 'Close', 'x', 18) : ''}</header>`));
    } else if (closable) {
      m.append(h(_btn('ov-close modal-x', 'Close', 'x', 18)));
    }
    const bodyEl = put(h('<div class="modal-body"></div>'), body);
    m.append(bodyEl);
    if (footer != null) m.append(put(h('<footer class="modal-foot"></footer>'), footer));
    const ovClass = 'ov-modal' + (isMobile() && size !== 'full' ? ' ov-modal-sheet' : '');
    const o = overlay({ panel: m, kind: 'modal', ovClass, onClose, closable, initialFocus });
    const x = m.querySelector('.ov-close');
    if (x) x.addEventListener('click', () => o.close('x'));
    return { el: m, body: bodyEl, close: o.close };
  },

  /** sheet({title, subtitle, body, footer, side='right'|'bottom', width=520, onClose}) → {el, body, close} */
  sheet({ title, subtitle, body, footer, side = 'right', width = 520, onClose, className = '', closable = true, initialFocus } = {}) {
    if (isMobile()) side = 'bottom';
    const id = uid('sh');
    const s = h(`<aside class="sheet ${side === 'bottom' ? 'bottom' : 'right'} ${esc(className)}" role="dialog" aria-modal="true" tabindex="-1" style="--sheet-w:${+width || 520}px"></aside>`);
    s.append(h('<div class="sheet-handle" aria-hidden="true"></div>'));
    if (title || subtitle) {
      s.setAttribute('aria-labelledby', id);
      s.append(h(`<header class="sheet-head"><div class="mh-text">${title ? `<h2 id="${id}">${esc(title)}</h2>` : ''}${subtitle ? `<p>${esc(subtitle)}</p>` : ''}</div>${closable ? _btn('ov-close', 'Close', 'x', 18) : ''}</header>`));
    } else if (closable) {
      s.append(h(_btn('ov-close modal-x', 'Close', 'x', 18)));
    }
    const bodyEl = put(h('<div class="sheet-body"></div>'), body);
    s.append(bodyEl);
    if (footer != null) s.append(put(h('<footer class="sheet-foot"></footer>'), footer));
    const o = overlay({ panel: s, kind: 'sheet', ovClass: 'ov-sheet' + (side === 'bottom' ? ' bottom' : ''), onClose, closable, initialFocus });
    const x = s.querySelector('.ov-close');
    if (x) x.addEventListener('click', () => o.close('x'));
    if (side === 'bottom') _dragToDismiss(s, () => o.close('drag'));
    return { el: s, body: bodyEl, close: o.close };
  },

  /** popover(anchor, content, {align, side, onClose, width, className, focus}) → {el, close} */
  popover(anchorEl, contentEl, { align = 'start', side = 'bottom', onClose, width, className = '', focus = 'panel', role } = {}) {
    if (_openPop && _openPop.anchor === anchorEl && anchorEl) {   // clicking the anchor again closes it
      const old = _openPop; old.close();
      return { el: old.el, close() {}, toggledOff: true };
    }
    if (_openPop) _openPop.close();
    const asSheet = isMobile();
    const el = h(`<div class="popover ${asSheet ? 'as-sheet' : ''} ${esc(className)}" tabindex="-1"></div>`);
    if (role) el.setAttribute('role', role);
    put(el, contentEl);
    let scrim = null;
    if (asSheet) {
      scrim = h('<div class="pop-scrim"></div>');
      _overlayRoot().append(scrim);
      scrim.addEventListener('click', () => close('scrim'));
    }
    _overlayRoot().append(el);
    const prevFocus = document.activeElement;
    let closed = false;
    const entry = { kind: 'popover', ov: el, panel: el, closable: true, prev: prevFocus, close: null };

    const place = () => {
      if (asSheet || closed || !anchorEl) return;
      const r = anchorEl.getBoundingClientRect();
      if (r.bottom < 0 || r.top > innerHeight || (r.width === 0 && r.height === 0)) { close('scroll'); return; }
      const vw = innerWidth, vh = innerHeight, gap = 8, m = 8;
      if (width === 'anchor') el.style.width = `${Math.round(r.width)}px`;
      else if (width) el.style.width = `${Math.min(+width, vw - 2 * m)}px`;
      el.style.maxHeight = '';
      const ph = el.offsetHeight, pw = el.offsetWidth;
      const below = vh - r.bottom - gap - m, above = r.top - gap - m;
      let s = side;
      if (s === 'bottom' && ph > below && above > below) s = 'top';
      else if (s === 'top' && ph > above && below > above) s = 'bottom';
      const room = s === 'bottom' ? below : above;
      if (ph > room) el.style.maxHeight = `${Math.max(120, room)}px`;
      const hNow = el.offsetHeight;
      let top = s === 'bottom' ? r.bottom + gap : r.top - gap - hNow;
      let left = align === 'end' ? r.right - pw : align === 'center' ? r.left + r.width / 2 - pw / 2 : r.left;
      left = clamp(left, m, vw - pw - m);
      top = clamp(top, m, vh - hNow - m);
      el.dataset.side = s;
      el.style.transformOrigin = `${align === 'end' ? 'right' : align === 'center' ? 'center' : 'left'} ${s === 'bottom' ? 'top' : 'bottom'}`;
      el.style.left = `${Math.round(left)}px`;
      el.style.top = `${Math.round(top)}px`;
    };
    const onScroll = throttle(place, 16);
    const onDown = e => {
      if (el.contains(e.target)) return;
      if (anchorEl && anchorEl.contains(e.target)) return;
      // a click inside a modal/sheet/menu opened FROM this popover keeps it
      const ovEl = e.target.closest && e.target.closest('.ov, .popover, .toast');
      if (ovEl && ovEl !== el && _stack.some(s => s.ov === ovEl && _stack.indexOf(s) > _stack.indexOf(entry))) return;
      close('outside');
    };
    const onFocusOut = e => {
      const t = e.relatedTarget;
      if (!t) return;
      if (el.contains(t) || (anchorEl && anchorEl.contains(t))) return;
      if (t.closest && t.closest('.ov, .toast')) return;
      setTimeout(() => { if (!el.contains(document.activeElement)) close('blur'); }, 0);
    };
    function close(reason) {
      if (closed) return;
      closed = true;
      const i = _stack.indexOf(entry);
      if (i >= 0) _stack.splice(i, 1);
      if (_openPop && _openPop.entry === entry) _openPop = null;
      document.removeEventListener('pointerdown', onDown, true);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onScroll);
      el.removeEventListener('focusout', onFocusOut);
      if (anchorEl && anchorEl.getAttribute('aria-expanded') === 'true') anchorEl.setAttribute('aria-expanded', 'false');
      el.classList.remove('open');
      if (scrim) scrim.classList.remove('open');
      setTimeout(() => { el.remove(); scrim && scrim.remove(); }, reducedMotion() ? 0 : 180);
      const hadFocus = el.contains(document.activeElement);
      try { onClose && onClose(reason); } catch (err) { console.error(err); }
      if ((hadFocus || reason === 'esc') && anchorEl && anchorEl.isConnected) {
        try { anchorEl.focus({ preventScroll: true }); } catch { /* ignore */ }
      }
    }
    entry.close = (r) => close(r || 'esc');
    _raise(el, scrim);
    _stack.push(entry);
    _openPop = { anchor: anchorEl, el, close: () => close('replaced'), entry };
    if (anchorEl && anchorEl.hasAttribute('aria-expanded')) anchorEl.setAttribute('aria-expanded', 'true');
    else if (anchorEl && (anchorEl.tagName === 'BUTTON' || anchorEl.getAttribute('role') === 'button')) anchorEl.setAttribute('aria-expanded', 'true');
    place();
    requestAnimationFrame(() => { place(); el.classList.add('open'); if (scrim) scrim.classList.add('open'); });
    setTimeout(() => {
      document.addEventListener('pointerdown', onDown, true);
      window.addEventListener('scroll', onScroll, true);
      window.addEventListener('resize', onScroll);
      el.addEventListener('focusout', onFocusOut);
    }, 0);
    if (focus === 'first') setTimeout(() => { const f = _visibleFocusables(el)[0]; (f || el).focus({ preventScroll: true }); }, 20);
    else if (focus === 'panel') setTimeout(() => { if (!closed) el.focus({ preventScroll: true }); }, 20);
    return { el, close: () => close('api'), reposition: place };
  },

  /** menu(anchor, items, opts) → close(). items: [{label, icon, hint, kbd, danger, disabled, checked, onClick} | '-' | {heading}] */
  menu(anchorEl, items = [], opts = {}) {
    const menu = h('<div class="menu" role="menu"></div>');
    let pop = null;
    for (const it of items) {
      if (it === '-' || it === null) { menu.append(h('<div class="menu-sep" role="separator"></div>')); continue; }
      if (it.heading) { menu.append(h(`<div class="menu-heading overline">${esc(it.heading)}</div>`)); continue; }
      const b = h(`<button type="button" class="menu-item ${it.danger ? 'danger' : ''}" role="${it.checked !== undefined ? 'menuitemcheckbox' : 'menuitem'}" tabindex="-1"></button>`);
      if (it.checked !== undefined) b.setAttribute('aria-checked', it.checked ? 'true' : 'false');
      if (it.disabled) b.setAttribute('aria-disabled', 'true');
      b.innerHTML = `${it.icon ? icon(it.icon, 16) : ''}<span class="mi-text"><span>${esc(it.label)}</span>${it.hint ? `<span class="mi-hint">${esc(it.hint)}</span>` : ''}</span>${it.kbd ? `<span class="mi-kbd">${kbd(it.kbd)}</span>` : ''}${it.checked ? `<span class="mi-check">${icon('check', 16)}</span>` : ''}`;
      if (it.disabled && it.disabledReason) b.dataset.tip = it.disabledReason;
      b.addEventListener('click', () => {
        if (it.disabled) return;
        pop && pop.close();
        try { it.onClick && it.onClick(); } catch (e) { console.error(e); }
      });
      menu.append(b);
    }
    const btns = () => $$('.menu-item', menu).filter(b => b.getAttribute('aria-disabled') !== 'true');
    menu.addEventListener('keydown', e => {
      const list = btns(), i = list.indexOf(document.activeElement);
      if (e.key === 'ArrowDown') { e.preventDefault(); (list[(i + 1) % list.length] || list[0])?.focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); (list[(i - 1 + list.length) % list.length] || list[list.length - 1])?.focus(); }
      else if (e.key === 'Home') { e.preventDefault(); list[0]?.focus(); }
      else if (e.key === 'End') { e.preventDefault(); list[list.length - 1]?.focus(); }
      else if (e.key === 'Tab') { pop && pop.close(); }
      else if (e.key.length === 1 && /\S/.test(e.key)) {
        const k = e.key.toLowerCase();
        const start = i + 1;
        const hit = [...list.slice(start), ...list.slice(0, start)].find(b => b.textContent.trim().toLowerCase().startsWith(k));
        if (hit) { e.preventDefault(); hit.focus(); }
      }
    });
    menu.addEventListener('pointermove', e => {
      const b = e.target.closest('.menu-item');
      if (b && b !== document.activeElement && b.getAttribute('aria-disabled') !== 'true') b.focus({ preventScroll: true });
    });
    pop = ui.popover(anchorEl, menu, { align: opts.align || 'start', side: opts.side || 'bottom', width: opts.width, onClose: opts.onClose, focus: 'none', className: 'menu-pop' });
    if (pop.toggledOff) return () => {};
    setTimeout(() => btns()[0]?.focus({ preventScroll: true }), 20);
    return () => pop.close();
  },

  /** confirm({title, text, ok, cancel, danger}) → Promise<boolean> */
  confirm({ title = 'Are you sure?', text = '', ok = 'OK', cancel = 'Cancel', danger = false } = {}) {
    return new Promise(resolve => {
      let answer = false;
      const foot = h(`<div style="display:contents"><button type="button" class="btn" data-a="no">${esc(cancel)}</button><button type="button" class="btn ${danger ? 'danger' : 'primary'}" data-a="yes">${esc(ok)}</button></div>`);
      const m = ui.modal({
        title, size: 'sm', body: text ? `<p class="muted">${esc(text)}</p>` : '', footer: foot,
        onClose: () => resolve(answer),
        initialFocus: () => foot.querySelector(danger ? '[data-a=no]' : '[data-a=yes]'),
      });
      foot.querySelector('[data-a=no]').addEventListener('click', () => { answer = false; m.close(); });
      foot.querySelector('[data-a=yes]').addEventListener('click', () => { answer = true; m.close(); });
    });
  },

  /** skeleton('card'|'row'|'line', n) → Element */
  skeleton(kind = 'card', n = 6) {
    const k = Math.max(1, n | 0);
    let html;
    if (kind === 'row') {
      html = `<div class="row-list" aria-busy="true"><span class="sr-only">Loading…</span>${Array.from({ length: k }, (_, i) => `<div class="sk-row"><div class="skeleton sk-thumb"></div><div class="sk-col"><div class="skeleton sk-line title" style="width:${[62, 48, 70, 55, 66, 44][i % 6]}%"></div><div class="skeleton sk-line" style="width:${[30, 24, 36, 28, 33, 22][i % 6]}%"></div></div></div>`).join('')}</div>`;
    } else if (kind === 'line') {
      html = `<div class="sk-lines" aria-busy="true"><span class="sr-only">Loading…</span>${Array.from({ length: k }, (_, i) => `<div class="skeleton sk-line" style="width:${[92, 78, 85, 64, 88, 72][i % 6]}%"></div>`).join('')}</div>`;
    } else {
      html = `<div class="grid" aria-busy="true"><span class="sr-only">Loading…</span>${Array.from({ length: k }, (_, i) => `<div class="sk-card"><div class="skeleton sk-media"></div><div class="skeleton sk-line title" style="width:${[72, 58, 80, 64, 70, 52][i % 6]}%"></div><div class="skeleton sk-line" style="width:${[38, 30, 44, 34, 40, 28][i % 6]}%"></div></div>`).join('')}</div>`;
    }
    return h(html);
  },

  /** empty({icon, title, text, action:{label, fn, href, primary, icon}}) → Element */
  empty({ icon: ic = 'sparkles', title = '', text = '', action } = {}) {
    const el = h(`<div class="empty"><div class="empty-icon">${icon(ic, 22)}</div>${title ? `<h3>${esc(title)}</h3>` : ''}${text ? `<p>${esc(text)}</p>` : ''}</div>`);
    if (action && action.label) {
      const a = h(action.href
        ? `<a class="btn ${action.primary ? 'primary' : ''}" href="${esc(action.href)}">${action.icon ? icon(action.icon, 16) : ''}<span>${esc(action.label)}</span></a>`
        : `<button type="button" class="btn ${action.primary ? 'primary' : ''}">${action.icon ? icon(action.icon, 16) : ''}<span>${esc(action.label)}</span></button>`);
      if (action.fn) a.addEventListener('click', e => { if (!action.href) e.preventDefault(); action.fn(e); });
      el.append(a);
    }
    return el;
  },

  /** generic overlay (extra) */
  overlay,
  /** how many overlays are open (extra) */
  depth() { return _stack.length; },
  /** close every overlay (extra) */
  closeAll() { [..._stack].reverse().forEach(s => s.close('route')); },
  /** close popovers/menus only (extra) */
  closePopovers() { [..._stack].reverse().filter(s => s.kind === 'popover').forEach(s => s.close('route')); },
};

function _dragToDismiss(sheetEl, close) {
  let startY = 0, dy = 0, t0 = 0, dragging = false, pid = null;
  const down = e => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    if (e.target.closest('button, a, input, select, textarea')) return;
    dragging = true; startY = e.clientY; t0 = performance.now(); dy = 0; pid = e.pointerId;
    sheetEl.style.transition = 'none';
    try { e.currentTarget.setPointerCapture(pid); } catch { /* ignore */ }
  };
  const move = e => {
    if (!dragging) return;
    dy = Math.max(0, e.clientY - startY);
    sheetEl.style.transform = `translateY(${dy}px)`;
  };
  const up = () => {
    if (!dragging) return;
    dragging = false;
    sheetEl.style.transition = '';
    const v = dy / Math.max(1, performance.now() - t0);
    sheetEl.style.transform = '';
    if (dy > sheetEl.offsetHeight * 0.3 || (v > 0.8 && dy > 24)) close();
  };
  for (const el of [sheetEl.querySelector('.sheet-handle'), sheetEl.querySelector('.sheet-head')]) {
    if (!el) continue;
    el.style.touchAction = 'none';
    el.addEventListener('pointerdown', down);
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerup', up);
    el.addEventListener('pointercancel', up);
  }
}

// ── toasts (Sonner-like stack, bottom-right, max 3) ───────────────────────────────────────────
const _toasts = [];   // newest last
let _toastExpanded = false;
const TOAST_ICON = { ok: 'check-circle', warn: 'alert', err: 'alert-circle', info: 'info' };
function _toastHost() {
  let host = document.getElementById('toasts');
  if (!host) { host = h('<section class="toasts" id="toasts" aria-label="Notifications"></section>'); document.body.append(host); }
  if (!host.dataset.wired) {
    host.dataset.wired = '1';
    let collapseT = 0;
    host.addEventListener('pointerenter', () => {
      clearTimeout(collapseT);
      if (!_toastExpanded) { _toastExpanded = true; _layoutToasts(); _toasts.forEach(t => t.pause()); }
    }, true);
    host.addEventListener('pointerleave', () => {
      clearTimeout(collapseT);
      collapseT = setTimeout(() => { _toastExpanded = false; _layoutToasts(); _toasts.forEach(t => t.resume()); }, 160);
    }, true);
    host.addEventListener('focusin', () => { _toasts.forEach(t => t.pause()); });
    host.addEventListener('focusout', e => { if (!host.contains(e.relatedTarget)) _toasts.forEach(t => t.resume()); });
  }
  return host;
}
function _layoutToasts() {
  let y = 0, depth = -1;
  for (let i = _toasts.length - 1; i >= 0; i--) {
    const t = _toasts[i];
    if (t.leaving) continue;                 // a closing toast fades in place; the others restack at once
    depth++;
    const el = t.el;
    el.style.zIndex = String(100 - depth);
    if (t.entering) {                      // keep the .entering start state (inline vars would override it)
      if (_toastExpanded) y += el.offsetHeight + 10;
      continue;
    }
    if (_toastExpanded) {
      el.style.setProperty('--y', `${-y}px`);
      el.style.setProperty('--s', '1');
      el.style.setProperty('--o', '1');
      y += el.offsetHeight + 10;
    } else {
      el.style.setProperty('--y', `${-depth * 10}px`);
      el.style.setProperty('--s', String(1 - depth * 0.05));
      el.style.setProperty('--o', depth > 2 ? '0' : String(1 - depth * 0.12));
    }
  }
}
function _toast(message, { kind = 'info', action = null, timeout, description = '' } = {}) {
  const host = _toastHost();
  const ms = timeout === undefined ? (kind === 'err' ? 0 : 4000) : timeout;
  const el = h(`<div class="toast ${esc(kind)} entering" role="${kind === 'err' ? 'alert' : 'status'}" aria-live="${kind === 'err' ? 'assertive' : 'polite'}">
    <span class="t-icon">${icon(TOAST_ICON[kind] || 'info', 18)}</span>
    <div class="t-text">${esc(message)}${description ? `<small>${esc(description)}</small>` : ''}</div>
    <div class="t-actions">${action && action.label ? `<button type="button" class="btn xs t-act">${esc(action.label)}</button>` : ''}<button type="button" class="btn icon ghost xs t-close" aria-label="Dismiss">${icon('x', 14)}</button></div>
  </div>`);
  let timer = 0, remaining = ms, startedAt = 0;
  const t = {
    el, leaving: false, entering: true,
    close() {
      if (t.leaving) return;
      t.leaving = true;
      clearTimeout(timer);
      el.classList.add('leaving');
      el.style.setProperty('--o', '0');    // inline vars beat .leaving, so fade through them
      el.style.zIndex = '0';               // the restacked toasts slide over it, not under it
      el.style.pointerEvents = 'none';
      const i = _toasts.indexOf(t);
      setTimeout(() => { el.remove(); const j = _toasts.indexOf(t); if (j >= 0) _toasts.splice(j, 1); _layoutToasts(); }, 200);
      if (i >= 0) _layoutToasts();
    },
    pause() { if (!remaining || t.leaving) return; clearTimeout(timer); remaining -= Date.now() - startedAt; },
    resume() { if (!ms || t.leaving) return; startedAt = Date.now(); clearTimeout(timer); timer = setTimeout(t.close, Math.max(1200, remaining)); },
  };
  el.querySelector('.t-close').addEventListener('click', () => t.close());
  const act = el.querySelector('.t-act');
  if (act) act.addEventListener('click', () => { t.close(); try { action.fn && action.fn(); } catch (e) { console.error(e); } });
  host.append(el);
  _toasts.push(t);
  while (_toasts.filter(x => !x.leaving).length > 3) _toasts.find(x => !x.leaving).close();
  _layoutToasts();
  requestAnimationFrame(() => requestAnimationFrame(() => { t.entering = false; el.classList.remove('entering'); _layoutToasts(); }));
  if (ms) { startedAt = Date.now(); timer = setTimeout(t.close, ms); if (_toastExpanded) t.pause(); }
  return { el, close: t.close };
}

// ── tooltips: any element with data-tip="…" (data-tip-side, data-tip-when="rail") ──────────────
let _tipEl = null, _tipFor = null, _tipTimer = 0, _tipWarmUntil = 0;
function _tipNode() {
  if (!_tipEl) { _tipEl = h('<div class="tooltip" role="tooltip" id="fs-tooltip"></div>'); document.body.append(_tipEl); }
  return _tipEl;
}
function _tipAllowed(t) {
  if (!t || !t.isConnected) return false;
  if (t.dataset.tipWhen === 'rail' && !document.documentElement.classList.contains('rail')) return false;
  return !!t.getAttribute('data-tip');
}
function _showTip(t) {
  if (!_tipAllowed(t)) return;
  const tip = _tipNode();
  tip.textContent = t.getAttribute('data-tip');
  tip.classList.remove('show');
  tip.style.left = '0px'; tip.style.top = '0px';
  const r = t.getBoundingClientRect(), tw = tip.offsetWidth, th = tip.offsetHeight, gap = 8, m = 6;
  let side = t.dataset.tipSide || 'top';
  if (side === 'top' && r.top - th - gap < m) side = 'bottom';
  if (side === 'bottom' && r.bottom + th + gap > innerHeight - m) side = 'top';
  if (side === 'right' && r.right + tw + gap > innerWidth - m) side = 'left';
  if (side === 'left' && r.left - tw - gap < m) side = 'right';
  let x, y;
  if (side === 'top') { x = r.left + r.width / 2 - tw / 2; y = r.top - th - gap; }
  else if (side === 'bottom') { x = r.left + r.width / 2 - tw / 2; y = r.bottom + gap; }
  else if (side === 'right') { x = r.right + gap; y = r.top + r.height / 2 - th / 2; }
  else { x = r.left - tw - gap; y = r.top + r.height / 2 - th / 2; }
  tip.style.left = `${Math.round(clamp(x, m, innerWidth - tw - m))}px`;
  tip.style.top = `${Math.round(clamp(y, m, innerHeight - th - m))}px`;
  tip.classList.add('show');
  if (t.dataset.tipWhen !== 'rail') t.setAttribute('aria-describedby', 'fs-tooltip');   // a rail tip repeats the link's own (visually hidden) name
  _tipFor = t;
}
function _hideTip() {
  clearTimeout(_tipTimer);
  if (_tipFor) { _tipFor.removeAttribute('aria-describedby'); _tipWarmUntil = Date.now() + 600; }
  _tipFor = null;
  if (_tipEl) _tipEl.classList.remove('show');
}
if (typeof document !== 'undefined') {
  document.addEventListener('pointerover', e => {
    if (e.pointerType === 'touch') return;
    const t = e.target.closest && e.target.closest('[data-tip]');
    if (t === _tipFor) return;
    _hideTip();
    if (!t || !_tipAllowed(t)) return;
    const wait = Date.now() < _tipWarmUntil ? 0 : 380;
    _tipTimer = setTimeout(() => _showTip(t), wait);
  }, true);
  document.addEventListener('pointerout', e => {
    const t = e.target.closest && e.target.closest('[data-tip]');
    if (!t) return;
    if (e.relatedTarget && t.contains(e.relatedTarget)) return;
    _hideTip();
  }, true);
  document.addEventListener('focusin', e => {
    const t = e.target.closest && e.target.closest('[data-tip]');
    _hideTip();
    if (t && e.target === t && t.matches(':focus-visible')) _tipTimer = setTimeout(() => _showTip(t), 200);
  });
  document.addEventListener('focusout', () => _hideTip());
  document.addEventListener('pointerdown', () => _hideTip(), true);
  document.addEventListener('scroll', () => _hideTip(), true);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && _tipFor) _hideTip(); }, true);
}

// ── clipboard ─────────────────────────────────────────────────────────────────────────────────
export async function copyText(str) {
  const s = String(str ?? '');
  let ok = false;
  try { await navigator.clipboard.writeText(s); ok = true; } catch {
    try {
      const ta = h('<textarea style="position:fixed;left:0;top:0;width:1px;height:1px;opacity:0" aria-hidden="true"></textarea>');
      ta.value = s; document.body.append(ta); ta.select(); ok = document.execCommand('copy'); ta.remove();
    } catch { ok = false; }
  }
  ui.toast(ok ? 'Copied' : 'Could not copy — select the text and copy it by hand', { kind: ok ? 'ok' : 'warn', timeout: ok ? 1600 : 4000 });
  return ok;
}

// ── media: hover previews (ONE player at a time) + lightbox ───────────────────────────────────
const _hp = { current: null, all: new Set(), io: null, ratios: new Map(), pickT: 0 };
function _hpRelease(s) {
  if (!s) return;
  clearTimeout(s.timer);
  if (s.video) {
    try { s.video.pause(); } catch { /* ignore */ }
    s.video.removeAttribute('src');
    try { s.video.load(); } catch { /* ignore */ }
  }
  s.el.classList.remove('is-playing');
  if (_hp.current === s) _hp.current = null;
}
/** pause and free the playing preview (extra; the lightbox calls it) */
export function stopPreviews() { _hpRelease(_hp.current); }
function _hpIO() {
  if (_hp.io || typeof IntersectionObserver === 'undefined') return _hp.io;
  _hp.io = new IntersectionObserver(entries => {
    for (const en of entries) {
      const s = en.target.__hp;
      if (!s) continue;
      _hp.ratios.set(s, en.isIntersecting ? en.intersectionRatio : 0);
      if (!en.isIntersecting && _hp.current === s) _hpRelease(s);
    }
    if (!canHover()) {                                        // touch: play the most visible card
      clearTimeout(_hp.pickT);
      _hp.pickT = setTimeout(() => {
        let best = null, br = 0.6;
        for (const [s, r] of _hp.ratios) if (r >= br && s.el.isConnected) { best = s; br = r; }
        if (best && best !== _hp.current) best.start();
        else if (!best && _hp.current) _hpRelease(_hp.current);
      }, 250);
    }
  }, { threshold: [0, 0.25, 0.5, 0.6, 0.75, 1] });
  return _hp.io;
}
if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => { if (document.hidden && _hp.current) _hp.current.video?.pause(); });
}
/**
 * hoverPreview(el, {src, poster, delay}) → cleanup. el = a .media16x9 box with a poster <img>.
 * Muted looping video on hover/focus after `delay`; preload none until the first hover; one player at a time;
 * pauses off-screen; nothing under reduced motion or Save-Data; touch → the most visible card plays.
 */
export function hoverPreview(el, { src, poster, delay = 120 } = {}) {
  if (!el || !src) return () => {};
  const saveData = !!(navigator.connection && navigator.connection.saveData);
  if (reducedMotion() || saveData) return () => {};
  if (poster && !el.querySelector('img')) el.prepend(h(`<img src="${esc(poster)}" alt="" loading="lazy" decoding="async">`));
  const host = el.closest('.media-card') || el;
  const s = {
    el, src, video: null, timer: 0, failed: false,
    start() {
      if (s.failed || !el.isConnected) return;
      if (_hp.current && _hp.current !== s) _hpRelease(_hp.current);
      _hp.current = s;
      if (!s.video) {
        const v = document.createElement('video');
        v.muted = true; v.defaultMuted = true; v.loop = true; v.playsInline = true; v.preload = 'none';
        v.setAttribute('muted', ''); v.setAttribute('playsinline', ''); v.setAttribute('aria-hidden', 'true');
        v.tabIndex = -1; v.disablePictureInPicture = true;
        v.addEventListener('playing', () => { if (_hp.current === s) el.classList.add('is-playing'); });
        v.addEventListener('error', () => { if (v.getAttribute('src')) { s.failed = true; _hpRelease(s); } });
        const img = el.querySelector(':scope > img');
        if (img) img.after(v); else el.prepend(v);
        s.video = v;
      }
      if (!s.video.getAttribute('src')) s.video.src = src;
      const p = s.video.play();
      if (p && p.catch) p.catch(() => {});
    },
    stop() {
      clearTimeout(s.timer);
      if (s.video) { try { s.video.pause(); } catch { /* ignore */ } }
      el.classList.remove('is-playing');
    },
  };
  el.__hp = s;
  _hp.all.add(s);
  const enter = e => {
    if (e.pointerType === 'touch' || !canHover()) return;
    clearTimeout(s.timer);
    s.timer = setTimeout(() => s.start(), delay);
  };
  const leave = () => s.stop();
  const fin = e => { if (e.target === host && host.matches(':focus-visible')) { clearTimeout(s.timer); s.timer = setTimeout(() => s.start(), delay); } };
  const fout = e => { if (!host.contains(e.relatedTarget)) s.stop(); };
  host.addEventListener('pointerenter', enter);
  host.addEventListener('pointerleave', leave);
  host.addEventListener('focusin', fin);
  host.addEventListener('focusout', fout);
  const io = _hpIO();
  if (io) io.observe(el);
  return () => {
    host.removeEventListener('pointerenter', enter);
    host.removeEventListener('pointerleave', leave);
    host.removeEventListener('focusin', fin);
    host.removeEventListener('focusout', fout);
    if (io) io.unobserve(el);
    _hp.ratios.delete(s);
    _hp.all.delete(s);
    _hpRelease(s);
    if (s.video) s.video.remove();
    delete el.__hp;
  };
}

/** big modal player with sound and controls; Esc closes. → {el, body, close} */
export function lightbox({ title, src, poster, subtitle } = {}) {
  stopPreviews();
  const v = document.createElement('video');
  v.controls = true; v.playsInline = true; v.preload = 'auto'; v.autoplay = true;
  if (poster) v.poster = poster;
  v.src = src;
  const m = ui.modal({
    title: title || 'Sample', subtitle, body: v, size: 'xl', className: 'lightbox',
    initialFocus: () => v,
    onClose() { try { v.pause(); } catch { /* ignore */ } v.removeAttribute('src'); try { v.load(); } catch { /* ignore */ } },
  });
  const p = v.play();
  if (p && p.catch) p.catch(() => {});
  return m;
}

// ── notify: permission (from a click only), chime, done ───────────────────────────────────────
let _actx = null;
function _audio() {
  if (_actx) return _actx;
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  try { _actx = new AC(); } catch { _actx = null; }
  return _actx;
}
if (typeof document !== 'undefined') {
  const unlock = () => {
    document.removeEventListener('pointerdown', unlock, true);
    document.removeEventListener('keydown', unlock, true);
    if (ls.get('fs.mute', false)) return;
    const a = _audio();
    if (a && a.state === 'suspended') a.resume().catch(() => {});
  };
  document.addEventListener('pointerdown', unlock, true);
  document.addEventListener('keydown', unlock, true);
}
export const notify = {
  /** ask for Notification permission — only from a click; remembers the answer (fs.notif, fs.notifAsked).
      fs.notifAsked only stops the automatic ask (first send) from repeating; {force:true} is an explicit
      "Allow desktop notifications" click and asks again while the browser still says 'default'. */
  ask({ force = false } = {}) {
    try {
      if (!('Notification' in window)) return Promise.resolve('unsupported');
      const p = Notification.permission;
      if (p !== 'default') { ls.setRaw('fs.notif', p); return Promise.resolve(p); }
      if (!force && ls.raw('fs.notifAsked') === '1') return Promise.resolve('default');
      if (navigator.userActivation && !navigator.userActivation.isActive) return Promise.resolve('default');
      ls.setRaw('fs.notifAsked', '1');
      return Promise.resolve(Notification.requestPermission()).then(r => { ls.setRaw('fs.notif', r); return r; }).catch(() => 'default');
    } catch { return Promise.resolve('unsupported'); }
  },
  /** a soft 2-note chime (A5 → E6); silent when fs.mute is on */
  chime() {
    if (ls.get('fs.mute', false)) return;
    const a = _audio();
    if (!a) return;
    try {
      if (a.state === 'suspended') a.resume().catch(() => {});
      const t0 = a.currentTime + 0.03;
      [[880, 0], [1318.51, 0.13]].forEach(([f, dt]) => {
        const o = a.createOscillator(), g = a.createGain();
        o.type = 'sine'; o.frequency.value = f;
        g.gain.setValueAtTime(0.0001, t0 + dt);
        g.gain.exponentialRampToValueAtTime(0.08, t0 + dt + 0.012);
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + dt + 0.34);
        o.connect(g); g.connect(a.destination);
        o.start(t0 + dt); o.stop(t0 + dt + 0.4);
      });
    } catch { /* audio unavailable */ }
  },
  muted() { return !!ls.get('fs.mute', false); },                                 // extra
  setMuted(on) { ls.set('fs.mute', !!on); bus.emit('mute', !!on); },               // extra
  /** desktop notification (if granted and the tab is not in front) + chime + toast with an action */
  done({ title, body = '', onClick, kind = 'ok', actionLabel = 'Open', icon: iconUrl } = {}) {
    try {
      const away = document.hidden || !document.hasFocus();
      if (away && 'Notification' in window && Notification.permission === 'granted') {
        const n = new Notification(title || 'Frontier', { body, tag: 'frontier-' + (title || ''), icon: iconUrl || undefined });
        n.onclick = () => { try { window.focus(); } catch { /* ignore */ } n.close(); onClick && onClick(); };
      }
    } catch { /* notifications unavailable */ }
    notify.chime();
    return ui.toast(title || 'Done', { kind, description: body, action: onClick ? { label: actionLabel, fn: onClick } : null, timeout: kind === 'err' ? 0 : 10000 });
  },
};

// ── router ────────────────────────────────────────────────────────────────────────────────────
export const PAGES = ['home', 'ideation', 'workflows', 'styles', 'avatars', 'shorts', 'voices', 'brands', 'models', 'projects', 'progress', 'cloud', 'products', 'spending', 'learn', 'makestyle', 'translate', 'desk', 'logointro', 'mystery']; // extra
const _r = { started: false, cleanup: null, name: null, mod: null, token: 0, title: 'Frontier', route: null };

function _parse(hash = location.hash) {
  let s = String(hash || '').replace(/^#!?/, '');
  let q = '';
  const qi = s.indexOf('?');
  if (qi >= 0) { q = s.slice(qi + 1); s = s.slice(0, qi); }
  if (!s.startsWith('/')) s = '/' + s;
  const segs = s.split('/').filter(Boolean).map(x => { try { return decodeURIComponent(x); } catch { return x; } });
  let name = segs[0] || 'home';
  let params = segs.slice(1);
  if (!PAGES.includes(name)) { name = 'home'; params = []; }
  const query = {};
  try { new URLSearchParams(q).forEach((v, k) => { query[k] = v; }); } catch { /* ignore */ }
  return { name, params, query, path: s };
}
function _markNav(name) {
  for (const a of $$('[data-nav]')) {
    if (a.dataset.nav === name) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
}
function _announce(text) {
  const a = document.getElementById('announcer');
  if (a) { a.textContent = ''; setTimeout(() => { a.textContent = text; }, 30); }
}
function _errorState(err, route) {
  const box = h('<div class="page"></div>');
  box.append(ui.empty({
    icon: 'alert', title: 'This page didn’t load',
    text: (err && err.message ? err.message : String(err || 'Unknown error')) + ' — reload, and if it stays broken, ask Claude Code.',
    action: { label: 'Reload', icon: 'refresh', fn: () => location.reload() },
  }));
  console.error(`[router] ${route && route.name}`, err);
  return box;
}
/** full:true (router.go {force}) skips the page's update() and renders it afresh */
async function _render({ full = false } = {}) {
  const route = _parse();
  const my = ++_r.token;
  const main = document.getElementById('main');
  if (!main) return;
  const sameName = route.name === _r.name && _r.mod;
  ui.closePopovers();
  if (!sameName || full) ui.closeAll();
  _markNav(route.name);
  _r.route = route;

  if (sameName && !full && typeof _r.mod.update === 'function') {  // optional in-place update (same page, new params)
    try { await _r.mod.update(route); } catch (e) { console.error(e); }
    if (my === _r.token) bus.emit('route', { ...route, title: _r.title });
    return;
  }
  if (typeof _r.cleanup === 'function') { try { _r.cleanup(); } catch (e) { console.error(e); } }
  _r.cleanup = null;

  const slow = setTimeout(() => {
    if (my !== _r.token) return;
    const p = h('<div class="page"></div>');
    p.append(ui.skeleton('line', 4));
    main.replaceChildren(p);
  }, 200);
  let mod;
  try {
    mod = (await import(`./pages/${route.name}.js`)).default;
    if (!mod || typeof mod.render !== 'function') throw new Error(`pages/${route.name}.js has no default { render }`);
  } catch (e) {
    clearTimeout(slow);
    if (my !== _r.token) return;
    _r.name = null; _r.mod = null;
    main.replaceChildren(_errorState(e, route));
    bus.emit('route', { ...route, title: 'Error' });
    return;
  }
  clearTimeout(slow);
  if (my !== _r.token) return;
  _r.name = route.name; _r.mod = mod;
  _r.title = mod.title || route.name;
  document.title = `${_r.title} — Frontier`;
  const view = document.createElement('div');
  view.className = 'view';
  view.dataset.page = route.name;
  main.replaceChildren(view);
  main.scrollTop = 0;
  try {
    let ret = mod.render(view, route);
    if (ret && typeof ret.then === 'function') ret = await ret;
    if (my !== _r.token) { if (typeof ret === 'function') { try { ret(); } catch { /* ignore */ } } return; }
    _r.cleanup = typeof ret === 'function' ? ret : null;
  } catch (e) {
    if (my === _r.token) view.replaceChildren(_errorState(e, route));
  }
  if (my !== _r.token) return;
  _announce(`${_r.title}`);
  bus.emit('route', { ...route, title: _r.title });
}

export const router = {
  start() {
    if (_r.started) return;
    _r.started = true;
    window.addEventListener('hashchange', () => _render());
    _render();
  },
  /** router.go('/projects') → location.hash = '#/projects'. {force:true} renders the page afresh (cleanup → render,
      never update()), also when already there or when only the query differs. */
  go(path, { force = false, replace = false } = {}) {
    const p = String(path || '/');
    const target = '#' + (p.startsWith('/') ? p : '/' + p);
    const cur = location.hash || '#/';
    if (replace) { history.replaceState(null, '', target); _render(); return; }
    if (cur === target || (target === '#/' && (cur === '#' || cur === ''))) {
      if (force) _render({ full: true });
      else { const m = document.getElementById('main'); if (m) m.scrollTo({ top: 0, behavior: reducedMotion() ? 'auto' : 'smooth' }); }
      return;
    }
    if (force) {                                   // hashchange would end in update(); push and render afresh instead
      try { history.pushState(null, '', target); _render({ full: true }); return; } catch { /* fall back to the hash */ }
    }
    location.hash = target;
  },
  /** change the URL without adding history (re-renders or calls update). extra */
  replace(path) { router.go(path, { replace: true }); },
  /** {name, params, query, path} */
  current() { return _parse(); },
  /** the current page module's title. extra */
  title() { return _r.title; },
};
