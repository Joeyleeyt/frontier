// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · refcount.js (references in Extra instructions, 10-16)
// The references an Extra-instructions text names, found the way POST /api/refs/parse finds them, and the time they add
// (Frontier watches each linked video and photo before it starts). Pure: no imports, no DOM, no state.
//   findRefs(text)            [{kind:'youtube'|'image'|'photo'|'style', key, token, start, end}] in text order, each once
//   countRefs(text)           {videos, photos, styles} — photos counts the uploads (@photo-<id>) and the picture links
//   refsSeconds(text, rates)  videos × video_s + photos × photo_s; rates.max_refs (when the server names one) caps how
//                             many of them, in text order, are watched
// draft.js prices the make time with it; composer/refs.js shows the time note before the server answers.
// ═══════════════════════════════════════════════════════════════════════════════════════════════

/** the server's defaults until GET /api/refs/styles answers: the seconds one video / one photo adds */
export const REF_RATES = Object.freeze({ video_s: 90, photo_s: 20 });

// a YouTube video, the link as pasted: watch?v=, youtu.be/, shorts/, live/, embed/ (a t= and any other parameter stay)
const YT = /https?:\/\/(?:(?:www|m|music)\.)?(?:youtube\.com\/(?:watch\/?\?(?:[^\s#"'<>]*?&)?v=|shorts\/|live\/|embed\/|v\/)|youtube-nocookie\.com\/embed\/|youtu\.be\/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])[^\s"'<>]*/gi;
// a picture link: an http(s) address whose path ends .jpg / .jpeg / .png / .webp / .gif (a query string may follow)
const PIC = /https?:\/\/[^\s"'<>]+?\.(?:jpe?g|png|webp|gif)(?:\?[^\s"'<>#]*)?(?:#[^\s"'<>]*)?(?=$|[\s"'<>)\]},.;:!?])/gi;
// any link: blanked out before the @ tokens are looked for (youtube.com/@channel names no style)
const LINK = /https?:\/\/[^\s"'<>]+/gi;
// an upload: "@photo-" + its 8 lowercase hex characters
const PHOTO = /(^|[^A-Za-z0-9._])@photo-([0-9a-f]{8})(?![A-Za-z0-9_-])/g;
// a style: "@" + its tag ([a-z0-9-]); an "@" right after a letter, digit, "." or "_" is an e-mail address, not a tag
const TAG = /(^|[^A-Za-z0-9._])@([A-Za-z0-9][A-Za-z0-9-]*)/g;
const TRAIL = /[)\]},.;:!?'"]+$/;      // punctuation after a link belongs to the sentence

/** every reference in the text, in the order they appear; the same video, photo, picture or style counts once */
export function findRefs(text) {
  const s = String(text || '');
  if (!s || (s.indexOf('@') < 0 && !/https?:\/\//i.test(s))) return [];
  const out = [], seen = new Set();
  const add = (kind, key, token, start) => {
    const k = `${kind}:${key}`;
    if (!token || seen.has(k)) return;
    seen.add(k);
    out.push({ kind, key, token, start, end: start + token.length });
  };
  for (const m of s.matchAll(YT)) add('youtube', m[1], m[0].replace(TRAIL, ''), m.index);
  for (const m of s.matchAll(PIC)) add('image', m[0].toLowerCase(), m[0], m.index);
  const bare = s.replace(LINK, u => ' '.repeat(u.length));          // same length: the positions still match the text
  for (const m of bare.matchAll(PHOTO)) add('photo', m[2], `@photo-${m[2]}`, m.index + m[1].length);
  for (const m of bare.matchAll(TAG)) {
    const tag = m[2].replace(/-+$/, '');
    if (/^photo-[0-9a-f]{8}$/.test(tag)) continue;                    // an upload, counted above
    add('style', tag.toLowerCase(), `@${tag}`, m.index + m[1].length);
  }
  return out.sort((a, b) => a.start - b.start);
}

/** {videos, photos, styles}: the YouTube links, the photos (uploads and picture links) and the @style tags */
export function countRefs(text) {
  const c = { videos: 0, photos: 0, styles: 0 };
  for (const r of findRefs(text)) {
    if (r.kind === 'youtube') c.videos++;
    else if (r.kind === 'style') c.styles++;
    else c.photos++;
  }
  return c;
}

const rate = (v, d) => { const n = +v; return Number.isFinite(n) && n >= 0 ? n : d; };
/** the seconds the references add to the make time (a style costs no extra time: it is already on this computer) */
export function refsSeconds(text, rates = REF_RATES) {
  const r = rates || REF_RATES;
  const vs = rate(r.video_s, REF_RATES.video_s), ps = rate(r.photo_s, REF_RATES.photo_s);
  const cap = Math.max(0, Math.floor(+r.max_refs || 0));
  let watched = findRefs(text).filter(x => x.kind !== 'style');
  if (cap) watched = watched.slice(0, cap);
  return watched.reduce((sum, x) => sum + (x.kind === 'youtube' ? vs : ps), 0);
}
