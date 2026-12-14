# -*- coding: utf-8 -*-
"""gates/footage_face.py — is the face on screen the person the words name? Measured (SFace), never guessed.

The literal footage gate's identity check (Robin: real photos of named people, verified). References: the person's
Wikipedia lead photo (one clear face; among same-named articles the one whose intro shares the most of the film's
topic words wins, so the bassist Louis Johnson loses to the Secretary of Defense), cached in ~/.frontier/faces; else
a photo PHOTO FX sourced for that subject in this job (weak: picked by its caption only). A big face on screen under
words that name people is compared with every named person's reference:
  verified    best cosine >= VERIFIED — the named person (a vision "person" doubt is overruled)
  mismatch    every big, sharp face < MISMATCH against a STRONG reference — a stranger under the name
  borderline  in between, or only weak references — the vision judge gets a second look with the number
  noface / noref   nothing to measure (profiles, backs, tiny figures; nobody with a reference)
SFace's own same-person line is 0.363 (faceid.py); measured refs 0.63-1.0, strangers < 0.36 (fast/sources.py)."""
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

VERIFIED = 0.45
VERIFIED_CROWD = 0.52   # with more than three faces on screen a stranger reaches 0.43 by chance (measured, NK guards)
MISMATCH = 0.30
BIG = 0.12              # face height / frame height: a face the viewer takes for a person of the story
LEAD = 0.20             # ...and the ONE person a shot is about: this tall and 1.6x the next face in its frame
SEEN = 0.07             # big enough to measure at all
CLEAR = 0.85            # YuNet score of a face sharp enough to call a stranger
FACES = Path.home() / ".frontier" / "faces"
UA = {"User-Agent": "FrontierFootageGate/1.0 (documentary tool; real photos of named people) python-requests/2"}
NEG_DAYS = 14


def _rj(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _wj(p: Path, data) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".part")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _bag(text) -> set:
    return {w for w in re.findall(r"[a-z]{4,}", str(text or "").lower())}


def available() -> bool:
    try:
        import faceid
        return faceid.available()
    except Exception:                                       # noqa: BLE001 - no recogniser: provenance only
        return False


def faces_in(img) -> list:
    """[(feature, h_share, score, frontal)] of every face in a BGR array or image path, the biggest first. `frontal`:
    both eyes seen and the nose between them (YuNet's landmarks) — a profile or a face looking down measures low
    against anyone (Yeltsin's bowed head at a bread-and-salt welcome scored 0.14 against his own portrait), so only a
    frontal face may call a stranger."""
    import cv2
    import faceid
    im = faceid._read(img)
    if im is None or not getattr(im, "size", 0):
        return []
    h, w = im.shape[:2]
    out = []
    with faceid._NET:
        det, rec = faceid._load()
        k = min(1.0, 1600.0 / max(h, w))
        small = im if k >= 1.0 else cv2.resize(im, (int(w * k), int(h * k)))
        det.setInputSize((small.shape[1], small.shape[0]))
        _, found = det.detect(small)
        for f in (found if found is not None else []):
            f = f.copy()
            f[:14] = f[:14] / k
            bx, by, bw, bh = [float(v) for v in f[:4]]
            (rx, ry), (lx, ly), (nx, ny) = f[4:6], f[6:8], f[8:10]
            eyes = abs(float(lx) - float(rx))
            mid = (float(lx) + float(rx)) / 2.0
            frontal = bw > 0 and eyes >= 0.28 * bw and abs(float(nx) - mid) <= 0.28 * max(1.0, eyes)
            out.append((rec.feature(rec.alignCrop(im, f)), bh / float(h), float(f[14]), bool(frontal)))
    out.sort(key=lambda r: r[1], reverse=True)
    return out


def video_frames(path: Path, dur: float, fracs=(0.25, 0.5, 0.75)) -> list:
    """BGR frames (1280 wide) of a clip at `fracs` of its length."""
    import cv2
    import numpy as np
    out = []
    for f in fracs:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, float(dur or 2.0) * f):.2f}", "-i", str(path),
                            "-frames:v", "1", "-vf", "scale=1280:-2", "-f", "image2pipe", "-vcodec", "png", "-"],
                           capture_output=True, timeout=60)
        if r.stdout:
            im = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR)
            if im is not None:
                out.append(im)
    return out


def media_faces(path: Path, kind: str, dur: float = 0.0) -> list:
    """[(feature, h_share, score, frame k, frontal)] over a clip's three frames (or a still), faces of SEEN height or
    more. `dur`: the part of the clip the viewer sees (never past its end)."""
    try:
        frames = [str(path)] if kind == "photo" else video_frames(Path(path), dur)
        got = []
        for k, fr in enumerate(frames):
            got += [(f, h, sc, k, fr_) for f, h, sc, fr_ in faces_in(fr) if h >= SEEN]
        return got
    except Exception:                                       # noqa: BLE001 - nothing measured is not a reject
        return []


def cosine(a, b) -> float:
    import cv2
    import faceid
    _, rec = faceid._load()
    with faceid._NET:
        return float(rec.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


# ── references ────────────────────────────────────────────────────────────────────────────────────────────────────
_LAST = [0.0]


def _api(params: dict) -> dict:
    """One Wikipedia API call, at most one per 1.5 s (the API answers 429 to bursts, Retry-After ~15 s), retried twice
    on 429 after the wait it asks for (capped at 30 s)."""
    import requests
    for k in range(3):
        time.sleep(max(0.0, _LAST[0] + 1.5 - time.time()))
        _LAST[0] = time.time()
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=20,
                         params=dict(params, format="json", formatversion=2))
        if r.status_code == 429 and k < 2:
            try:
                wait = float(r.headers.get("retry-after") or 15)
            except ValueError:
                wait = 15.0
            time.sleep(min(30.0, max(2.0, wait)))
            continue
        r.raise_for_status()
        return r.json()
    return {}


def _toks(name: str) -> list:
    import youtube as yt
    return yt._name_toks(re.sub(r"\s*\(.*?\)", "", str(name or "")).replace("-", " "))


def _same(title: str, name: str) -> bool:
    """`title` names exactly `name`: every name token in it and at most one more (a middle name or initial). Stricter
    than youtube.same_person, which calls Kim Jong Il "Kim Jong Un" (first name + one shared later token)."""
    a, b = set(_toks(title)), set(_toks(name))
    return bool(b) and b <= a and len(a - b) <= (1 if len(b) >= 2 else 0)


def wiki_reference(name: str, topic: str = "", log=print) -> dict:
    """{"name", "path", "title", "strong": True} — the lead photo of `name`'s Wikipedia article, when it holds one
    clear face; {} when there is none (remembered NEG_DAYS days). Cached in ~/.frontier/faces."""
    name = " ".join(str(name or "").split())[:80]
    if len(name) < 4 or " " not in name.strip():
        return {}                                          # a bare surname names too many people
    key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") + "_" + hashlib.sha1(
        " ".join(sorted(_bag(topic)))[:4000].encode()).hexdigest()[:8]
    idx_f = FACES / "index.json"
    idx = _rj(idx_f, {}) or {}
    hit = idx.get(key)
    if hit and (hit.get("path") and Path(hit["path"]).exists()):
        return hit
    if hit and not hit.get("path") and time.time() - float(hit.get("at") or 0) < NEG_DAYS * 86400:
        return {}
    out = {}
    try:
        titles = []
        for q in ([f"{name} {' '.join(list(_bag(topic))[:4])}"] if topic else []) + [name]:
            for x in (_api({"action": "query", "list": "search", "srsearch": q, "srlimit": 8}).get("query") or {}).get(
                    "search") or []:
                t = str(x.get("title") or "")
                if t not in titles and _same(t, name):
                    titles.append(t)
            if titles:
                break
        pages = (_api({"action": "query", "prop": "pageimages|extracts|pageprops", "piprop": "thumbnail",
                       "pithumbsize": 800, "exintro": 1, "explaintext": 1, "exsentences": 3, "redirects": 1,
                       "titles": "|".join(titles[:6])}).get("query") or {}).get("pages") or [] if titles else []
        tb = _bag(topic)
        best = None
        for p in pages:
            if (p.get("pageprops") or {}).get("disambiguation") is not None or not (p.get("thumbnail") or {}).get("source"):
                continue
            ext = str(p.get("extract") or "")
            sc = len(_bag(ext) & tb) + (2 if re.search(r"\b(born|died)\b|\(\s*\d{4}|\b\d{4}\s*[–-]\s*\d{4}\b", ext) else 0)
            if best is None or sc > best[0]:
                best = (sc, p)
        if best:
            import requests
            p = best[1]
            FACES.mkdir(parents=True, exist_ok=True)
            dest = FACES / f"{key}.jpg"
            r = requests.get(p["thumbnail"]["source"], headers=UA, timeout=30)
            if r.status_code == 200 and len(r.content) > 3000:
                dest.write_bytes(r.content)
                fs = faces_in(str(dest))
                one = fs and fs[0][1] >= 0.12 and fs[0][3] and (len(fs) == 1 or fs[0][1] >= 2.0 * fs[1][1])
                if one:
                    out = {"name": name, "path": str(dest), "title": p.get("title"), "strong": True}
                else:
                    dest.unlink(missing_ok=True)
    except Exception as e:                                  # noqa: BLE001 - no reference: the vision decides
        log(f"  footage gate: no Wikipedia photo of {name} ({str(e)[:80]})")
        return {}
    idx = _rj(idx_f, {}) or {}
    idx[key] = dict(out, at=time.time()) if out else {"at": time.time(), "name": name}
    _wj(idx_f, idx)
    return out


def spot_photos(job: Path) -> list:
    """[{k, file, subject, words, photo, box}] — PHOTO FX spotlights of this job (photofx/spot_KK.mp4 <- mKK/pick.json)."""
    pdir = Path(job) / "photofx"
    moments = _rj(pdir / "moments.json", []) or []
    out = []
    for k, m in enumerate(moments if isinstance(moments, list) else []):
        pick = _rj(pdir / f"m{k:02d}" / "pick.json", {}) or {}
        if str(m.get("kind") or "") == "spotlight" and pick.get("photo") and Path(pick["photo"]).exists():
            out.append({"k": k, "file": f"spot_{k:02d}.mp4", "subject": str(m.get("subject") or ""),
                        "words": str(m.get("words") or ""), "photo": pick["photo"], "box": pick.get("box"),
                        "source": f'{pick.get("source", "")} "{pick.get("title", "")}"'})
    return out


def photo_face(photo: str, box=None, min_h: float = 0.08, frontal_only: bool = False):
    """The subject's face in a picked photo: the biggest face inside its subject box when it is THE face there —
    min_h of the box's height and 1.6x any other (Yeltsin bowed over bread and salt is not found, and the bystanders
    behind him are alike in size: no face, not a stranger); None otherwise."""
    import faceid
    im = faceid._read(photo)
    if im is None:
        return None
    if box and len(box) == 4:
        h, w = im.shape[:2]
        x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in box]
        pad = 0.05
        im = im[int(max(0, y0 - pad) * h):int(min(1, y1 + pad) * h), int(max(0, x0 - pad) * w):int(min(1, x1 + pad) * w)]
    fs = faces_in(im) if im is not None and im.size else []
    if not fs or fs[0][1] < min_h or (frontal_only and not fs[0][3]) or (len(fs) > 1 and fs[0][1] < 1.6 * fs[1][1]):
        return None
    return fs[0][0]


class People:
    """The film's named people and their reference faces, built lazily (a name nobody's words reach costs nothing)."""

    def __init__(self, job: Path, topic: str = "", log=print, wiki: bool = True):
        self.job, self.topic, self.log, self.wiki = Path(job), topic, log, wiki
        self.spots = spot_photos(job) if available() else []
        self._refs = {}

    def refs(self, name: str) -> list:
        """[(feature, "wiki" | "photofx", where)] for `name`."""
        if name in self._refs:
            return self._refs[name]
        got = []
        ref = wiki_reference(name, self.topic, self.log) if self.wiki else {}
        if ref:
            f = photo_face(ref["path"], min_h=0.08)
            if f is not None:
                got.append((f, "wiki", ref.get("title") or ""))
        if not got:
            for s in self.spots:
                if s["subject"] and _same(s["subject"], name):
                    f = photo_face(s["photo"], s.get("box"), frontal_only=True)
                    if f is not None:
                        got.append((f, "photofx", s["file"]))
        self._refs[name] = got
        return got


def _best(feat, refs: dict) -> tuple:
    """(cosine, name) of a face against the closest reference of `refs` {name: [(feature, kind, where)]}."""
    b_, w_ = -1.0, ""
    for n, rs in refs.items():
        for rf, _kind, _w in rs:
            c = cosine(rf, feat)
            if c > b_:
                b_, w_ = c, n
    return b_, w_


def check(faces: list, names: list, people: People, others: list = ()) -> dict:
    """{"status", "sim", "who", "faces"} for the faces of one shot under words naming `names` (see the module doc).
    A stranger is called only for the ONE person a shot is about — the lead face: LEAD tall, 1.6x the next, sharp and
    FRONTAL, in at least two of a clip's frames (bodyguards around a car or a hall of delegates under a sentence about
    Kim are the right picture: NK test 10-14, three crowd shots measured 0.10-0.28). A lead face that is another of the
    film's people (`others`: Trump at the Hanoi podium under a sentence about Kim's trip) is "other" — the eyes decide."""
    big = [f for f in faces if f[1] >= SEEN]
    if not names:
        return {"status": "nonames", "sim": None, "who": "", "faces": len(big)}
    if not big:
        return {"status": "noface", "sim": None, "who": "", "faces": 0}
    refs = {n: people.refs(n) for n in names}
    refs = {n: r for n, r in refs.items() if r}
    if not refs:
        return {"status": "noref", "sim": None, "who": "", "faces": len(big)}
    sims = [_best(f[0], refs) for f in big]
    k_best = max(range(len(big)), key=lambda k: sims[k][0])
    best, who = sims[k_best]
    strong = len(refs) == len(names) and all(any(k == "wiki" for _f, k, _w in rs) for rs in refs.values())
    frames = {}
    for k, f in enumerate(big):
        frames.setdefault(f[3] if len(f) > 3 else 0, []).append(k)
    lead = []
    for ks in frames.values():
        ks = sorted(ks, key=lambda k: -big[k][1])
        h2 = big[ks[1]][1] if len(ks) > 1 else 0.0
        f0 = big[ks[0]]
        if f0[1] >= LEAD and f0[1] >= 1.6 * h2 and f0[2] >= CLEAR and (len(f0) < 5 or f0[4]):
            lead.append(ks[0])
    crowd = len(big) > 3 * max(1, len(frames)) or max(len(v) for v in frames.values()) > 3
    need = VERIFIED_CROWD if crowd else VERIFIED
    out = {"sim": round(best, 3), "who": who, "faces": len(big), "lead": len(lead), "ref": "wiki" if strong else "weak"}
    if best >= need:
        return dict(out, status="verified")
    lead_low = lead and all(sims[k][0] < MISMATCH for k in lead)
    if lead_low and others:
        orefs = {n: r for n, r in ((n, people.refs(n)) for n in others if n not in refs) if r}
        o_sim, o_who = max((_best(big[k][0], orefs) for k in lead), default=(-1.0, ""))
        if o_sim >= VERIFIED:
            return dict(out, status="other", other=o_who, other_sim=round(o_sim, 3))
    if strong and lead_low and len(lead) >= (1 if len(frames) == 1 else 2):
        return dict(out, status="mismatch")
    if lead and max(sims[k][0] for k in lead) < need:
        return dict(out, status="borderline")          # the one person the shot is about, not measured as the name
    return dict(out, status="crowd")                   # faces, none of them the one person the shot is about


def check_spots(people: People) -> dict:
    """{spot file: check()} — each PHOTO FX spotlight's own photo against its subject's Wikipedia face. Only a big,
    frontal face in the subject box can call a spotlight wrong (its own photo is the weak reference)."""
    out = {}
    for s in people.spots:
        if not s["subject"] or " " not in s["subject"].strip():
            continue
        f = photo_face(s["photo"], s.get("box"), frontal_only=True)
        if f is None:
            out[s["file"]] = {"status": "noface", "sim": None, "who": s["subject"]}
            continue
        ref = wiki_reference(s["subject"], people.topic, people.log) if people.wiki else {}
        rf = photo_face(ref["path"], min_h=0.08) if ref else None
        if rf is None:
            out[s["file"]] = {"status": "noref", "sim": None, "who": s["subject"]}
            continue
        c = cosine(rf, f)
        out[s["file"]] = {"status": "verified" if c >= VERIFIED else ("mismatch" if c < MISMATCH else "borderline"),
                          "sim": round(c, 3), "who": s["subject"], "ref": ref.get("title"), "photo": s["photo"]}
    return out


def caption_clash(subject: str, caption: str, everyone: list) -> str:
    """The film person a picked photo's caption names INSTEAD of its subject ("" = none): "Image: North Korean leader
    Kim Jong-il" picked for Kim Yo Jong (c811fb, 10-14). Token-exact (youtube.same_person calls those two one man)."""
    cap = set(_toks(caption))
    subj = set(_toks(subject))
    if not cap or len(subj) < 2 or subj <= cap:
        return ""
    for n in everyone:
        t = set(_toks(n))
        if len(t) >= 2 and t <= cap and t != subj:
            return n
    return ""
