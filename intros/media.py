"""intros/media.py — fill a preset's media slots from a FINISHED Frontier job (integration path; the samples pass
hand-picked public-domain media instead).

    media = from_job(job, plan)      # raises MediaMissing -> the integrator keeps the v5 opening

Pictures come from the job's own picture timeline (job/plan.json: [kind, path, flag, seconds] in order — the footage
and stills the v5 engine already matched to the narration of the opening), never from a new download, so every
"never repeat footage" and "footage matches narration" guarantee of the director carries over. A still for a kit
scene is a frame grab of the clip that sat under the same words. Places resolve through the bundled Natural Earth
gazetteer (geo.py); numbers come from the narration itself (and plan.validate checks them against job/facts.md).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import geo
from .render import frame_of

NUMS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
        "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
        "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALE = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12}


class MediaMissing(RuntimeError):
    pass


def number_in(text: str) -> tuple:
    """(formatted number, unit words) of the LARGEST number in a sentence (the stake): ('6,000,000', 'PAGES OF GOVERNMENT')."""
    toks = re.findall(r"[\w$%.,'-]+", text)
    found = []
    j = 0
    while j < len(toks):
        try:
            num, unit, k = _number_at(toks, j)
        except ValueError:
            j += 1
            continue
        found.append((float(re.sub(r"[^\d.]", "", num) or 0), num, unit))
        j = k
    if not found:
        raise MediaMissing(f"no number in {text!r}")
    best = max(found, key=lambda f: f[0])
    return best[1], best[2]


def _number_at(toks: list, j: int) -> tuple:
    """(formatted number, unit words, index after it) for a number starting at toks[j]; ValueError if none."""
    w = toks[j].lower().strip(",.")
    if re.fullmatch(r"\$?\d[\d,]*(\.\d+)?%?", w):
        return w.upper(), " ".join(toks[j + 1:j + 4]).upper().strip(",."), j + 1
    if w in NUMS:
        total, cur, k = 0, 0, j
        while k < len(toks):
            x = toks[k].lower().strip(",.")
            if x in NUMS:
                cur += NUMS[x]
            elif x == "hundred":
                cur = max(cur, 1) * 100
            elif x in SCALE:
                total += max(cur, 1) * SCALE[x]
                cur = 0
            elif x != "and":
                break
            k += 1
        return f"{total + cur:,}", " ".join(toks[k:k + 3]).upper().strip(",."), k
    raise ValueError("no number here")


# places a documentary names that Natural Earth's gazetteer lacks -> the admin-1 / country shape drawn for them
ALIASES = {"langley": "Virginia", "the pentagon": "Virginia", "pentagon": "Virginia", "arlington": "Virginia",
           "los alamos": "New Mexico", "roswell": "New Mexico", "area 51": "Nevada", "chernobyl": "Ukraine",
           "pripyat": "Ukraine", "dealey plaza": "Texas", "cape canaveral": "Florida", "houston": "Texas",
           "bletchley park": "United Kingdom", "pearl harbor": "Hawaii", "guantanamo": "Cuba", "sentosa": "Singapore"}


def place_of(sentence: str) -> dict:
    """A roll-call item from a 1-4 word sentence: country / admin-1 shape, or a city drawn as its admin-1."""
    name = re.sub(r"[^\w\s'-]", "", sentence).strip()
    bare = re.sub(r"^the\s+", "", name, flags=re.I)        # s5_intro_b 10-14: "The Philippines" -> Philippines shape
    if bare != name and bare.lower() not in ALIASES:
        try:
            geo.find_id(bare)
            return {"place": bare, "name": name, "sub": ""}
        except KeyError:
            pass
    if name.lower() in ALIASES:
        return {"place": ALIASES[name.lower()], "name": name, "sub": ALIASES[name.lower()]}
    try:
        geo.find_id(name)
        return {"place": name, "name": name, "sub": ""}
    except KeyError:
        pass
    g = geo._gaz()
    c = next((c for c in g["cities"] if c["name"].lower() == name.lower()), None)
    if c and c.get("adm1"):
        try:
            geo.find_id(c["adm1"])
            return {"place": c["adm1"], "name": name, "sub": f"{c['adm1']}, {c['country']}"}
        except KeyError:
            pass
    raise MediaMissing(f"place {name!r} has no shape in the gazetteer")


def _timeline(job: Path) -> list:
    rows = json.loads((job / "plan.json").read_text(encoding="utf-8"))
    out, t = [], 0.0
    for r in rows:
        kind, path, dur = r[0], str(r[1]), float(r[3] if len(r) > 3 else 4.0)
        is_img = path.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
        if kind in ("video", "clip", "footage") or (not is_img and kind not in ("motion", "graphic", "kit", "map")):
            out.append({"kind": "clip", "src": path, "t0": t, "t1": t + dur})
        elif is_img:
            out.append({"kind": "still", "src": path, "t0": t, "t1": t + dur})
        t += dur                                   # designed graphics (motion rows) are never re-used as pictures
    return [o for o in out if Path(o["src"]).exists()]


_DUR = {}


def _dur(path) -> float:
    """Seconds of a media file (ffprobe, cached); 0 when unreadable."""
    path = str(path)
    if path not in _DUR:
        import subprocess
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True)
        try:
            _DUR[path] = float(r.stdout.strip() or 0)
        except ValueError:
            _DUR[path] = 0.0
    return _DUR[path]


class _Pool:
    """The job's opening pictures; every request takes the unused picture that sat CLOSEST to the slot's words, so the
    intro keeps v5's narration match (footage must match narration) and never uses one picture twice."""

    def __init__(self, job: Path, until: float):
        self.items = [o for o in _timeline(job) if o["t0"] < until + 15.0]
        self.used = set()
        self.job = job

    def _take(self, t: float, kinds: tuple) -> dict:
        cand = [(abs(0.5 * (o["t0"] + o["t1"]) - t) - (5.0 if o["t0"] <= t <= o["t1"] else 0.0), k)
                for k, o in enumerate(self.items) if k not in self.used and o["kind"] in kinds]
        if not cand:
            raise MediaMissing(f"the opening has no unused {'/'.join(kinds)} near {t:.1f} s")
        k = min(cand)[1]
        self.used.add(k)
        return self.items[k]

    def clip(self, t: float = 0.0, need: float = 0.0) -> dict:
        """need > 0 (s5_intro_b 10-14): the clip must hold the window it fills — a 2.5-s cut under a 5-s slot
        truncated the intro (frame-count guard -> v5 opening). Too-short clips are skipped; when no clip is left the
        slot gets a still (seg_media pushes it), so a stills-heavy history opening still fills P6's proof/kinetic."""
        short = set()
        if need > 0:
            short = {k for k, o in enumerate(self.items)
                     if o["kind"] == "clip" and k not in self.used and _dur(o["src"]) < need + 0.35}
        self.used |= short
        try:
            o = self._take(t, ("clip",))
        except MediaMissing:
            if need <= 0:
                raise
            o = None
        finally:
            self.used -= short
        if o is None:
            return {"src": str(self.still(t)), "ss": 0.0}
        return {"src": o["src"], "ss": 0.3}

    def still(self, t: float = 0.0) -> Path:
        try:
            o = self._take(t, ("still",))
        except MediaMissing:
            o = self._take(t, ("clip",))
        if o["kind"] == "still":
            return Path(o["src"])
        out = self.job / "intro_media" / f"grab_{len(self.used):02d}.jpg"
        out.parent.mkdir(exist_ok=True)
        return frame_of(o["src"], 1.0, out)


def _shown_after(job: Path, until: float) -> set:
    """File names of the pictures/scenes the body shows from `until` on (job/plan.json): never re-used in the intro."""
    out, t = set(), 0.0
    for r in json.loads((job / "plan.json").read_text(encoding="utf-8")):
        if t >= until - 0.5:
            out.add(Path(str(r[1])).name)
        t += float(r[3] if len(r) > 3 else 4.0)
    return out


def _p8_spot(job: Path, name: str, until: float):
    """s4_intro_a 10-14: the photo photofx picked for a spotlight on the NAMED subject (its caption matched the name)."""
    f = job / "photofx" / "moments.json"
    toks = [w.lower() for w in re.findall(r"\w+", name or "") if len(w) > 3]
    if not toks or not f.exists():
        return None
    later = _shown_after(job, until)
    moms = json.loads(f.read_text(encoding="utf-8"))
    ks = [k for k, mo in enumerate(moms) if mo.get("kind") == "spotlight"
          and any(t in str(mo.get("subject") or mo.get("words") or "").lower() for t in toks)]
    # a photo photofx found and checked for this name in an earlier pass, then left off the timeline (moments.json
    # rewritten): its pick.json still names the person in its search
    for d in sorted((job / "photofx").glob("m[0-9][0-9]")):
        k = int(d.name[1:])
        try:
            q = json.loads((d / "pick.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if k not in ks and sum(t in (str(q.get("query") or "") + " " + str(q.get("title") or "")).lower() for t in toks) >= 2:
            ks.append(k)
    for k in ks:
        if f"spot_{k:02d}.mp4" in later:
            continue
        try:
            pick = json.loads((job / "photofx" / f"m{k:02d}" / "pick.json").read_text(encoding="utf-8"))
            ph = Path(pick["photo"])
        except (OSError, ValueError, KeyError):
            continue
        if not ph.exists():
            continue
        b = pick.get("box")                              # the subject's box photofx found: a wide photo (a whole
        if isinstance(b, list) and len(b) == 4 and (b[2] - b[0]) < 0.6:    # ID card, a group) -> the subject's print
            from PIL import Image
            im = Image.open(ph).convert("RGB")
            out = job / "intro_media" / f"print_{k:02d}.jpg"
            out.parent.mkdir(exist_ok=True)
            im.crop((int(b[0] * im.width), int(b[1] * im.height), int(b[2] * im.width), int(b[3] * im.height))).save(out, quality=92)
            return out
        return ph
    return None


def _p8_footage(job: Path, plan: dict, until: float, skip_lines: str = ""):
    """s4_intro_a 10-14: P8's footage stills. The candidates are the clips the footage watcher downloaded for the
    hook's sentences (youtube/clips.json: path, line, t) + the v5 timeline's clips, minus anything the body shows after
    the intro. take(slot) = a frame grab (clip middle) of the unused clip whose matched line lies inside that slot's
    words, else the unused one planned nearest the slot's middle. The v5 timeline alone had too few pictures: under a
    designed cold open the edit plan places 2-3 long rows (render 2: two clips for four P8 pictures).
    Render 3: two cuts of ONE YouTube video (yt_001_50 / yt_001_51: the same Lisbon street) became the prop and the room
    -> a taken clip retires every candidate of the same footage stem; clips matched to `skip_lines` (the S1 sentence,
    when photofx's checked photo is the print: portraits / name cards of the same man) are not used."""
    later, cands = _shown_after(job, until), []
    f = job / "youtube" / "clips.json"
    if f.exists():
        for c in json.loads(f.read_text(encoding="utf-8")):
            pth = Path(str(c.get("path") or ""))
            if pth.exists() and pth.name not in later:
                cands.append({"src": pth, "line": str(c.get("line") or ""), "t": float(c.get("t") or 0.0)})
    seen = {c["src"].name for c in cands}
    for o in _timeline(job):
        if o["kind"] == "clip" and Path(o["src"]).name not in seen | later:
            cands.append({"src": Path(o["src"]), "line": "", "t": o["t0"]})
    norm = lambda x: re.sub(r"[^a-z0-9 ]+", "", x.lower())
    stem = lambda pth: re.sub(r"_\d+$", "", Path(pth).stem)          # yt_001_50 / yt_001_51 -> yt_001
    used = set()
    if skip_lines:
        gone = {stem(c["src"]) for c in cands if c["line"] and norm(c["line"])[:40] in norm(skip_lines)}
        used |= {k for k, c in enumerate(cands) if stem(c["src"]) in gone}
    grabs = []

    def take(slot: str) -> Path:
        s = _slot(plan, slot) or {}
        text, mid = norm(s.get("text") or ""), 0.5 * (float(s.get("t") or 0.0) + float(s.get("t_end") or 0.0))
        free = [k for k in range(len(cands)) if k not in used]
        if not free:
            raise MediaMissing(f"no unused clip left for P8 slot {slot}")
        hit = [k for k in free if cands[k]["line"] and norm(cands[k]["line"])[:40] in text]
        k = hit[0] if hit else min(free, key=lambda k: abs(cands[k]["t"] - mid))
        used.update(j for j, c in enumerate(cands) if stem(c["src"]) == stem(cands[k]["src"]))
        d = _dur(cands[k]["src"])
        take.src, take.dur = cands[k]["src"], d
        grabs.append(k)
        out = job / "intro_media" / f"p8_{len(grabs):02d}_{slot}.jpg"
        out.parent.mkdir(exist_ok=True)
        return frame_of(cands[k]["src"], max(0.3, min(0.5 * d, d - 0.3)) if d > 0.6 else 0.0, out)
    return take


def _p8_page(job: Path, until: float, t_doc: float):
    """s4_intro_a 10-14: a real page headlines.py captured (cap_NN: the claim's first line boxed; press_NN: an old
    paper's article area, framed, not highlighted) that the body does not show again; the one nearest the doc slot."""
    d = job / "headlines"
    if not (d / "moments.json").exists():
        return None
    later, cands = _shown_after(job, until), []
    for k, mo in enumerate(json.loads((d / "moments.json").read_text(encoding="utf-8"))):
        if {f"headline_{k:02d}.mp4", f"press_{k:02d}.mp4"} & later:
            continue
        cj, pj = d / f"cap_{k:02d}.json", d / f"press_{k:02d}" / "press.json"
        try:
            if cj.exists() and (d / f"cap_{k:02d}.jpg").exists():
                c = json.loads(cj.read_text(encoding="utf-8"))
                ln = (c.get("lines") or [None])[0]
                if not c.get("ok", True) or not ln:
                    continue
                w_, h_ = float(c["img_w"]), float(c["img_h"])
                box, aspect = [ln["x"] / w_, ln["y"] / h_, ln["w"] / w_, ln["h"] / h_], w_ / h_
                page = {"img": d / f"cap_{k:02d}.jpg", "credit": " · ".join(x for x in (str(c.get("outlet") or c.get("site") or ""),
                                                                                       str(c.get("date") or "")[:10]) if x)}
            elif pj.exists():
                p = json.loads(pj.read_text(encoding="utf-8"))
                x0, y0, x1, y1 = p["box"]
                box, aspect = [x0, y0, x1 - x0, y1 - y0], float(p["size"][0]) / float(p["size"][1])
                page = {"img": Path(p["photo"]), "highlight": False,
                        "credit": ", ".join(x for x in (str(p.get("paper") or ""), str(p.get("date") or "")) if x)}
            else:
                continue
        except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
            continue
        if not Path(page["img"]).exists():
            continue
        page["box"] = box                                   # the card window is 0.54 W: the boxed line must fit in it
        page["zoom"] = max(0.6, min(1.75, 0.86 / max(0.05, box[2] * aspect)))
        cands.append((abs(float(mo.get("at_s") or 0.0) - t_doc), k, page))
    return min(cands, key=lambda c: (c[0], c[1]))[2] if cands else None


def _slot(plan, name):
    return next((s for s in plan["slots"] if s["slot"] == name), None)


_P6_STOP = set("that this with from into over under ever what when they their there were have been only about".split())


def _p6_words(text: str) -> set:
    out = set()
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        if len(w) >= 4 and w not in _P6_STOP:
            out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def _caps(text: str) -> list:
    """Capitalised words of a sentence except its first word ('A Spanish fleet ... Manila Bay' -> Spanish, Manila, Bay)."""
    return [m.group(0) for m in re.finditer(r"[A-Z][\w'-]+", text or "") if m.start() > 0]


def _p6_card(place: str, out: Path, size: tuple = (1920, 480)) -> Path:
    """P6 strip band for one named place drawn from the roll-call's own shape (own graphic, B&W in the kit: a callback
    with a visible state change, not a repeat) — the pipeline has no photo OF Cuba / Guam for the 3-strip card."""
    from PIL import Image, ImageDraw
    g = geo.shape(place)
    W_, H_ = size
    im = Image.new("RGB", (W_, H_), (44, 46, 48))
    d = ImageDraw.Draw(im)
    k = (W_ * 0.30) / max(g["span"], 1.6 if H_ < 600 else 3.5)   # a city (Manila) keeps its coast in view
    lat_c = -g["cy"]
    half = 0.5 * W_ / k
    pts = lambda r: [((r[i] - g["cx"]) * k + W_ * 0.62, (r[i + 1] - g["cy"]) * k + H_ * 0.5) for i in range(0, len(r) - 1, 2)]
    for r in geo.context((g["cx"] - half, lat_c - half, g["cx"] + half, lat_c + half)):
        if len(r) >= 6:
            d.polygon(pts(r), fill=(70, 72, 74), outline=(96, 98, 100))
    for r in g["rings"]:
        if len(r) >= 6:
            d.polygon(pts(r), fill=(205, 205, 200), outline=(250, 250, 245))
    if g["span"] * k < 0.08 * W_:                            # a small place: a ring marks it
        cx_, cy_, rr = W_ * 0.62, H_ * 0.5, 0.06 * W_
        d.ellipse((cx_ - rr, cy_ - rr, cx_ + rr, cy_ + rr), outline=(235, 235, 230), width=6)
    out.parent.mkdir(exist_ok=True)
    im.save(out, quality=92)
    return out


def _p6_media(job: Path, plan: dict, places: list, until: float) -> dict:
    """s5_intro_b 10-14: P6's pictures, matched to the narration. Render 3 of 'The War That Cost Spain Its Empire': the
    v5 timeline under the cold open held 3 clips + 2 AI stills (map/object/vox/press scenes cover the rest) and the
    nearest-in-time pool ran out at the 2nd answer. Candidates: the timeline's clips/stills, the judged clips the
    footage watcher downloaded for the hook (youtube/clips.json: line/need/why) and photofx's vetted photos (pick.json
    query) — minus every row the body shows past `until` (never repeat). Each slot takes the unused candidate whose
    matched line is in its words, else the best word overlap, else the nearest in time; one candidate per stem.
    Strips = the places' own shapes (_p6_card). The exit fade-up = the body's next shot when it is footage."""
    rows, t, body = json.loads((job / "plan.json").read_text(encoding="utf-8")), 0.0, []
    for r in rows:
        dur = float(r[3] if len(r) > 3 else 4.0)
        if t + dur > until + 0.3:
            body.append((t, r))
        t += dur
    later = {Path(str(r[1])).name for _, r in body}
    cands, seen = [], set()

    def add(src, kind, t0, text="", line=""):
        p = Path(str(src))
        if p.exists() and p.name not in later and p.name not in seen:
            seen.add(p.name)
            cands.append({"src": p, "kind": kind, "t": t0, "words": _p6_words(text + " " + line), "line": line})
    f = job / "youtube" / "clips.json"
    for c in (json.loads(f.read_text(encoding="utf-8")) if f.exists() else []):
        add(c.get("path"), "clip", float(c.get("t") or 0.0), " ".join(str(c.get(k) or "") for k in ("need", "subject", "why")),
            str(c.get("line") or ""))
    for o in _timeline(job):
        add(o["src"], o["kind"], o["t0"])
    try:                                                      # the subjects the body's photo scenes show: a vetted
        moms = json.loads((job / "photofx" / "moments.json").read_text(encoding="utf-8"))   # photo of the same thing
    except (OSError, ValueError):                             # (USS Maine) may be the very picture they cut out
        moms = []
    body_subj = [_p6_words(" ".join(map(str, moms[int(mm.group(2))].get("things") or [])) + " " + str(moms[int(mm.group(2))].get("words") or ""))
                 for mm in (re.match(r"(objects|spot)_(\d\d)", n) for n in later) if mm and int(mm.group(2)) < len(moms)]
    for pk in sorted((job / "photofx").glob("m[0-9][0-9]/pick.json")):
        try:
            q = json.loads(pk.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        qtext = str(q.get("query") or "") + " " + str(q.get("title") or "")
        if f"spot_{pk.parent.name[1:]}.mp4" not in later and not any(len(_p6_words(qtext) & b) >= 2 for b in body_subj):
            add(q.get("photo") or "", "still", -99.0, qtext)
    stem = lambda c: re.sub(r"_\d+$", "", c["src"].stem)
    used = set()

    def take(slot_text: str, t0: float, need: float = 0.0, clip_only: bool = False, strong: bool = False):
        st = slot_text.lower()
        free = [c for c in cands if stem(c) not in used and (c["kind"] == "clip" or not clip_only)
                and (need <= 0 or c["kind"] != "clip" or _dur(c["src"]) >= need + 0.35)]
        if not free:
            raise MediaMissing(f"P6: no unused picture left for '{slot_text[:30]}'")
        sw = _p6_words(slot_text)
        key = lambda c: (bool(c["line"]) and c["line"].lower().rstrip(". ")[:30] in st, len(sw & c["words"]), -abs(c["t"] - t0))
        best = max(free, key=key)
        if strong and not key(best)[0] and key(best)[1] < 2:
            return None                                       # weak match: the caller draws the named place instead
        used.add(stem(best))
        return best

    def place_in(text: str):
        """The gazetteer place a sentence names (2-word names first, never its first word) and its token."""
        toks = _caps(text)
        for n in [" ".join(toks[i:i + 2]) for i in range(len(toks) - 1)] + toks:
            try:
                return place_of(n), n.split()[0].lower()
            except MediaMissing:
                continue
        return None, None

    def still(c, at: float = None) -> Path:
        if c["kind"] == "still":
            return c["src"]
        d = _dur(c["src"])
        out = job / "intro_media" / f"p6_{c['src'].stem}.jpg"
        out.parent.mkdir(exist_ok=True)
        return frame_of(c["src"], at if at is not None else (max(0.3, min(0.5 * d, d - 0.3)) if d > 0.6 else 0.0), out)

    s4, s5, s3, s10 = (_slot(plan, k) for k in ("S4", "S5", "S3", "S10"))
    m5 = take(s5["text"], s5["t"], need=max(1.0, s3["t"] - s5["t"]), clip_only=True)
    order = [2, 0, 1][:len(s3["items"])]                       # the hidden 3rd answer chooses first
    s3m, s3e = {}, {}
    for k in order:
        it = s3["items"][k]
        s3m[k] = take(it["text"], it["t"], strong=(k != 2))
        pl, tok = place_in(it["text"])
        if s3m[k] is None:                                    # e.g. 'Manila Bay' with no Manila picture: its own map card
            s3m[k] = take(it["text"], it["t"]) if pl is None else {"card": _p6_card(
                pl["place"], job / "intro_media" / f"p6_s3card_{k}.jpg", (1920, 1080))}
        nxt_t = s3["items"][k + 1]["t"] if k + 1 < len(s3["items"]) else float(s10["t"])
        if k != 2 and nxt_t - it["t"] > 2.8:                  # a long answer gets a hard punch-in on its place (law 6/8)
            caps = _caps(it["text"])
            w = tok or (caps[-1].lower() if caps else None)
            if w:
                s3e[k] = {"punch": {"word": w, "z": 1.3}}
    # the exit fade-up = the picture the body shows the moment the overlay ends (its row's own file, any kind: a seamless
    # hand-over, not a repeat); a row that cannot be read -> the S10 sentence's own match
    on = next(((t0, r) for t0, r in body if t0 <= until + 0.05 < t0 + float(r[3] if len(r) > 3 else 4.0)), None)
    exit_img = None
    if on is not None and Path(str(on[1][1])).exists():
        src = Path(str(on[1][1]))
        try:
            exit_img = still({"src": src, "kind": "still" if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
                              else "clip"}, at=max(0.0, until - on[0] + 0.05))
        except Exception:                                     # noqa: BLE001 - fall back to the sentence's match
            exit_img = None
        if exit_img is not None and not Path(exit_img).exists():
            exit_img = None
    if exit_img is None:
        exit_img = still(take(s10["text"], s10["t"]))
    proof = take(s4["text"], s4["t_end"])
    strips = [{"img": _p6_card(p["place"], job / "intro_media" / f"p6_card_{k}.jpg"), "label": p["name"].upper()}
              for k, p in enumerate(places[:3])]
    return {"m5": {"src": str(m5["src"]), "ss": 0.3 if m5["kind"] == "clip" else 0.0},
            "s3": [{"img": s3m[k]["card"] if "card" in s3m[k] else still(s3m[k]), **s3e.get(k, {})}
                   for k in range(len(s3["items"]))],
            "proof": [{"src": str(proof["src"]), "ss": 0.3 if proof["kind"] == "clip" else 0.0}],
            "strips": strips, "exit": exit_img}


def from_job(job, plan: dict) -> dict:
    """Media for the built presets from the job's own opening pictures (see module doc)."""
    job = Path(job)
    if not (job / "plan.json").exists():
        raise MediaMissing("job has no plan.json (picture timeline) yet")
    pool = _Pool(job, plan.get("t1", 60.0))
    pid = plan["preset"]
    if pid == "P6":
        s0, s4, s5, s3, s10 = (_slot(plan, k) for k in ("S0", "S4", "S5", "S3", "S10"))
        places = [place_of(i["text"]) for i in s0["items"]]
        if len(places) < 2:
            raise MediaMissing("P6 needs 2-4 named places in the opening")
        num, unit = number_in(s4["text"])
        m = _p6_media(job, plan, places, float(plan.get("total_s") or plan.get("t1") or 60.0))   # s5_intro_b 10-14
        last = re.findall(r"[\w']+", s10["text"])
        return {"S0": places, "S4": {"strips": m["strips"], "number": num, "unit": unit, "source": ""},
                "proof": m["proof"], "S5": m["m5"],
                "S3": [{**e, "fy": 0.45, **({"kill": True, "typed_key": ""} if k == 2 else {})}
                       for k, e in enumerate(m["s3"])],
                "S10": {"keyword": last[-1].lower() if last else "", "exit_img": m["exit"]}}
    if pid == "P1":
        s6 = _slot(plan, "S6")
        verbs = re.findall(r"\b(?:will|to|have to|must)\s+(\w+)", s6["text"]) or ["get"]
        yr = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", _slot(plan, "S0")["text"] or "")
        st = {k: _slot(plan, k)["t"] for k in ("S0", "S1", "S3", "S4", "S2", "S6")}
        return {"S0": {"a": pool.clip(st["S0"]), "b": pool.clip(st["S0"])},
                "S1": {"oner": pool.clip(st["S1"]), "evidence": {"img": pool.still(st["S1"] + 3.0)}},
                "S3": pool.clip(st["S3"]), "S4": pool.clip(st["S4"]),
                "S2": {"img": pool.still(st["S2"]), "annot": {"x": 0.72, "y": 0.42, "lines": ["", ""]}},
                "S6": {"verbs": [{"word": v, "src": pool.clip(st["S6"] + k)["src"], "ss": 0.3} for k, v in enumerate(verbs[:3])]},
                "badge": {"badge_top": "", "badge_value": yr.group(1) if yr else "", "badge_label": "YEAR"}}
    if pid == "P8":
        s1 = _slot(plan, "S1")
        m = re.search(r"(?i:this is|meet)\s+([A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*)*)", s1["text"] or "")   # s4a: 'This is'
        num, unit = number_in(_slot(plan, "S4")["text"])
        # s4_intro_a 10-14: the years come from the hook's own slots (the plan has no "script" key -> the ruler read
        # 0..0 on a real job); fewer than two years = no ruler -> v5 opening kept
        yrs = [int(y) for y in re.findall(r"\b(1[5-9]\d\d|20\d\d)\b", " ".join(s.get("text") or "" for s in plan["slots"]))][:2]
        if len(yrs) < 2:
            raise MediaMissing("P8 needs two years in the hook (name slot + ruler slot)")
        sl = {k: (_slot(plan, k) or {}).get("t", 0.0) for k in ("S1", "name", "ruler", "doc", "S4")}
        until = float(plan.get("total_s") or plan.get("t1") or 30.0)
        name = re.sub(r"[.,;:]+$", "", m.group(1)) if m else ""
        if not name:
            raise MediaMissing("P8 needs 'This is <Name>' in its first sentence")
        # s4_intro_a 10-14: the subject is the real photo photofx found for the NAME (vetted by caption), the page is a
        # real capture headlines.py made with its line boxes; a frame grab of footage is never "highlighted" as a page.
        # Footage stills come from the clips the watcher matched to each slot's words (_p8_footage), the page first;
        # the dark room behind the ruler is optional (a near-black room needs no picture when none is left).
        spot = _p8_spot(job, name, until)
        take = _p8_footage(job, plan, until, skip_lines=(s1.get("text") or "") if spot else "")
        # a footage frame in the page window COVERS the card window (0.54 W x 0.76 H): zoom 1.0 showed its middle
        # 54 % only (render 3: a D-Day frame read as grey fog)
        doc = _p8_page(job, until, sl["doc"]) or {"img": take("doc"), "box": [0.0, 0.0, 1.0, 1.0], "zoom": 0.76,
                                                   "highlight": False}
        doc_src = getattr(take, "src", None) if doc.get("highlight") is False else None
        prt = spot or take("S1")
        prop = take("name")
        extra = {}
        try:
            room = take("ruler")
            # the ruler slot held one picture for ~7 s after the year landed (QC cadence 6.9 s): the room comes up on a
            # word late in the slot (t5's set-piece lift) and a second real picture slides in on an earlier one (t4)
            rw = [w for w in re.findall(r"[A-Za-z][\w'-]*", (_slot(plan, "ruler") or {}).get("text") or "")]
            pick_w = lambda f: min((j for j, w in enumerate(rw) if len(w) >= 4), key=lambda j: abs(j - f * len(rw)), default=None)
            j3, js = pick_w(0.45), pick_w(0.75)
            if js is not None:
                extra["steel_word"] = rw[js].lower()
            if j3 is not None and j3 != js:
                try:
                    extra["prop3"] = {"img": take("ruler"), "word": rw[j3].lower()}
                except MediaMissing:
                    pass
        except MediaMissing:
            room = None
        if doc_src is not None:
            # a footage frame in the page window has no highlight sweep: the second real picture arrives late in the
            # slot (t4's 'what the money became'), else the window held one frame ~6 s (render 3 plan: 6.45 s) —
            # another clip when one is left, else a later second of the same clip (never the same second)
            dw = re.findall(r"[A-Za-z][\w'-]*", (_slot(plan, "doc") or {}).get("text") or "")
            j2 = min((j for j, w in enumerate(dw) if len(w) >= 4), key=lambda j: abs(j - 0.8 * len(dw)), default=None)
            if j2 is not None:
                try:
                    img2 = take("doc")
                except MediaMissing:
                    d = _dur(doc_src)
                    img2 = frame_of(doc_src, max(0.3, d * 0.85 if d > 1.5 else 0.0), job / "intro_media" / "p8_doc2.jpg")
                extra["prop2"] = {"img": img2, "word": dw[j2].lower()}
        try:                                       # moments/motion 10-14: pictures for the bursts on key words
            from .burst import burst_images
            extra["burst"] = burst_images(job, plan, until, [prt, prop, room, doc.get("img"),
                                                             (extra.get("prop2") or {}).get("img"), (extra.get("prop3") or {}).get("img")])
        except Exception:                          # noqa: BLE001 - no burst pictures = the builder recaps its own
            extra["burst"] = []
        return {"print": {"img": prt}, "prop": {"img": prop}, "room": {"img": room}, "doc": doc, "name": name,
                "bio": [], "years": yrs, "number": num, "num_label": unit.lower(), **extra}
    raise MediaMissing(f"no media resolver for {pid}")
