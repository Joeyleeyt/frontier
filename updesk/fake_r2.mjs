// updesk/fake_r2.mjs — an in-memory stand-in for a Cloudflare R2 bucket binding (the calls worker.js makes: put, get
// with range/onlyIf, head, delete, list, createMultipartUpload / resumeMultipartUpload). For the tests
// (tests/test_updesk_worker.mjs) and the local preview of the uploader's page (updesk/dev.mjs) — never deployed.

async function bytesOf(value) {
  if (value == null) return new Uint8Array(0);
  if (typeof value === 'string') return new TextEncoder().encode(value);
  if (value instanceof Uint8Array) return value;
  if (value instanceof ArrayBuffer) return new Uint8Array(value);
  if (ArrayBuffer.isView(value)) return new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
  if (typeof value.getReader === 'function') {
    const chunks = [];
    let n = 0;
    const r = value.getReader();
    for (;;) {
      const { done, value: c } = await r.read();
      if (done) break;
      const b = c instanceof Uint8Array ? c : new Uint8Array(c);
      chunks.push(b);
      n += b.length;
    }
    const out = new Uint8Array(n);
    let o = 0;
    for (const c of chunks) { out.set(c, o); o += c.length; }
    return out;
  }
  if (typeof value.arrayBuffer === 'function') return new Uint8Array(await value.arrayBuffer());
  throw new TypeError('fake R2: cannot store this value');
}

function parseRange(h, size) {
  const raw = typeof h.get === 'function' ? h.get('range') : null;
  if (raw) {
    const m = /^bytes=(\d*)-(\d*)$/.exec(raw.trim());
    if (!m) return null;
    if (m[1] === '') return { suffix: Number(m[2]) };
    const offset = Number(m[1]);
    if (m[2] === '') return { offset };
    return { offset, length: Math.min(size - 1, Number(m[2])) - offset + 1 };
  }
  if (h && (h.offset != null || h.length != null || h.suffix != null)) return { ...h };
  return null;
}

let _n = 0;

export class FakeR2 {
  constructor() {
    this.objects = new Map();
    this.uploads = new Map();
    this.calls = 0;                       // how many binding calls the worker made (subrequest budget checks)
  }

  _meta(o) {
    return {
      key: o.key, size: o.data.length, etag: o.etag, httpEtag: `"${o.etag}"`, uploaded: o.uploaded,
      httpMetadata: { ...o.httpMetadata }, customMetadata: { ...(o.customMetadata || {}) },
      writeHttpMetadata(h) { if (o.httpMetadata.contentType) h.set('content-type', o.httpMetadata.contentType); },
    };
  }

  async put(key, value, opts = {}) {
    this.calls++;
    const data = await bytesOf(value);
    const o = { key, data, httpMetadata: { ...(opts.httpMetadata || {}) }, customMetadata: { ...(opts.customMetadata || {}) },
      uploaded: new Date(), etag: `e${++_n}` };
    this.objects.set(key, o);
    return this._meta(o);
  }

  async head(key) {
    this.calls++;
    const o = this.objects.get(key);
    return o ? this._meta(o) : null;
  }

  async get(key, opts = {}) {
    this.calls++;
    const o = this.objects.get(key);
    if (!o) return null;
    const meta = this._meta(o);
    const cond = opts.onlyIf;
    if (cond && typeof cond.get === 'function') {
      const inm = cond.get('if-none-match');
      if (inm && inm.replace(/"/g, '') === o.etag) return meta;            // R2Object without a body: "not modified"
    }
    let slice = o.data;
    let range;
    if (opts.range) {
      range = parseRange(opts.range, o.data.length);
      if (range) {
        let off, len;
        if (range.suffix != null) { len = Math.min(o.data.length, range.suffix); off = o.data.length - len; }
        else { off = range.offset || 0; len = range.length != null ? range.length : o.data.length - off; }
        slice = o.data.slice(off, off + len);
      }
    }
    const data = slice;
    return {
      ...meta, range,
      body: new ReadableStream({ start(c) { if (data.length) c.enqueue(data); c.close(); } }),
      async arrayBuffer() { return data.slice().buffer; },
      async text() { return new TextDecoder().decode(data); },
      async json() { return JSON.parse(new TextDecoder().decode(data)); },
    };
  }

  async delete(keys) {
    this.calls++;
    for (const k of Array.isArray(keys) ? keys : [keys]) this.objects.delete(k);
  }

  async list({ prefix = '', cursor, limit = 1000, include = [] } = {}) {
    this.calls++;
    const keys = [...this.objects.keys()].filter(k => k.startsWith(prefix)).sort();
    const start = cursor ? Number(cursor) : 0;
    const page = keys.slice(start, start + limit);
    const truncated = start + limit < keys.length;
    return {
      objects: page.map(k => {                             // like R2: custom metadata only when it is asked for
        const m = this._meta(this.objects.get(k));
        if (!include.includes('customMetadata')) m.customMetadata = undefined;
        return m;
      }),
      truncated, cursor: truncated ? String(start + limit) : undefined, delimitedPrefixes: [],
    };
  }

  async createMultipartUpload(key, opts = {}) {
    this.calls++;
    const id = `up${++_n}`;
    this.uploads.set(id, { key, parts: new Map(), httpMetadata: { ...(opts.httpMetadata || {}) } });
    return this.resumeMultipartUpload(key, id);
  }

  resumeMultipartUpload(key, uploadId) {
    const self = this;
    return {
      key, uploadId,
      async uploadPart(n, value) {
        self.calls++;
        const u = self.uploads.get(uploadId);
        if (!u || u.key !== key) throw new Error('The specified multipart upload does not exist. (10024)');
        const data = await bytesOf(value);
        const etag = `p${n}-${++_n}`;
        u.parts.set(n, { data, etag });
        return { partNumber: n, etag };
      },
      async complete(parts) {
        self.calls++;
        const u = self.uploads.get(uploadId);
        if (!u || u.key !== key) throw new Error('The specified multipart upload does not exist. (10024)');
        const got = parts.map(p => {
          const x = u.parts.get(p.partNumber);
          if (!x || x.etag !== p.etag) throw new Error(`part ${p.partNumber}: wrong etag`);
          return x.data;
        });
        for (let i = 0; i < got.length - 1; i++) {        // R2: every part but the last has the same size
          if (got[i].length !== got[0].length) throw new Error('All non-trailing parts must have the same length. (10048)');
        }
        const n = got.reduce((a, b) => a + b.length, 0);
        const data = new Uint8Array(n);
        let o = 0;
        for (const g of got) { data.set(g, o); o += g.length; }
        self.uploads.delete(uploadId);
        const obj = { key, data, httpMetadata: u.httpMetadata, uploaded: new Date(), etag: `m${++_n}` };
        self.objects.set(key, obj);
        return self._meta(obj);
      },
      async abort() {
        self.calls++;
        self.uploads.delete(uploadId);
      },
    };
  }
}
