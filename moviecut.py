"""MOVIE COUNTDOWN's cut (look.movie_cut, 2026-11-20, the boss's note on the first test):

    "Movie clip - image - image - movie clip. The movie clip should last 3 seconds long, otherwise it will get
     copyright claims."

apply(mv, job, plan, style) -> plan
    Every run of footage between two scenes (a rank card, the end) is laid out again as clips of the film at most
    `clip_s` long and stills of the SAME film (`still_s` each) in a varied order (`rhythm`: one or two of each, never
    the same figure twice running — the boss, 2026-11-23: "a bit more random, so that the viewer doesn't know what it
    can expect next"; "order": "fixed" keeps clip - `stills` stills - clip) — the run keeps
    its length, so the voice, the cards and everything placed on the clock stay where they were. Which film a moment
    belongs to comes from chapters.json (the "## Title (Year)" lines); the opening before the first entry takes stills
    of every film on the list in turn. A film without stills keeps its clips, each still cut to `clip_s`, the next
    clip of the run following on.

stills(mv, job, film, year, n) -> [path]
    Up to n stills of the film (frames from it, its set photos), found on Bing Images through Chromium and checked by
    eye in one Claude call; cached in movie_stills/NN/stills.json.
"""
import itertools
import json
import random
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

STOCK_HOSTS = ("alamy", "gettyimages", "shutterstock", "istockphoto", "dreamstime", "123rf", "depositphotos",
               "agefotostock", "superstock", "bigstock", "canstockphoto", "pond5", "mary evans", "everettcollection",
               "photo12", "imago-images", "pinterest")

DEFAULTS = {"clip_s": 3.0, "still_s": 2.4, "stills": 2, "per_film": 14, "min_tail": 0.8, "soft_h": 540, "min_pool": 8,
            "match": True, "order": "varied"}


def _log(mv, msg: str) -> None:
    try:
        mv.log(msg)
    except Exception:                                     # noqa: BLE001
        print(msg)


def settings(mv, style: str) -> dict:
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    raw = look.get("movie_cut")
    if not raw:
        return {}
    cfg = dict(DEFAULTS)
    if isinstance(raw, dict):
        cfg.update({k: raw[k] for k in raw if k in DEFAULTS})
    return cfg


def _shape(p: Path) -> tuple:
    from PIL import Image
    try:
        with Image.open(p) as im:
            return im.size
    except OSError:
        return (0, 0)


def stills(mv, job: Path, film: str, year: str, n: int, k: int, people: list = None) -> list:
    """Up to n checked stills of the film. `people`: the actors (and characters) the entry's narration names — their
    stills are searched by name too, so a sentence about an actor has a picture of them (the boss, 2026-11-22). Each
    kept still's caption and what it shows go to stills.json "info" (the per-sentence pick reads them)."""
    import photofx
    import posters
    folder = Path(job) / "movie_stills" / f"{int(k):02d}"
    meta = folder / "stills.json"
    want = f"{film} ({year})" if year else film
    people = [p for p in (people or []) if p][:3]
    if meta.exists():
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
            if d.get("film") == want and d.get("stills") and all(Path(p).exists() for p in d["stills"]) \
                    and (d.get("people") or []) == people:
                return d["stills"]
        except (OSError, ValueError):
            pass
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{film} {year}".strip()
    got = []
    # the second round is plainer: Bing sometimes answers a long query with nothing (2026-11-21: 8 of 10 films empty)
    rounds = [[f"{name} film still", f"{name} movie scene", f"{name} behind the scenes"]
              + [f"{p} in {name}" for p in people],
              [f"{name} movie", f"{film} movie scene", f"{film} {year} still".strip(), f"{film} film"]]
    for r, queries in enumerate(rounds):
        try:
            for c, p in photofx.bing_photos(queries, folder / f"bing{r or ''}", n=2 * n, log=lambda m: _log(mv, m),
                                            people=False, min_side=600):
                text = f"{c.get('title') or ''} {c.get('url') or ''}"
                w, h = _shape(Path(p))
                # a still is a wide frame: a one-sheet poster (the rank card shows it) or a phone screenshot is not
                host = f"{c.get('source') or ''} {c.get('url') or ''} {c.get('page') or ''}".lower()
                if posters.NOT_ART.search(text) or w < 900 or w / max(1, h) < 1.25 or                         any(x in host for x in STOCK_HOSTS):
                    continue
                if all(Path(p) != q for _, q in got):
                    got.append((c, Path(p)))
        except Exception as e:                            # noqa: BLE001
            _log(mv, f"    movie stills: search failed for {want} — {str(e)[:100]}")
        if len(got) >= 4:
            break
        _log(mv, f"    movie stills: {len(got)} wide picture(s) of {want} after round {r + 1}"
                 + (" — searching again, plainer" if r == 0 else ""))
    keep, info = [], {}
    if got:
        show = got[:16]
        caps = "\n".join(f"{i + 1}. {str(c.get('title') or '')[:110]}" for i, (c, _) in enumerate(show))
        prompt = (f"These are {len(show)} pictures found for the film \"{want}\". What the web says each one is:\n{caps}\n\n"
                  f"Which of them are REAL frames from this "
                  f"exact film (a scene still) or real photos from its set, sharp and clean? Leave out: another film (a "
                  f"remake, a sequel, a different film of the same name), a poster, a DVD or Blu-ray cover, a collage, "
                  f"fan art, a toy, a video game, a screenshot of a website, a picture with a big logo or text across "
                  f"it, ANY watermark (alamy, getty, shutterstock, dreamstime — even faint, even repeated small), "
                  f"near-duplicates of a picture you already kept. For each one you keep, say in under 14 words what it "
                  f"shows (the scene, the action, the creature or object); name a person or character only when its "
                  f"caption names them — never from a face. Answer JSON only: "
                  f"{{\"keep\": [numbers 1-{len(show)}], \"what\": {{\"3\": \"...\"}}}}")
        try:
            raw = mv.claude_vision(prompt, [str(p) for _, p in show], max_tokens=1400)
            m = re.search(r"\"keep\"\s*:\s*\[([^\]]*)\]", raw or "")
            nums = [int(x) for x in re.findall(r"\d+", m.group(1))] if m else []
            keep = [str(show[i - 1][1]) for i in nums if 1 <= i <= len(show)]
            try:
                whats = (json.loads(re.search(r"\{.*\}", raw, re.S).group(0)).get("what") or {})
            except (ValueError, AttributeError, TypeError):
                whats = {}
            for i in nums:
                if 1 <= i <= len(show):
                    info[str(show[i - 1][1])] = {"what": str(whats.get(str(i)) or "")[:160],
                                                 "title": str(show[i - 1][0].get("title") or "")[:160]}
        except Exception as e:                            # noqa: BLE001 - unchecked pictures are not shown
            _log(mv, f"    movie stills: no check for {want} — {str(e)[:100]}")
    keep = list(dict.fromkeys(keep))[:n]
    meta.write_text(json.dumps({"film": want, "stills": keep, "people": people,
                                "info": {p: info[p] for p in keep if p in info}}, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    _log(mv, f"    movie stills: {len(keep)} still(s) of {want}")
    return keep


def _info(job: Path, k: int) -> dict:
    try:
        d = json.loads((Path(job) / "movie_stills" / f"{int(k):02d}" / "stills.json").read_text(encoding="utf-8"))
        return d.get("info") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def describe(mv, job: Path, k: int, film: str, paths: list) -> dict:
    """{path: {"what"}} for stills nothing describes yet (frames cut from the film's own clips, an older cache) — one
    vision call, cached in movie_stills/NN/described.json."""
    f = Path(job) / "movie_stills" / f"{int(k):02d}" / "described.json"
    try:
        have = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        have = {}
    todo = [p for p in paths if p not in have][:16]
    if todo:
        prompt = (f"These {len(todo)} pictures are frames from the film \"{film}\". For each, say in under 14 words what "
                  f"it shows (the scene, the action, the creature or object, how many people, where). Never guess who "
                  f"a face is. Answer JSON only: {{\"what\": {{\"1\": \"...\", \"2\": \"...\"}}}}")
        try:
            raw = mv.claude_vision(prompt, [str(p) for p in todo], max_tokens=1200)
            whats = json.loads(re.search(r"\{.*\}", raw or "", re.S).group(0)).get("what") or {}
            for i, p in enumerate(todo):
                have[p] = {"what": str(whats.get(str(i + 1)) or "")[:160]}
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(have, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:                            # noqa: BLE001 - the pick reads the captions it has
            _log(mv, f"    movie stills: no descriptions for {film} — {str(e)[:100]}")
    return {p: have[p] for p in paths if p in have}


ASSIGN_PROMPT = """A ranked film countdown is on the film "[FILM]". While the narrator speaks, stills of that film are
shown one after another. For each moment below, choose the still that best shows what is being said at that moment.

THE STILLS:
[STILLS]

THE MOMENTS (what the narrator is saying while the still is on screen):
[MOMENTS]

Rules:
- A moment that names an actor or a character gets a still whose caption or description has that person, when one does.
- A moment about a scene, a creature, an effect or a place gets the still that shows it.
- When nothing fits, a strong general still of the film.
- Never the same still in two moments next to each other; use every still before you repeat one, unless a repeat
  clearly fits better.

Answer JSON only: {"picks": [still number for moment 1, for moment 2, ...]} — exactly [N] numbers."""


def assign(mv, job: Path, k: int, film: str, moments: list, pool: list, info: dict) -> list:
    """[still path for each moment] — Claude matches the stills to what is said (cached in movie_stills/NN/assign.json
    for these exact moments and stills); [] when it could not."""
    import hashlib
    if not moments or len(pool) < 2:
        return []
    rows = []
    for i, p in enumerate(pool):
        d = info.get(p) or {}
        txt = " — ".join(x for x in (d.get("title", ""), d.get("what", "")) if x).strip()
        rows.append(f"{i + 1}. {txt or 'a still of the film'}")
    stills_txt = "\n".join(rows)
    moments_txt = "\n".join(f"{i + 1}. \"{m}\"" for i, m in enumerate(moments))
    sig = hashlib.sha1((stills_txt + "|" + moments_txt).encode("utf-8")).hexdigest()[:16]
    f = Path(job) / "movie_stills" / f"{int(k):02d}" / "assign.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        if d.get("sig") == sig and len(d.get("picks") or []) == len(moments):
            return [pool[i] for i in d["picks"]]
    except (OSError, ValueError, IndexError, TypeError):
        pass
    prompt = (ASSIGN_PROMPT.replace("[FILM]", film).replace("[STILLS]", stills_txt)
              .replace("[MOMENTS]", moments_txt).replace("[N]", str(len(moments))))
    try:
        raw = mv.claude(prompt, getattr(mv, "UTILITY_MODEL", "claude-sonnet-5"), max_tokens=1500)
        picks = [int(x) - 1 for x in json.loads(re.search(r"\{.*\}", raw or "", re.S).group(0)).get("picks") or []]
    except Exception as e:                                # noqa: BLE001 - the stills keep their turn order
        _log(mv, f"    movie stills: no per-sentence pick for {film} — {str(e)[:100]}")
        return []
    if len(picks) != len(moments) or any(not 0 <= i < len(pool) for i in picks):
        return []
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"sig": sig, "picks": picks}), encoding="utf-8")
    return [pool[i] for i in picks]


def _dur(p: Path) -> float:
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                           capture_output=True, text=True, timeout=30, encoding="utf-8")
        return float(r.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def _pieces(row, clip_s: float, gap_s: float = 0.6, split: bool = False) -> list:
    """A downloaded clip longer than one cut, as its own pieces of `clip_s` (<stem>_cNN.mp4, cut once and kept): the
    same shot can come back after the stills, its next three seconds, the way the reference channel cuts (a 9 s clip
    of one scene gives three cuts, not one). A short clip is itself. `split`: a clip of 5 s and more already gives two."""
    import subprocess
    src = Path(str(row[1]))
    L = _dur(src) if src.exists() else 0.0
    if L < (clip_s + gap_s + 1.5 if split else 2 * clip_s + gap_s):
        return [row]
    out, s, k = [], 0.0, 0
    while s + 1.2 <= L and k < 8:
        d = min(clip_s, L - s)
        dst = src.with_name(f"{src.stem}_c{k:02d}{src.suffix}")
        if not dst.exists() or dst.stat().st_size < 2000:
            try:
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.3f}", "-i", str(src), "-t", f"{d:.3f}",
                                "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
                                str(dst)], check=True, capture_output=True, timeout=120)
            except (OSError, subprocess.SubprocessError):
                return out or [row]
        out.append([row[0], str(dst), row[2], round(d, 3)])
        s += d + gap_s
        k += 1
    return out or [row]


def _films(job: Path) -> list:
    """[(t, film, year, n)] of every list entry, in order (chapters.json)."""
    import posters
    try:
        chs = json.loads((Path(job) / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for c in chs:
        if c.get("t") is None:
            continue
        film, year = posters.split_title(c.get("title", ""))
        if film:
            out.append((float(c["t"]), film, year, int(c.get("n") or len(out) + 1)))
    return out


def _compact(x: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (x or "").lower().replace("&", "and"))


def _clip_titles(job: Path) -> dict:
    """{"yt_046_6": source video title} from youtube/clips.json — a piece without a title takes its source video's."""
    try:
        cl = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    by_vid = {}
    for c in cl:
        if c.get("title") and c.get("video"):
            by_vid.setdefault(c["video"], c["title"])
    def catalog_title(vid):
        try:
            d = json.loads((Path(job) / "youtube" / "catalog" / f"{vid}.json").read_text(encoding="utf-8"))
            return (d.get("title") or (d.get("info") or {}).get("title") or "") if isinstance(d, dict) else ""
        except (OSError, ValueError, TypeError):
            return ""

    out = {}
    for c in cl:
        m = re.search(r"(yt_\d+_\d+)", Path(str(c.get("path") or "")).name)
        if m:
            # no title (2026-11-21: an Aliens and a Blade Runner clip under E.T.): the cached video's title, else the
            # subject the shot was found for ("Aliens, 1986, Ripley returns ...")
            out[m.group(1)] = (c.get("title") or by_vid.get(c.get("video")) or catalog_title(c.get("video"))
                               or str(c.get("subject") or ""))
    return out


def _clip_heights(job: Path) -> dict:
    """{"yt_028_1": picture lines left after the crop} from youtube/clips.json (eff_h, else the source's src_h)."""
    try:
        cl = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for c in cl:
        m = re.search(r"(yt_\d+_\d+)", Path(str(c.get("path") or "")).name)
        h = c.get("eff_h") or c.get("src_h")
        if m and h:
            try:
                out[m.group(1)] = int(h)
            except (TypeError, ValueError):
                pass
    return out


def _films_named(title: str, films: list) -> set:
    """The list entries a source title names ("The Thing (7/10) Movie CLIP" -> The Thing). "The X" also matches "X"
    when the title carries the year."""
    t = _compact(title)
    got = set()
    for _, film, year, k in films:
        f = _compact(film)
        if f and f in t:
            got.add(k)
        elif film.lower().startswith("the ") and len(_compact(film[4:])) >= 5 and _compact(film[4:]) in t                 and (not year or year in title):
            got.add(k)
    return got


def _frame_stills(job: Path, k: int, film_of, plan: list, n: int = 6) -> list:
    """Stills cut from the film's OWN downloaded clips, from a moment the timeline does not show (the clips nobody
    picked first, then the middle of the longer ones) — no search, so a film always has pictures between its clips
    (2026-11-21: Bing stopped answering after two films). film_of(name) -> set of list entries."""
    import subprocess
    from PIL import Image, ImageStat
    try:
        cl = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    on_plan = {re.sub(r"_c\d\d$", "", Path(str(r[1])).stem) for r in plan if r[0] == "video"}
    cands = []
    for c in cl:
        src = Path(str(c.get("path") or ""))
        if not src.exists():
            src = Path(job) / "youtube" / src.name
        if not src.exists() or k not in (film_of(src.name) or set()):
            continue
        cands.append((src.stem in on_plan, src))
    cands.sort(key=lambda x: x[0])                        # clips the timeline never shows come first
    folder = Path(job) / "movie_stills" / f"{int(k):02d}"
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i, (_, src) in enumerate(cands[: 3 * n]):
        L = _dur(src)
        if L < 1.0:
            continue
        dst = folder / f"frame_{i:02d}.jpg"
        if not dst.exists():
            try:
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{L * 0.62:.2f}", "-i", str(src), "-frames:v", "1",
                                "-q:v", "2", str(dst)], check=True, capture_output=True, timeout=60)
            except (OSError, subprocess.SubprocessError):
                continue
        try:
            with Image.open(dst) as im:
                if ImageStat.Stat(im.convert("L").resize((64, 36))).mean[0] < 28:     # a black or fading frame
                    continue
        except OSError:
            continue
        out.append(str(dst))
        if len(out) >= n:
            break
    return out


def _match_stills(mv, job: Path, out: list, films: list, pools: dict) -> int:
    """The boss, 2026-11-22: "the images do not match the script well". Every still of an entry is chosen again for
    what the narrator says while it is on screen (assign: one Claude call per film, all films side by side). The rows
    change in place; the count of stills placed."""
    try:
        cues = mv._parse_srt_full((Path(job) / "subs.srt").read_text(encoding="utf-8"))
    except (OSError, AttributeError):
        return 0

    def said(t0, t1):
        return " ".join(txt for st, en, txt in cues if en > t0 - 0.6 and st < t1)[:260]

    t, rows = 0.0, []
    for i, r in enumerate(out):
        rows.append((i, t, float(r[3])))
        t += float(r[3])
    jobs = []
    for idx, (t0, film, year, k) in enumerate(films):
        t1 = films[idx + 1][0] if idx + 1 < len(films) else 1e9
        pool = list(dict.fromkeys(pools.get(k) or []))
        if len(pool) < 2:
            continue
        slots = [(i, said(s, s + d)) for i, s, d in rows if out[i][0] == "photo" and t0 <= s < t1 and out[i][1] in pool]
        if slots:
            jobs.append((k, f"{film} ({year})" if year else film, slots, pool))
    if not jobs:
        return 0

    def one(j):
        k, label, slots, pool = j
        info = {p: d for p, d in _info(job, k).items() if (d or {}).get("what")}
        info.update(describe(mv, job, k, label, [p for p in pool if p not in info]))
        for p, d in _info(job, k).items():               # a caption without a description still names the people
            info.setdefault(p, d)
        return j, assign(mv, job, k, label, [s for _, s in slots], pool, info)

    n = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for (k, label, slots, pool), picks in ex.map(one, jobs):
            if not picks:
                continue
            for (i, _), p in zip(slots, picks):
                r = out[i]
                new = [r[0], p, r[2], r[3]]
                out[i] = tuple(new) if isinstance(r, tuple) else new
                n += 1
            # never one picture twice in a row (it reads as a frozen frame): the next still of the pool instead
            for (i, _) in slots:
                if i > 0 and out[i - 1][1] == out[i][1]:
                    alt = next((p for p in pool if p != out[i][1] and (i + 1 >= len(out) or out[i + 1][1] != p)), None)
                    if alt:
                        r = out[i]
                        out[i] = (r[0], alt, r[2], r[3]) if isinstance(r, tuple) else [r[0], alt, r[2], r[3]]
    return n


def _regular(q: str) -> int:
    """How guessable an order is: every stretch that goes on repeating a figure of 2-6 cuts past the first repeat."""
    n = 0
    for p in range(2, 7):
        run = best = 0
        for x in range(len(q) - p):
            run = run + 1 if q[x] == q[x + p] else 0
            best = max(best, run)
        n += max(0, best - p - 1)
    return n


def rhythm(rnd, D: float, clip_s: float, still_s: float, have: int, state: dict) -> str:
    """The order of footage ("F") and stills ("S") for D seconds (and some to spare) — the boss, 2026-11-23: "still -
    footage - still - footage - footage - still - footage - still - still - footage - footage - still ... more random,
    so that the viewer doesn't know what it can expect next". One or two of a kind, never three. Of many random orders
    the least guessable one that uses about as many clips as stills and no more clips than the film has (`have`);
    `state` remembers the films before it, so neighbours do not open alike."""
    past = state.setdefault("past", [])
    best, best_s = "", 1e9
    for _ in range(240):
        pf, ps = rnd.uniform(0.0, 0.5), rnd.uniform(0.2, 0.65)
        kind, q, t, n_f, n_s = rnd.choice("FS"), "", 0.0, 0, 0
        while t < D * 1.35 + 4:
            for _k in range(2 if rnd.random() < (pf if kind == "F" else ps) else 1):
                q += kind
                if t < D - 0.8:
                    n_f, n_s = n_f + (kind == "F"), n_s + (kind == "S")
                t += clip_s if kind == "F" else still_s
            kind = "S" if kind == "F" else "F"
        runs = [len(list(g)) for _, g in itertools.groupby(q[: n_f + n_s])]
        sc = 4 * _regular(q[: n_f + n_s]) + 6 * max(0, n_f - have)
        sc += 12 * abs(n_f / max(1, n_f + n_s) - 0.5)         # about as much footage as stills
        sc += 2 * (len(runs) >= 5 and (1 not in runs or 2 not in runs))
        for x, o in enumerate(reversed(past[-3:])):           # not like the films before it
            sc += (5 - x) * (o[:6] == q[:6]) + 2 * (x < 2 and o[:3] == q[:3])
        sc += 2 * (len(past) >= 2 and past[-1][:1] == past[-2][:1] == q[:1])
        sc += rnd.random()
        if sc < best_s:
            best, best_s = q, sc
    past.append(best)
    return best


def _clip_moments(job: Path) -> dict:
    """{"yt_046_6": (source video, the second it starts at)} from youtube/clips.json."""
    try:
        cl = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for c in cl:
        m = re.search(r"(yt_\d+_\d+)", Path(str(c.get("path") or "")).name)
        if m and c.get("video"):
            try:
                out[m.group(1)] = (str(c["video"]), float(c.get("start") or 0.0))
            except (TypeError, ValueError):
                pass
    return out


def _moment(row, moments: dict, step: float) -> tuple:
    """(source, second) of a clip row; a piece (<stem>_cNN) is NN steps into its clip."""
    stem = Path(str(row[1])).stem
    p = re.search(r"_c(\d\d)$", stem)
    base = re.sub(r"_c\d\d$", "", stem)
    m = re.search(r"(yt_\d+_\d+)", base)
    src, s = moments.get(m.group(1), (base, 0.0)) if m else (base, 0.0)
    return src, s + (int(p.group(1)) * step if p else 0.0)


_SIGS: dict = {}


def _sig(path) -> list:
    """A picture's small grey layout (a clip: four a second of its first 3 s), each normalised; [] when
    unreadable."""
    import subprocess
    from PIL import Image
    key = str(path)
    if key in _SIGS:
        return _SIGS[key]
    out = []
    try:
        p = Path(key)
        ims = []
        if p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
            r = subprocess.run(["ffmpeg", "-v", "error", "-t", "3", "-i", key, "-vf", "fps=4,scale=32:18", "-pix_fmt",
                                "gray", "-f", "rawvideo", "-"], capture_output=True, timeout=60)
            ims = [list(r.stdout[k:k + 576]) for k in range(0, len(r.stdout) - 575, 576)][:12]
        else:
            with Image.open(p) as im:
                ims = [list(im.convert("L").resize((32, 18)).getdata())]
        for v in ims:
            m = sum(v) / len(v)
            d = [x - m for x in v]
            n = sum(x * x for x in d) ** 0.5
            if n > 40:                                     # a black or blank frame looks like nothing in particular
                out.append([x / n for x in d])
    except Exception:                                      # noqa: BLE001 - then nothing looks like it
        out = []
    _SIGS[key] = out
    return out


def _alike(a, b, limit: float = 0.8) -> bool:       # measured 2026-11-23: the same frame 0.90+, others 0.69 at most
    """Do two pictures (clips or stills) show nearly the same frame?"""
    return any(sum(x * y for x, y in zip(u, v)) >= limit for u in _sig(a) for v in _sig(b))


def _part_twins(out: list, films: list, pools: dict) -> int:
    """No still beside a clip or a still that shows the same frame (2026-11-23: The Terminator's stills were frames of
    its own clips and sat beside them — it read as one shot standing still): another still of the film takes its
    place, the least shown that resembles neither neighbour. Rows change in place; the count."""
    t, n, shown = 0.0, 0, {}
    for r in out:
        if r[0] == "photo":
            shown[r[1]] = shown.get(r[1], 0) + 1
    for i, r in enumerate(out):
        t0, t = t, t + float(r[3])
        if r[0] != "photo":
            continue
        near = [out[x][1] for x in (i - 1, i + 1) if 0 <= x < len(out) and out[x][0] in ("video", "photo")]
        if not any(_alike(r[1], q) for q in near):
            continue
        k = next((f[3] for f in reversed(films) if t0 + 0.05 >= f[0]), None)
        pool = (pools.get(k) or []) if k is not None else [q for f in films for q in (pools.get(f[3]) or [])]
        free = [q for q in dict.fromkeys(pool) if q != r[1] and q not in near and not any(_alike(q, w) for w in near)]
        if not free:
            continue
        q = min(free, key=lambda x: shown.get(x, 0))
        shown[r[1]] -= 1
        shown[q] = shown.get(q, 0) + 1
        out[i] = (r[0], q, r[2], r[3]) if isinstance(r, tuple) else [r[0], q, r[2], r[3]]
        n += 1
    return n


def _filmed_on(a, b, moments: dict, step: float) -> bool:
    """Would b straight after a read as one shot running on (the same source, under 10 s apart)? Two clips in a row
    must be two moments of the film, or they add up to one 6-second copy."""
    if Path(str(a[1])).name == Path(str(b[1])).name:
        return True
    sa, ta = _moment(a, moments, step)
    sb, tb = _moment(b, moments, step)
    return (sa == sb and abs(ta - tb) < 10.0) or _alike(a[1], b[1])


def apply(mv, job: Path, plan: list, style: str) -> list:
    cfg = settings(mv, style)
    if not cfg or not plan:
        return plan
    films = _films(job)
    if not films:
        _log(mv, "  movie cut: no \"## Title (Year)\" entries — the plan stays as it was")
        return plan
    # the actors and characters each entry's narration names (moviefx.cast, one Claude call, cached): their stills are
    # searched by name too, and the name cards read the same list
    named = {}
    try:
        import moviefx
        for n, ppl in (moviefx.cast(mv, job) or {}).items():
            acts = [p["name"] for p in ppl if p.get("kind") == "actor"] + \
                   [p["name"] for p in ppl if p.get("kind") == "character"]
            named[int(n)] = list(dict.fromkeys(acts))[:3]
    except Exception as e:                                # noqa: BLE001 - the plain searches then
        _log(mv, f"  movie cut: no cast list — {type(e).__name__}: {str(e)[:100]}")
    with ThreadPoolExecutor(max_workers=1) as ex:          # one at a time: parallel Bing sessions came back empty
        pools = dict(zip([f[3] for f in films],
                         ex.map(lambda f: stills(mv, job, f[1], f[2], int(cfg["per_film"]), f[3], named.get(f[3])),
                                films)))
    if not any(pools.values()):
        _log(mv, "  movie cut: no stills found for any film — clips only, each cut to "
                 f"{cfg['clip_s']:.0f} s")
    # every clip's film, from its source video's title: a clip of the next film that ran into this entry's tail (the
    # footage windows straddle the rank cards), or of a film not on the list at all, is not shown under this entry
    titles = _clip_titles(job)
    heights = _clip_heights(job)
    soft_h = int(cfg.get("soft_h") or 540)

    def height(row):
        m = re.search(r"(yt_\d+_\d+)", Path(str(row[1])).name)
        return heights.get(m.group(1), 1080) if m else 1080

    def trailer(row):
        m = re.search(r"(yt_\d+_\d+)", Path(str(row[1])).name)
        return bool(m and re.search(r"\b(trailer|teaser|tv spot)s?\b", str(titles.get(m.group(1)) or ""), re.I))

    def clip_films(row):
        m = re.search(r"(yt_\d+_\d+)", Path(str(row[1])).name)
        title = titles.get(m.group(1), "") if m else ""
        return _films_named(title, films) if title else None      # None: no title known — the judge passed it

    all_films = {f[3] for f in films}
    by_film = {k: [] for k in all_films}
    for r in plan:
        if r[0] == "video":
            fs = clip_films(r)
            for k in (fs or ()):
                if len(fs) == 1:
                    by_film[k].append(r)
    # a film Bing gave fewer than two stills: frames of its own clips, from moments the timeline does not show
    def film_of_name(name):
        m = re.search(r"(yt_\d+_\d+)", name)
        title = titles.get(m.group(1), "") if m else ""
        return _films_named(title, films) if title else set()
    # 2026-11-22: a pool of three stills shown twice a cycle repeated the same pictures all through an entry — under
    # `min_pool` the film's own clips give frames too
    min_pool = int(cfg.get("min_pool") or 8)
    for _, film, year, k in films:
        if len(pools.get(k) or []) < min_pool:
            got = _frame_stills(job, k, film_of_name, plan, n=max(2, min_pool - len(pools.get(k) or [])))
            if got:
                pools[k] = list(pools.get(k) or []) + got
                _log(mv, f"    movie stills: {len(got)} frame(s) of {film} ({year}) from its own clips")
    used = {k: 0 for k in pools}
    shown = set()
    n_moved = n_dropped = n_soft = 0
    hook_turn = [0]

    def film_at(t: float):
        cur = None
        for t0, _, _, k in films:
            if t + 0.05 >= t0:
                cur = k
        if cur is None:                                   # the opening: every film of the list in turn
            ks = [k for k in pools if pools[k]]
            if not ks:
                return None
            hook_turn[0] += 1
            return ks[hook_turn[0] % len(ks)]
        return cur

    run_pics = []

    def next_still(k):
        pool = pools.get(k) or run_pics
        if not pool:
            return None
        p = pool[used.get(k, 0) % len(pool)]
        used[k] = used.get(k, 0) + 1
        return p

    clip_s, still_s, per = float(cfg["clip_s"]), float(cfg["still_s"]), max(1, int(cfg["stills"]))
    varied = str(cfg.get("order") or "varied") != "fixed"
    moments, step = _clip_moments(job), clip_s + 0.6
    # the same video renders the same order every time; another video gets another
    rnd, state = random.Random(f"movie cut {Path(job).name}"), {}

    out, t, i, n_clip, n_still, n_again = [], 0.0, 0, 0, 0, 0
    while i < len(plan):
        row = plan[i]
        if row[0] not in ("video", "photo"):
            out.append(row)
            t += float(row[3])
            i += 1
            continue
        j = i
        while j < len(plan) and plan[j][0] in ("video", "photo"):
            j += 1
        run = plan[i:j]
        D = sum(float(r[3]) for r in run)
        k_run = None
        for t0, _, _, k in films:
            if t + 0.05 >= t0:
                k_run = k
        mine = all_films if k_run is None else {k_run}
        clips = []
        for r in run:
            if r[0] != "video":
                continue
            fs = clip_films(r)
            if fs is None or (fs & mine):
                clips.append(r)
            else:
                n_dropped += 1
        if k_run is not None:
            # this film's own clips that the timeline put under another entry: they belong here
            for r in by_film.get(k_run, []):
                if r not in clips and r[1] not in shown:
                    clips.append(r)
                    n_moved += 1
        if not clips and k_run is not None:
            clips = list(by_film.get(k_run, []))
        if not clips:
            # nothing of this film: a clip whose film is not known, else its stills alone — never another film's scenes
            # (2026-11-23: RoboCop under The Terminator); only an entry without two stills keeps what it had
            clips = [r for r in run if r[0] == "video" and clip_films(r) is None]
            if not clips and (k_run is None or len(set(pools.get(k_run) or [])) < 2):
                clips = [r for r in run if r[0] == "video"]
            elif not clips:
                _log(mv, f"    ⚠ movie cut: no footage of entry {k_run}'s own film — its stills only")
        # a soft clip (cropped to under 540 lines) only when the entry has too little sharper footage, and a soft
        # TRAILER last of all: an old trailer is blurrier than its line count says (Brazil's 1985 trailer at 522
        # lines looked worse than a 444-line Movieclips scene)
        tiers = [[r for r in clips if height(r) >= soft_h],
                 sorted((r for r in clips if height(r) < soft_h and not trailer(r)), key=height, reverse=True),
                 sorted((r for r in clips if height(r) < soft_h and trailer(r)), key=height, reverse=True)]
        cuts = int(D // (clip_s + still_s)) + 2 if varied else int(D // (clip_s + per * still_s)) + 1
        keep = []
        for tier in tiers:
            secs = sum((_dur(Path(str(r[1]))) or float(r[3])) for r in keep)
            if keep and (len(keep) >= 3 or secs >= cuts * (clip_s + 0.6)):
                break                                    # the kept clips' later seconds cover the entry
            keep += tier
        if keep:
            n_soft += len(clips) - len(keep)
            clips = keep
        shown.update(r[1] for r in clips)
        run_pics[:] = [r[1] for r in run if r[0] == "photo"]
        if run_pics:
            used.setdefault(None, 0)
        # as many cuts as the run needs (one every clip + stills): the longer clips give their later seconds too
        need = cuts
        if len(clips) < need:
            more = []
            for r in clips:
                more.append(_pieces(r, clip_s, split=varied))
            # first pieces of every clip, then the second pieces, ... (a new shot before the same shot again)
            clips = [p for lap in range(max((len(m) for m in more), default=0)) for m in more if lap < len(m)
                     for p in [m[lap]]]
        new, c, queue, failed, unseen = [], 0.0, list(clips), set(), True
        order = itertools.cycle(rhythm(rnd, D, clip_s, still_s, len(clips), state) if varied else "F" + "S" * per)
        while c < D - 0.05:
            left = D - c
            kind = next(order)
            prev = new[-1] if new else None
            after_clip = prev is not None and prev[0] == "video"
            if kind == "F":
                if not queue and clips and (not after_clip or "S" in failed):
                    # every clip of the run is used: they come round again (a 3 s cut seen twice is better than stills
                    # alone, or one shot held for a minute — the copyright claim), never as the second clip in a row
                    queue, unseen = list(clips), False
                    n_again += 1
                ok = [x for x, q in enumerate(queue) if not after_clip or not _filmed_on(prev, q, moments, step)]
                # the second clip of two comes from another source video when there is one
                at = next((x for x in ok if not after_clip or _moment(queue[x], moments, step)[0]
                           != _moment(prev, moments, step)[0]), ok[0] if ok else None)
                if at is not None and not unseen and len(queue) > 1 and not after_clip:
                    last = next((r[1] for r in reversed(new) if r[0] == "video"), None)
                    if queue[at][1] == last:                 # come round again: not the clip that was just on
                        at = (at + 1) % len(queue)
                if at is None:
                    failed.add("F")
                else:
                    r = queue.pop(at)
                    d = min(clip_s, float(r[3]), left)
                    new.append([r[0], r[1], r[2], round(d, 3)])
                    c += d
                    n_clip += 1
                    failed.clear()
            else:
                p = next_still(film_at(t + c))
                if p is None or (prev is not None and prev[1] == p):   # one picture twice in a row reads as frozen
                    failed.add("S")
                else:
                    d = min(still_s, left)
                    new.append(["photo", p, False, round(d, 3)])
                    c += d
                    n_still += 1
                    failed.clear()
            if failed == {"F", "S"}:
                if clips:
                    # no still to part them: any clip but the one that was just on, still at most clip_s long
                    if not queue:
                        queue, n_again = list(clips), n_again + 1
                    r = queue.pop(next((x for x, q in enumerate(queue) if prev is None or q[1] != prev[1]), 0))
                    d = min(clip_s, float(r[3]), D - c)
                    new.append([r[0], r[1], r[2], round(d, 3)])
                    c += d
                    n_clip += 1
                    failed.clear()
                # nothing at all left (no clip, no still): the last row holds the rest
                elif new:
                    new[-1][3] = round(float(new[-1][3]) + (D - c), 3)
                    c = D
                else:
                    new = [list(r) for r in run]
                    c = D
        # a sliver at the end goes to the row before it (a 0.3 s flash of a picture reads as a glitch)
        if len(new) > 1 and float(new[-1][3]) < float(cfg["min_tail"]):
            sliver = float(new[-1][3])
            for back in range(2, min(len(new), 4) + 1):
                r = new[-back]
                if r[0] != "video" or float(r[3]) + sliver <= clip_s + 0.05:
                    r[3] = round(float(r[3]) + sliver, 3)
                    new.pop()
                    break
        drift = D - sum(float(r[3]) for r in new)
        if new and abs(drift) > 1e-3:
            new[-1][3] = round(float(new[-1][3]) + drift, 3)
        out += [tuple(r) if isinstance(run[0], tuple) else r for r in new]
        t += D
        i = j
    n_matched = _match_stills(mv, job, out, films, pools) if cfg.get("match", True) else 0
    if n_matched:
        _log(mv, f"  movie cut: {n_matched} still(s) chosen for the sentence they are shown under")
    n_twin = _part_twins(out, films, pools) if varied else 0
    if n_twin:
        _log(mv, f"  movie cut: {n_twin} still(s) changed that showed the same frame as the picture beside them")
    long = [r for r in out if r[0] == "video" and float(r[3]) > clip_s + 0.05]
    _log(mv, f"  movie cut: {n_clip} clip(s) of at most {clip_s:.0f} s, {n_still} still(s) between them "
             f"({sum(1 for k in pools if pools[k])} of {len(pools)} films have stills"
             + (f"; clips came round again {n_again}x" if n_again else "")
             + (f"; {n_dropped} clip(s) of another film left out, {n_moved} moved to their own film" if n_dropped
                else "")
             + (f"; {n_soft} soft clip(s) under {soft_h} lines left out" if n_soft else "") + ")"
             + (f" ⚠ {len(long)} clip(s) still over {clip_s:.0f} s" if long else ""))
    return out
