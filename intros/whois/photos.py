"""intros/whois/photos.py — three real photos of the person for the WHO IS windows and the dive.

Sources, in order: Wikimedia Commons (the person's category + a search; free licences with their credit lines, big
originals), then Frontier's Bing route (photofx.bing_photos, through Chromium) when Commons has fewer than three good
ones. Every candidate goes through faceid (YuNet + SFace, ~/.frontier/models): the person is the face that recurs in
the most pictures (a sibling or a leader beside them recurs less), then each picture is scored by the size and
sharpness of THAT face. The best one becomes the middle window and the dive; two different others the side windows.

    python3 -m intros.whois.photos "Kim Yo Jong" --work /tmp/kyj [--alias "Kim Yo-jong"]

Returns / writes work/photos.json: {"picks": [left, middle, right] each {"file", "face": [x, y, w, h], "credit",
"licence", "url", "title"}, "windows": [3 crops], "dive": [3 placements]} — the crops follow the reference: windows
are 3:4 head-and-shoulders (head ≈ 30 % of the height), the dive frames the middle face with the head at ≈ 42 % of
the frame height and the side photos adjacent.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "Frontier/6 (documentary intro; contact aspreklady@gmail.com)"}
W, H = 1920, 1080
MIN_FACE = 110            # px — a face smaller than this in the original is too soft for a window
GOOD_FACE = 150           # px — below this many good faces the Bing route is asked too
_last = [0.0]


def _get(params: dict, tries: int = 5) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    for k in range(tries):
        wait = 1.1 - (time.time() - _last[0])                 # Commons answers 429 to bursts: one call per ~1 s
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:                                # noqa: BLE001
            if "429" in str(e):
                time.sleep(6 + 6 * k)
            else:
                time.sleep(1 + k)
    return {}


def _strip(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html or "").strip()


def _rows(d: dict) -> list:
    out = []
    for p in (d.get("query") or {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        mime = ii.get("mime") or ""
        if not mime.startswith("image/") or mime.endswith(("svg+xml", "gif", "tiff")):
            continue
        out.append({"title": p.get("title", ""), "w": ii.get("width") or 0, "h": ii.get("height") or 0,
                    "url": ii.get("url"), "thumb": ii.get("thumburl"),
                    "licence": _strip((md.get("LicenseShortName") or {}).get("value")),
                    "artist": _strip((md.get("Artist") or {}).get("value"))[:120],
                    "credit": _strip((md.get("Credit") or {}).get("value"))[:160]})
    return out


def commons(who: str, aliases: list, n: int = 24) -> list:
    """Candidates from the person's Commons categories and a file search, biggest first."""
    prop = {"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 3200}
    rows, seen = [], set()
    names = [who] + [a for a in (aliases or []) if a and a != who]
    for nm in names:
        for cat in (f"Category:{nm}", f"Category:{nm.replace(' ', '-', 1)}" if " " in nm else None):
            if not cat:
                continue
            d = _get(dict({"action": "query", "format": "json", "generator": "categorymembers", "gcmtitle": cat,
                           "gcmtype": "file", "gcmlimit": 100}, **prop))
            rows += _rows(d)
            # one level of sub-categories (e.g. "Kim Yo-jong and Mike Pompeo")
            sub = _get({"action": "query", "format": "json", "list": "categorymembers", "cmtitle": cat,
                        "cmtype": "subcat", "cmlimit": 20})
            for c in ((sub.get("query") or {}).get("categorymembers") or [])[:6]:
                rows += _rows(_get(dict({"action": "query", "format": "json", "generator": "categorymembers",
                                         "gcmtitle": c["title"], "gcmtype": "file", "gcmlimit": 50}, **prop)))
        rows += _rows(_get(dict({"action": "query", "format": "json", "generator": "search", "gsrsearch": f'"{nm}"',
                                 "gsrnamespace": 6, "gsrlimit": 30}, **prop)))
    out = []
    for r in sorted(rows, key=lambda r: -(r["w"] * r["h"])):
        if r["title"] in seen or min(r["w"], r["h"]) < 500:
            continue
        if re.search(r"signature|logo|map|flag|coat of arms|stamp|diagram", r["title"], re.I):
            continue
        seen.add(r["title"])
        out.append(r)
    return out[:n]


def _download(row: dict, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9]+", "_", row["title"].split(":", 1)[-1])[:80] + ".jpg"
    dest = folder / name
    if dest.exists() and dest.stat().st_size > 10000:
        return dest
    url = row.get("thumb") or row["url"]
    for k in range(4):
        wait = 1.1 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                data = r.read()
            dest.write_bytes(data)
            return dest
        except Exception as e:                                # noqa: BLE001
            time.sleep(6 + 6 * k if "429" in str(e) else 1 + k)
    return None


# ── faces ───────────────────────────────────────────────────────────────────────────────────────
def _faces(path: Path) -> list:
    import faceid
    try:
        return faceid.faces(path)
    except Exception:                                         # noqa: BLE001
        return []


def _sharp(path: Path, box) -> float:
    """Laplacian variance of the face area (a soft or tiny face scores low)."""
    import cv2
    im = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if im is None:
        return 0.0
    x, y, w, h = [int(v) for v in box]
    reg = im[max(0, y):y + h, max(0, x):x + w]
    if reg.size == 0:
        return 0.0
    reg = cv2.resize(reg, (160, int(160 * reg.shape[0] / max(1, reg.shape[1]))))
    return float(cv2.Laplacian(reg, cv2.CV_64F).var())


def _cos(a, b) -> float:
    a, b = a.ravel(), b.ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def identify(cands: list, log=print) -> list:
    """cands = [{"file", ...}] → the same list with "face" (the person's face box) where the person was found.
    The person = the identity that appears in the most pictures (SFace cosine ≥ 0.42 counts as the same face)."""
    allf = []
    for i, c in enumerate(cands):
        for feat, box, sc in _faces(Path(c["file"])):
            if box[3] >= 40:
                allf.append((i, feat, box))
    if not allf:
        return []
    best, best_n = None, 0
    for _, f, _ in allf:
        n = len({i for i, g, _ in allf if _cos(f, g) >= 0.42})
        if n > best_n:
            best, best_n = f, n
    # the centroid of that identity, then each picture's best match
    members = [g for _, g, _ in allf if _cos(best, g) >= 0.42]
    cen = np.mean([m.ravel() for m in members], axis=0)
    out = []
    for i, c in enumerate(cands):
        mine = [(_cos(cen, g), b) for j, g, b in allf if j == i]
        mine = [m for m in mine if m[0] >= 0.40]
        if mine:
            sim, box = max(mine, key=lambda m: (m[0] > 0.5, m[1][2] * m[1][3]))
            feat = next(g for j, g, b in allf if j == i and b == box)
            out.append(dict(c, face=[int(v) for v in box], sim=round(sim, 3), _feat=feat))
    log(f"  whois photos: the person is in {len(out)} of {len(cands)} pictures (identity seen {best_n}×)")
    return out


def _phash(path: Path) -> int:
    from PIL import Image
    im = Image.open(path).convert("L").resize((9, 8))
    a = np.asarray(im, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def _base_title(t: str) -> str:
    t = re.sub(r"\((cropped|crop)[^)]*\)", "", (t or "").split(":", 1)[-1], flags=re.I)
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"\.(jpe?g|png|webp|tiff?)$", "", t.strip(), flags=re.I).lower())


def _face_patch(c: dict):
    import cv2
    im = cv2.imdecode(np.fromfile(str(c["file"]), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    x, y, w, h = c["face"]
    reg = im[max(0, y):y + h, max(0, x):x + w]
    reg = cv2.resize(reg, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
    return (reg - reg.mean()) / (reg.std() + 1e-6)


def _outfit(c: dict):
    """Mean colour (Lab) of the clothes under the face — two picks in the same outfit are one event: skip the second."""
    import cv2
    im = cv2.imdecode(np.fromfile(str(c["file"]), dtype=np.uint8), cv2.IMREAD_COLOR)
    x, y, w, h = c["face"]
    reg = im[int(y + h * 1.25):int(y + h * 2.4), max(0, int(x - w * 0.2)):int(x + w * 1.2)]
    if reg.size == 0:
        return None
    lab = cv2.cvtColor(reg, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    return lab.mean(0)


def _same_event(a: dict, b: dict) -> bool:
    oa, ob = a.get("_outfit"), b.get("_outfit")
    return oa is not None and ob is not None and float(np.linalg.norm(oa - ob)) < 14


def _same_photo(a: dict, b: dict) -> bool:
    """Two files of one photograph (an original and its "(cropped)" copy, a resized repost)."""
    if _base_title(a.get("title")) and _base_title(a.get("title")) == _base_title(b.get("title")):
        return True
    if _cos(a["_feat"], b["_feat"]) >= 0.92:
        return True
    return float((_face_patch(a) * _face_patch(b)).mean()) >= 0.90


def pick(found: list) -> list:
    """Three pictures [left, middle, right]: the middle = the biggest sharp face WITH room around it (the dive needs the
    photo to run past the face on both sides); the sides = the next best. A second copy of the same photograph (Commons
    keeps "(cropped)" versions next to the original) is dropped: its face feature is nearly identical (cos ≥ 0.92)."""
    from PIL import Image
    for c in found:
        x, y, w, h = c["face"]
        iw, ih = Image.open(c["file"]).size
        c["room"] = min(1.0, iw / (w * 4.5)) * min(1.0, ih / (h * 3.2))
        c["score"] = (min(h, 520) / 520 + 0.25 * min(1.0, _sharp(Path(c["file"]), c["face"]) / 300)
                      + 0.3 * c.get("sim", 0) + 0.45 * c["room"])
    ok = [c for c in found if c["face"][3] >= GOOD_FACE]
    if len(ok) < 3:
        ok = [c for c in found if c["face"][3] >= MIN_FACE] or found
    # one file per photograph: of an original and its "(cropped)" copies keep the one with room around the face
    ok.sort(key=lambda c: (-(c["room"] >= 0.8), -c["face"][3]))
    uniq = []
    for c in ok:
        if not any(_same_photo(c, d) for d in uniq):
            uniq.append(c)
    ok = sorted(uniq, key=lambda c: -c["score"])
    for c in ok:
        c["_outfit"] = _outfit(c)
    chosen = []
    for strict in (True, False):                               # different outfits (events) first, then anything
        for c in ok:
            if c in chosen or any(_same_photo(c, d) or (strict and _same_event(c, d)) for d in chosen):
                continue
            chosen.append(c)
            if len(chosen) == 3:
                break
        if len(chosen) == 3:
            break
    for c in chosen:
        c["_h"] = _phash(Path(c["file"]))
    if len(chosen) < 3:
        return []
    # the dive photo: the best one that has room around the face
    mid = max(chosen, key=lambda c: (c["room"] >= 0.8, c["score"]))
    rest = [c for c in chosen if c is not mid]
    return [rest[0], mid, rest[1]]


def _unused_pick_tail(ok, chosen):
    for c in ok:
        if any(_same_photo(c, d) for d in chosen):
            continue
        hsh = _phash(Path(c["file"]))
        if any(bin(hsh ^ d["_h"]).count("1") <= 10 for d in chosen):
            continue
        c["_h"] = hsh
        chosen.append(c)
        if len(chosen) == 3:
            break
    if len(chosen) < 3:
        return []
    # the dive photo: the best one that has room around the face
    mid = max(chosen, key=lambda c: (c["room"] >= 0.8, c["score"]))
    rest = [c for c in chosen if c is not mid]
    return [rest[0], mid, rest[1]]


# ── crops ───────────────────────────────────────────────────────────────────────────────────────
def window_crop(c: dict, size) -> list:
    """3:4 head-and-shoulders crop: head ≈ 30 % of the crop height, the face centre a third from the top."""
    iw, ih = size
    x, y, w, h = c["face"]
    head = h * 1.35
    ch = min(ih, head / 0.36)
    cw = min(iw, ch * 0.75)
    ch = cw / 0.75
    cx, cy = x + w / 2, y + h * 0.45
    x0 = min(max(0, cx - cw / 2), iw - cw)
    y0 = min(max(0, cy - ch * 0.33), ih - ch)
    return [int(x0), int(y0), int(x0 + cw), int(y0 + ch)]


def dive_place(c: dict, size, slot: int) -> dict:
    """The dive (S4): middle photo with the head at ≈ 42 % of the frame height, face at (0.45 W, 0.38 H), spanning
    0.26–0.71 W; side photos adjacent, a little bigger (closer to the camera, they stay out of focus)."""
    iw, ih = size
    x, y, w, h = c["face"]
    head = h * 1.35
    fx, fy = x + w / 2, y + h * 0.45
    if slot == 1:
        sc = 0.42 * H / head
        at = (0.45 * W, 0.38 * H)
        x0 = fx - (at[0] - 0.26 * W) / sc
        x1 = x0 + 0.45 * W / sc
    elif slot == 0:
        sc = 0.44 * H / head
        at = (0.12 * W, 0.36 * H)
        x1 = fx + (0.26 * W - at[0]) / sc
        x0 = x1 - 0.30 * W / sc
    else:
        sc = 0.44 * H / head
        at = (0.81 * W, 0.37 * H)
        x0 = fx - (at[0] - 0.71 * W) / sc
        x1 = x0 + 0.30 * W / sc
    if x1 - x0 > iw:                                          # a narrow photo: scale up until it fills its span
        k = (x1 - x0) / iw
        sc *= k
        span = (0.45 if slot == 1 else 0.30) * W / sc
        x0 = fx - (at[0] - (0.26 if slot == 1 else (0.71 if slot == 2 else 0.26 - 0.30)) * W) / sc if slot != 0 else \
            fx + (0.26 * W - at[0]) / sc - span
        x1 = x0 + span
    x0, x1 = max(0, int(x0)), min(iw, int(x1))
    return {"file": c["file"], "crop": [x0, 0, x1, ih], "face": [fx, fy], "scale": round(sc, 4),
            "at": [round(at[0], 1), round(at[1], 1)]}


def find(who: str, work: Path, aliases: list = None, log=print, bing: bool = True) -> dict:
    """The three photos + their crops; cached in work/photos.json."""
    from PIL import Image
    work = Path(work)
    cache = work / "photos.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text())
        except ValueError:
            pass
    folder = work / "photos"
    rows = commons(who, aliases or [])
    log(f"  whois photos: {len(rows)} Commons candidates for {who!r}")
    cands = []
    for r in rows:
        p = _download(r, folder)
        if p:
            cands.append(dict(r, file=str(p), source="commons"))
    found = identify(cands, log)
    if len([c for c in found if c["face"][3] >= GOOD_FACE]) < 3 and bing:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            import photofx
            got = photofx.bing_photos([f"{who}", f"{who} photo", f"{who} portrait"], folder / "bing", n=16, log=log)
            more = [{"file": str(p), "title": (c.get("title") or c.get("source") or "")[:120], "url": c.get("url"),
                     "licence": "unknown (web)", "credit": c.get("source") or "", "source": "bing"} for c, p in got]
            found = identify(cands + more, log)
        except Exception as e:                                # noqa: BLE001
            log(f"  whois photos: Bing route failed — {str(e)[:100]}")
    picks = pick(found)
    if not picks:
        raise RuntimeError(f"fewer than three usable photos of {who}")
    sizes = [Image.open(c["file"]).size for c in picks]
    out = {"picks": [{k: c.get(k) for k in ("file", "face", "sim", "room", "title", "url", "licence", "artist", "credit", "source")}
                     for c in picks],
           "windows": [{"file": c["file"], "crop": window_crop(c, s)} for c, s in zip(picks, sizes)],
           "dive": [dive_place(c, s, k) for k, (c, s) in enumerate(zip(picks, sizes))]}
    cache.write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    who = args[0]
    work = Path(args[args.index("--work") + 1]) if "--work" in args else Path("/tmp/whois_photos")
    aliases = [args[i + 1] for i, a in enumerate(args) if a == "--alias"]
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    print(json.dumps(find(who, work, aliases, bing="--no-bing" not in args), indent=1))
