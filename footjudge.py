# -*- coding: utf-8 -*-
"""footjudge — does every real-footage shot show what the narrator says under it?

Robin, 2026-10-04: "záběry nějaký nematchovaly co se tam říkalo vůbec" — the FBI sample showed a Colombian police
arrest (POLICIA caps) under Hanssen's arrest at the footbridge, and an arrest clip carrying the yellow "FBI TRUE" bug
of a CBS docuseries in its corner. The picker (youtube._pick) chooses shots from what a watcher WROTE about them; this
looks at the PICTURE. Three frames of every cut clip go on a contact sheet, a row per clip, with the words spoken
while it is on screen and where it comes from (source title, channel, the shot log's line about it — never a face),
and a vision model answers keep / replace / drop with a reason:
  - a named person may only be shown when the clip's SOURCE is about that person or event (no face recognition),
  - the place / era / topic must not be contradicted (other police, another country's lettering, another decade),
  - no lettering ADDED on the picture: subtitles, captions, lower thirds, a channel or programme bug in any corner,
  - no CG / AI / game picture passed off as real, no black or garbled frames.
"replace" looks for the next best unused shot of the job's own catalogue (youtube/catalog/*.json, the watcher's shot
logs, filtered by youtube.usable() with strict text) for that stretch, cuts it (youtube.cut_clip) and judges it the
same way; "drop" (or no candidate that passes) leaves the moment to the engine's own fallbacks (other footage,
graphics).

Cheapest capable eyes first: Gemini's own API with the sheets inline (free tier), the same request through the
OpenLux relay, then Claude (make_video.claude_vision). FOOTJUDGE_VISION=gemini|openlux|claude puts one first.
About one call per six clips (FOOTJUDGE_BATCH) — two or three calls per minute of a documentary.

  python3 footjudge.py <job_dir>            report only: <job>/footjudge/report.json + rejects.jpg + the sheets
  python3 footjudge.py <job_dir> --apply    also rewrite youtube/clips.json (rejects out, replacements in; the old
                                            file kept as clips.before-footjudge.json, rejected clips moved to
                                            youtube/rejected/) and clear the timeline (plan.json, segments) so the
                                            next render builds it from the fixed set
  --no-replace     judge only, never cut a replacement
  --only a,b       judge only these clips (file names)
  --no-cache       judge every clip afresh (no verdict from footjudge/verdicts.json, the token diet's verdict cache)

Engine hook: youtube.fetch_clips calls judge_new() on a fresh pick, before clips.json is written (FOOTJUDGE=0: off).
"""
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

BATCH = max(1, int(os.environ.get("FOOTJUDGE_BATCH", "6")))           # clips per contact sheet (= per vision call)
CANDIDATES = max(0, int(os.environ.get("FOOTJUDGE_CANDIDATES", "3")))  # replacement shots tried per rejected slot
TILE_W, TILE_H = 512, 288                                               # one frame on the sheet
LABEL_W = 120
FRACS = (0.12, 0.5, 0.88)                                               # where in a clip the frames are taken
VERDICTS = ("keep", "replace", "drop")
JUDGE_V = 1                                                             # bump to judge cached jobs again

PROMPT = """You are the picture editor of a documentary titled "[TITLE]". The attached contact sheet has one ROW per
real-footage shot, labelled at the left (C1, C2 ...): three frames from the start, middle and end of the shot,
exactly as the viewer will see them, and a fourth tile (split by magenta lines) with the four corners of the middle
frame enlarged — top-left, top-right / bottom-left, bottom-right — where channel logos and bugs hide. Below you get, for each shot, the words the narrator speaks while it is on
screen and where the shot comes from (its source video's title and channel, and what a footage logger wrote about it).

Decide for EVERY shot whether its picture belongs under those words (the words spoken while it is on screen; a
"story around it" is only background for the era and place, the shot does not have to show it):
1. PEOPLE — never identify anyone by their face. When the words name or point at a person ("Hanssen", "he was
   arrested", "his wife"), the shot may show a person only when its SOURCE (title, channel, logger's note) is about
   that person or that very event AND nothing in the picture contradicts it (another country's police or uniforms,
   another era, another person's name in the frame, a different event). A source about someone or something else
   means it is the wrong person.
2. PLACE / ERA / TOPIC — the country, city, organisation, decade and subject the words talk about must not be
   contradicted by the picture: lettering in another language or naming another place, other police or army insignia
   (e.g. "POLICIA" helmets under an FBI arrest in Virginia), modern cars or phones under 1960s words, a different
   building, a different event. Generic mood b-roll (a skyline, a road, a corridor, documents, hands) is fine when it
   plausibly belongs to the same place and time. A shot whose source is about the place or institution the words name
   (the prison, the building, the city) fits. Words with no picture of their own (a summary, a number, a closing line,
   a call to subscribe) take any b-roll of the story that contradicts nothing — keep it.
3. ADDED TEXT — lettering laid OVER the picture is never allowed: subtitles, captions, lower thirds, name tags, news
   tickers, a channel logo / watermark / programme bug in ANY corner (even small, faint or half cut off at the edge),
   an editor's title card, a timecode, another video or photo inset over a presenter (picture-in-picture). Check all
   four corners of all three frames. Text that is part of the filmed scene or object (a name on a building, a street
   sign, a filmed document or newspaper, a booking photo's name placard, a uniform's patch) is fine.
4. FAKE / BROKEN — a CG render, AI-generated picture, video game or cartoon shown as if it were real footage;
   black, frozen, garbled or badly blurred frames; a split screen or another creator's edit with effects.

Verdicts:
- "keep": fits the words, nothing added on the picture.
- "replace": wrong for these words (person / place / era / topic) or has added text or a logo — but real footage
  could show these words, so another shot should be found.
- "drop": broken or fake, or nothing real could show these words — a graphic should take the moment.
Be strict on 1, 3 and 4 (one wrong person under a name, one logo in a corner, and the video looks stolen or wrong);
be fair on 2 (b-roll that fits the mood and contradicts nothing is a keep).

Answer ONLY with a JSON array, one object per shot, in this exact shape:
[{"id": "C1", "verdict": "keep", "problem": "none", "where": "", "reason": "one short sentence"}]
problem is the most serious one of: none, person, place, era, topic, text, logo, fake, broken (lettering that is
part of the scene but names another country or force, like a "POLICIA" cap, is "place", not "text"). "where": the
frame and corner of any added text or logo ("" if none).

SHOTS:
[SHOTS]"""

# literal footage (Robin 2026-10-04 "nematchovalo to o cem se tam mluvilo"): a film made with youtube literal beats holds
# every shot to ITS OWN sentence and that sentence's subject — mood b-roll is not a keep under a sentence that names a
# person, place, building, object or event (the dhow harbour under "he opened the World Trade Centre" was kept before)
LITERAL_RULES = """
5. LITERAL — this film shows, under every sentence, footage of exactly what that sentence says. Each shot below gives
   the sentence it was chosen for, that sentence's SUBJECT, and whether the sentence is "literal" (it names something a
   camera could film) or "illustrative" (abstract: a number, a judgement, a closing line). Class the picture against
   that subject: "literal" (the very person / place / building / object / event, in the right era), "illustrative" (the
   same subject in another year, the process the words describe, the institution the words name), "generic" (topic
   b-roll that does not show this sentence's subject: a skyline, a street, a facade), "wrong" (another named thing,
   place, person, event or era). Under a "literal" sentence a generic or wrong picture is "replace" with problem "topic"
   — rule 2's mood b-roll does NOT apply there. Under an "illustrative" sentence a generic picture that contradicts
   nothing may stay ("keep").
   PEOPLE under rule 5: when the sentence is about a person (its "person" is given), a person in the picture must be
   THAT person by the source's title / channel or the logger's words. Anyone else — another named person (the agency's
   director, an official from another case, a reporter or guide on location) — and anyone nobody names (a man smoking,
   an agent at a desk, a figure walking) is "wrong", verdict "replace", problem "person": the viewer takes him for the
   person the words name. "Illustrative" never applies to a face.
   ERA under rule 5: a picture from another decade than a year the sentence names (1990s tourists or modern drone
   footage under "1966"), or another country's or city's film for a named place, is "wrong" too — except the named
   person themself (his photo from another year still shows the man the sentence is about: "illustrative") and a
   named building that still stands (its facade today under the year it opened: "illustrative").
   A shot that fits the film but not THIS sentence (a headquarters facade under "at home: daily Mass", a street of the
   city under "fewer than sixty thousand people live here") is "generic", never "literal".
Every answer also says "match": literal, illustrative, generic or wrong."""
PROMPT_LITERAL = PROMPT.replace("\nVerdicts:", LITERAL_RULES + "\n\nVerdicts:", 1).replace(
    '[{"id": "C1", "verdict": "keep", "problem": "none", "where": "", "reason": "one short sentence"}]',
    '[{"id": "C1", "verdict": "keep", "match": "literal", "problem": "none", "where": "", "reason": "one short sentence"}]',
    1)
MATCHES = ("literal", "illustrative", "generic", "wrong")


# ── small helpers ─────────────────────────────────────────────────────────────────────────────────────────────────
def _log(engine, msg: str) -> None:
    (getattr(engine, "log", None) or print)(msg)


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _mmss(t) -> str:
    t = max(0.0, float(t or 0))
    return f"{int(t // 60)}:{t % 60:04.1f}"


def _sec(v) -> float:
    m = re.match(r"^\s*(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\s*$", str(v or ""))
    if m:
        return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    try:
        return float(v)
    except (TypeError, ValueError):
        return -1.0


def _bag(text) -> set:
    stop = {"that", "this", "with", "from", "were", "have", "been", "their", "they", "them", "then", "than", "into",
            "after", "before", "about", "which", "while", "would", "there", "where", "when", "what", "footage", "shot",
            "video", "archive", "exterior", "interior", "view", "shows", "showing"}
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 3 and w not in stop}


def _json_list(raw: str) -> list:
    """The verdict objects in a model's reply, however it wrapped them (a relay may drop the JSON mode and answer
    with prose around the array, or cut it off)."""
    raw = re.sub(r"```(?:json)?", "", str(raw or ""))
    m = re.search(r"\[.*\]", raw, re.DOTALL)
    if m:
        try:
            got = json.loads(m.group(0))
            if isinstance(got, list):
                return [x for x in got if isinstance(x, dict)]
        except ValueError:
            pass
    out = []
    for m in re.finditer(r"\{[^{}]*\}", raw):
        try:
            x = json.loads(m.group(0))
        except ValueError:
            continue
        if isinstance(x, dict):
            out.append(x)
    return out


# ── the words under a clip ────────────────────────────────────────────────────────────────────────────────────────
def _parse_srt(text: str) -> list:
    out = []
    for blk in re.split(r"\n\s*\n", (text or "").strip()):
        m = re.search(r"(\d\d):(\d\d):(\d\d)[,.](\d+)\s*-->\s*(\d\d):(\d\d):(\d\d)[,.](\d+)", blk)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        en = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        txt = " ".join(l for l in blk.splitlines() if "-->" not in l and not l.strip().isdigit()).strip()
        if txt and en > st:
            out.append((st, en, txt))
    return out


def spoken_words(job: Path) -> list:
    """[(second, word)] for the whole voice: words.json (each subtitle word on the voice's own clock) when it was made
    for this subs.srt, else every cue's words spread over it by their letters."""
    import hashlib
    srt = job / "subs.srt"
    try:
        cues = _parse_srt(srt.read_text(encoding="utf-8"))
    except OSError:
        return []
    clock = {}
    try:
        d = json.loads((job / "words.json").read_text(encoding="utf-8"))
        if d.get("srt") == hashlib.sha1(srt.read_bytes()).hexdigest()[:16]:
            clock = {int(k): v for k, v in (d.get("cues") or {}).items()}
    except (OSError, ValueError, AttributeError, TypeError):
        clock = {}
    out = []
    for i, (st, en, txt) in enumerate(cues):
        ws = txt.split()
        times = clock.get(i)
        if times and len(times) == len(ws):
            out += [(float(t[0]), w) for t, w in zip(times, ws)]
            continue
        weights = [len(re.sub(r"\W", "", w)) + 1 for w in ws]
        tot, acc = float(sum(weights) or 1), 0
        for w, wt in zip(ws, weights):
            out.append((st + (en - st) * acc / tot, w))
            acc += wt
    return out


def words_between(words: list, a: float, b: float) -> str:
    return " ".join(w for t, w in words if a - 0.25 <= t < b + 0.25)


# ── where each clip is on screen ──────────────────────────────────────────────────────────────────────────────────
def _final_video(job: Path):
    vids = [p for p in job.glob("*.mp4") if not p.name.startswith(("_", "."))]
    return max(vids, key=lambda p: p.stat().st_size) if vids else None


def _gray(path: Path, fps: float, w: int = 96, h: int = 54, timeout: int = 900):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(path), "-vf",
                        f"fps={fps},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=timeout)
    a = np.frombuffer(r.stdout, np.uint8)
    n = a.size // (w * h)
    return a[: n * w * h].reshape(n, h, w).astype(np.float32)


def _views(frames, s: float):
    """`frames` (n, h, w) as the 48x27 grid a picture at scale `s` of the frame would give: s < 1 = the centre of the
    frame (an inset of the clip), s > 1 = the clip pushed in (its centre), normalised for correlation."""
    import numpy as np
    from PIL import Image
    n, h, w = frames.shape
    out = np.empty((n, 27, 48), np.float32)
    cw, ch = (w * s, h * s) if s <= 1 else (w / s, h / s)
    x0, y0 = (w - cw) / 2, (h - ch) / 2
    for i in range(n):
        im = Image.fromarray(frames[i].astype(np.uint8)).resize((48, 27), Image.BILINEAR,
                                                                 box=(x0, y0, x0 + cw, y0 + ch))
        out[i] = np.asarray(im, np.float32)
    out -= out.mean(axis=(1, 2), keepdims=True)
    out /= (out.std(axis=(1, 2), keepdims=True) + 2.0)        # a flat (black, white) frame correlates with nothing
    return out.reshape(n, -1)


def match_final(final: Path, rows: list, fps: float = 4.0) -> dict:
    """{clip name: (start, end)} where each clip is seen in the finished video — for a job rendered elsewhere (a farm
    pod sends back the mp4, not plan.json). Small gray frames, correlated at a few insets and push-ins and a slower
    playback; a clip that matches nothing well is left out (its time is then estimated from its sentence)."""
    import numpy as np
    fin = _gray(final, fps)
    if not len(fin):
        return {}
    scales = (0.78, 0.88, 1.0, 1.12, 1.25)
    full = _views(fin, 1.0)
    fin_v = {s: (_views(fin, s) if s < 1 else full) for s in scales}
    found = {}
    for r in rows:
        p = Path(r["path"])
        if not p.exists():
            continue
        clip = _gray(p, fps, timeout=120)
        if len(clip) < 3:
            continue
        best = (0.0, None, 0.0)
        for s in scales:
            cv = _views(clip, 1.0 if s <= 1 else s)
            with np.errstate(all="ignore"):                       # (macOS Accelerate warns on clean matmuls)
                M = np.nan_to_num(cv.astype(np.float64) @ fin_v[s].T.astype(np.float64) / cv.shape[1])
            for off in sorted({0, max(0, len(clip) // 2 - 4)}):
                ks = np.arange(off, min(len(clip), off + 8))
                for slow in (1.0, 1.2, 1.35):
                    idx = np.round((ks - off) * slow).astype(int)
                    span = len(fin) - idx[-1]
                    if span <= 0:
                        continue
                    sc = M[ks[:, None], idx[:, None] + np.arange(span)[None, :]].mean(axis=0)
                    t = int(sc.argmax())
                    if sc[t] > best[0]:
                        best = (float(sc[t]), (t - off * slow) / fps, slow)
        if best[0] >= 0.6 and best[1] is not None:
            found[p.name] = (max(0.0, best[1]), best[1] + float(r.get("dur") or 4.0) * best[2], round(best[0], 2))
    # a clip only runs until the next one is seen
    order = sorted(found.items(), key=lambda kv: kv[1][0])
    for (n1, v1), (n2, v2) in zip(order, order[1:]):
        if v2[0] < v1[1]:
            found[n1] = (v1[0], max(v1[0] + 1.0, v2[0]), v1[2])
    return found


def placements(engine, job: Path, rows: list) -> dict:
    """{clip name: {"t", "end", "how", "on"}} — when each clip is on screen. plan.json (a local render) knows it
    exactly; else the finished video (match_final); else the sentence the timeline puts it on (_footage_lines)."""
    out = {}
    names = {Path(r["path"]).name: r for r in rows}
    try:
        plan = json.loads((job / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        plan = None
    if isinstance(plan, list) and plan and all(isinstance(e, list) and len(e) >= 4 for e in plan):
        t = 0.0
        for e in plan:
            try:
                kind, path, dur = str(e[0]), str(e[1]), float(e[3])
            except (TypeError, ValueError):
                continue
            n = Path(path).name
            if kind == "video" and n in names and n not in out:
                out[n] = {"t": round(t, 2), "end": round(t + dur, 2), "how": "plan", "on": True}
            t += dur
        for n in names:
            out.setdefault(n, {"t": None, "end": None, "how": "plan", "on": False})
        return out
    final = _final_video(job)
    if final is not None:
        try:
            seen = match_final(final, rows)
        except Exception as e:                                   # noqa: BLE001 - the estimate is still there
            _log(engine, f"footjudge: could not match the finished video ({str(e)[:80]}) — estimating")
            seen = {}
        for n, (a, b, sc) in seen.items():
            out[n] = {"t": round(a, 2), "end": round(b, 2), "how": f"final {sc}", "on": True}
    line_at = {}
    try:
        if engine is not None and hasattr(engine, "_footage_lines"):
            line_at = engine._footage_lines(job)
    except Exception:                                            # noqa: BLE001
        line_at = {}
    for n, r in names.items():
        if n in out:
            continue
        t = line_at.get(n)
        if t is None:
            out[n] = {"t": None, "end": None, "how": "unknown", "on": None}
        else:
            out[n] = {"t": round(float(t), 2), "end": round(float(t) + max(3.0, float(r.get("dur") or 4.0)), 2),
                      "how": "estimate" if final is None else "estimate (not seen in the video)",
                      "on": None if final is None else False}
    return out


# ── where a clip comes from ───────────────────────────────────────────────────────────────────────────────────────
_CATS: dict = {}


def catalog(ydir: Path, vid: str) -> dict:
    key = (str(ydir), vid)
    if key not in _CATS:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(vid))[:110]
        try:
            _CATS[key] = json.loads((ydir / "catalog" / f"{safe}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _CATS[key] = {}
    return _CATS[key]


def shot_note(ydir: Path, vid: str, start: float) -> str:
    """What the watcher wrote about the shot a clip was cut from."""
    best, note = 9e9, ""
    for sh in catalog(ydir, vid).get("shots") or []:
        a, b = _sec(sh.get("start")), _sec(sh.get("end"))
        if a < 0:
            continue
        d = 0.0 if a - 0.5 <= start <= b else min(abs(a - start), abs(b - start))
        if d < best:
            best, note = d, str(sh.get("shows") or "")
    return note if best <= 3.0 else ""


# ── frames and sheets ─────────────────────────────────────────────────────────────────────────────────────────────
def _font(size: int):
    from PIL import ImageFont
    for f in ("/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def frames(path: Path, dur: float = 0.0, n: int = 3) -> list:
    """`n` frames of a clip (PIL, TILE_W x TILE_H) spread from its start to its end."""
    from PIL import Image
    dur = float(dur or 0) or 4.0
    fr = FRACS if n == 3 else tuple((k + 0.5) / n for k in range(n))
    out = []
    for f in fr:
        got = None
        for t in (dur * f, 0.0):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                                "-vf", f"scale={TILE_W}:{TILE_H}", "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
                               capture_output=True, timeout=60)
            if r.stdout:
                try:
                    got = Image.open(io.BytesIO(r.stdout)).convert("RGB")
                    break
                except Exception:                                # noqa: BLE001
                    got = None
        out.append(got or Image.new("RGB", (TILE_W, TILE_H), (0, 0, 0)))
    if n == 3:
        out.append(corners(path, dur * 0.5))
    return out


def corners(path: Path, t: float):
    """The four corners of the frame at `t`, each a fifth of the full picture enlarged into one TILE_W x TILE_H tile
    (top-left, top-right / bottom-left, bottom-right) — a channel bug is a few dozen pixels on a 1080p frame and
    all but vanishes on a 512-wide thumbnail."""
    from PIL import Image
    tile = Image.new("RGB", (TILE_W, TILE_H), (255, 0, 255))
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(path), "-frames:v", "1",
                        "-vf", "scale=1920:1080", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"],
                       capture_output=True, timeout=60)
    try:
        im = Image.open(io.BytesIO(r.stdout)).convert("RGB")
    except Exception:                                        # noqa: BLE001
        return tile
    cw, ch, w2, h2 = 400, 225, TILE_W // 2 - 2, TILE_H // 2 - 2
    for k, (x, y) in enumerate(((0, 0), (1920 - cw, 0), (0, 1080 - ch), (1920 - cw, 1080 - ch))):
        tile.paste(im.crop((x, y, x + cw, y + ch)).resize((w2, h2)), ((k % 2) * (w2 + 4), (k // 2) * (h2 + 4)))
    return tile


def sheet(rows: list, dest: Path, captions: bool = False) -> Path:
    """A contact sheet: per row a label (C1 ...) and its frames; `captions`: a line of text under each row."""
    from PIL import Image, ImageDraw
    cap_h = 34 if captions else 0
    W = LABEL_W + TILE_W * max([len(r["frames"][:4]) for r in rows] or [3]) + 12
    H = len(rows) * (TILE_H + cap_h + 6)
    im = Image.new("RGB", (W, max(1, H)), (24, 24, 24))
    d = ImageDraw.Draw(im)
    big, small = _font(44), _font(21)
    for i, row in enumerate(rows):
        y = i * (TILE_H + cap_h + 6)
        d.rectangle([0, y, LABEL_W - 6, y + TILE_H], fill=(245, 245, 245))
        d.text((14, y + TILE_H // 2 - 26), row["label"], fill=(0, 0, 0), font=big)
        for k, f in enumerate(row["frames"][:4]):
            im.paste(f, (LABEL_W + k * (TILE_W + 4), y))
        if captions:
            d.text((8, y + TILE_H + 5), row.get("caption", "")[:150], fill=(255, 220, 120), font=small)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=84)
    return dest


# ── the eyes ──────────────────────────────────────────────────────────────────────────────────────────────────────
_NO_SCHEMA: set = set()       # direct Gemini models that refused the verdict schema (HTTP 400) in this process
_THROTTLED: dict = {}         # eyes -> when they last answered 429 / 503 (the wide judge pool stays off for a while)


def _busy(who: str, r) -> bool:
    """Notes that these eyes answered "too busy" just now (for the wide pool); always True."""
    _THROTTLED[str(who).lower()] = time.time()
    return True


def verdict_schema(labels: list, literal: bool = False) -> dict:
    """F2: the answer's shape as a Gemini responseSchema (OpenAPI subset): one object per shot on the sheet — every
    label exactly once (enum, min = max items), a verdict of VERDICTS, under literal rules a match of MATCHES — so the
    eyes cannot leave a shot out or invent a verdict (25 of 54 first-look sheets were asked again on 2026-10-10).
    The fields in the prompt's own order (the reason after the verdict, as the prompt asks)."""
    props = {"id": {"type": "STRING", "format": "enum", "enum": [str(x) for x in labels]},
             "verdict": {"type": "STRING", "format": "enum", "enum": list(VERDICTS)}}
    order = ["id", "verdict"]
    if literal:
        props["match"] = {"type": "STRING", "format": "enum", "enum": list(MATCHES)}
        order.append("match")
    props.update(problem={"type": "STRING"}, where={"type": "STRING"}, reason={"type": "STRING"})
    order += ["problem", "where", "reason"]
    return {"type": "ARRAY", "minItems": len(labels), "maxItems": len(labels),
            "items": {"type": "OBJECT", "properties": props, "required": list(order), "propertyOrdering": order}}


def _busy_args(busy_s: float = None) -> dict:
    """The Backoff of one sheet the eyes answer 429 / 503: 20, 45, 80 s as before (145 s) — or, under busy_cap (the
    footage gate in stage 4, where the render waits on every sheet), only the waits that fit in `busy_s`; then the
    next eyes take the sheet (Armáda 10-16: two first-look sheets sat ~140 s on a busy Gemini)."""
    legacy, budget = (20, 45, 80), 145.0
    if busy_s is not None:
        keep, tot = [], 0.0
        for w in legacy:
            if tot + w > float(busy_s):
                break
            keep.append(w)
            tot += w
        legacy, budget = tuple(keep), max(0.0, float(busy_s))
    return {"budget": budget, "legacy": legacy, "default": False}


# ── speed 10-23 (d1, FRONTIER_FAST_GEMINI_FREE, on by default): a free Gemini key is not a six-sheet key ─────────────
# fix1 (code 0187481, Concorde 20-min clone on the MacBook): the stage-4 footage gate took 593 s (gate.footage.look 240,
# fill 311, cuts 42) against 160 s on the original run. footjudge sent six sheets at once (FRONTIER_FAST_JUDGE_WORKERS)
# to a key ~/.frontier/quotas.json knew as free; Gemini answered 503 and 429 "You exceeded your current quota" (its
# per-minute limit), every sheet sat out its 20 s (busy_cap) and gave up, the shared breaker opened for 120 s only after
# three in a row — then Claude judged. On the original run the key's day was already spent: Claude at once, and fast.
#   - a key known to be on the free tier (quotas.free; learned from a 429 naming the tier, youtube.gemini_tier) takes
#     FOOTJUDGE_GEMINI_FREE_PAR (2) sheets at once; a sheet that finds them taken goes to the next eyes at once (ask)
#   - a free key's first quota 429 rests Google's own Gemini eyes FOOTJUDGE_GEMINI_429_S (600 s) in footjudge (the
#     watcher's breaker counts it as before; a spent day — any key's — goes to quotas.py and the shared breaker, as the
#     watcher's does)
#   - a free key's 503 is asked once more after FOOTJUDGE_GEMINI_503_S (5 s), then the next eyes take the sheet
# Only while other eyes can take the sheet: eyes that are the last a sheet has are waited on as before, and a key not
# known free (a paid one) is waited on as before too. The prompt, the sheet and the verdict rules are the same — only
# which eyes answer and how long they are waited on change. 0: as before.
# Review 10-23 (d1 v2): a sheet handed on by d1 (slots full, resting, a quick 429 / 503) comes back to Gemini ONCE as
# its last eyes when the eyes after it fail (ask: Claude counts as "able" with no key behind it — kie without
# ANTHROPIC_API_KEY, a plan limit — and those sheets were left unjudged); a look that asks Gemini or OpenLux first
# (prefer: the second look past the Claude budget, STRICT_GEMINI) never hands a sheet to Claude early, nor counts
# Claude's pool in its own (_spare_claude); and the eyes after the free key take at most their own pool's sheets at once
# (_HANDOFF.others, from _judge_pass), so a resting key never turns its two workers into two more Claude Code calls.
_EYES_REST: dict = {}         # eyes -> (until, why): resting after a quota 429 (this process, footjudge only)
_HANDOFF = threading.local()  # .later: other eyes can take the sheet this thread's ask() hands _gemini (None: unknown);
#                               .handed: _gemini handed the sheet on (d1's quick 429 / 503); .others: the pass's
#                               semaphore for the eyes after a capped free key (None: no limit, as before)


def _gfree() -> bool:
    try:
        import youtube as yt
        return yt._fast("GEMINI_FREE")
    except Exception:                                            # noqa: BLE001
        return False


def _num(name: str, default: float) -> float:
    try:
        return float(_env(name) or default)
    except ValueError:
        return float(default)


def _known_free() -> bool:
    """Google's own Gemini key is known to be on the free tier (quotas.free) and the switch is on."""
    if not _gfree() or not _env("GEMINI_API_KEY"):
        return False
    try:
        import quotas
        return quotas.free("gemini")
    except Exception:                                            # noqa: BLE001 - unsure: not known free
        return False


def _free_cap() -> int:
    """Sheets at once on Google's own Gemini key: FOOTJUDGE_GEMINI_FREE_PAR (2; 0: no cap) when the key is known free,
    else 0 (no cap, as before)."""
    return max(0, int(_num("FOOTJUDGE_GEMINI_FREE_PAR", 2))) if _known_free() else 0


def _spare_claude(prefer: str) -> bool:
    """A look that asks Gemini or the relay first on purpose (prefer: the second look past this video's Claude budget,
    FRONTIER_TOKEN_AB_STRICT_GEMINI, FOOTJUDGE_SECOND=gemini): d1 never hands its sheets to Claude early — Claude stays
    the last eyes, reached only as before (review 10-23)."""
    return _gfree() and str(prefer or "").strip().lower() in ("gemini", "openlux")


def _others():
    """The pass's limit on the eyes after a capped free key (_HANDOFF.others), else a no-op."""
    lim = getattr(_HANDOFF, "others", None) if _gfree() else None
    if lim is not None:
        return lim
    import contextlib
    return contextlib.nullcontext()


def _resting(who: str) -> bool:
    return _gfree() and (_EYES_REST.get(who) or (0.0, ""))[0] > time.time()


def _rest(who: str, r) -> None:
    """These eyes answered a quota 429: not asked first for FOOTJUDGE_GEMINI_429_S (600 s)."""
    s = max(0.0, _num("FOOTJUDGE_GEMINI_429_S", 600.0))
    was = _resting(who)
    why = ("its day quota is spent (HTTP 429)" if re.search(r"PerDay", str(getattr(r, "text", "") or ""))
           else "its per-minute quota is used up (HTTP 429)")
    _EYES_REST[who] = (max((_EYES_REST.get(who) or (0.0, ""))[0], time.time() + s), why)
    if not was:
        _yt_event("judge_eyes_rest", who=who, rest_s=round(s), err=" ".join(str(getattr(r, "text", "") or "")
                                                                        .split())[:140])
        try:
            import youtube as yt
            yt._say(f"    footjudge: {who} — {why}; the next eyes judge for {s / 60:.0f} min (FRONTIER_FAST_GEMINI_FREE)")
        except Exception:                                        # noqa: BLE001
            pass


def _quota_429(r) -> bool:
    """A 429 that is Google's quota answer ("You exceeded your current quota", RESOURCE_EXHAUSTED), not a bare "busy"."""
    if getattr(r, "status_code", None) != 429:
        return False
    return bool(re.search(r"exceeded your current quota|RESOURCE_EXHAUSTED|quota", str(getattr(r, "text", "") or ""),
                          re.I))


def _able(who: str, engine) -> bool:
    """Whether these eyes could take a sheet now (a key, not refused, its breaker closed; Claude: an engine)."""
    if who == "claude":
        return engine is not None and hasattr(engine, "claude_vision")
    key = {"gemini": "GEMINI_API_KEY", "openlux": "OPENLUX_API_KEY"}.get(who)
    if not key or not _env(key) or who in _DEAD:
        return False
    try:
        import youtube as yt
        return not yt.breaker(who).is_open()
    except Exception:                                            # noqa: BLE001
        return True


def _gemini(prompt: str, images: list, relay: bool = False, schema: dict = None, busy_s: float = None) -> str:
    """Gemini's native generateContent with the sheets inline — Google's own key, or the same body through the
    OpenLux relay. Models newest first; a busy minute is waited out; a 200 with an error body is a failure.
    `schema` (F2, direct Gemini only — the relay drops schemas): the answer must have this shape; a model that
    refuses it (HTTP 400) is asked once more without it, and not given it again in this process. d1
    (FRONTIER_FAST_GEMINI_FREE): when ask() says other eyes can take the sheet (_HANDOFF.later), a quota 429 from
    Google's own key is not waited on and a free key's 503 is asked once more after FOOTJUDGE_GEMINI_503_S (5 s);
    the last eyes, or a direct caller: the waits as before."""
    import requests
    import youtube as yt
    if relay:
        key = _env("OPENLUX_API_KEY")
        base = (_env("OPENLUX_BASE_URL") or "https://api.openlux.ai").rstrip("/")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        models = [_env("OPENLUX_MODEL")] if _env("OPENLUX_MODEL") else list(yt.OPENLUX_MODELS)
    else:
        key = _env("GEMINI_API_KEY")
        base = "https://generativelanguage.googleapis.com"
        headers = {"x-goog-api-key": key}
        models = [_env("GEMINI_MODEL")] if _env("GEMINI_MODEL") else list(yt.GEMINI_MODELS)
    if not key:
        raise RuntimeError("no key")
    parts = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(Path(p).read_bytes()).decode()}}
             for p in images] + [{"text": prompt}]
    body = {"contents": [{"parts": parts}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    who, last = ("OpenLux" if relay else "Gemini"), ""
    own = not relay and _gfree()                                 # (d1: Google's own key, the switch on)
    quick = own and bool(getattr(_HANDOFF, "later", False))      # (other eyes can take the sheet)
    # (d1: the watcher's tier note — an older youtube.py, kept beside a `.new` by update.py, has none: nothing learned)
    tier = (getattr(yt, "gemini_tier", None) if own else None) or (lambda lane, r=None: True)
    for model in models:
        url = f"{base}/v1beta/models/{model}:generateContent"
        # F2 schema: FRONTIER_FAST_JUDGE_SCHEMA=1 (default off: the plan waits for a Q11-logged render first)
        use = (schema if (schema and not relay and model not in _NO_SCHEMA and yt._fast("JUDGE_SCHEMA", False))
               else None)
        sent = dict(body, generationConfig=dict(body["generationConfig"], responseSchema=use)) if use else body
        # Frontier 6 speed (10-16, Q4): a Gemini 3 Flash looks at YT_WATCH_THINKING ("low"), not at Gemini 3's default
        # "high" thinking (youtube.gemini_thinking; FRONTIER_FAST_WATCH_THINK=0: nothing sent, as before)
        think = yt.gemini_thinking(model, base) if hasattr(yt, "gemini_thinking") else {}
        if think:
            sent = dict(sent, generationConfig=dict(sent["generationConfig"], thinkingConfig=think))
        r = requests.post(url, headers=headers, json=sent, timeout=yt._timeout(300))
        if think and r.status_code == 400 and re.search(r"think", r.text or "", re.I):
            yt.gemini_no_think(base, model, r, f"footjudge {who}")      # asked again without it, never offered again
            sent = dict(sent, generationConfig={k: v for k, v in sent["generationConfig"].items()
                                                if k != "thinkingConfig"})
            r = requests.post(url, headers=headers, json=sent, timeout=yt._timeout(300))
        # a busy minute is waited 20, 45, 80 s as before, and logged (Q3, FRONTIER_FAST_BACKOFF=1 — default off until a
        # Q11-logged render is compared: as long as the server asks)
        bo = yt.Backoff(f"footjudge {who} {model}", **_busy_args(busy_s))

        def settle(r, payload):
            """The busy answers of one request waited out (`bo`), or — d1, another eyes behind these — handed on."""
            again503 = 0
            while r.status_code in (429, 503) and _busy(who, r):
                if own:
                    tier("gemini", r)                            # a 429 naming the free tier: the key is known free
                    if _quota_429(r) and _known_free():          # (a paid key's 429: waited as before)
                        _rest("gemini", r)
                        if quick:
                            _yt_event("backoff_give_up", who=f"footjudge {who} {model}", status=429, tries=bo.n + 1,
                                      waited_s=round(bo.waited, 1), hint_s=round(yt.retry_after(r), 1), d1=True)
                            _HANDOFF.handed = True               # (ask: Gemini comes back once if the next eyes fail)
                            break                                # not waited on: the next eyes take the sheet
                    elif r.status_code == 503 and quick and _known_free():
                        if again503:
                            _yt_event("backoff_give_up", who=f"footjudge {who} {model}", status=503, tries=2,
                                      waited_s=round(bo.waited, 1), hint_s=0.0, d1=True)
                            _HANDOFF.handed = True
                            break                                # the next eyes take the sheet
                        again503 = 1
                        d = max(0.0, _num("FOOTJUDGE_GEMINI_503_S", 5.0))
                        _yt_event("backoff", who=f"footjudge {who} {model}", status=503, wait_s=round(d, 1),
                                  hint_s=0.0, attempt=2, d1=True)
                        time.sleep(d)
                        r = requests.post(url, headers=headers, json=payload, timeout=yt._timeout(300))
                        continue
                if not bo.wait(r):
                    break
                r = requests.post(url, headers=headers, json=payload, timeout=yt._timeout(300))
            return r
        r = settle(r, sent)
        if use is not None and r.status_code == 400:
            # F2: a model (or a key's API version) that will not take the schema answers as before, without it
            _NO_SCHEMA.add(model)
            _yt_event("judge_schema_refused", who=who, model=model, err=" ".join((r.text or "").split())[:140])
            r = requests.post(url, headers=headers, json=body, timeout=yt._timeout(300))
            r = settle(r, body)
        if r.status_code == 404 or (r.status_code in (400, 403, 503) and re.search(r"model", r.text or "", re.I)
                                    and re.search(r"not (found|exist|support|available)|no available|invalid model",
                                                  r.text or "", re.I)):
            last = f"{model}: {r.text[:80]}"
            continue
        if not r.ok:
            extra = ""
            if own and r.status_code == 429:
                # d1: the quota's scope and the server's "come back in", as the watcher writes them — a spent day then
                # opens the shared breaker and rests the key in quotas.py for every Frontier here, not just footjudge
                hint = yt.retry_after(r)
                day = bool(re.search(r"PerDay", r.text or ""))
                extra = (f" (quota spent{' per day' if day else ''}, retry in {hint:.0f} s)" if hint >= 600 or day
                         else (f" (retry in {hint:.0f} s)" if hint else ""))
                try:
                    import quotas
                    quotas.bad_answer("gemini", f"{who} HTTP 429{extra}: {r.text[:160]}", hint)
                except Exception:                                # noqa: BLE001 - accounting never costs the sheet
                    pass
            raise RuntimeError(f"{who} HTTP {r.status_code}{extra}: {r.text[:160]}")
        try:
            d = r.json()
        except ValueError:
            raise yt.ProviderDown(f"{who}: answer was not JSON")
        ps = (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        text = "".join(p.get("text", "") for p in ps if not p.get("thought"))
        if not text:
            raise (yt.ProviderDown if d.get("error") else RuntimeError)(f"{who} said: {str(d.get('error') or d)[:160]}")
        return text
    raise RuntimeError(f"no {who} model answered ({last})")


_DEAD: set = set()            # eyes refused for good in this process (a 401/403 key): not asked again
NOTE = {"replace": ""}        # why the last replacement search stopped early (YouTube refusing this machine)


def _via(who: str, call):
    """One call to a provider through its breaker (youtube.breaker, shared with the watcher: an OpenLux outage or a
    refused Gemini key seen there is not waited on here again). FRONTIER_FAST_BREAKERS=0: straight through."""
    import youtube as yt
    return yt.through(who, call)


def _yt_step(name: str, job=None):
    """youtube._Step: the wall time of one footjudge phase in the job's _timings.jsonl (speedlog), or nothing."""
    try:
        import youtube as yt
        return yt._Step(name, job)
    except Exception:                                            # noqa: BLE001
        import contextlib
        return contextlib.nullcontext()


def _yt_set_job(job) -> None:
    try:
        import youtube as yt
        yt._set_job(job)
    except Exception:                                            # noqa: BLE001
        pass


def _yt_event(kind: str, **fields) -> None:
    """A wait / retry / fallback line in the job's _events.jsonl (youtube._event -> speedlog); never fails."""
    try:
        import youtube as yt
        yt._event(kind, **fields)
    except Exception:                                            # noqa: BLE001
        pass


# ── token diet, the LOSSY levers (footage step 2): OFF until their A/B (TOKEN_PLAN.md §5.2, Ověření V3 / V5.5) ────────
#   FRONTIER_TOKEN_AB_SHEET_RESIZE=1   the contact sheets Claude reads shrunk to FOOTJUDGE_CLAUDE_EDGE (1568) px on the
#                                      longer side (2180 x 1764 today); Gemini / OpenLux get the sheet as before
#   FRONTIER_TOKEN_AB_STRICT_GEMINI=1  a strict literal look (autostyle, WORKSHOP, NOCTURNE) asks Gemini first when there
#                                      is a direct Gemini key (V3: Claude first today); a reject still gets Claude's
#                                      second look (FOOTJUDGE_SECOND)
# FRONTIER_TOKEN_DIET=0 turns both off. A verdict judged under either is cached apart from today's (verdict_keys).
CLAUDE_EDGE = max(256, int(os.environ.get("FOOTJUDGE_CLAUDE_EDGE", "1568")))


def _ab(name: str) -> str:
    """A LOSSY token-diet lever (youtube._ab / make_video._token_ab): "" unless FRONTIER_TOKEN_AB_<name> is set."""
    if (os.environ.get("FRONTIER_TOKEN_DIET") or "1").strip() == "0":
        return ""
    v = (os.environ.get("FRONTIER_TOKEN_AB_" + name) or "").strip().lower()
    if v in ("", "0", "off", "no", "false"):
        return ""
    return "1" if v in ("1", "on", "yes", "true") else v


def _strict_first(strict: bool) -> str:
    """The eyes a look asks first: "" (the usual order) unless the look is strict literal — then Claude (V3), or with
    FRONTIER_TOKEN_AB_STRICT_GEMINI and a direct Gemini key, Gemini. FOOTJUDGE_VISION, when set, chooses as before."""
    if _env("FOOTJUDGE_VISION") or not strict:
        return ""
    if _ab("STRICT_GEMINI") and _env("GEMINI_API_KEY") and "gemini" not in _DEAD:
        return "gemini"
    return "claude"


def _for_claude(images: list) -> tuple:
    """([image paths Claude reads], [temporary files to remove]) — with FRONTIER_TOKEN_AB_SHEET_RESIZE each sheet larger
    than CLAUDE_EDGE px on its longer side as a shrunk copy beside it (<sheet>.c1568.jpg); anything that fails, or the
    lever off: the sheet itself."""
    paths = [str(p) for p in images]
    if not _ab("SHEET_RESIZE"):
        return paths, []
    out, tmp = [], []
    for p in paths:
        try:
            from PIL import Image
            with Image.open(p) as im:
                w, h = im.size
                if max(w, h) <= CLAUDE_EDGE:
                    out.append(p)
                    continue
                f = CLAUDE_EDGE / float(max(w, h))
                small = im.convert("RGB").resize((max(1, int(round(w * f))), max(1, int(round(h * f)))), Image.LANCZOS)
            dest = Path(p).with_name(f"{Path(p).stem}.c{CLAUDE_EDGE}.jpg")
            small.save(dest, "JPEG", quality=88)
            out.append(str(dest))
            tmp.append(dest)
        except Exception:                                        # noqa: BLE001 - the full sheet then
            out.append(p)
    return out, tmp


def _order(prefer: str = "") -> list:
    """The eyes in the order ask() tries them — eyes whose free day is used up or that rest after unusable answers
    (quotas.py, the watchers' day account every Frontier on this computer shares) last (footage express 10-21: never
    asked first while other eyes can answer)."""
    order = [w for w in ("gemini", "openlux", "claude") if w not in _DEAD]
    first = (prefer or _env("FOOTJUDGE_VISION")).lower()
    if first in order:
        order.remove(first)
        order.insert(0, first)
    try:
        import quotas
        order = quotas.next_lane(order)
    except Exception:                                            # noqa: BLE001 - the order as it was
        pass
    if _gfree():                                                 # d1: eyes resting after a quota 429 go last too —
        # behind the other eyes before Claude only, on a look that spares Claude (never moved earlier)
        cut = order.index("claude") if _spare_claude(prefer) and "claude" in order else len(order)
        head = order[:cut]
        order = [w for w in head if not _resting(w)] + [w for w in head if _resting(w)] + order[cut:]
    return order


def _named(engine, kind: str):
    """youtube._named (token diet): the engine's claude_step(kind) around a look's Claude call, or nothing."""
    try:
        import youtube as yt
        return yt._named(engine, kind)
    except Exception:                                            # noqa: BLE001
        import contextlib
        return contextlib.nullcontext()


def _can_system(engine) -> bool:
    """The engine can send Claude a separate system prompt that its route caches (youtube._has_system:
    make_video.claude_system, not a farm pod / kie / FRONTIER_TOKEN_SYSTEM=0, FRONTIER_TOKEN_FOOTAGE_SYSTEM on)."""
    try:
        import youtube as yt
        return bool(yt._has_system(engine))
    except Exception:                                            # noqa: BLE001
        return False


def _asking(engine, kind: str, system: str = ""):
    """youtube._asking (token diet): the Claude call named `kind` ("" keeps the caller's), `system` — an exact prefix
    of the prompt — sent as the system prompt when the engine can; a no-op with an older youtube.py."""
    try:
        import youtube as yt
        return yt._asking(engine, kind, system)
    except Exception:                                            # noqa: BLE001
        import contextlib
        return contextlib.nullcontext(False)


def ask(engine, prompt: str, images: list, prefer: str = "", schema: dict = None, system: str = "",
        busy_s: float = None) -> tuple:
    """(reply, which eyes answered) — the cheapest vision that answers (`prefer`: those eyes first). `schema`: the
    answer's shape, for the direct Gemini lane only (verdict_schema). `system` (token diet): the start of `prompt` that
    is the same on every sheet (the rules) — Claude gets it as its cached system prompt and the rest as the message,
    when the engine can send one; Gemini and OpenLux always get the whole prompt. `busy_s` (busy_cap): how long busy
    eyes are waited on before the next ones. d1 (FRONTIER_FAST_GEMINI_FREE): while other eyes could take the sheet,
    Google's own Gemini is skipped when it rests after a quota 429 or when its free key already has
    FOOTJUDGE_GEMINI_FREE_PAR sheets (quotas.take) — as the last eyes a sheet has it is asked as before, waiting for a
    free slot. A sheet d1 handed on comes back to Gemini once, as its last eyes, when the eyes after it fail; a look
    that spares Claude (_spare_claude) does not count Claude as eyes to hand on to, and Gemini comes back before it."""
    order = _order(prefer)
    errs = []
    bk = {"busy_s": busy_s} if busy_s is not None else {}        # (only under busy_cap: the call as before otherwise)
    gfree = _gfree()
    spare = gfree and _spare_claude(prefer)
    back = []                                                    # (d1: Gemini put back once in `order`)

    def ahead(i):
        """The eyes d1 may hand this sheet to: those after `i` — on a look that spares Claude, those before Claude."""
        rest = order[i + 1:]
        return rest[:rest.index("claude")] if spare and "claude" in rest else rest

    def come_back(i):
        """d1 handed this sheet on: Gemini is asked once more right after the eyes it was handed to (so before Claude
        on a look that spares Claude) — there as the last eyes, waiting for its slot and its busy minutes as before."""
        if back or "gemini" in _DEAD:
            return
        back.append(1)
        order.insert(i + 1 + len(ahead(i)), "gemini")            # (always after i: the loop reaches it)

    for i, who in enumerate(order):
        later = gfree and any(_able(w, engine) for w in ahead(i))   # (d1: other eyes could take this sheet)
        try:
            if who == "gemini" and _env("GEMINI_API_KEY"):
                if not gfree:
                    return _via("gemini", lambda: _gemini(prompt, images, schema=schema, **bk)), who
                if later and _resting("gemini"):
                    errs.append(f"gemini: {_EYES_REST['gemini'][1]} — resting")
                    _yt_event("judge_eyes_skipped", who=who, why="rest")
                    come_back(i)
                    continue
                cap = _free_cap()
                held = False
                if cap:
                    import quotas
                    held = quotas.take("gemini", cap, wait=not later)
                    if not held:
                        errs.append(f"gemini: its free key has {cap} sheets at once already")
                        _yt_event("judge_eyes_skipped", who=who, why="free_full", cap=cap)
                        come_back(i)
                        continue
                _HANDOFF.later, _HANDOFF.handed = later, False
                try:
                    return _via("gemini", lambda: _gemini(prompt, images, schema=schema, **bk)), who
                finally:
                    _HANDOFF.later = None
                    if held:
                        quotas.give("gemini")
            if who == "openlux" and _env("OPENLUX_API_KEY"):
                with _others():                                  # (d1: the pass's pool for the eyes after a free key)
                    return _via("openlux", lambda: _gemini(prompt, images, relay=True, **bk)), who
            if who == "claude" and engine is not None and hasattr(engine, "claude_vision"):
                sysp = system if system and len(system) < len(prompt) and prompt.startswith(system) else ""
                seen, tmp = _for_claude(images)                  # token diet (lossy, off): a smaller sheet
                try:
                    with _others(), _asking(engine, "", sysp) as sent:
                        return engine.claude_vision(prompt[len(sysp):] if sent else prompt, seen,
                                                    max_tokens=3000), who
                finally:
                    for t in tmp:
                        try:
                            t.unlink()
                        except OSError:
                            pass
        except Exception as e:                                   # noqa: BLE001 - the next eyes take it
            errs.append(f"{who}: {str(e)[:90]}")
            _yt_event("judge_eyes_failed", who=who, err=" ".join(str(e).split())[:140])
            if re.search(r"HTTP 40[13]\b", str(e)):
                _DEAD.add(who)
                _log(engine, f"  footjudge: {who} refused this key ({' '.join(str(e).split())[:90]}) — the next eyes judge")
            if who == "gemini" and gfree and getattr(_HANDOFF, "handed", False):
                _HANDOFF.handed = False
                come_back(i)                                     # (a quick 429 / 503 handed it on)
    raise RuntimeError("no vision model answered — " + "; ".join(errs))


SECOND = """SECOND LOOK. Another editor flagged the shots below; their reasons are given. Look again, carefully and on
your own: confirm "replace" or "drop" only when the problem is really visible in the frames or really follows from the
source, otherwise say "keep". The rules are the same:

"""


# ── token diet (2026-10-12): the verdict cache ──────────────────────────────────────────────────────────────────────
# A verdict depends on the picture (the source moment and the clip cut from it) and on what the clip is held to (its
# words, its sentence's person, subject and mode, its source and the logger's note, which look, which eyes first, the
# second look's flag, the prompt). The same question is not paid for twice: <job>/footjudge/verdicts.json keeps every
# answered verdict under "video|start|end|sha1(all that)" — a re-run of the job reads it, and so does the story's other
# language version (F5): youtube.story_open gives a beat that tells a source beat in another language the source's own
# words too (`story_words`), and the story source's verdicts.json is read beside the job's own.
# FRONTIER_TOKEN_VERDICT_CACHE=0: every clip is judged again. "Redo everything" (youtube.fetch_clips' force, or
# `footjudge.py <job> --no-cache`) reads none of it (fresh_verdicts) and writes the fresh verdicts; the job's own key
# also carries the title, the pick's line, the sentences around it and the job's Redo salt (llm_cache.redo_salt).
VERDICT_FILE = "verdicts.json"
_VC_LOCK = threading.Lock()
_VC_SIG: list = []
_VC_FRESH: dict = {}             # out_dir -> how many fresh_verdicts() are open on it (Redo: nothing read from the file)


def _vc_on() -> bool:
    if (os.environ.get("FRONTIER_TOKEN_DIET") or "1").strip() == "0":
        return False
    return (os.environ.get("FRONTIER_TOKEN_VERDICT_CACHE") or "1").strip() != "0"


def _vc_sig() -> str:
    """The prompts' fingerprint: an edit of the rules asks every clip again."""
    if not _VC_SIG:
        import hashlib
        _VC_SIG.append(hashlib.sha1(f"{JUDGE_V}\n{PROMPT}\n{LITERAL_RULES}\n{SECOND}".encode("utf-8")).hexdigest()[:12])
    return _VC_SIG[0]


def verdict_keys(it: dict, look: str, prefer: str = "", title: str = "", salt: str = "", write: bool = False) -> list:
    """The cache keys of one item's verdict: this job's own question first (its words, the title, the pick's line, the
    sentences around it, the job's Redo `salt`), then (a language version) the story source's words for the same
    sentence. `write`: also the key a language version of this story reads it under (the words alone). [] for an item
    without a known moment or clip file."""
    import hashlib
    r = it.get("row") or {}
    try:
        vid, s, e = str(r["video"]), float(r["start"]), float(r["end"])
        size = Path(it["path"]).stat().st_size
    except (KeyError, TypeError, ValueError, OSError):
        return []
    if not vid or vid == "None":
        return []
    # (the eyes asked first as _order() chooses them: `prefer`, else FOOTJUDGE_VISION)
    base = [_vc_sig(), look, str(prefer or _env("FOOTJUDGE_VISION")).lower(), bool(it.get("subject")),
            str(it.get("person") or ""),
            str(it.get("subject") or ""), str(it.get("mode") or ""), str(it.get("src") or ""), str(it.get("note") or ""),
            str(it.get("_flag") or "") if look == "second" else "", int(size)]
    if _ab("SHEET_RESIZE"):                                  # (a lossy A/B arm's verdicts never stand in for today's)
        base.append(f"sheet<={CLAUDE_EDGE}")
    words = str(it.get("words") or "")
    own = base + [words, str(title or ""), str(it.get("line") or ""), str(it.get("context") or "")]
    if salt:                                                 # (before the first Redo: no salt, the same keys)
        own.append(f"redo:{salt}")
    arms = [own]
    if write:
        arms.append(base + [words])                          # what a language version of this story asks under
    sw = str(it.get("story_words") or "")[:420]
    if sw and sw != words:
        arms.append(base + [sw])                             # (F5) the story source's own words for this sentence
    return [f"{vid}|{s:.2f}|{e:.2f}|" + hashlib.sha1(json.dumps(arm, ensure_ascii=False).encode("utf-8"))
            .hexdigest()[:20] for arm in arms]


def _vc_files(out_dir: Path) -> list:
    """The job's own verdicts.json, then its story source's (youtube/story.json, F5) — read in that order."""
    out = [Path(out_dir) / VERDICT_FILE]
    try:
        src = json.loads((Path(out_dir).parent / "youtube" / "story.json").read_text(encoding="utf-8")).get("source")
        if src and Path(src).resolve() != Path(out_dir).parent.resolve():
            out.append(Path(src) / "footjudge" / VERDICT_FILE)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return out


def _vc_read(out_dir: Path) -> dict:
    got = {}
    for f in reversed(_vc_files(out_dir)):                   # the job's own answers win
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and isinstance(d.get("verdicts"), dict):
            got.update({k: v for k, v in d["verdicts"].items() if isinstance(v, dict) and v.get("verdict") in VERDICTS})
    return got


def _vc_write(out_dir: Path, new: dict) -> None:
    """Adds answered verdicts to the job's verdicts.json (whole-file replace, so a reader never sees half of it)."""
    if not new:
        return
    f = Path(out_dir) / VERDICT_FILE
    with _VC_LOCK:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            have = d.get("verdicts") if isinstance(d, dict) and isinstance(d.get("verdicts"), dict) else {}
        except (OSError, ValueError):
            have = {}
        have.update(new)
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(json.dumps({"v": 1, "verdicts": have}, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(f)
        except OSError:
            pass


_BUSY_CAP: dict = {}             # out_dir -> seconds busy eyes are waited on per sheet judged into it (busy_cap)


class busy_cap:
    """`with busy_cap(out_dir, 20):` — every sheet judged into `out_dir` waits at most that long on busy (429 / 503)
    eyes, then the next eyes take it (the footage gate in stage 4: the render waits on it; the fetch keeps its 145 s).
    Keyed by the folder, not the thread, as fresh_verdicts is: the replacement cuts judge on worker threads."""

    def __init__(self, out_dir, seconds: float):
        self.key, self.s = str(Path(out_dir).resolve()), max(0.0, float(seconds))

    def __enter__(self):
        with _VC_LOCK:
            _BUSY_CAP[self.key] = self.s
        return self

    def __exit__(self, *exc):
        with _VC_LOCK:
            _BUSY_CAP.pop(self.key, None)
        return False


def _busy_for(out_dir):
    try:
        return _BUSY_CAP.get(str(Path(out_dir).resolve()))
    except (OSError, RuntimeError, TypeError):
        return None


class fresh_verdicts:
    """`with fresh_verdicts(out_dir):` — every look inside judges afresh (Redo everything: youtube.fetch_clips' force,
    `footjudge.py <job> --no-cache`): <out_dir>/verdicts.json is not read, the fresh verdicts are still written. Keyed by
    the folder, not the thread: the replacement rounds judge on worker threads. `on` False: nothing changes."""

    def __init__(self, out_dir, on: bool = True):
        self.key = str(Path(out_dir).resolve()) if on else ""

    def __enter__(self):
        if self.key:
            with _VC_LOCK:
                _VC_FRESH[self.key] = _VC_FRESH.get(self.key, 0) + 1
        return self

    def __exit__(self, *exc):
        if self.key:
            with _VC_LOCK:
                n = _VC_FRESH.get(self.key, 0) - 1
                if n > 0:
                    _VC_FRESH[self.key] = n
                else:
                    _VC_FRESH.pop(self.key, None)
        return False


def _vc_fresh(out_dir: Path) -> bool:
    try:
        key = str(Path(out_dir).resolve())
    except OSError:
        return False
    with _VC_LOCK:
        return bool(_VC_FRESH.get(key))


def _vc_salt(out_dir: Path) -> str:
    """The job's Redo salt (llm_cache.redo_salt: <job>/llm_redo.json, bumped by "Redo everything"), "" without one."""
    try:
        import llm_cache
        return str(llm_cache.redo_salt(Path(out_dir).parent) or "")
    except Exception:                                        # noqa: BLE001 - no salt: the keys as before
        return ""


def _channel_rule(engine) -> str:
    """The channel's own rule for every shot (look.youtube.judge_rule), e.g. a period channel that shows nothing filmed
    after its war — a collector's hands opening a can passed as "illustrative" under rule 5 before (2026-10-14)."""
    try:
        look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(getattr(engine, "_STYLE_NOW", "") or "") or {})
                .get("look") or {})
        r = str(((look.get("youtube") or {}) if isinstance(look.get("youtube"), dict) else {}).get("judge_rule") or "")
    except (AttributeError, TypeError):
        r = ""
    return f"6. THIS CHANNEL — {r.strip()}" if r.strip() else ""


def _judge_pass(engine, items: list, title: str, out_dir: Path, tag: str, batch_n: int, prefer: str = "",
                second: bool = False) -> dict:
    """One look at every item, `batch_n` clips per contact sheet (FOOTJUDGE_WORKERS sheets at a time, default 3);
    ids the answer left out are asked once more. Token diet: a clip judged before under the same words (this job's or
    its story source's verdicts.json) is not asked again; the rules go as Claude's cached system prompt."""
    from concurrent.futures import ThreadPoolExecutor
    res = {}
    todo = list(items)
    look = "second" if second else "first"
    kind = "footjudge.second" if second else ("footjudge.cand" if str(tag).startswith("cand") else "footjudge.first")
    vc = ({} if _vc_fresh(out_dir) else _vc_read(out_dir)) if _vc_on() else None     # (Redo: read none, write)
    salt = _vc_salt(out_dir) if vc is not None else ""
    busy = _busy_for(out_dir)                                # (busy_cap: the footage gate's short wait)
    if vc:
        for it in todo:
            hit = next((vc[k] for k in verdict_keys(it, look, prefer, title, salt) if k in vc), None)
            if hit is not None:
                res[it["id"]] = dict({k: v for k, v in hit.items() if k != "at"}, cached=True)
        if res:
            todo = [it for it in todo if it["id"] not in res]
            _log(engine, f"  footjudge: {len(res)} of {len(items)} clip(s) judged before under the same words "
                         f"({VERDICT_FILE}) — not asked again")
            _yt_event("footjudge_cached", tag=tag, clips=len(res), of=len(items))
    for attempt in range(2):
        if not todo:
            break
        if attempt:
            _yt_event("footjudge_reask", tag=tag, clips=len(todo), of=len(items))

        def one(b0, batch):
            got = {}
            rows, lines = [], []
            for k, it in enumerate(batch, 1):
                lab = f"C{k}"
                it["_lab"] = lab
                rows.append({"label": lab, "frames": it.get("_frames") or frames(Path(it["path"]), it.get("dur"))})
                it["_frames"] = rows[-1]["frames"]
                lines.append(f'{lab} — narrator while on screen: "{it.get("words") or "(not known)"}"'
                             + (f' | chosen for the sentence: "{it["line"]}"' if it.get("line") else "")
                             + f' | source: {it.get("src") or "(unknown)"}'
                             + (f' | logger saw: "{it["note"]}"' if it.get("note") else "")
                             + (f' | story around it (background only): "{it["context"]}"' if it.get("context") else "")
                             + (f' | this sentence\'s subject: "{it["subject"]}" ({it.get("mode") or "literal"} sentence)'
                                if it.get("subject") else "")
                             + (f' | this sentence is about the person: "{it["person"]}"' if it.get("person") else "")
                             + (f' | flagged because: "{it["_flag"]}"' if second and it.get("_flag") else ""))
            sp = sheet(rows, out_dir / f"{tag}_{attempt}{b0 // batch_n:02d}.jpg")
            # literal footage: shots that carry their sentence's subject are held to it (PROMPT_LITERAL)
            base = PROMPT_LITERAL if any(it.get("subject") for it in batch) else PROMPT
            literal = base is PROMPT_LITERAL
            rule = _channel_rule(engine)
            if rule:                                             # look.youtube.judge_rule: the channel's own rule
                base = base.replace("\nVerdicts:", "\n" + rule + "\n\nVerdicts:", 1)
            prompt = (SECOND if second else "") + base.replace("[TITLE]", title).replace("[SHOTS]", "\n".join(lines))
            # token diet: everything before the shot lines (the rules, the title) is the same on every sheet of this
            # look — Claude's cached system prompt
            head = (SECOND if second else "") + base[:base.index("[SHOTS]")].replace("[TITLE]", title)
            try:
                with _named(engine, kind):
                    raw, eyes = ask(engine, prompt, [sp], prefer=prefer,
                                    schema=verdict_schema([it["_lab"] for it in batch], literal),
                                    **({"system": head} if _can_system(engine) else {}),
                                    **({"busy_s": busy} if busy is not None else {}))
            except Exception as e:                               # noqa: BLE001
                _log(engine, f"  footjudge: {str(e)[:160]}")
                return got
            by_lab = {str(x.get("id") or "").strip().upper(): x for x in _json_list(raw)}
            for it in batch:
                x = by_lab.get(it["_lab"])
                if not x:
                    continue
                v = str(x.get("verdict") or "").strip().lower()
                if v not in VERDICTS:
                    continue
                got[it["id"]] = {"verdict": v, "problem": str(x.get("problem") or "")[:20],
                                 "where": str(x.get("where") or "")[:80], "reason": str(x.get("reason") or "")[:240],
                                 "eyes": eyes}
                m = str(x.get("match") or "").strip().lower()
                if it.get("subject") and m in MATCHES:
                    got[it["id"]]["match"] = m
                    # a picture of another subject under a sentence that names its own is never kept, whatever the
                    # verdict said (the eyes sometimes keep "fits the mood" and call it generic in the same breath)
                    if v == "keep" and (m == "wrong" or (m == "generic" and it.get("mode") != "illustrative")):
                        got[it["id"]].update(verdict="replace", problem="topic",
                                             reason=f"{m} under a sentence about {it['subject'][:60]}: "
                                                    + got[it["id"]]["reason"][:160])
            if vc is not None:                                   # token diet: kept for a re-run / the other language
                stamp = time.strftime("%Y-%m-%d %H:%M")
                _vc_write(out_dir, {k: dict(got[it["id"]], at=stamp) for it in batch if it["id"] in got
                                    for k in verdict_keys(it, look, prefer, title, salt, write=True)})
            return got
        starts = list(range(0, len(todo), batch_n))
        n_w, w_cap = _pool(engine, prefer, len(starts))
        t_pass, narrow = time.time(), threading.Semaphore(3)
        # d1 (review 10-23): the pool is the free key's few sheets + the next eyes' own pool — the next eyes never take
        # more than their own pool at once, also once the free key rests (else 2 more Claude Code calls)
        others = threading.Semaphore(n_w - w_cap) if w_cap and n_w > w_cap else None

        def gated(b0):
            _HANDOFF.others = others
            try:
                # a wide pass whose eyes start saying "too busy" goes back to three sheets at a time
                if n_w > 3 and not _env("FOOTJUDGE_WORKERS") and _throttled_since(t_pass):
                    with narrow:
                        return one(b0, todo[b0:b0 + batch_n])
                return one(b0, todo[b0:b0 + batch_n])
            finally:
                _HANDOFF.others = None
        with ThreadPoolExecutor(max_workers=n_w) as ex:
            try:
                from youtube import Progress as _Prog
                prog_j = _Prog(engine, "footage judge:", len(starts))
            except Exception:                                    # noqa: BLE001 - a progress line never costs the judging
                prog_j = None
            for got in ex.map(gated, starts):
                res.update(got)
                if prog_j is not None:
                    prog_j.tick()
        todo = [it for it in todo if it["id"] not in res]
    return res


def _workers(engine, prefer: str = "", sheets: int = 0) -> int:
    """Contact sheets judged at once: FOOTJUDGE_WORKERS, else 6 when the first eyes can take them (Frontier 6 speed Q4,
    FRONTIER_FAST_JUDGE_WORKERS, below), else 3. F2, FRONTIER_FAST_JUDGE_WIDE=1 (OFF by default
    until the A/B: a wider pool on a throttled relay only adds 429s): FOOTJUDGE_WIDE_WORKERS (6) while the eyes asked
    first are the direct Gemini key with headroom — not refused, its breaker closed, no 429 / 503 from it in the
    last FOOTJUDGE_WIDE_QUIET_S (600 s). d1 (FRONTIER_FAST_GEMINI_FREE): a free Gemini key asked first takes
    FOOTJUDGE_GEMINI_FREE_PAR (2) sheets (ask() hands the rest on) — the pool is those plus what the next eyes would
    take on their own."""
    return _pool(engine, prefer, sheets)[0]


def _pool(engine, prefer: str = "", sheets: int = 0) -> tuple:
    """(_workers, the free key's share of them): 0 unless d1 widened the pool by a capped free key's sheets — the rest
    are the next eyes' own pool (_judge_pass holds them to it). On a look that spares Claude (_spare_claude) the next
    eyes are never Claude: its pool is not added, the sheets wait for the free key's slots (or the relay's)."""
    if _env("FOOTJUDGE_WORKERS"):
        return max(1, int(_env("FOOTJUDGE_WORKERS"))), 0
    have = {"gemini": bool(_env("GEMINI_API_KEY")), "openlux": bool(_env("OPENLUX_API_KEY")),
            "claude": engine is not None and hasattr(engine, "claude_vision")}
    order = [w for w in _order(prefer) if have.get(w)]
    first = order[0] if order else ""
    cap = _free_cap() if first == "gemini" else 0
    if cap:
        rest = order[1:]                                         # (the eyes ask() hands a sheet to: as ahead() there)
        if _spare_claude(prefer) and "claude" in rest:
            rest = rest[:rest.index("claude")]
        nxt = rest[0] if rest else ""
        n = cap + (_width(engine, nxt, sheets, say=False) if nxt else 0)
        if sheets > cap:
            _log(engine, f"  footjudge: {min(n, sheets)} sheets at once — {cap} on the free Gemini key"
                         + (f", the rest {nxt}" if nxt else "") + " (FRONTIER_FAST_GEMINI_FREE)")
        return n, (cap if nxt else 0)
    return _width(engine, first, sheets), 0


def _width(engine, first: str, sheets: int = 0, say: bool = True) -> int:
    """_workers for the eyes asked `first` (the pool as it was before d1)."""
    import youtube as yt
    quiet = yt._num_env("FOOTJUDGE_WIDE_QUIET_S", 600.0)
    wide = max(3, int(yt._num_env("FOOTJUDGE_WIDE_WORKERS", 6)))
    if not yt._fast("JUDGE_WIDE", default=False):
        # Frontier 6 speed (10-16, Q4, FRONTIER_FAST_JUDGE_WORKERS=1): six sheets at once whenever the eyes asked first
        # can take them — Gemini or the OpenLux relay with no "too busy" in the last FOOTJUDGE_WIDE_QUIET_S, or Claude on
        # an API lane (the engine's Claude limiter caps the calls on this computer; Claude Code keeps 3: its 6 slots
        # are shared with the picks). A pass that hears "too busy" goes back to three (_judge_pass). 0: 3, as before.
        if not yt._fast("JUDGE_WORKERS") or not first:
            return 3
        if first in ("gemini", "openlux"):
            if yt.breaker(first).is_open() or time.time() - _THROTTLED.get(first, 0.0) < quiet:
                return 3
        elif str(getattr(engine, "CLAUDE_PROVIDER", "") or "").strip().lower() not in (
                "anthropic", "anthropic_direct", "openlux"):
            return 3
        if sheets > 3 and say:
            _log(engine, f"  footjudge: {min(wide, sheets)} sheets at once ({first}; FRONTIER_FAST_JUDGE_WORKERS)")
        return wide
    if first != "gemini" or yt.breaker("gemini").is_open() or time.time() - _THROTTLED.get("gemini", 0.0) < quiet:
        return 3
    if sheets > 3 and say:
        _log(engine, f"  footjudge: {min(wide, sheets)} sheets at once on the direct Gemini key (FRONTIER_FAST_JUDGE_WIDE)")
    return wide


def _throttled_since(t: float) -> bool:
    """Whether eyes said "too busy" since `t` (a wide pass then goes back to three sheets at a time). d1: not the eyes
    that already rest after a quota 429, nor a free Gemini key held to its own few sheets — the other eyes' sheets are
    not narrowed for them."""
    gfree = _gfree()
    cap = _free_cap() if gfree else 0
    seen = [v for k, v in list(_THROTTLED.items())
            if not (gfree and (_resting(k) or (k == "gemini" and cap)))]
    return max(seen or [0.0]) >= t


def _second_eyes(engine, prefer: str, n: int = 0) -> tuple:
    """(eyes, ask) for the second look. Token diet (integrator, 2026-10-12): a second look by Claude is an OPTIONAL step —
    past this video's Claude budget (engine.budget_left("footjudge.second"), which writes the skip down) Gemini answers it
    when there is a direct Gemini or OpenLux key (no Claude tokens), else it is not asked and the first look stands.
    Anything else (other eyes named in FOOTJUDGE_SECOND, an engine without a budget) is asked as before."""
    if prefer != "claude":
        return prefer, True
    f = getattr(engine, "budget_left", None) if engine is not None else None
    if not callable(f):
        return prefer, True
    try:
        if f("footjudge.second"):
            return prefer, True
    except Exception:                                            # noqa: BLE001 - a budget never stops a look
        return prefer, True
    for who, key in (("gemini", "GEMINI_API_KEY"), ("openlux", "OPENLUX_API_KEY")):
        if _env(key) and who not in _DEAD:
            _log(engine, f"  footjudge: {n} second look(s) go to {who} — this video's Claude budget is spent")
            return who, True
    _log(engine, f"  footjudge: {n} second look(s) left out — this video's Claude budget is spent and there is no "
                 f"Gemini key; the first look stands (FRONTIER_CLAUDE_BUDGET_USD=0: no budget)")
    return prefer, False


def judge(engine, items: list, title: str, out_dir: Path, tag: str = "sheet", second: bool = True,
          prefer: str = "") -> dict:
    """{id: {"verdict", "problem", "where", "reason", "eyes"}} for items [{id, path, dur, words, line, src, note}].
    First look: BATCH clips per contact sheet, one call each. Every clip it rejects gets a SECOND look — three per
    sheet, by other eyes where there are any (FOOTJUDGE_SECOND, default claude; "off" skips it) — and stays rejected
    only when that look agrees: one look alone threw out a booking photo for its name placard and prison b-roll under
    "at ADX Florence" on one run and kept them on the next. A clip nobody could judge is "unjudged" (kept)."""
    res = _judge_pass(engine, items, title, out_dir, tag, BATCH, prefer=prefer)
    flagged = [it for it in items if res.get(it["id"], {}).get("verdict") in ("replace", "drop")]
    if flagged and second and _env("FOOTJUDGE_SECOND").lower() not in ("0", "off", "no"):
        for it in flagged:
            it["_flag"] = f'{res[it["id"]]["problem"]}: {res[it["id"]]["reason"]}'
        prefer = _env("FOOTJUDGE_SECOND").lower() or "claude"
        prefer, go = _second_eyes(engine, prefer, len(flagged))
        again = _judge_pass(engine, flagged, title, out_dir, tag + "_2nd", 3, prefer=prefer, second=True) if go else {}
        for it in flagged:
            a, b = res[it["id"]], again.get(it["id"])
            if b is None:
                a["second"] = "no answer"                          # the first look stands
            elif b["verdict"] == "keep":
                res[it["id"]] = dict(b, reason=f'kept on a second look ({b["eyes"]}): {b["reason"]}',
                                     first=f'{a["verdict"]} ({a["problem"]}): {a["reason"]}')
            else:                                                  # both reject: the closer look's words stand
                res[it["id"]] = dict(b, first=f'{a["eyes"]}: {a["verdict"]} ({a["problem"]}) {a["reason"]}'[:240])
    for it in items:
        res.setdefault(it["id"], {"verdict": "unjudged", "problem": "", "where": "", "reason": "no vision answer",
                                  "eyes": ""})
    return res


# ── replacements from the job's own catalogue ─────────────────────────────────────────────────────────────────────
def _src_of(ydir: Path, vid: str, known: dict) -> tuple:
    """(title, channel) of a source video: from the clips / the fetch's own info, else yt-dlp (cached per job)."""
    if vid in known and (known[vid][0] or known[vid][1]):
        return known[vid]
    cache_f = ydir / "footjudge_sources.json"
    try:
        cache = json.loads(cache_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if vid not in cache:
        tc = ("", "")
        if str(vid).startswith("ia:"):
            tc = ("", "Internet Archive")
        else:
            try:
                # Frontier 6 speed (10-16): Wagami's metadata (one call, no yt-dlp page read through the proxy) first
                import youtube as yt
                m = (yt.wagami_meta([vid]) if hasattr(yt, "wagami_meta") else {}).get(str(vid)) or {}
                if m.get("title") or m.get("channel"):
                    tc = (str(m.get("title") or ""), str(m.get("channel") or ""))
            except Exception:                                    # noqa: BLE001 - yt-dlp below
                tc = ("", "")
        if not str(vid).startswith("ia:") and not (tc[0] or tc[1]):
            try:
                import youtube as yt
                r = subprocess.run(yt.ytdlp(vid) + ["-q", "--no-warnings", "--skip-download", "--print",
                                                 "%(title)s\t%(channel)s", yt._watch_url(vid)],
                                   capture_output=True, text=True, timeout=120)
                got = (r.stdout or "").strip().splitlines()
                if got and "\t" in got[-1]:
                    tc = tuple(got[-1].split("\t", 1))
            except Exception:                                    # noqa: BLE001
                pass
        cache[vid] = list(tc)
        try:
            cache_f.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return tuple(cache[vid])


def catalog_rows(job: Path, known: dict, cfg: dict) -> list:
    """[(vid, words of its summary, title, channel, its usable shots)] of the job's catalogue — read once for every slot
    of a replacement pass (footage express 10-21: candidates() read and parsed every shot log again for each of the PL
    film's 56 slots)."""
    import youtube as yt
    out = []
    for cat in sorted((Path(job) / "youtube" / "catalog").glob("*.json")):
        try:
            lg = json.loads(cat.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        vid = str(lg.get("id") or cat.stem)
        title, channel = known.get(vid, ("", ""))
        out.append((vid, _bag(lg.get("video")), title, channel,
                    yt.usable(lg, f"{title} {channel}", channel=channel, vid=vid, cfg=cfg)))
    return out


def candidates(job: Path, row: dict, want: str, cfg: dict, taken: dict, known: dict, k: int,
               subject: str = "", cat: list = None) -> list:
    """The best unused shots of the job's catalogue for a slot: what the words, its sentence and its stretch's need
    talk about, against what the watcher wrote about each usable shot. [(score, vid, shot)]. `subject` (literal
    footage): the sentence's own subject must be in the shot's log line, or in its source with the shot on the words.
    `cat`: catalog_rows() read once for the whole pass (else read here)."""
    import youtube as yt
    want_b = _bag(want)
    subj_b = _bag(subject) - {"illustrative"}
    used = yt._used()
    out = []
    for vid, summary, title, channel, shots_ in (cat if cat is not None else catalog_rows(job, known, cfg)):
        for s in shots_:
            if s["kind"] == "game":
                continue
            if any(not (s["end"] <= a or s["start"] >= b) for a, b in taken.get(vid, [])):
                continue
            if yt._overlaps(used.get(vid, []), s["start"], s["end"], job.name):
                continue
            hit = len(_bag(s["shows"]) & want_b)
            if not hit and len(summary & want_b) < 2:
                continue
            if subj_b:
                # literal: the sentence's own subject in the shot (or in its source video, with the shot touching
                # the words) — never a shot of something else that merely shares a word with the stretch
                s_hit = len(_bag(s["shows"]) & subj_b)
                v_hit = len((summary | _bag(f"{title} {channel}")) & subj_b)
                if not s_hit and not (v_hit and hit):
                    continue
                out.append((3 * s_hit + 2 * hit + v_hit + 0.5 * len(summary & want_b), vid, s))
                continue
            out.append((2 * hit + 0.5 * len(summary & want_b), vid, s))
    out.sort(key=lambda x: (-x[0], x[1], x[2]["start"]))
    # at most two shots of one source video, so a wrong source cannot fill the whole list
    per, picked = {}, []
    for c in out:
        if per.get(c[1], 0) >= 2:
            continue
        per[c[1]] = per.get(c[1], 0) + 1
        picked.append(c)
        if len(picked) >= k:
            break
    return picked


def _free_name(ydir: Path, w: int, taken_names: set) -> Path:
    for j in range(50, 400):
        p = ydir / f"yt_{int(w):03d}_{j}.mp4"
        if not p.exists() and p.name not in taken_names:
            taken_names.add(p.name)
            return p
    raise RuntimeError("no free clip name")


def find_replacements(engine, job: Path, title: str, bad: list, rows: list, cfg: dict, known: dict,
                      out_dir: Path, needs: list = None, tries: int = 0, reuse: bool = False) -> dict:
    """{rejected clip name: new row} — for each "replace" slot the next best unused catalogue shots are cut and
    judged; the first that passes takes the slot. `tries`: at most this many candidates cut a slot (the footage gate in
    stage 4: one round). `reuse` (the gate): a moment the job's own fetch judged and only ever rejected
    (footjudge/verdicts.json, _known_rejects) is not cut and judged again."""
    import youtube as yt
    ydir = job / "youtube"
    if needs is None:
        try:
            needs = json.loads((ydir / "needs.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            needs = []
    by_w = {int(n.get("w") or 0): n for n in needs if isinstance(n, dict)}
    taken = {}
    for r in rows:                                           # every moment already in the job (kept or rejected)
        taken.setdefault(str(r.get("video")), []).append((float(r.get("start") or 0) - 1.0,
                                                          float(r.get("end") or 0) + 1.0))
    if reuse:
        for vid, a, e in _known_rejects(job):
            taken.setdefault(vid, []).append((a - 1.0, e + 1.0))
    names = {Path(r["path"]).name for r in rows}
    trials, out = [], {}
    NOTE["replace"] = ""
    cat = catalog_rows(job, known, cfg)                      # (read once for every slot of this pass)
    if yt._fast("JUDGE_ROUNDS"):                             # F1: rank rounds (0: every candidate cut first, below)
        if yt._fast("JUDGE_CHAINS"):                         # footage express 10-21: chains, no round barriers
            return _in_chains(engine, job, title, bad, cfg, known, out_dir, by_w, taken, names, cat, tries=tries)
        return _in_rounds(engine, job, title, bad, cfg, known, out_dir, by_w, taken, names, cat, tries=tries)
    for b in bad:
        if NOTE["replace"]:
            break
        r = b["row"]
        n = by_w.get(int(r.get("w") or 0)) or {}
        want = " ".join([b.get("words") or "", r.get("line") or "", r.get("need") or "", n.get("q") or "",
                         n.get("q2") or ""])
        lit = bool(n.get("beat"))                            # literal footage: held to the sentence's own subject
        if lit:
            want += " " + " ".join([n.get("subject") or "", " ".join(n.get("qs") or [])])
        for score, vid, s in candidates(job, r, want, cfg, taken, known, _tries(lit, job, tries),
                                        subject=(n.get("subject") or "") if lit else "", cat=cat):
            a, e = float(s["start"]), min(float(s["end"]), float(s["start"]) + 12.0)
            taken.setdefault(vid, []).append((a, e))
            dest = _free_name(ydir, int(r.get("w") or 0), names)
            meta = {}
            if not _thumb_ok(engine, vid, ydir, cfg, s):
                continue
            try:
                got = yt.cut_clip(vid, a, e, dest, ydir, logo=s.get("text") == "small", corner=s.get("logo") or "",
                                  cfg=cfg if yt.is_v2(cfg) else None, kind=s.get("kind") or "", meta=meta)
            except Exception as ex:                          # noqa: BLE001
                _log(engine, f"    {vid} {_mmss(a)}: not cut — {str(ex)[:90]}")
                got = 0.0
            if got <= 0:
                dest.unlink(missing_ok=True)
                # YouTube asking this machine to sign in refuses every other cut too: stop instead of waiting on each
                if _refused():
                    NOTE["replace"] = f"YouTube refused the downloads ({(yt.last_error() or '')[:70]})"
                    _yt_event("footjudge_cut_refused", err=(yt.last_error() or "")[:140])
                    _log(engine, f"  footjudge: {NOTE['replace']} — no replacement shots on this machine")
                    break
                continue
            tt, ch = _src_of(ydir, vid, known)
            new = {"path": str(dest), "w": r.get("w", 0), "t": r.get("t", 0), "order": r.get("order", 0),
                   "dur": round(got, 2), "video": vid, "start": a, "end": e, "need": r.get("need", ""),
                   "line": r.get("line", ""), "title": str(tt)[:160], "channel": str(ch)[:80]}
            if meta.get("eff_h"):
                new.update(eff_h=int(meta["eff_h"]), src_h=int(meta.get("src_h") or 0))
            if lit:
                new.update(subject=r.get("subject") or n.get("subject", ""), mode=r.get("mode") or n.get("mode", ""),
                           match="", why=str(s.get("shows", ""))[:120])
            trials.append({"id": f"{b['name']}>{dest.name}", "for": b["name"], "rank": len(trials), "row": new,
                           "path": str(dest), "dur": got, "words": b.get("words") or "", "line": r.get("line", ""),
                           "src": f'"{tt}" by {ch}' if tt or ch else "", "note": s.get("shows", ""),
                           **({"subject": new["subject"], "mode": new["mode"], "context": b.get("context", "")}
                              if lit else {}),
                           **({"story_words": b["story_words"]} if b.get("story_words") else {})})
    if not trials:
        return out
    _log(engine, f"  footjudge: {len(trials)} replacement shot(s) cut for {len(bad)} slot(s) — judging them")
    # a stand-in must pass at once — under a strict literal sentence by the same eyes as the first look (judge_new)
    strict = any(t.get("subject") for t in trials) and str((cfg or {}).get("literal") or "") == "strict"
    verdicts = judge(engine, trials, title, out_dir, tag="cand", second=False,
                     prefer=_strict_first(strict))
    for b in bad:
        mine = [t for t in trials if t["for"] == b["name"]]
        for t in sorted(mine, key=lambda t: t["rank"]):
            v = verdicts.get(t["id"], {})
            t["verdict"] = v
            if v.get("verdict") == "keep" and b["name"] not in out:
                out[b["name"]] = dict(t["row"], footjudge={"replaces": b["name"], "reason": v.get("reason", "")})
                if "match" in t["row"]:
                    out[b["name"]]["match"] = v.get("match") or "illustrative"
        for t in mine:                                       # the shots that did not take the slot go
            if out.get(b["name"], {}).get("path") != t["path"]:
                Path(t["path"]).unlink(missing_ok=True)
    return out


# ── F1: replacement shots in rank rounds ─────────────────────────────────────────────────────────────────────────
# Measured 2026-10-10 (run_cz): 242 replacement cuts, one after another (22.6 s each, 91 min), all made before any
# was judged — for 37 replacements. Rounds: the best candidate of every rejected slot is cut (in parallel, through
# youtube's yt-dlp slots), judged at once, and only the slots it did not fill go on to their next candidate. The
# candidates themselves are chosen exactly as before — serially, in slot order, each claiming its moment (`taken`,
# never-repeat via youtube._used) and its file name — so the winner is still "the first that passes, by rank".
# FRONTIER_FAST_JUDGE_ROUNDS=0: every candidate cut first, one at a time (the loop above).
def _cut_candidate(engine, ydir: Path, cfg: dict, cand: tuple, stop=None):
    """(seconds cut, cut_clip's meta) of one candidate shot (vid, shot, start, end, dest); a failed cut leaves no
    file. `stop` (threading.Event): set by the cut that finds YouTube refusing this machine; a cut that starts after
    it is called off (None). Never raises."""
    import youtube as yt
    if stop is not None and stop.is_set():
        return None
    vid, s, a, e, dest = cand
    meta = {}
    if not _thumb_ok(engine, vid, ydir, cfg, s):
        return 0.0, {"why": "source under the floor (its thumbnail said HD)"}
    try:
        got = yt.cut_clip(vid, a, e, dest, ydir, logo=s.get("text") == "small", corner=s.get("logo") or "",
                          cfg=cfg if yt.is_v2(cfg) else None, kind=s.get("kind") or "", meta=meta)
    except Exception as ex:                                  # noqa: BLE001
        _log(engine, f"    {vid} {_mmss(a)}: not cut — {str(ex)[:90]}")
        got = 0.0
    if got <= 0:
        Path(dest).unlink(missing_ok=True)
        if stop is not None and _refused():
            stop.set()
    return got, meta


def _trial(slot: dict, cand: tuple, got: float, meta: dict, ydir: Path, known: dict, rank: int) -> dict:
    """The judge's item for one cut candidate, with the clips.json row it becomes if it takes the slot (the same
    fields the one-at-a-time loop writes)."""
    b, r, n, lit = slot["b"], slot["r"], slot["n"], slot["lit"]
    vid, s, a, e, dest = cand
    tt, ch = _src_of(ydir, vid, known)
    new = {"path": str(dest), "w": r.get("w", 0), "t": r.get("t", 0), "order": r.get("order", 0),
           "dur": round(got, 2), "video": vid, "start": a, "end": e, "need": r.get("need", ""),
           "line": r.get("line", ""), "title": str(tt)[:160], "channel": str(ch)[:80]}
    if meta.get("eff_h"):
        new.update(eff_h=int(meta["eff_h"]), src_h=int(meta.get("src_h") or 0))
    if lit:
        new.update(subject=r.get("subject") or n.get("subject", ""), mode=r.get("mode") or n.get("mode", ""),
                   match="", why=str(s.get("shows", ""))[:120])
    return {"id": f"{b['name']}>{Path(dest).name}", "for": b["name"], "rank": rank, "row": new,
            "path": str(dest), "dur": got, "words": b.get("words") or "", "line": r.get("line", ""),
            "src": f'"{tt}" by {ch}' if tt or ch else "", "note": s.get("shows", ""),
            **({"subject": new["subject"], "mode": new["mode"], "context": b.get("context", "")} if lit else {}),
            **({"story_words": b["story_words"]} if b.get("story_words") else {})}


def _thumb_ok(engine, vid: str, ydir: Path, cfg: dict, s: dict) -> bool:
    """F4 (youtube.thumb_height_ok): a video called HD only by its thumbnail must clear the 480-line rule and this
    shot's floor before a replacement is cut from it; True for every other video."""
    import youtube as yt
    try:
        ok, h, need = yt.thumb_height_ok(vid, ydir, cfg, s.get("kind") or "")
    except Exception:                                        # noqa: BLE001 - older youtube.py: the cut decides
        return True
    if not ok:
        _log(engine, f"    {vid}: {h} lines, under the {need}p this shot needs (its thumbnail said HD) — not cut")
    return ok


def _refused() -> bool:
    """YouTube refuses this machine with nothing to get around it (youtube.refused_now: not while the proxy is on)"""
    import youtube as yt
    if hasattr(yt, "refused_now"):
        return yt.refused_now()
    return bool(re.search(r"sign in to confirm|not a bot|cookies|HTTP Error 403|429", yt.last_error() or "", re.I))


def _tries(lit: bool = False, job=None, cap: int = 0) -> int:
    """Candidates cut at most for one rejected slot: FOOTJUDGE_TRIES, else CANDIDATES (+1 for a literal sentence) — and
    under the job's footage Express (youtube.express) at most 2 (the PL film of 10-17: tries 3-4 filled 11 of 56 slots;
    in chains they cost little time, so only Express gives them up). `cap` (the caller's own limit, the footage gate's
    one round): at most that many."""
    import youtube as yt
    n = CANDIDATES + (1 if lit else 0)
    if _env("FOOTJUDGE_TRIES"):
        try:
            n = max(1, int(_env("FOOTJUDGE_TRIES")))
        except ValueError:
            pass
    elif hasattr(yt, "express") and yt.express(job):
        n = min(n, 2)
    else:
        import quality                # the Quality dial: Fast cuts at most judge_tries (2) a slot; others as before
        n = min(n, int(quality.knob("judge_tries", job, n)))
    return min(n, int(cap)) if cap and int(cap) > 0 else n


def _known_rejects(job) -> list:
    """[(video, start, end)] — the moments the job's own fetch cut and judged (footjudge/verdicts.json, any words) and
    never kept: the footage gate in stage 4 does not cut and judge them again (footage express 10-21, Armáda: the
    gate's four rounds of stand-ins cut through YouTube's refusals what the fetch had already turned down)."""
    try:
        d = json.loads((Path(job) / "footjudge" / VERDICT_FILE).read_text(encoding="utf-8"))
        rows = d.get("verdicts") if isinstance(d, dict) else None
    except (OSError, ValueError):
        return []
    seen = {}
    for k, v in (rows or {}).items():
        parts = str(k).split("|")
        if len(parts) < 4 or not isinstance(v, dict) or v.get("verdict") not in VERDICTS:
            continue
        try:
            m = (parts[0], float(parts[1]), float(parts[2]))
        except ValueError:
            continue
        kept = v.get("verdict") not in ("replace", "drop")
        seen[m] = seen.get(m, False) or kept
    return [m for m, kept in seen.items() if not kept]


def _slots(job: Path, bad: list, cfg: dict, known: dict, by_w: dict, taken: dict, names: set, cat: list,
           tries: int = 0) -> list:
    """The rejected slots with their ranked candidates — chosen serially, in slot order, each claiming its moment
    (`taken`) and its file name, as the one-at-a-time loop does: rounds and chains try the very same shots."""
    ydir = job / "youtube"
    slots = []
    for b in bad:
        r = b["row"]
        n = by_w.get(int(r.get("w") or 0)) or {}
        want = " ".join([b.get("words") or "", r.get("line") or "", r.get("need") or "", n.get("q") or "",
                         n.get("q2") or ""])
        lit = bool(n.get("beat"))                            # literal footage: held to the sentence's own subject
        if lit:
            want += " " + " ".join([n.get("subject") or "", " ".join(n.get("qs") or [])])
        cands = []
        for score, vid, s in candidates(job, r, want, cfg, taken, known, _tries(lit, job, tries),
                                        subject=(n.get("subject") or "") if lit else "", cat=cat):
            a, e = float(s["start"]), min(float(s["end"]), float(s["start"]) + 12.0)
            taken.setdefault(vid, []).append((a, e))
            cands.append((vid, s, a, e, _free_name(ydir, int(r.get("w") or 0), names)))
        if cands:
            slots.append({"b": b, "r": r, "n": n, "lit": lit, "cands": cands})
    return slots


def _in_rounds(engine, job: Path, title: str, bad: list, cfg: dict, known: dict, out_dir: Path, by_w: dict,
               taken: dict, names: set, cat: list = None, tries: int = 0) -> dict:
    """find_replacements in rank rounds: {rejected clip name: new row}."""
    import youtube as yt
    from concurrent.futures import ThreadPoolExecutor, as_completed
    ydir = job / "youtube"
    slots = _slots(job, bad, cfg, known, by_w, taken, names, cat if cat is not None else catalog_rows(job, known, cfg),
                   tries=tries)
    out = {}
    total = sum(len(x["cands"]) for x in slots)
    if not total:
        return out
    # a stand-in must pass at once — under a strict literal sentence by the same eyes as the first look (judge_new)
    strict = str((cfg or {}).get("literal") or "") == "strict" and any(
        x["lit"] and (x["r"].get("subject") or x["n"].get("subject")) for x in slots)
    prefer = _strict_first(strict)
    workers = yt.cut_workers() if hasattr(yt, "cut_workers") else yt._pool(6)
    cut_n, k = 0, 0
    while not NOTE["replace"]:
        todo = [x for x in slots if x["b"]["name"] not in out and k < len(x["cands"])]
        if not todo:
            break
        got_, stop = {}, threading.Event()
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo)))) as ex:
            futs = {ex.submit(_cut_candidate, engine, ydir, cfg, x["cands"][k], stop): i for i, x in enumerate(todo)}
            for f in as_completed(futs):
                if f.cancelled() or f.result() is None:
                    continue
                got_[futs[f]] = f.result()
                # YouTube asking this machine to sign in refuses every other cut too: the cuts not started yet are
                # called off (the ones under way finish and are judged) and no further round starts
                if got_[futs[f]][0] <= 0 and not NOTE["replace"] and (stop.is_set() or _refused()):
                    stop.set()
                    NOTE["replace"] = f"YouTube refused the downloads ({(yt.last_error() or '')[:70]})"
                    _yt_event("footjudge_cut_refused", err=(yt.last_error() or "")[:140])
                    _log(engine, f"  footjudge: {NOTE['replace']} — no replacement shots on this machine")
                    for g in futs:
                        g.cancel()
        cut_n += len(got_)
        trials = [_trial(todo[i], todo[i]["cands"][k], got_[i][0], got_[i][1], ydir, known, k)
                  for i in sorted(got_) if got_[i][0] > 0]
        kept = 0
        if trials:
            _log(engine, f"  footjudge: round {k + 1} — {len(trials)} replacement shot(s) cut for {len(todo)} slot(s)"
                         f" — judging them")
            verdicts = judge(engine, trials, title, out_dir, tag="cand" if k == 0 else f"cand{k + 1}", second=False,
                             prefer=prefer)
            for t in trials:
                v = verdicts.get(t["id"], {})
                if v.get("verdict") == "keep" and t["for"] not in out:
                    out[t["for"]] = dict(t["row"], footjudge={"replaces": t["for"], "reason": v.get("reason", "")})
                    if "match" in t["row"]:
                        out[t["for"]]["match"] = v.get("match") or "illustrative"
                    kept += 1
                else:                                        # the shots that did not take the slot go
                    Path(t["path"]).unlink(missing_ok=True)
        _yt_event("footjudge_round", round=k + 1, slots=len(todo), cut=len(trials), tried=len(got_), kept=kept)
        k += 1
    _log(engine, f"  footjudge: {len(out)} of {len(slots)} slot(s) filled in {k} rank round(s) — {cut_n} cut(s) "
                 f"tried of the {total} candidate(s) cutting everything first would take")
    return {x["b"]["name"]: out[x["b"]["name"]] for x in slots if x["b"]["name"] in out}     # in slot order, as before


# ── footage express (10-21): replacements in chains, not rounds ───────────────────────────────────────────────────
# Measured on the PL film of 10-17: four rank rounds took 11.9 min for 56 slots, each round waiting for its slowest cut
# and its slowest sheet (5.0 / 2.5 / 2.0 / 2.4 min) — and rounds 3-4 still filled 11 slots. In chains every slot goes on
# to its next candidate the moment its current one is refused or will not cut, and the judge takes the cut candidates
# as they come: a sheet of up to BATCH, waiting at most FOOTJUDGE_SHEET_WAIT_S (4 s) for a fuller one while cuts are
# still running. The winner of a slot is still the first candidate by rank that passes (a slot tries them in order,
# one at a time). No new try starts after FOOTJUDGE_REPLACE_S (600 s). FRONTIER_FAST_JUDGE_CHAINS=0: the rounds.
def _in_chains(engine, job: Path, title: str, bad: list, cfg: dict, known: dict, out_dir: Path, by_w: dict,
               taken: dict, names: set, cat: list = None, tries: int = 0) -> dict:
    """find_replacements in chains: {rejected clip name: new row}, in slot order."""
    import youtube as yt
    from concurrent.futures import ThreadPoolExecutor
    ydir = job / "youtube"
    slots = _slots(job, bad, cfg, known, by_w, taken, names, cat if cat is not None else catalog_rows(job, known, cfg),
                   tries=tries)
    out = {}
    total = sum(len(x["cands"]) for x in slots)
    if not total:
        return out
    strict = str((cfg or {}).get("literal") or "") == "strict" and any(
        x["lit"] and (x["r"].get("subject") or x["n"].get("subject")) for x in slots)
    prefer = _strict_first(strict)
    cut_w = max(1, min(yt.cut_workers() if hasattr(yt, "cut_workers") else yt._pool(6), len(slots)))
    judge_w = max(1, _workers(engine, prefer, max(1, len(slots) // BATCH)))
    wait_s = max(0.0, float(yt._num_env("FOOTJUDGE_SHEET_WAIT_S", 4.0)))
    stop_at = time.time() + max(0.2, float(yt._num_env("FOOTJUDGE_REPLACE_S", 600.0)))
    stop = threading.Event()
    cv = threading.Condition()
    st = {"cuts": 0, "judging": 0, "sheets": 0, "tried": 0, "cut_ok": 0, "late": 0, "deep": 0}
    ready = []                                   # [(slot index, rank, candidate, seconds, meta, when ready)]
    for x in slots:
        x["k"], x["done"] = 0, False
    t0 = time.time()

    def next_try(i):                             # under cv: the slot's next candidate goes to the cutters, or it ends
        x = slots[i]
        if x["done"]:
            return
        if x["b"]["name"] in out or x["k"] >= len(x["cands"]) or NOTE["replace"] or stop.is_set():
            x["done"] = True
            return
        if time.time() > stop_at:
            x["done"] = True
            st["late"] += 1
            return
        rank = x["k"]
        x["k"] += 1
        st["cuts"] += 1
        st["tried"] += 1
        st["deep"] = max(st["deep"], rank + 1)
        cutters.submit(cut_one, i, rank, x["cands"][rank])

    def cut_one(i, rank, cand):
        res = None
        try:
            res = _cut_candidate(engine, ydir, cfg, cand, stop)
        finally:
            with cv:
                st["cuts"] -= 1
                if res is not None and res[0] > 0:
                    st["cut_ok"] += 1
                    ready.append((i, rank, cand, res[0], res[1], time.time()))
                else:
                    if res is not None and not NOTE["replace"] and (stop.is_set() or _refused()):
                        # YouTube asking this machine to sign in refuses every other cut too: nothing new starts
                        stop.set()
                        NOTE["replace"] = f"YouTube refused the downloads ({(yt.last_error() or '')[:70]})"
                        _yt_event("footjudge_cut_refused", err=(yt.last_error() or "")[:140])
                        _log(engine, f"  footjudge: {NOTE['replace']} — no replacement shots on this machine")
                    next_try(i)
                cv.notify_all()

    def judge_sheet(batch, tag):
        trials = [_trial(slots[i], cand, got, meta, ydir, known, rank) for i, rank, cand, got, meta, _t in batch]
        verdicts = {}
        try:
            verdicts = judge(engine, trials, title, out_dir, tag=tag, second=False, prefer=prefer)
        except Exception as e:                   # noqa: BLE001 - an unjudged stand-in never takes a slot
            _log(engine, f"  footjudge: a sheet of stand-ins not judged — {str(e)[:120]}")
        finally:
            with cv:
                for t, (i, rank, cand, got, meta, _t) in zip(trials, batch):
                    v = verdicts.get(t["id"], {})
                    if v.get("verdict") == "keep" and t["for"] not in out:
                        out[t["for"]] = dict(t["row"], footjudge={"replaces": t["for"], "reason": v.get("reason", "")})
                        if "match" in t["row"]:
                            out[t["for"]]["match"] = v.get("match") or "illustrative"
                        slots[i]["done"] = True
                    else:                        # the shot that did not take the slot goes; its slot tries the next
                        Path(t["path"]).unlink(missing_ok=True)
                        next_try(i)
                st["judging"] -= 1
                cv.notify_all()

    cutters = ThreadPoolExecutor(max_workers=cut_w)
    judges = ThreadPoolExecutor(max_workers=judge_w)
    try:
        with cv:
            for i in range(len(slots)):
                next_try(i)
            while True:
                now = time.time()
                while ready and st["judging"] < judge_w and (
                        len(ready) >= BATCH or st["cuts"] == 0 or now - ready[0][5] >= wait_s):
                    batch, ready[:] = ready[:BATCH], ready[BATCH:]
                    st["judging"] += 1
                    st["sheets"] += 1
                    judges.submit(judge_sheet, batch, f"chain{st['sheets']:03d}")
                if not ready and st["cuts"] == 0 and st["judging"] == 0:
                    break
                # (a partial sheet is sent the moment its oldest stand-in has waited wait_s, not at the next wake-up)
                cv.wait(timeout=max(0.01, min(0.5, wait_s - (time.time() - ready[0][5]))) if ready else 0.5)
    finally:
        cutters.shutdown(wait=True)
        judges.shutdown(wait=True)
    filled = len(out)
    secs = time.time() - t0
    _yt_event("footjudge_chains", slots=len(slots), filled=filled, tried=st["tried"], cut=st["cut_ok"],
              sheets=st["sheets"], deepest=st["deep"], late=st["late"], s=round(secs, 1))
    _log(engine, f"  footjudge: {filled} of {len(slots)} slot(s) filled in chains ({secs:.0f} s, {st['tried']} cut(s) "
                 f"tried of {total} candidate(s), {st['sheets']} sheet(s), deepest try {st['deep']})"
                 + (f"; {st['late']} slot(s) left at the {yt._num_env('FOOTJUDGE_REPLACE_S', 600.0):.0f}-s cap"
                    if st["late"] else ""))
    return {x["b"]["name"]: out[x["b"]["name"]] for x in slots if x["b"]["name"] in out}     # in slot order, as before


# ── one job ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _cfg_for(engine, job: Path) -> dict:
    """The job's footage settings (its look.youtube), with strict text on whatever the look says (Robin 10-03)."""
    import types
    import youtube as yt
    style = ""
    try:
        style = (job / "style.txt").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    eng = engine
    st = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style)) if engine is not None else None
    if not st:
        try:
            st = json.loads((job / "auto_style.json").read_text(encoding="utf-8"))
            eng = types.SimpleNamespace(STYLE_INFO={style: st})
        except (OSError, ValueError):
            eng = None
    cfg = yt.settings(eng, style)
    if not cfg.get("strict_text"):
        cfg["strict_text"], cfg["text_check"] = True, True
    return cfg


def _title_of(job: Path) -> str:
    try:
        return (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        return job.name


def run(job: Path, apply: bool = False, replace: bool = True, only: set = None, engine=None,
        fresh: bool = False) -> dict:
    """Judge every clip of a planned job; with `apply`, rewrite its footage choice. Returns the report dict.
    `fresh` (--no-cache): no verdict is taken from <job>/footjudge/verdicts.json (token diet's verdict cache)."""
    if fresh:
        with fresh_verdicts(Path(job) / "footjudge"):
            return run(job, apply, replace, only, engine)
    job = Path(job)
    _yt_set_job(job)                                         # its waits and retries go to this job's _events.jsonl
    ydir = job / "youtube"
    rows = [r for r in json.loads((ydir / "clips.json").read_text(encoding="utf-8")) if Path(r["path"]).exists()]
    if only:
        rows_judged = [r for r in rows if Path(r["path"]).name in only]
    else:
        rows_judged = rows
    title = _title_of(job)
    out_dir = job / "footjudge"
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    where = placements(engine, job, rows)
    words = spoken_words(job)
    known = {str(r.get("video")): (str(r.get("title") or ""), str(r.get("channel") or "")) for r in rows}
    items = []
    for r in rows_judged:
        n = Path(r["path"]).name
        p = where.get(n) or {}
        ws = words_between(words, p["t"], p["end"]) if p.get("t") is not None else ""
        tt, ch = known.get(str(r.get("video")), ("", ""))
        items.append({"id": n, "path": r["path"], "dur": r.get("dur"), "words": ws or r.get("line", ""),
                      "line": r.get("line", ""), "src": f'"{tt}" by {ch}' if tt or ch else "",
                      "note": shot_note(ydir, str(r.get("video")), float(r.get("start") or 0)), "row": r})
    _log(engine, f"footjudge: {title} — {len(items)} clip(s), timing from "
                 + ", ".join(sorted({(where.get(i['id']) or {}).get('how', '?').split(' ')[0] for i in items})))
    verdicts = judge(engine, items, title, out_dir)
    bad = []
    for it in items:
        v = verdicts.get(it["id"], {})
        it["verdict"] = v
        if v.get("verdict") in ("replace", "drop"):
            bad.append({"name": it["id"], "row": it["row"], "words": it["words"], "verdict": v["verdict"]})
    repl = {}
    if replace and CANDIDATES and any(b["verdict"] == "replace" for b in bad):
        cfg = _cfg_for(engine, job)
        repl = find_replacements(engine, job, title, [b for b in bad if b["verdict"] == "replace"], rows, cfg,
                                 known, out_dir)
    report = {"job": str(job), "title": title, "judged": len(items), "v": JUDGE_V, "seconds": round(time.time() - t0),
              "replacements": NOTE["replace"] or f"{len(repl)} found", "clips": []}
    for it in items:
        n, p, v = it["id"], where.get(it["id"]) or {}, it["verdict"]
        report["clips"].append({"clip": n, "at": p.get("t"), "until": p.get("end"), "timing": p.get("how"),
                                "on_screen": p.get("on"), "video": it["row"].get("video"),
                                "source": it["src"], "words": it["words"], **v,
                                "replacement": (Path(repl[n]["path"]).name if n in repl else None)})
    if only:                                                 # a partial pass adds to the job's earlier report
        try:
            old = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
            mine = {c["clip"] for c in report["clips"]}
            report["clips"] = [c for c in old.get("clips") or [] if c.get("clip") not in mine] + report["clips"]
            report["clips"].sort(key=lambda c: (c.get("at") is None, c.get("at") or 0))
        except (OSError, ValueError, AttributeError):
            pass
    # the rejected clips, one row each with their time, verdict and reason under the frames
    rej = [c for c in report["clips"] if c.get("verdict") in ("replace", "drop")]
    if rej:
        fr = {it["id"]: it.get("_frames") for it in items}
        at_ = lambda n: ydir / n if (ydir / n).exists() else ydir / "rejected" / n
        sheet([{"label": f"{i + 1}", "frames": fr.get(c["clip"]) or frames(at_(c["clip"])),
                "caption": f"{_mmss(c['at']) if c['at'] is not None else '?'}  {c['clip']}  "
                           f"{c['verdict'].upper()} ({c.get('problem')}): {c.get('reason')}"}
               for i, c in enumerate(sorted(rej, key=lambda c: (c["at"] is None, c["at"] or 0)))],
              out_dir / "rejects.jpg", captions=True)
        report["rejects_sheet"] = str(out_dir / "rejects.jpg")
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    if apply:
        apply_fix(engine, job, rows, report, repl)
    return report


def apply_fix(engine, job: Path, rows: list, report: dict, repl: dict) -> None:
    """Rewrite the job's footage choice: rejected clips out of clips.json (into youtube/rejected/), their
    replacements in at the same stretch and order; footage_seconds.json and broll_tags.json follow; the timeline
    (plan.json, plan_meta.json, footage_again.json, segments) goes, so the next render builds it from this set."""
    ydir = job / "youtube"
    rej = {c["clip"] for c in report["clips"] if c.get("verdict") in ("replace", "drop")}
    if not rej:
        _log(engine, "footjudge: nothing to change")
        return
    back = ydir / "clips.before-footjudge.json"
    if not back.exists():
        shutil.copy2(ydir / "clips.json", back)
    new_rows = []
    for r in json.loads((ydir / "clips.json").read_text(encoding="utf-8")):
        n = Path(r["path"]).name
        if n not in rej:
            new_rows.append(r)
        elif n in repl:
            new_rows.append(repl[n])
    (ydir / "rejected").mkdir(exist_ok=True)
    for n in rej:
        src = ydir / n
        if src.exists():
            src.replace(ydir / "rejected" / n)
    (ydir / "clips.json").write_text(json.dumps(new_rows, indent=1, ensure_ascii=False), encoding="utf-8")
    try:
        fs = {Path(r["path"]).name: float(r["dur"]) for r in new_rows}
        (job / "footage_seconds.json").write_text(json.dumps(fs, indent=1), encoding="utf-8")
        tf = job / "broll_tags.json"
        tags = json.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {}
        win_s = float(tags.get("_win_s") or 30.0)
        for n in rej:
            tags.pop(n, None)
        for r in new_rows:
            tags[Path(r["path"]).name] = int(float(r.get("t") or 0) // win_s)
        tags["_win_s"] = win_s
        tf.write_text(json.dumps(tags, indent=1), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        pass
    for name in ("plan.json", "plan_meta.json", "footage_again.json"):
        (job / name).unlink(missing_ok=True)
    for f in (job / "segments").glob("seg_*.mp4") if (job / "segments").exists() else []:
        f.unlink(missing_ok=True)
    try:                                                     # an earlier --apply on this job stays on record
        before = json.loads((job / "footjudge" / "applied.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = {}
    (job / "footjudge" / "applied.json").write_text(json.dumps(
        {"at": time.strftime("%Y-%m-%d %H:%M"), "removed": sorted(set(rej) | set(before.get("removed") or [])),
         "replaced": dict(before.get("replaced") or {}, **{k: Path(v["path"]).name for k, v in repl.items()})},
        indent=1), encoding="utf-8")
    _log(engine, f"footjudge: clips.json rewritten — {len(rej)} out, {len(repl)} replacement(s) in; "
                 "the timeline is rebuilt on the next render")


def refill(job: Path, engine=None) -> dict:
    """The slots an --apply emptied ("replace" verdicts with no stand-in, e.g. while YouTube refused this machine):
    their catalogue candidates cut, judged and put into clips.json now. Returns {old clip: new row}."""
    ydir, out_dir = job / "youtube", job / "footjudge"
    try:
        rep = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
        applied = json.loads((out_dir / "applied.json").read_text(encoding="utf-8"))
        old = json.loads((ydir / "clips.before-footjudge.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _log(engine, "footjudge: nothing to refill (no applied report)")
        return {}
    done = set((applied.get("replaced") or {}).keys())
    by = {c["clip"]: c for c in rep.get("clips") or []}
    bad = [{"name": Path(r["path"]).name, "row": r, "words": (by.get(Path(r["path"]).name) or {}).get("words", ""),
            "verdict": "replace"} for r in old
           if Path(r["path"]).name in set(applied.get("removed") or []) - done
           and (by.get(Path(r["path"]).name) or {}).get("verdict") == "replace"]
    if not bad:
        _log(engine, "footjudge: every emptied slot already has its stand-in")
        return {}
    rows = json.loads((ydir / "clips.json").read_text(encoding="utf-8"))
    known = {str(r.get("video")): (str(r.get("title") or ""), str(r.get("channel") or "")) for r in old}
    repl = find_replacements(engine, job, _title_of(job), bad, old + [r for r in rows if r not in old],
                             _cfg_for(engine, job), known, out_dir)
    if repl:
        rows += list(repl.values())
        rows.sort(key=lambda r: (int(r.get("w") or 0), int(r.get("order") or 0)))
        (ydir / "clips.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
        fs = {Path(r["path"]).name: float(r["dur"]) for r in rows}
        (job / "footage_seconds.json").write_text(json.dumps(fs, indent=1), encoding="utf-8")
        try:
            tf = job / "broll_tags.json"
            tags = json.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {}
            win_s = float(tags.get("_win_s") or 30.0)
            for r in repl.values():
                tags[Path(r["path"]).name] = int(float(r.get("t") or 0) // win_s)
            tf.write_text(json.dumps(dict(tags, _win_s=win_s), indent=1), encoding="utf-8")
        except (OSError, ValueError, TypeError):
            pass
        for name in ("plan.json", "plan_meta.json", "footage_again.json"):
            (job / name).unlink(missing_ok=True)
        for f in (job / "segments").glob("seg_*.mp4") if (job / "segments").exists() else []:
            f.unlink(missing_ok=True)
        applied["replaced"] = dict(applied.get("replaced") or {}, **{k: Path(v["path"]).name for k, v in repl.items()})
        (out_dir / "applied.json").write_text(json.dumps(applied, indent=1), encoding="utf-8")
    _log(engine, f"footjudge: {len(repl)} of {len(bad)} emptied slot(s) refilled"
                 + (f" — {NOTE['replace']}" if NOTE["replace"] else ""))
    return repl


def undo(job: Path, engine=None) -> None:
    """Put back what --apply changed: the old clips.json, the rejected clips out of youtube/rejected/, the
    replacement clips removed (the timeline it cleared is simply built again on the next render)."""
    ydir = job / "youtube"
    back = ydir / "clips.before-footjudge.json"
    if not back.exists():
        _log(engine, "footjudge: nothing to undo (no clips.before-footjudge.json)")
        return
    try:
        applied = json.loads((job / "footjudge" / "applied.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        applied = {}
    old = json.loads(back.read_text(encoding="utf-8"))
    keep = {Path(r["path"]).name for r in old}
    for n in (applied.get("replaced") or {}).values():
        if n not in keep:
            (ydir / n).unlink(missing_ok=True)
    for f in (ydir / "rejected").glob("*.mp4") if (ydir / "rejected").exists() else []:
        if f.name in keep and not (ydir / f.name).exists():
            f.replace(ydir / f.name)
    shutil.copy2(back, ydir / "clips.json")
    back.unlink()
    (job / "footage_seconds.json").write_text(json.dumps({Path(r["path"]).name: float(r["dur"]) for r in old},
                                                         indent=1), encoding="utf-8")
    for name in ("plan.json", "plan_meta.json", "footage_again.json"):
        (job / name).unlink(missing_ok=True)
    (job / "footjudge" / "applied.json").unlink(missing_ok=True)
    _log(engine, f"footjudge: {len(old)} clips put back as they were")


# ── the engine hook ───────────────────────────────────────────────────────────────────────────────────────────────
_CORNER_WORDS = (("tl", r"top[- ]?left|upper[- ]?left|\btl\b|levý horní|left top"),
                 ("tr", r"top[- ]?right|upper[- ]?right|\btr\b|pravý horní|right top"),
                 ("bl", r"bottom[- ]?left|lower[- ]?left|\bbl\b|levý dolní|left bottom"),
                 ("br", r"bottom[- ]?right|lower[- ]?right|\bbr\b|pravý dolní|right bottom"))
_NOT_CORNER = r"cent(er|re)|middle|across|whole|full[- ]?frame|lower third|subtitle|caption|ticker|band|banner|overlay"


def logo_corner(where: str, reason: str = "") -> str:
    """The one corner a judge's "where" / reason puts a logo in (tl/tr/bl/br), or "" (none, several, or across the
    picture — a watermark through the middle, subtitles, a ticker: those are replaced, never cropped)."""
    import re as _re
    t = f"{where} {reason}".lower()
    if _re.search(_NOT_CORNER, t):
        return ""
    hits = [c for c, rx in _CORNER_WORDS if _re.search(rx, t)]
    return hits[0] if len(hits) == 1 else ""


def known_logos(ydir: Path) -> dict:
    """{video id: corner} — source videos with a burned-in channel bug (youtube/logos.json): every shot of them is
    cut with that corner cropped from the start (youtube.cut_clip reads it)."""
    try:
        d = json.loads((Path(ydir) / "logos.json").read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in d.items() if str(v) in ("tl", "tr", "bl", "br")} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def fix_logos(engine, job: Path, bad: list, verdicts: dict, cfg: dict) -> dict:
    """R11 (Robin 10-16: "to musíš dělat rovnou ty vodoznaky … na tom musíme šetřit čas"): {clip name: new row} — a
    clip rejected ONLY for a logo / bug in one corner is cut again from its cached section with that corner cropped
    out (the cut's own logo crop: no download, no replacement search, no second judging), and its source video is
    remembered in youtube/logos.json so its other shots are cut clean from the start."""
    import youtube as yt
    ydir = Path(job) / "youtube"
    logos = known_logos(ydir)
    out = {}
    for b in bad:
        v = verdicts.get(b["name"]) or {}
        if v.get("verdict") != "replace" or str(v.get("problem")) not in ("logo", "text"):
            continue
        c = logo_corner(str(v.get("where") or ""), str(v.get("reason") or ""))
        r = b.get("row") or {}
        vid, s0, e0 = str(r.get("video") or ""), r.get("start"), r.get("end")
        if not c or not vid or s0 is None or e0 is None:
            continue
        dest = ydir / f"{Path(b['name']).stem}_lg{c}.mp4"
        try:
            got = yt.cut_clip(vid, float(s0), float(e0), dest, ydir, logo=True, corner=c, cfg=cfg)
        except Exception as e:                                   # noqa: BLE001 - replaced then
            _log(engine, f"    {b['name']}: logo crop failed — {str(e)[:100]}")
            continue
        if got and got >= max(1.0, 0.6 * float(r.get("dur") or got)):
            out[b["name"]] = dict(r, path=str(dest), dur=round(float(got), 2), logo_fixed=c)
            logos[vid] = c
            _log(engine, f"    {b['name']}: the {c} logo cropped out ({got:.1f} s kept, no replacement needed)")
    if out:
        try:
            (ydir / "logos.json").write_text(json.dumps(logos, indent=1), encoding="utf-8")
        except OSError:
            pass
    return out


def _known(info: dict, rows: list = ()) -> dict:
    """{video: (title, channel)} from the fetch's own info, then the rows' own."""
    known = {str(v): (str((i or {}).get("title") or ""), str((i or {}).get("channel") or "")) for v, i in info.items()}
    for r in rows or ():
        known.setdefault(str(r.get("video")), (str(r.get("title") or ""), str(r.get("channel") or "")))
    return known


def _item(r: dict, ydir: Path, by_w: dict, known: dict) -> dict:
    """The judge's item for one clips.json row — the same for judge_new and Prejudge (the verdict cache keys on it)."""
    n = Path(r["path"]).name
    tt, ch = known.get(str(r.get("video")), (str(r.get("title") or ""), str(r.get("channel") or "")))
    need = by_w.get(int(r.get("w") or 0)) or {}
    stretch = str(need.get("text") or "")
    if need.get("beat"):
        # literal footage: the clip is judged against ITS OWN sentence (the beat it was picked for, whole) and that
        # sentence's subject; the sentences around it are background for the era and place only
        w_ = int(r.get("w") or 0)
        around = " … ".join(str((by_w.get(k) or {}).get("text") or "")[:160] for k in (w_ - 1, w_ + 1) if k in by_w)
        return {"id": n, "path": r["path"], "dur": r.get("dur"), "words": stretch[:420],
                "context": around[:340], "line": r.get("line") or "", "src": f'"{tt}" by {ch}' if tt or ch else "",
                "note": shot_note(ydir, str(r.get("video")), float(r.get("start") or 0)), "row": r,
                "subject": str(need.get("subject") or need.get("need") or "")[:160],
                "mode": str(need.get("mode") or "literal"),
                **({"person": str(need["person"])[:80]} if need.get("person") else {}),
                # token diet: the story source's own words for this sentence (F5), a verdict cache key
                **({"story_words": str(need["_story_text"])[:420]} if need.get("_story_text") else {})}
    return {"id": n, "path": r["path"], "dur": r.get("dur"), "words": r.get("line") or "",
            "context": stretch[:420], "line": "", "src": f'"{tt}" by {ch}' if tt or ch else "",
            "note": shot_note(ydir, str(r.get("video")), float(r.get("start") or 0)), "row": r}


class Prejudge:
    """footage express (10-21, FRONTIER_FAST_JUDGE_STREAM, default on): the first look while the clips are still being
    cut. Measured on the PL film of 10-17: the first look (and the second look of what it rejected) took 6.4 min AFTER
    the last cut. youtube.fetch_clips hands every clip it keeps to add(); a full sheet (BATCH clips) is judged at once —
    the very items, eyes and second looks judge_new would ask — and finish() gives judge_new the verdicts (judge_new
    asks only about the clips it was not given; sheets not started yet go back to it). A clip diversify lets go was
    judged for nothing: a sheet now and then."""

    def __init__(self, engine, job, needs: list, info: dict, cfg: dict, title: str = "", fresh: bool = False):
        from concurrent.futures import ThreadPoolExecutor
        self.engine, self.job = engine, Path(job)
        self.ydir, self.out_dir = self.job / "youtube", self.job / "footjudge"
        self.by_w = {int(n.get("w") or 0): n for n in needs or [] if isinstance(n, dict)}
        self.info, self.title, self.fresh = info, title or _title_of(self.job), fresh
        strict = str((cfg or {}).get("literal") or "") == "strict" and any(
            n.get("beat") and (n.get("subject") or n.get("need")) for n in self.by_w.values())
        self.prefer = _strict_first(strict)
        self.lock = threading.Lock()
        self.queue, self.futs, self.done = [], [], {}
        self.closed, self.n = False, 0
        self.pool = ThreadPoolExecutor(max_workers=max(1, _workers(engine, self.prefer, 3)),
                                       thread_name_prefix="prejudge")

    def add(self, row: dict) -> None:
        """One clip just cut and kept (a no-op once finish() ran: the top-up judges its own)."""
        with self.lock:
            if self.closed:
                return
            self.queue.append(dict(row))
            if len(self.queue) >= BATCH:
                batch, self.queue = self.queue[:BATCH], self.queue[BATCH:]
                self.n += 1
                self.futs.append(self.pool.submit(self._judge, batch, f"pre{self.n:03d}"))

    def _judge(self, batch: list, tag: str) -> None:
        try:
            # (only this sheet's videos, as _known() reads them: the fetch adds Archive films to `info` meanwhile)
            known = {}
            for r in batch:
                v_ = str(r.get("video"))
                i_ = self.info.get(v_)
                known[v_] = ((str((i_ or {}).get("title") or ""), str((i_ or {}).get("channel") or "")) if v_ in self.info
                             else (str(r.get("title") or ""), str(r.get("channel") or "")))
            items = [_item(r, self.ydir, self.by_w, known) for r in batch]
            with fresh_verdicts(self.out_dir, self.fresh):
                res = judge(self.engine, items, self.title, self.out_dir, tag=tag, prefer=self.prefer)
        except Exception as e:                                 # noqa: BLE001 - judge_new asks about them again
            _log(self.engine, f"  footjudge: a sheet judged early failed — {type(e).__name__}: {str(e)[:100]}")
            return
        with self.lock:
            for it in items:
                v = res.get(it["id"]) or {}
                if v.get("verdict") not in VERDICTS:           # (an unjudged clip is asked again by judge_new)
                    continue
                try:
                    self.done[it["id"]] = (str(it["path"]), Path(it["path"]).stat().st_size, v)
                except OSError:
                    pass

    def finish(self) -> dict:
        """No more clips: the sheets not started yet are given back (judge_new asks about them with the rest), the ones
        under way are waited for. {clip name: (path, size, verdict)}."""
        with self.lock:
            self.closed = True
            self.queue = []
            futs = list(self.futs)
        for f in futs:
            f.cancel()
        for f in futs:
            if not f.cancelled():
                try:
                    f.result()
                except Exception:                              # noqa: BLE001 - _judge never raises; belt and braces
                    pass
        self.pool.shutdown(wait=True)
        with self.lock:
            return dict(self.done)


def judge_new(engine, job: Path, rows: list, needs: list, info: dict, cfg: dict, title: str,
              fresh: bool = False, pre: dict = None) -> list:
    """youtube.fetch_clips, right after a fresh pick is cut: every clip judged against its stretch's words (the
    sentence it was chosen for and the narration of its stretch — the voice may not be timed yet); rejects out,
    replacements cut from the catalogue in. Returns the rows to keep. Off with FOOTJUDGE=0. `fresh` (fetch_clips'
    force, "Redo everything"): no verdict is taken from the verdict cache — every clip is looked at again. `pre`:
    Prejudge.finish() — the verdicts of the clips judged while they were being cut."""
    if _env("FOOTJUDGE").lower() in ("0", "false", "no", "off") or not rows:
        return rows
    if fresh:
        with fresh_verdicts(Path(job) / "footjudge"):
            return judge_new(engine, job, rows, needs, info, cfg, title, pre=pre)
    job = Path(job)
    ydir = job / "youtube"
    out_dir = job / "footjudge"
    by_w = {int(n.get("w") or 0): n for n in needs if isinstance(n, dict)}
    known = _known(info, rows)
    items = [_item(r, ydir, by_w, known) for r in rows]
    t0 = time.time()
    _log(engine, f"  footjudge: checking {len(items)} clip(s) against their words...")
    # literal footage at its strictest (autostyle looks: youtube literal "strict"): the first look is Claude's, not the
    # cheap eyes' — on the real BEFORE frames of the Dubai/FBI samples (2026-10-04) OpenLux kept a street scene under
    # "fewer than sixty thousand people live here" and the FBI facade under "at home: daily Mass", and a keep is never
    # looked at twice; FOOTJUDGE_VISION still chooses the eyes when set
    strict = str((cfg or {}).get("literal") or "") == "strict" and any(it.get("subject") for it in items)
    first = _strict_first(strict)                           # (token diet A/B: Gemini first — STRICT_GEMINI)
    # footage express (10-21): the clips a Prejudge already judged while they were being cut (the same items, the same
    # eyes) keep its verdicts — the file must still be the one it looked at; only the others are asked now
    early = {}
    for it in items:
        p_ = (pre or {}).get(it["id"])
        try:
            if p_ and p_[0] == str(it["path"]) and p_[1] == Path(it["path"]).stat().st_size:
                early[it["id"]] = p_[2]
        except OSError:
            pass
    if early:
        _log(engine, f"  footjudge: {len(early)} of {len(items)} clip(s) judged while they were cut")
        _yt_event("footjudge_streamed", judged=len(early), of=len(items))
    todo = [it for it in items if it["id"] not in early]
    verdicts = dict(early)
    if todo:
        verdicts.update(judge(engine, todo, title or _title_of(job), out_dir, prefer=first))
    for it in items:                                         # literal: what the eyes saw, kept beside the pick's own
        if it.get("subject") and verdicts.get(it["id"], {}).get("match"):
            it["row"]["judged"] = verdicts[it["id"]]["match"]
    bad = [{"name": it["id"], "row": it["row"], "words": it["words"], "verdict": verdicts[it["id"]]["verdict"],
            **({"context": it.get("context", "")} if it.get("subject") else {}),
            **({"story_words": it["story_words"]} if it.get("story_words") else {})}
           for it in items if verdicts.get(it["id"], {}).get("verdict") in ("replace", "drop")]
    if not bad:
        _log(engine, f"  footjudge: all {len(items)} clip(s) fit their words ({time.time() - t0:.0f}s)")
        return rows
    for b in bad:
        v = verdicts[b["name"]]
        _log(engine, f"    {b['name']}: {v['verdict']} ({v['problem']}) — {v['reason'][:110]}")
    try:                                     # R11: a logo in a corner is cropped out at once — no replacement round
        fixed = fix_logos(engine, job, bad, verdicts, cfg)
    except Exception as e:                   # noqa: BLE001 - replaced as before
        _log(engine, f"  footjudge: logo crop skipped — {type(e).__name__}: {str(e)[:120]}")
        fixed = {}
    if fixed:
        rows = [fixed.get(Path(r["path"]).name, r) for r in rows]
        bad = [b for b in bad if b["name"] not in fixed]
        if not bad:
            _log(engine, f"  footjudge: {len(fixed)} logo(s) cropped out, every other clip fits ({time.time() - t0:.0f}s)")
            return rows
    repl = {}
    rep = [b for b in bad if b["verdict"] == "replace"]
    if rep and CANDIDATES:
        try:
            with _yt_step("footjudge.replacements", job):
                repl = find_replacements(engine, job, title or _title_of(job), rep, rows, cfg, known, out_dir, needs)
        except Exception as e:                                   # noqa: BLE001 - a lost replacement is a fallback
            _log(engine, f"  footjudge: replacements skipped — {str(e)[:120]}")
    names = {b["name"] for b in bad}
    (ydir / "rejected").mkdir(exist_ok=True)
    out = []
    for r in rows:
        n = Path(r["path"]).name
        if n not in names:
            out.append(r)
            continue
        if n in repl:
            out.append(repl[n])
        p = Path(r["path"])
        if p.exists():
            p.replace(ydir / "rejected" / n)
    try:
        (out_dir / "hook.json").write_text(json.dumps(
            {"v": JUDGE_V, "at": time.strftime("%Y-%m-%d %H:%M"), "judged": len(items),
             "rejected": {b["name"]: verdicts[b["name"]] for b in bad},
             "replaced": {k: Path(v["path"]).name for k, v in repl.items()}}, indent=1, ensure_ascii=False),
            encoding="utf-8")
    except OSError:
        pass
    _log(engine, f"  footjudge: {len(bad)} of {len(items)} clip(s) rejected, {len(repl)} replaced "
                 f"({time.time() - t0:.0f}s)")
    return out


# ── CLI ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Judge a job's real footage against the words under it.")
    ap.add_argument("job")
    ap.add_argument("--apply", action="store_true", help="rewrite youtube/clips.json and clear the timeline")
    ap.add_argument("--no-replace", action="store_true", help="never cut replacement shots")
    ap.add_argument("--only", default="", help="comma-separated clip file names")
    ap.add_argument("--undo", action="store_true", help="put back the clips.json an --apply replaced")
    ap.add_argument("--refill", action="store_true",
                    help="after an --apply that found no stand-ins (YouTube refusing downloads): try the slots again")
    ap.add_argument("--no-cache", action="store_true",
                    help="judge every clip afresh: no verdict from footjudge/verdicts.json (still written)")
    a = ap.parse_args(argv)
    if a.undo:
        undo(Path(a.job).expanduser())
        return 0
    try:
        sys.argv = [sys.argv[0]]
        import make_video as engine                         # .env, claude_vision, _footage_lines
    except Exception as e:                                   # noqa: BLE001 - the judge still works without it
        print(f"(make_video not importable: {e}; Gemini only)")
        engine = None
        try:
            from dotenv import load_dotenv
            load_dotenv(HERE / ".env", override=True)
        except ImportError:
            pass
    if a.refill:
        with fresh_verdicts(Path(a.job).expanduser() / "footjudge", a.no_cache):
            refill(Path(a.job).expanduser(), engine)
        return 0
    only = {x.strip() for x in a.only.split(",") if x.strip()} or None
    rep = run(Path(a.job).expanduser(), apply=a.apply, replace=not a.no_replace, only=only, engine=engine,
              fresh=a.no_cache)
    print(f"\n{rep['title']} — {rep['judged']} clip(s) judged in {rep['seconds']}s")
    for c in sorted(rep["clips"], key=lambda c: (c["at"] is None, c["at"] or 0)):
        v = c.get("verdict", "?")
        mark = {"keep": "  ok ", "replace": "REPL ", "drop": "DROP ", "unjudged": "  ?  "}.get(v, v)
        at = _mmss(c["at"]) if c["at"] is not None else "  ?  "
        print(f"{mark} {at:>7}  {c['clip']:<14} {(c.get('problem') or ''):<7} {c.get('reason', '')[:110]}"
              + (f"  -> {c['replacement']}" if c.get("replacement") else ""))
    if rep.get("rejects_sheet"):
        print(f"\nrejected clips, with frames: {rep['rejects_sheet']}")
    print(f"replacements: {rep.get('replacements')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
