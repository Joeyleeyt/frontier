// tests/test_updesk_worker.mjs — the Upload desk's Cloudflare Worker (updesk/worker.js) against an in-memory R2
// (updesk/fake_r2.mjs): who may do what, the uploader's cookie, files with Range, big files in parts, the tick and
// its undo, the owner's settings, the hourly sweep, and that the page's own script compiles.
//     node tests/test_updesk_worker.mjs
import assert from 'node:assert/strict';
import vm from 'node:vm';
import worker, { sweep, youtubeLink } from '../updesk/worker.js';
import { FakeR2 } from '../updesk/fake_r2.mjs';

const VA = 'va_' + 'x'.repeat(40), OWNER = 'own_' + 'y'.repeat(40);
const env = { DESK: new FakeR2(), VA_KEY: VA, OWNER_KEY: OWNER, DESK_VERSION: 'test1' };
let passed = 0;
const ok = (cond, what) => { assert.ok(cond, what); passed++; };
const eq = (a, b, what) => { assert.deepEqual(a, b, what); passed++; };

async function call(method, path, { key, cookie, body, headers = {} } = {}) {
  const h = new Headers(headers);
  if (key) h.set('x-desk-key', key);
  if (cookie) h.set('cookie', cookie);
  let b = body;
  if (b !== undefined && typeof b !== 'string' && !(b instanceof Uint8Array)) { b = JSON.stringify(b); h.set('content-type', 'application/json'); }
  const req = new Request('https://desk.example.workers.dev' + path, { method, headers: h, body: b, duplex: 'half' });
  return worker.fetch(req, env, { waitUntil() {} });
}
const J = async r => r.json();
const ID = '20261016-081500-a1b2c3', ID2 = '20261016-093000-d4e5f6';

// ── who may come in ──
let r = await call('GET', '/');
eq(r.status, 401, 'no key: locked');
ok((await r.text()).includes('This upload desk is private'), 'locked page says why');
r = await call('GET', '/?k=nope');
eq(r.status, 401, 'a wrong key: locked');
ok((await r.text()).includes('doesn’t work any more'), 'old link explained');
r = await call('GET', '/?k=' + encodeURIComponent(VA));
eq(r.status, 302, 'the uploader’s link sets the cookie and redirects');
eq(r.headers.get('location'), '/', 'redirect drops the key from the address bar');
const setc = r.headers.get('set-cookie');
ok(/^fd=/.test(setc) && /HttpOnly/.test(setc) && /Secure/.test(setc) && /SameSite=Lax/.test(setc), 'cookie flags');
const COOKIE = setc.split(';')[0];
r = await call('GET', '/', { cookie: COOKIE });
eq(r.status, 200, 'the page with the cookie');
const page = await r.text();
ok(page.includes('<title>Upload desk</title>') && page.includes('Mark as uploaded'), 'the page');
ok(/x-frame-options/i.test([...r.headers.keys()].join(',')) && r.headers.get('x-robots-tag').includes('noindex'), 'no framing, no indexing');
const src = page.split('<script>')[1].split('</script>')[0];
new vm.Script(src); passed++;                                           // the page's script compiles
ok(!src.includes('</script'), 'no early script end');
r = await call('GET', '/api/items');
eq(r.status, 401, 'api without a key');
r = await call('GET', '/api/items', { cookie: 'fd=' + encodeURIComponent('bad') });
eq(r.status, 401, 'api with a wrong cookie');
r = await call('GET', '/api/owner/ping', { cookie: COOKIE });
eq(r.status, 403, 'the uploader cannot use the owner API');
r = await call('GET', '/api/owner/ping', { key: OWNER });
eq((await J(r)).version, 'test1', 'owner ping');

// ── files: small, then big in parts ──
const thumb = new Uint8Array(Array.from({ length: 300 }, (_, i) => i % 256));
r = await call('PUT', `/api/owner/file/${ID}/thumb-1.jpg`, { key: OWNER, body: thumb, headers: { 'content-type': 'image/jpeg' } });
eq((await J(r)).size, 300, 'a small file');
r = await call('POST', `/api/owner/mpu/${ID}/video.mp4`, { key: OWNER, body: { action: 'create', type: 'video/mp4' } });
const up = (await J(r)).upload;
ok(up, 'a multipart upload');
const video = new TextEncoder().encode('0123456789abcdefghij');      // 20 bytes: parts of 8, 8, 4
const etags = [];
for (let i = 0; i < 3; i++) {
  r = await call('PUT', `/api/owner/mpu/${ID}/video.mp4?upload=${up}&part=${i + 1}`, { key: OWNER, body: video.slice(i * 8, i * 8 + 8) });
  const d = await J(r);
  eq(d.part, i + 1, 'part number back');
  etags.push({ part: d.part, etag: d.etag });
}
r = await call('POST', `/api/owner/mpu/${ID}/video.mp4`, { key: OWNER, body: { action: 'complete', upload: up, parts: [etags[2], etags[0], etags[1]] } });
eq((await J(r)).size, 20, 'parts put together in order');
r = await call('PUT', `/api/owner/mpu/${ID}/video.mp4?upload=${up}&part=0`, { key: OWNER, body: 'x' });
eq(r.status, 400, 'part 0 refused');
r = await call('PUT', `/api/owner/file/../thumb.jpg`, { key: OWNER, body: 'x' });
ok(r.status === 400 || r.status === 404, 'no path tricks');

r = await call('GET', `/f/${ID}/video.mp4`, { cookie: COOKIE });
eq(r.status, 200, 'the uploader downloads');
eq(await r.text(), '0123456789abcdefghij', 'whole file');
eq(r.headers.get('accept-ranges'), 'bytes', 'ranges offered');
r = await call('GET', `/f/${ID}/video.mp4`, { cookie: COOKIE, headers: { range: 'bytes=2-5' } });
eq(r.status, 206, 'a range');
eq(await r.text(), '2345', 'the right bytes');
eq(r.headers.get('content-range'), 'bytes 2-5/20', 'content-range');
r = await call('GET', `/f/${ID}/video.mp4`, { cookie: COOKIE, headers: { range: 'bytes=-3' } });
eq(await r.text(), 'hij', 'a suffix range');
eq(r.headers.get('content-range'), 'bytes 17-19/20', 'suffix content-range');
r = await call('GET', `/f/${ID}/video.mp4`, { cookie: COOKIE, headers: { range: 'bytes=15-' } });
eq(await r.text(), 'fghij', 'an open range');
r = await call('HEAD', `/f/${ID}/video.mp4`, { cookie: COOKIE });
eq(r.headers.get('content-length'), '20', 'HEAD gives the size');
r = await call('GET', `/f/${ID}/video.mp4?dl=${encodeURIComponent('Kim’s billions: the money.mp4')}`, { cookie: COOKIE });
const cd = r.headers.get('content-disposition');
ok(cd.startsWith('attachment;') && cd.includes("filename*=UTF-8''Kim%E2%80%99s%20billions") && /filename="Kim_s billions/.test(cd), 'download name, any language');
r = await call('GET', `/f/${ID}/nope.mp4`, { cookie: COOKIE });
eq(r.status, 404, 'missing file');
r = await call('GET', `/f/bad-id/video.mp4`, { cookie: COOKIE });
eq(r.status, 404, 'bad id');
const etag = (await call('GET', `/f/${ID}/thumb-1.jpg`, { cookie: COOKIE })).headers.get('etag');
r = await call('GET', `/f/${ID}/thumb-1.jpg`, { cookie: COOKIE, headers: { 'if-none-match': etag } });
eq(r.status, 304, 'not modified');

// ── the video's line ──
const item = {
  created: 1792130000, title: 'Jak bohatý je Kim', titles: ['Jak bohatý je Kim', 'Kim má 5 miliard'], ab: 'pairs',
  description: 'Popis\n\nCHAPTERS\n0:00 Úvod', tags: ['kim', 'korea'], channel: { name: 'Temné režimy', handle: '@temne' },
  video: { name: 'video.mp4', size: 20, seconds: 1800 }, thumbs: [{ name: 'thumb-1.jpg', size: 300 }],
  publish: { mode: 'schedule', at: 1792170000, tz: 'Europe/Prague' }, settings: { altered: false, language: 'Czech' },
  state: 'uploaded', uploaded_at: 5, evil: '<script>',
};
r = await call('PUT', `/api/owner/items/${ID}`, { key: OWNER, body: item });
let it = (await J(r)).item;
eq(it.state, 'waiting', 'a new line waits — the owner cannot tick it by sending state');
eq(it.uploaded_at, null, 'no tick time');
ok(!('evil' in it), 'unknown keys dropped');
r = await call('PUT', `/api/owner/items/${ID}`, { key: OWNER, body: item, cookie: COOKIE });
eq(r.status, 200, 'owner key wins over a cookie');
r = await call('PUT', `/api/owner/items/${ID}`, { cookie: COOKIE, body: item });
eq(r.status, 403, 'the uploader cannot write lines');
r = await call('GET', '/api/items', { cookie: COOKIE });
let d = await J(r);
eq(d.items.length, 1, 'one video on the desk');
eq(d.role, 'va', 'role');
eq(d.config.keep_hours, 24, 'a day by default');

// ── the tick ──
r = await call('POST', `/api/items/${ID}/done`, { cookie: COOKIE, body: { url: 'https://example.com/x' } });
eq(r.status, 400, 'not a YouTube link');
r = await call('POST', `/api/items/${ID}/done`, { cookie: COOKIE, body: { url: 'https://studio.youtube.com/video/dQw4w9WgXcQ/edit' } });
it = (await J(r)).item;
eq([it.state, it.youtube_url, it.uploaded_by], ['uploaded', 'https://youtu.be/dQw4w9WgXcQ', 'va'], 'ticked with the link');
ok(it.uploaded_at > 1792000000, 'tick time');
r = await call('PUT', `/api/owner/items/${ID}`, { key: OWNER, body: { ...item, title: 'Jiný titulek' } });
it = (await J(r)).item;
eq([it.state, it.youtube_url, it.title], ['uploaded', 'https://youtu.be/dQw4w9WgXcQ', 'Jiný titulek'], 'a re-sent line keeps the tick');
r = await call('POST', `/api/items/${ID}/undo`, { cookie: COOKIE });
it = (await J(r)).item;
eq([it.state, it.youtube_url, it.uploaded_at], ['waiting', '', null], 'untick');
r = await call('POST', `/api/items/${ID}/done`, { cookie: COOKIE, body: {} });
eq((await J(r)).item.youtube_url, '', 'a tick without a link');
r = await call('POST', `/api/items/20991231-000000-ffffff/done`, { cookie: COOKIE, body: {} });
eq(r.status, 404, 'tick of a video that is gone');

// ── settings and the sweep ──
r = await call('PUT', '/api/owner/config', { key: OWNER, body: { keep_hours: 0 } });
eq(r.status, 400, 'keep_hours checked');
r = await call('PUT', '/api/owner/config', { key: OWNER, body: { keep_hours: 6, desk_name: 'Robin’s desk', notes: 'Upload before 16:00' } });
eq((await J(r)).config, { keep_hours: 6, desk_name: 'Robin’s desk', notes: 'Upload before 16:00', va_key: VA }, 'settings saved (the owner sees the key)');
it = (await J(await call('GET', '/api/items', { key: OWNER }))).items[0];
let rep = await sweep(env, it.uploaded_at + 5 * 3600);
eq(rep.removed, [], 'not yet: 5 of 6 hours');
rep = await sweep(env, it.uploaded_at + 6 * 3600 + 1);
eq(rep.removed, [ID], 'files go after 6 hours');
eq([...env.DESK.objects.keys()].filter(k => k.startsWith(`files/${ID}/`)), [], 'no files left');
r = await call('GET', `/f/${ID}/video.mp4`, { cookie: COOKIE });
eq(r.status, 404, 'download after the sweep: gone');
r = await call('POST', `/api/items/${ID}/undo`, { cookie: COOKIE });
eq(r.status, 409, 'no untick once the files are gone');
it = (await J(await call('GET', '/api/items', { key: OWNER }))).items[0];
ok(it.files_removed_at > 0, 'the line remembers when');
rep = await sweep(env, it.files_removed_at + 6 * 86400);
eq(rep.forgotten, [], 'the line stays a week');
rep = await sweep(env, it.files_removed_at + 7 * 86400);
eq(rep.forgotten, [ID], 'then it goes');
d = await J(await call('GET', '/api/items', { cookie: COOKIE }));
eq(d.items.length, 0, 'empty desk');
r = await call('POST', '/api/owner/sweep', { key: OWNER });
eq((await J(r)).removed, [], 'sweep now');

// ── removing a video from the desk ──
await call('PUT', `/api/owner/file/${ID2}/video.mp4`, { key: OWNER, body: 'abc' });
await call('PUT', `/api/owner/items/${ID2}`, { key: OWNER, body: { title: 'x', video: { name: 'video.mp4', size: 3 } } });
r = await call('DELETE', `/api/owner/items/${ID2}`, { key: OWNER });
eq((await J(r)).files, 1, 'its files go');
eq([...env.DESK.objects.keys()].filter(k => k.includes(ID2)), [], 'nothing left of it');

// ── channel pictures, abort ──
r = await call('PUT', '/api/owner/channel/temne-rezimy.jpg', { key: OWNER, body: thumb, headers: { 'content-type': 'image/jpeg' } });
eq((await J(r)).key, 'c/temne-rezimy.jpg', 'a channel picture');
r = await call('GET', '/c/temne-rezimy.jpg', { cookie: COOKIE });
eq(r.headers.get('content-type'), 'image/jpeg', 'served with its type');
r = await call('POST', `/api/owner/mpu/${ID2}/video.mp4`, { key: OWNER, body: { action: 'create' } });
const up2 = (await J(r)).upload;
r = await call('POST', `/api/owner/mpu/${ID2}/video.mp4`, { key: OWNER, body: { action: 'abort', upload: up2 } });
eq((await J(r)).ok, true, 'abort');
eq(env.DESK.uploads.size, 0, 'no upload left open');

// ── many videos: one list call + one read each, inside the free plan's budget ──
for (let i = 0; i < 60; i++) {
  const id = `20261017-${String(100000 + i).slice(-6)}-${(0xa00000 + i).toString(16)}`;
  await call('PUT', `/api/owner/items/${id}`, { key: OWNER, body: { title: 'v' + i } });
}
env.DESK.calls = 0;
d = await J(await call('GET', '/api/items', { cookie: COOKIE }));
eq(d.items.length, 60, 'sixty lines');
ok(env.DESK.calls <= 63, `binding calls for the list: ${env.DESK.calls}`);
ok(d.items[0].id > d.items[59].id, 'newest first');

// ── the state rides in R2 metadata: the page reads every video to upload and the 40 last uploaded ──
for (let i = 0; i < 45; i++) {
  const id = `20261018-${String(100000 + i).slice(-6)}-${(0xb00000 + i).toString(16)}`;
  await call('PUT', `/api/owner/items/${id}`, { key: OWNER, body: { title: 'u' + i } });
  await call('POST', `/api/items/${id}/done`, { cookie: COOKIE, body: {} });
}
d = await J(await call('GET', '/api/items', { cookie: COOKIE }));
eq([d.items.filter(i => i.state !== 'uploaded').length, d.items.filter(i => i.state === 'uploaded').length], [60, 40],
  'all sixty to upload, the forty last uploaded');
ok(env.DESK.objects.get('items/20261018-100044-b0002c.json').customMetadata.state === 'uploaded', 'the tick is in the metadata');
// a line written before the metadata (no customMetadata) is still swept
const OLD = '20261001-080000-0c0c0c';
await env.DESK.put(`files/${OLD}/video.mp4`, 'abc');
await env.DESK.put(`items/${OLD}.json`, JSON.stringify({ id: OLD, title: 'old', state: 'uploaded', uploaded_at: 1000 }));
rep = await sweep(env, 1000 + 7 * 3600);
ok(rep.removed.includes(OLD) && !env.DESK.objects.has(`files/${OLD}/video.mp4`), 'an old line without metadata is swept too');
env.DESK.calls = 0;
await sweep(env, 1000 + 8 * 3600);
ok(env.DESK.calls < 12, `a sweep with nothing to do reads no lines (${env.DESK.calls} calls for ${env.DESK.objects.size} objects)`);

// ── another computer of the owner gets the keys with a token that manages this Worker ──
const realFetch = globalThis.fetch;
const GOOD = 'g'.repeat(40);
const READONLY = 'r'.repeat(40);
globalThis.fetch = async (u, init) => {
  // like Cloudflare: switching the Worker's address on is a WRITE — a read-only token gets 403
  const ok = String(u) === 'https://api.cloudflare.com/client/v4/accounts/acc1/workers/scripts/frontier-upload-desk/subdomain'
    && init.method === 'POST' && (init.headers || {}).authorization === `Bearer ${GOOD}`;
  return new Response('{}', { status: ok ? 200 : 403 });
};
r = await call('POST', '/api/claim', { body: { token: GOOD } });
eq(r.status, 400, 'claim: no account bindings, no keys');
env.ACCOUNT_ID = 'acc1'; env.SCRIPT_NAME = 'frontier-upload-desk';
r = await call('POST', '/api/claim', { body: { token: GOOD } });
eq(await J(r), { owner_key: OWNER, va_key: VA }, 'claim: a token that manages the desk gets both keys');
r = await call('POST', '/api/claim', { body: { token: READONLY } });
eq(r.status, 403, 'claim: a token that cannot change the Worker is refused');
r = await call('POST', '/api/claim', { body: { token: 'short' } });
eq(r.status, 400, 'claim: not a token');
const fakeFetch = globalThis.fetch;
globalThis.fetch = realFetch;

// ── the uploader's key lives in the desk's config: a new link reaches every computer, a deploy cannot undo it ──
const NEWVA = 'newva_' + 'z'.repeat(30);
r = await call('PUT', '/api/owner/config', { key: OWNER, body: { va_key: 'short' } });
eq(r.status, 400, 'a bad key is refused');
r = await call('PUT', '/api/owner/config', { key: OWNER, body: { va_key: NEWVA } });
eq((await J(r)).config.va_key, NEWVA, 'a new uploader key');
r = await call('GET', '/api/items', { cookie: COOKIE });
eq(r.status, 401, 'the old link stops working');
r = await call('GET', '/?k=' + encodeURIComponent(VA));
eq(r.status, 401, 'the old link cannot sign in again');
r = await call('GET', '/?k=' + encodeURIComponent(NEWVA));
eq(r.status, 302, 'the new link signs in');
const COOKIE2 = r.headers.get('set-cookie').split(';')[0];
d = await J(await call('GET', '/api/items', { cookie: COOKIE2 }));
ok(!('va_key' in d.config), 'the uploader never sees the key in the config');
d = await J(await call('GET', '/api/owner/ping', { key: OWNER }));
eq(d.config.va_key, NEWVA, 'Frontier reads the current key with its ping');
globalThis.fetch = fakeFetch;
r = await call('POST', '/api/claim', { body: { token: GOOD } });
eq((await J(r)).va_key, NEWVA, 'a joining computer gets the current key');
globalThis.fetch = realFetch;

// ── every line's state for Frontier's sync, from the listing ──
d = await J(await call('GET', '/api/owner/states', { key: OWNER }));
ok(d.states.length >= 105 && d.states.every(x => ['waiting', 'uploaded'].includes(x.state)), `states of every line (${d.states.length})`);
r = await call('GET', '/api/owner/states', { cookie: COOKIE2 });
eq(r.status, 403, 'states are the owner’s');

// ── an upload R2 forgot is a 404 (Frontier starts it again) ──
const ID3 = '20261019-101010-0d0d0d';
r = await call('POST', `/api/owner/mpu/${ID3}/video.mp4`, { key: OWNER, body: { action: 'create' } });
const up3 = (await J(r)).upload;
await call('POST', `/api/owner/mpu/${ID3}/video.mp4`, { key: OWNER, body: { action: 'abort', upload: up3 } });
r = await call('PUT', `/api/owner/mpu/${ID3}/video.mp4?upload=${up3}&part=1`, { key: OWNER, body: 'abc' });
eq(r.status, 404, 'a part for a forgotten upload: 404');
r = await call('POST', `/api/owner/mpu/${ID3}/video.mp4`, { key: OWNER, body: { action: 'complete', upload: up3, parts: [{ part: 1, etag: 'x' }] } });
eq(r.status, 404, 'completing a forgotten upload: 404');

// ── YouTube links ──
eq(youtubeLink(''), '', 'nothing');
eq(youtubeLink('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10s'), 'https://youtu.be/dQw4w9WgXcQ', 'watch');
eq(youtubeLink('youtu.be/dQw4w9WgXcQ'), 'https://youtu.be/dQw4w9WgXcQ', 'short link');
eq(youtubeLink('https://youtube.com/shorts/dQw4w9WgXcQ?feature=share'), 'https://youtu.be/dQw4w9WgXcQ', 'shorts');
eq(youtubeLink('dQw4w9WgXcQ'), 'https://youtu.be/dQw4w9WgXcQ', 'a bare id');
eq(youtubeLink('https://vimeo.com/123'), null, 'not YouTube');
eq(youtubeLink('https://www.youtube.com/watch?v=short'), null, 'a broken id');

r = await call('GET', '/nothing', { cookie: COOKIE2 });
eq(r.status, 404, 'unknown path');
r = await call('GET', '/robots.txt');
ok((await r.text()).includes('Disallow: /'), 'robots');
console.log(`test_updesk_worker: ${passed} checks OK`);
