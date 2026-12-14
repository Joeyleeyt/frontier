"""surge.py — SURGE (the FAST style) as a Frontier scene DLC (named surge, not fast: the fast/ package would shadow a
fast.py module): the whole narration becomes ONE rhythm-first cut film
(frontier_refs/bibles/FAST_STYLE.md) that covers [0, total], so Frontier's own footage never shows.

  add_to_timeline(segs, srt, job, style, force, workers, engine)     make_video._with_scene_dlcs (last in SCENE_DLCS)
      1 plan    one Claude call per ~150 s of narration (direct(): family glow|paper, the hook's subject + topics, the
                reveal words, a literal search description for every noun) -> fast/timeline.plan (rhythm-first cuts,
                the hook burst, reveals hard-placed with a sub hit) -> job/fast/edl.json + job/fast_captions.json
      2 supply  fast/sources.supply: YouTube / Pexels / Wikipedia / archive.org pieces, vision-judged, never twice
      3 kit     fast/graphics.render_items: card montage / count card / life stack / collage / hero word / title card
                (Chromium, stepped) — a failed kit falls back to stepped stills or a canvas
      4 render  fast/timeline.render_cuts -> job/fast/threed_fast_<sha>.mp4 (frame-exact, chunked + cached; named by
                content because make_video keeps its plan + segments by the film's name); the bright spans go to
                fast_captions.json (CAP-A dark ink there)
      the supply is kept under job/fast/supply_key.json and the director's answer under job/fast/director.json, so a
      re-run of an unchanged job costs nothing but the final mux
      returns [(0, film, total)]. Captions: look.captions.mode "fast" (fast/captions.py reads job/fast_captions.json).
      Sound: sfx.mix -> fast/sound.mix_hook reads job/fast/edl.json. "threed_" = make_video's "a rendered film that
      fills the video" (no footage grade, captions and the caption plan kept).
  fills(engine, style)               make_video._threed_fills: the film will take every footage slot
  after_voice(mv, job, mp3, srt, style)  the v4 pace (fast/sound.pace): ~200 wpm by cutting the pauses found in the
                                     audio + atempo <= 1.18, a 0.55 s pause kept before reveal words; subtitles re-timed

    /usr/bin/python3 surge.py pace|plan|supply|render|all|status "<job>" [--scale 0.5] [--force] [--no-judge] [--no-kit]
                                                                 [--sources pexels,wiki] [--label]
On the shared Mac run the CLI through /usr/bin/python3 ~/pharos3d/gpurun.py fast nice -n 10 ... (Chromium + ffmpeg).
"""
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STYLE_KEY = "fast"                     # look.fast marks a SURGE channel
FILM = "threed_fast.mp4"
FPS = 30
PROMPT_V = 3                           # bump when the director prompt changes (the plan cache key)
DEFAULTS = {"on": True, "family": "auto", "model": "", "seed": None, "cruise": False, "cruise_after_s": 300.0,
            "sources": ["yt", "pexels", "wiki", "ia"], "judge": True, "kit": True, "scale": 1.0, "chunk_s": 20.0,
            "part_s": 150.0, "pace": True, "wpm": None, "accent": "", "budget": None, "label": False,
            "remember": True, "clarity": True}   # r3 10-14: fast/timeline CLARITY knob (false = the 10-14 pace)
CANVAS = {"glow": "#0A0C0C", "paper": "#FEFEFE"}
HERO_GROUND = "#2A262E"                # G-HERO's radial ground, flat (only when the kit cannot draw it)
ACCENTS = ("orange", "olive", "lime", "blue")


def _log(engine, msg: str) -> None:
    (engine.log if engine is not None and hasattr(engine, "log") else print)(f"SURGE: {msg}")


def _info(engine, style: str) -> dict:
    return ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}) if engine is not None else {}


def cfg_of(engine, style: str) -> dict:
    info = _info(engine, style)
    look = info.get("look") or {}
    c = dict(DEFAULTS)
    if isinstance(look.get(STYLE_KEY), dict):
        c.update({k: v for k, v in look[STYLE_KEY].items() if k in DEFAULTS})
    c["language"] = str(info.get("language") or "English")
    if os.environ.get("FAST_SCALE"):                               # a quick half-size draft / a family test
        c["scale"] = float(os.environ["FAST_SCALE"])
    if os.environ.get("FAST_FAMILY") in ("glow", "paper"):
        c["family"] = os.environ["FAST_FAMILY"]
    return c


def enabled(engine, style: str) -> bool:
    """a SURGE channel (look.fast) whose film is on (look.fast.on, the DLC not switched off)"""
    look = _info(engine, style).get("look") or {}
    if not isinstance(look.get(STYLE_KEY), dict) or look[STYLE_KEY].get("on", True) is False:
        return False
    return "surge" not in (getattr(engine, "_DLC_OFF", None) or set())


def can_render(cfg: dict) -> str:
    """'' when this machine can make the film, else why not"""
    if not shutil.which("ffmpeg"):
        return "ffmpeg is not installed"
    try:
        import numpy  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError:
        return "numpy / Pillow are not installed"
    if not (HERE / "fast" / "timeline.py").exists():
        return "fast/timeline.py is missing"
    return ""


def fills(engine, style: str) -> bool:
    """make_video._threed_fills: this job's SURGE film takes every footage slot"""
    try:
        return enabled(engine, style) and not can_render(cfg_of(engine, style))
    except Exception:                                              # noqa: BLE001 - never worth the video
        return False


def word_clock(engine, job: Path, srt: Path) -> list:
    """[{w, s, e}] — the subtitle words on the voice's clock (whisper where it heard the cue, else by letters)"""
    cues = engine._parse_srt_full(Path(srt).read_text(encoding="utf-8"))
    try:
        clock = engine._word_clock(job, srt) or {}
    except Exception:                                              # noqa: BLE001 - letters instead
        clock = {}
    words = []
    for k, (st, en, txt) in enumerate(cues):
        ws = (txt or "").split()
        if not ws:
            continue
        heard = clock.get(k)
        if heard and len(heard) == len(ws):
            words += [{"w": w, "s": float(a), "e": float(b)} for w, (a, b) in zip(ws, heard)]
            continue
        wt = [len(re.sub(r"\W", "", w)) + 1 for w in ws]
        tot, acc = float(sum(wt) or 1), 0
        for w, x in zip(ws, wt):
            a = st + (en - st) * acc / tot
            acc += x
            words.append({"w": w, "s": a, "e": st + (en - st) * acc / tot})
    return words


# ── fix-wire 10-14: reveal onsets ON THE VOICE + ONE reveal list for the pace and the cut list ──────────────────────
# (v6: whisper heard "ChatGPT" 0.13 s late; the pace paused before its own rule finder's "AI" while the cut list
#  revealed the director's Nvidia / $40,000 / ChatGPT / $3 / "more" -> 0.7 s of silence on a static shot)
PAUSE_PER_MIN, PAUSE_GAP_S = 4.0, 5.0  # bible §10a: 3-4 placed pauses >= 0.5 s a minute, each right before a reveal


def voice_gaps(mp3: Path, under_db: float = 30.0, min_s: float = 0.04) -> list:
    """[(a, b)] the audible gaps of a voice stem: 10 ms frames (32 ms windows) of its 250-3500 Hz energy `under_db`
    under the speech's 95th percentile, >= min_s long (review-numbers/heard.py's measure)"""
    import numpy as np
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True, timeout=600).stdout
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
    hop, win, sr = 160, 512, 16000
    n = (len(x) - win) // hop
    if n < 10:
        return []
    f = np.fft.rfftfreq(win, 1.0 / sr)
    band, han = (f >= 250) & (f < 3500), np.hanning(win).astype(np.float32)
    db = np.empty(n, np.float32)
    for c in range(0, n, 20000):                                   # chunked: a 40-min voice stays small
        k = np.arange(c, min(n, c + 20000))
        S = np.abs(np.fft.rfft(x[k[:, None] * hop + np.arange(win)[None, :]] * han, axis=1)) ** 2
        db[k] = 10 * np.log10(S[:, band].sum(1) + 1e-12)
    on = db > np.percentile(db, 95) - under_db
    t = (np.arange(n) * hop + win / 2) / sr
    out, i = [], 0
    while i < n:
        if on[i]:
            i += 1
            continue
        j = i
        while j < n and not on[j]:
            j += 1
        if (j - i) * hop / sr >= min_s:
            out.append((float(t[i]), float(t[min(j, n - 1)])))
        i = j
    return out


def snap_onsets(mp3: Path, words: list, idx, log=None) -> list:
    """QA before the plan: each reveal word starts where the voice starts it — the end of the audible gap within
    -0.25..+0.15 s of the clock's start (a longer gap and a nearer end win: a stop consonant inside a word is ~40 ms);
    the word before ends where that gap begins. Words change in place. -> [[word, clock, voice]]"""
    try:
        gaps = voice_gaps(mp3)
    except Exception as e:                                         # noqa: BLE001 - the clock as it is
        (log or print)(f"SURGE: reveal onsets not checked on the voice — {type(e).__name__}: {str(e)[:120]}")
        return []
    moved = []
    for i in sorted({int(i) for i in idx if 0 <= int(i) < len(words)}):
        s, lo = words[i]["s"], (words[i - 1]["s"] + 0.05 if i else 0.0)
        near = [(a, b) for a, b in gaps if s - 0.25 <= b <= s + 0.15 and lo < b < words[i]["e"] - 0.03]
        if not near:
            continue
        a, b = min(near, key=lambda g: 0.5 * abs(g[1] - s) - min(g[1] - g[0], 0.3))
        if abs(b - s) < 0.01:
            continue
        words[i]["s"] = round(b, 3)
        if i and words[i - 1]["s"] + 0.03 < a < words[i - 1]["e"]:
            words[i - 1]["e"] = round(a, 3)
        moved.append([words[i]["w"], round(s, 3), round(b, 3)])
    return moved


def _store_onsets(engine, job: Path, srt: Path, words: list) -> None:
    """the snapped starts into make_video's word clock cache (job/words.json), so the captions (fast/captions.srt_words
    -> _word_clock) switch on with the same voice onsets as the cut and the hit"""
    cache = _rj(Path(job) / "words.json", {}) or {}
    cues = engine._parse_srt_full(Path(srt).read_text(encoding="utf-8"))
    pos = [(str(k), j, w) for k, (_s, _e, txt) in enumerate(cues) for j, w in enumerate((txt or "").split())]
    if not cache.get("cues") or len(pos) != len(words) or any(w != x["w"] for (_k, _j, w), x in zip(pos, words)):
        return
    for (k, j, _w), x in zip(pos, words):
        row = (cache["cues"].get(k) or [])
        if j < len(row):
            row[j] = [round(x["s"], 3), round(max(x["e"], x["s"] + 0.02), 3)]
    _wj(Path(job) / "words.json", cache)


def _text_key(words: list) -> str:
    return hashlib.sha1(" ".join(x["w"] for x in words).encode()).hexdigest()[:16]


def _pause_set(words: list, rv: list, span_s: float) -> set:
    """the reveals that get the placed 0.55 s voice pause: the hero first, then money > name > record > count > era >
    thesis, >= PAUSE_GAP_S apart, <= PAUSE_PER_MIN a minute (the others keep their micro-silence duck, bible §10b)"""
    rank = {"money": 0, "name": 1, "record": 2, "count": 3, "era": 4, "thesis": 5}
    cap, keep = max(1, int(round(PAUSE_PER_MIN * span_s / 60.0))), []
    for r in sorted(rv, key=lambda r: (not r.get("hero"), rank.get(r.get("kind"), 9), words[r["i"]]["s"])):
        if len(keep) < cap and all(abs(words[r["i"]]["s"] - words[k]["s"]) >= PAUSE_GAP_S for k in keep):
            keep.append(r["i"])
    return set(keep)


def shared_reveals(job: Path, words: list, d: dict, total: float, after_t: float) -> list:
    """ONE reveal list for the voice's pauses and the cut list (job/fast/reveals.json): the director's reveals (+ the
    rule finder's top-up) through the timeline's own filter (>= 2.5 s apart, none in the hook); "pause" on the subset
    the pace keeps a 0.55 s pause before"""
    from fast import timeline as T
    got = T.find_reveals(words, T.sentences(words), _reveals(words, d, total), after_t=after_t)
    paused = _pause_set(words, got, max(total, words[-1]["e"]))
    out = [{"i": r["i"], "w": words[r["i"]]["w"], "kind": r["kind"], "hero": bool(r.get("hero")),
            "pause": r["i"] in paused} for r in got]
    _wj(Path(job) / "fast" / "reveals.json", {"text": _text_key(words), "reveals": out})
    return out


def stored_reveals(job: Path, words: list):
    """the list the voice was paced on, when it belongs to these words (else None)"""
    st = _rj(Path(job) / "fast" / "reveals.json", {}) or {}
    rv = st.get("reveals")
    if st.get("text") != _text_key(words) or not isinstance(rv, list) or any(
            not 0 <= int(r.get("i", -1)) < len(words) or words[int(r["i"])]["w"] != r.get("w") for r in rv):
        return None
    return rv


class _Lock:
    """one runner per job (job/fast/.runner.lock, released when the process dies) — memory 'one job, one runner'"""

    def __init__(self, root: Path, engine=None):
        self.f, self.root, self.engine = None, root, engine

    def __enter__(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.f = open(self.root / ".runner.lock", "a+", encoding="utf-8")
        try:
            import fcntl
            said = False
            while True:
                try:
                    fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if not said:
                        _log(self.engine, "waiting for another runner of this job (one job, one runner)")
                        said = True
                    time.sleep(5)
        except ImportError:                                        # Windows: no flock
            pass
        return self

    def __exit__(self, *a):
        try:
            self.f.close()
        except OSError:
            pass


def _rj(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _wj(p: Path, data) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ── the director: ONE Claude call per part — family, the hook, the reveals, a literal picture for every noun ─────────
DIRECTOR_PROMPT = """You direct the PICTURES of a FAST documentary video (the SURGE style). The edit is rhythm-first: a new
picture every 0.4-0.7 s from the first frame to the last, each shot showing the most concrete thing said inside its
half second; the first sentence is a burst of 24-31 tiny images; the few REVEAL words get a hard cut, a sub hit and a
graphic. You do not time anything — you name WHAT the camera shows.

TITLE: [TITLE]
LANGUAGE OF THE NARRATION: [LANGUAGE]
[PART]
NARRATION:
[TEXT]

Answer with ONE JSON object and nothing else:
{"family": "glow" | "paper", "accent": "orange" | "olive" | "lime" | "blue",
 "hook": {"kind": "person" | "thing", "subject": "<the subject of sentence 1>",
          "topics": [{"words": "<noun>", "class": "<class>", "desc": "<what the camera sees>", "entity": ""}]},
 "reveals": [{"words": "<1-4 words exactly as spoken>", "kind": "name|money|record|era|count|thesis", "hero": false}],
 "nouns": [{"words": "<2-5 words exactly as spoken>", "class": "<class>", "desc": "<what the camera sees>",
            "entity": "<the proper name the picture must show, or ''>"}]}

RULES
- family: "glow" for a person's life, rise, ambition or fall (dark grounds, white flashes); "paper" for a system, money,
  an institution, a market or a paper trail (white paper pages, real headlines). accent only matters for "paper".
- hook: sentence 1 is shown as ~24 images of 1-4 frames. kind "person" when sentence 1 is about one real person: ONE
  topic, the person's real photos from childhood to today (desc "<Name> photos at different ages"). kind "thing": 4-6
  topics in the order the sentence implies, each a different REAL picture of the subject itself or of its claim: its
  real place (the actual restaurant / building, "entity" = its name), its real products, its real founder's photos,
  the money figure as banknote macros of its currency — never the first proper noun just because it comes first,
  never lifestyle stock (couples, diners, posed teams), screens, tickers or billboards. When the narration holds the
  subject's name back for a later reveal, these pictures show its products and places without its name or logo.
- nouns: EVERY concrete thing the narration says, in narration order: names, companies, places, objects, crowds,
  numbers with their unit, years — never a bare time phrase ("three years later", "today": those shots show the
  sentence's next concrete thing). "words" is copied EXACTLY from the narration (same spelling, digits, language).
  desc = what a camera literally sees, 5-12 words of ENGLISH a stock / YouTube / Wikipedia search finds: a person ->
  "<Name> portrait photo" or "<Name> speaking on stage"; a company -> "<Company> headquarters sign, low angle"; money ->
  "stacks of <currency> banknotes, macro close-up"; a year -> "archival news footage <year>, <what happened then>"; an
  abstract word -> the most concrete object that stands for it ("bankrupt" -> "empty office, boxes packed"). Never a
  chart, map, logo card, written text, graphic or AI image; real people only as real photos or footage.
- class: person | company | place | event | era | product | money | object | people | tech | nature | abstract.
- PICTURES THAT ARE TRUE (a viewer reads every face as the people of the story):
  * specific real people said as a group ("two engineers founded it", "the founders", "the brothers") -> class
    "person", entity = their real names comma-separated ("Bill Hewlett, David Packard"), desc "<names> portrait
    photos"; never stock people standing in for them.
  * an event of the story (founded in a garage, worked as a dishwasher, signed the deal) -> its REAL place or a real
    object of it ("HP Garage on Addison Avenue, Palo Alto", "stack of dirty dishes in a restaurant sink, close-up"),
    entity = the place's name; never actors re-enacting it, never a stranger doing it.
  * a year / an era -> the subject's field in that year WITHOUT people ("1970s computer terminal and teletype",
    "1980s factory floor, machines only"); faces of unknown people would read as the story's people.
  * a sentence "X did Y" -> desc shows X, the DOER, at work or its equipment, never the object Y alone: "farmers burned
    the fields" -> "farmers' tractors burning stubble fields"; "scalpers bought every console" -> "scalper's room
    stacked with sealed console boxes" (not empty store shelves, which read as any shortage).
  * an abstract phrase -> 1-3 objects without people that show it ("months from bankruptcy" -> "wall calendar with
    days crossed out in red, close-up", "unpaid bills stamped final notice on a desk").
  * a place said with its country / city ("Samsung's fabs in Korea") -> desc names both ("Samsung semiconductor fab,
    Pyeongtaek, South Korea, exterior"); the same company elsewhere is wrong.
  * a company's value / size today -> its real headquarters or products in daylight ("Apple Park headquarters,
    Cupertino, aerial, daytime"); a money figure -> banknote macros of its currency, never screens or tickers.
- reveals: 3-5 per minute, at least 2.5 s apart, none in sentence 1: the words where a hidden fact lands — a name said
  for the first time, a money figure, a record (biggest, first, only), a year that opens an era, the thesis word.
  Exactly ONE has "hero": true: the named reveal 5-10 s in (the hook's biggest hit) when there is one.
- Only what the narration says. No commentary, no markdown, the JSON object only."""


def _norm(s: str) -> str:
    return re.sub(r"[^\w$€£%]+", "", str(s).lower())


def _toks(s: str) -> list:
    return [t for t in (_norm(x) for x in str(s).split()) if t]


def locate(words: list, phrase: str, start: int = 0) -> int:
    """index of the word where `phrase` (as spoken) begins, searching from `start` then from 0; -1 when not said"""
    want = _toks(phrase)
    if not want:
        return -1
    have = [_norm(x["w"]) for x in words]
    for n in (len(want), 2, 1):          # fix-graphics 10-14: the whole phrase anywhere beats a prefix after `start`
        for lo in (start, 0):            # (director reveals come unordered: "Its name: Nvidia" after "In 1993" matched
            if n > len(want) or (n == 1 and len(want[0]) < 3 and len(want) > 1):   # "its" of "its chips. One" ->
                continue                                                          # the hero landed on "One")
            for i in range(lo, len(have) - n + 1):
                if have[i:i + n] == want[:n]:
                    return i
    return -1


def _parse(raw: str) -> dict:
    t = re.sub(r"```(?:json)?", "", raw or "")
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        return {}
    for fix in (lambda x: x, lambda x: re.sub(r",\s*([}\]])", r"\1", x)):
        try:
            got = json.loads(fix(t[a:b + 1]))
            return got if isinstance(got, dict) else {}
        except ValueError:
            continue
    return {}


def _parts(words: list, part_s: float) -> list:
    """[(i0, i1)] word ranges of ~part_s seconds, cut after a sentence end"""
    out, a = [], 0
    for i, x in enumerate(words):
        if x["s"] - words[a]["s"] >= part_s and re.search(r"[.!?…]['\"”)]*$", words[i - 1]["w"]):
            out.append((a, i))
            a = i
    out.append((a, len(words)))
    if len(out) > 1 and words[out[-1][1] - 1]["e"] - words[out[-1][0]]["s"] < part_s * 0.4:
        out[-2:] = [(out[-2][0], out[-1][1])]
    return out


def direct(engine, words: list, title: str, cfg: dict, root: Path, force: bool = False, log=print) -> dict:
    """the director's picture plan (cached in job/fast/director.json for the same narration + prompt)"""
    text = " ".join(x["w"] for x in words)
    key = hashlib.sha1(json.dumps([PROMPT_V, text, title, cfg.get("language"), cfg.get("model")]).encode()
                       ).hexdigest()[:16]
    cache = root / "director.json"
    old = _rj(cache, {}) or {}
    if old.get("key") == key and not force and old.get("plan"):
        return old["plan"]
    model = cfg.get("model") or getattr(engine, "SCRIPT_MODEL", "") or "claude-sonnet-5"
    parts = _parts(words, float(cfg.get("part_s") or 150.0))
    out = {"family": "", "accent": "", "hook": {}, "reveals": [], "nouns": []}
    for k, (a, b) in enumerate(parts):
        part = ("" if len(parts) == 1 else
                f"THIS IS PART {k + 1} OF {len(parts)} of the narration" + (" (it opens the video)." if k == 0 else
                f". The film so far named: {', '.join(n['words'] for n in out['nouns'][-40:])}. Return family, accent "
                "and hook only in part 1; here return reveals and nouns."))
        prompt = (DIRECTOR_PROMPT.replace("[TITLE]", title or "").replace("[LANGUAGE]", cfg.get("language") or "English")
                  .replace("[PART]", part).replace("[TEXT]", " ".join(x["w"] for x in words[a:b])))
        if hasattr(engine, "_extra_block"):
            prompt += engine._extra_block()
        got = {}
        for attempt in range(2):
            step = engine.claude_step("director") if hasattr(engine, "claude_step") else None
            if step is not None:
                with step:
                    raw = engine.claude(prompt, model, max_tokens=12000)
            else:
                raw = engine.claude(prompt, model, max_tokens=12000)
            got = _parse(raw)
            if isinstance(got.get("nouns"), list):
                break
            log(f"SURGE: the director's answer was not the plan (attempt {attempt + 1})")
            prompt += "\n\nIMPORTANT: answer with the JSON object only, beginning with '{' and ending with '}'."
        if not isinstance(got.get("nouns"), list):
            raise RuntimeError("the director returned no picture plan")
        if k == 0:
            out.update(family=str(got.get("family") or ""), accent=str(got.get("accent") or ""),
                       hook=got.get("hook") if isinstance(got.get("hook"), dict) else {})
        out["reveals"] += [r for r in got.get("reveals") or [] if isinstance(r, dict) and r.get("words")]
        out["nouns"] += [n for n in got.get("nouns") or [] if isinstance(n, dict) and n.get("words") and n.get("desc")]
    _wj(cache, {"key": key, "model": model, "plan": out})
    return out


# ── the cut list: fast/timeline.plan + the director's pictures on its shots ─────────────────────────────────────────
VARIANT = ("close-up", "wide shot", "different angle", "detail", "from above")
SKIP_SRC = ("canvas", "fx")


def _content(s: str) -> set:
    from fast.timeline import STOP
    return {t for t in _toks(s) if (len(t) >= 3 and t not in STOP) or re.search(r"\d", t)}


def _same(a: str, b: str) -> bool:
    ca, cb = _content(a), _content(b)
    return bool(ca and cb and (ca & cb))


def _set_pic(it: dict, n: dict, variant: int = 0) -> None:
    desc = " ".join(str(n.get("desc") or "").split())
    if variant:
        desc += ", " + VARIANT[(variant - 1) % len(VARIANT)]
    dev = it.get("device") or ""
    if dev in ("card_montage", "count_card", "photo_deck"):
        desc += ", a different one in each picture"
    elif dev == "life_stack":
        desc = f"{n.get('entity') or n['words']} photos at different ages"
    elif dev == "g3_strobe":
        desc += ", macro close-up"
    it["noun"] = re.sub(r"^[^\w$€£]+|[^\w%]+$", "", str(n["words"])) or it.get("noun", "")
    it["query"] = it["desc"] = desc
    if n.get("class"):
        it["class"] = str(n["class"]).lower()
    if n.get("entity"):
        it["entity"] = str(n["entity"])
    elif "entity" in it and not _same(it["entity"], it["noun"]):
        it.pop("entity")


def _hook_pictures(items: list, d: dict, family: str, avoid=()) -> None:
    """the hook burst shows the director's subject (a life in photos) or its 4-6 topics in order — not the first
    proper noun of sentence 1, and never a name the film reveals later (`avoid`)"""
    hook = d.get("hook") or {}
    topics = [t for t in hook.get("topics") or [] if isinstance(t, dict) and t.get("desc")]
    # fix-rhythm 10-14: the director's hook topic "Nvidia value" (HQ sign, a phone with the logo) put the name in the
    # hook 3.4-3.9 s before "Its name: Nvidia." — a topic naming a later name reveal is not a hook picture
    spoil = [t for t in topics if any(_same(f"{t.get('words', '')} {t.get('entity', '')} {t.get('desc', '')}", a)
                                      for a in avoid)]
    if spoil and len(spoil) < len(topics):
        topics = [t for t in topics if t not in spoil]
    subj = str(hook.get("subject") or "").strip()
    if not topics and subj:
        topics = [{"words": subj, "desc": f"{subj} photos at different ages" if hook.get("kind") == "person" else subj,
                   "class": "person" if hook.get("kind") == "person" else "object",
                   "entity": subj if hook.get("kind") == "person" else ""}]
    if not topics:
        return
    plain = [it for it in items if it["kind"] == "hook" and it.get("src") in ("photo", "footage", "still", "doc")
             and it.get("device") not in ("money_macro",)]
    money = next((t for t in topics if str(t.get("class")).lower() == "money"), None)
    for k, it in enumerate(plain):
        t = topics[min(len(topics) - 1, k * len(topics) // max(1, len(plain)))]
        _set_pic(it, {"words": t.get("words") or subj, "desc": t["desc"], "class": t.get("class") or "object",
                      "entity": t.get("entity") or ""})
        it["src"] = "still" if hook.get("kind") == "person" else "footage"
        it.pop("events", None)
    for it in items:
        if it["kind"] == "hook" and it.get("device") == "money_macro" and not money:
            t = topics[-1]
            _set_pic(it, {"words": t.get("words") or subj, "desc": t["desc"] + ", macro", "class": t.get("class")})
        elif it["kind"] == "hook" and it.get("device") == "money_macro":
            cur = _currency(f"{money.get('words', '')} {money.get('desc', '')} {subj}")
            if cur:                                    # sample 10-14: "banknote macro" alone brought zloty notes
                it["query"] = it["desc"] = f"{cur} banknote macro close-up"     # under "$5 trillion"
        elif it.get("device") == "collage":
            it["noun"] = subj or it.get("noun", "")


def _currency(text: str) -> str:
    """the banknotes a money figure means: "$5 trillion" -> "US dollar" ("" when the text names none)"""
    t = str(text)
    for pat, cur in ((r"\$|\bdollars?\b|\bUSD\b", "US dollar"), (r"€|\beuros?\b", "euro"), (r"£|\bpounds?\b", "pound sterling"),
                     (r"\bKč\b|\bkorun", "Czech koruna"), (r"\bzł\b|\bzłot|\bzlot", "Polish zloty"), (r"¥|\byen\b", "Japanese yen")):
        if re.search(pat, t, re.I):
            return cur
    return ""


BANNED = re.compile(r"\b(chart|graph|infographic|diagram|illustration|animation|animated|graphic|render(ed)?|"
                    r"ai[- ]generated|map of|text reading|words? on screen|logo on white|icon)\b", re.I)
TIME_PHRASE = re.compile(r"^((\w+|\d+)\s)?(years?|months?|weeks?|days?|decades?|hours?|minutes?)\s(later|ago|after|before|"
                         r"on)$|^(today|now|then|later|soon|once|back then|at first|in the end)$", re.I)
MONEY_PIC = re.compile(r"banknote|bills?\b|cash|notes?\b|money", re.I)


def _located(words: list, d: dict, hook_end: int = 10 ** 9) -> list:
    """the director's nouns (and the hook's topics) where the narration says them, in time order; a description
    that asks for a chart / graphic / text (the style shows real things only) is dropped"""
    out, cur = [], 0
    rows = [dict(t, hook=True) for t in (d.get("hook") or {}).get("topics") or [] if isinstance(t, dict)] + \
        list(d.get("nouns") or [])
    for n in rows:
        if not n.get("words") or not n.get("desc") or BANNED.search(str(n["desc"])) or \
                TIME_PHRASE.match(" ".join(_toks(n["words"]))):
            continue
        i = locate(words, n["words"], 0 if n.get("hook") else cur)
        if n.get("hook") and i >= hook_end:            # a hook topic is a picture of sentence 1 only
            continue
        if i >= 0:
            out.append(dict(n, i=i, s=words[i]["s"]))
            cur = max(cur, i) if not n.get("hook") else cur
            j = i                                      # sample 10-14: a named entity said again later ("Today Nvidia
            while n.get("entity") and not n.get("hook"):   # is worth...") is pictured again, not the last noun
                nj = locate(words, n["words"], j + max(1, len(_toks(n["words"]))))
                if nj <= j:                            # locate() falls back to the first mention: no later one
                    break
                j = nj
                out.append(dict(n, i=j, s=words[j]["s"]))
    out.sort(key=lambda n: n["s"])
    seen, uniq = set(), []
    for n in out:
        if (n["i"], _norm(n["words"])) not in seen:
            seen.add((n["i"], _norm(n["words"])))
            uniq.append(n)
    return uniq


def apply_director(pl: dict, words: list, d: dict) -> dict:
    """the director's nouns on the rhythm's shots: each shot shows the noun said inside its span (the timeline's own
    pick when it is one of them), else the latest noun of the same sentence, else the nearest one said just before;
    never the same noun three shots running"""
    from fast import timeline as T
    family = pl["family"]
    sents = T.sentences(words)
    nouns = _located(words, d, sents[0][1] if sents else 10 ** 9)
    sent_of = {i: k for k, (a, b) in enumerate(sents) for i in range(a, b)}
    for n in nouns:
        n["sent"] = sent_of.get(n["i"], -1)
    items = pl["items"]
    # fix-rhythm 10-14 (review of v6): a picture never runs AHEAD of its noun (Nvidia's HQ under "Its name:" 0.77 s
    # early, "$40,000" / "$3 million" before their own reveal cuts, TSMC 1.2 s early) and never carries an OLDER
    # phrase's noun ("$40,000" bills under "bet:", a $5 insert under "silicon comes" = 9 money pictures in 37 s).
    # A noun shows while its own words are said (its span), or as another piece of the noun this sentence just said
    # (money: only under its own words); a reveal's noun / name never before its reveal. A shot with nothing of its
    # own is marked "nounless" and timeline.resolve_nounless folds it into the shot before (1.0-1.3 s shots) or a
    # breath frame — this also covers fix-wire's c0072 case (older noun under a 3-f insert).
    rvl = [(int(r["i"]), float(r["t"]), str(r.get("word") or ""), r.get("kind") == "name" or bool(r.get("hero")))
           for r in pl.get("reveals") or [] if r.get("i") is not None]
    names = [w for _i, _t, w, nm in rvl if nm] + [str(r.get("words") or "") for r in d.get("reveals") or []
                                                 if isinstance(r, dict) and str(r.get("kind")).lower() == "name"]
    # fix-sources 10-14: a hook topic the director took from sentence 2 ("thirty days from going broke") put wall
    # calendars under "...is now worth over $5 trillion" — the burst shows sentence 1's topics only
    h1 = [t for t in (d.get("hook") or {}).get("topics") or [] if isinstance(t, dict)
          and 0 <= locate(words, str(t.get("words") or "")) < (sents[0][1] if sents else 10 ** 9)]
    d_hook = dict(d, hook=dict(d.get("hook") or {}, topics=h1)) if h1 else d
    _hook_pictures(items, d_hook, family, avoid=[x for x in names if x.strip()])
    for n in nouns:
        last = min(len(words) - 1, n["i"] + max(1, len(_toks(n["words"]))) - 1)
        # fix-v4 10-14: a noun whose phrase runs INTO a later non-name reveal ("Today Nvidia is worth | more than the
        # entire German stock market") ends before the reveal word instead of being blocked until it — v3 showed the
        # Frankfurt floor over "Today Nvidia is worth" 1.4 s before the exchange was named, and no cut at the sentence
        cut_at = [ri for ri, _rt, _rw, nm in rvl if not nm and n["i"] < ri <= last]
        if cut_at:
            last = min(cut_at) - 1
        n["e"] = max(n["s"], min(words[last]["e"], words[last]["s"] + 0.45))   # whisper stretches a word into
        #                                                                        the pause after it ("million." 0.8 s)
        n["money"] = str(n.get("class")).lower() == "money" or bool(re.search(r"[$€£¥]|\bKč\b|\bzł\b", n["words"]))
        n["revs"] = [(rt, nm and (_same(n["words"], rw) or _same(n.get("entity") or "", rw)) or n["i"] <= ri <= last)
                     for ri, rt, rw, nm in rvl]

    def _early(n: dict, it: dict, t1: float) -> bool:      # its reveal (or the name it shows) is still to come
        own = it.get("reveal") and it.get("word_i") is not None and n["i"] <= int(it["word_i"]) <= n["i"] + 6
        return not own and any(hit and t1 <= rt - 0.02 for rt, hit in n["revs"])

    # a plain shot (>= 14 f) inside which a NEW noun starts is cut 3 f before that noun (bible §2.3/§5.1: a picture
    # leads its noun by 0-4 f) — v6 showed a noun up to 1 s before it was said ("Gamers" over "The first one flopped.")
    split = []
    for it in items:
        f0, f1 = it["f0"], it["f1"]
        cut = None
        if it["kind"] == "body" and not it.get("device") and f1 - f0 >= 14:
            on = sorted(int(round(n["s"] * FPS)) - 3 for n in nouns if not n.get("hook") and
                        not any(hit for _rt, hit in n["revs"]) and n["s"] >= f0 / FPS + 0.13)
            cut = next((c for c in on if f0 + 7 <= c <= f1 - 7), None)
        if cut is None:
            split.append(it)
            continue
        it["f1"], it["t1"] = cut, round(cut / FPS, 3)
        split += [it, dict(it, f0=cut, f1=f1, t0=round(cut / FPS, 3), t1=round(f1 / FPS, 3), id=f"{it.get('id', 'c')}n",
                           transition="cut", sfx=[], noun="", query="", desc="", word_i=None,
                           overlay={k: v for k, v in (it.get("overlay") or {}).items() if k != "giant"})]   # G4: once
    items[:] = split

    recent, used = [], {}
    for it in items:
        src = str(it.get("src") or "")
        if it["kind"] in ("breath", "hook") or src in SKIP_SRC or src.startswith("owned:") or src == "kit:hero_word":
            continue
        t0, t1 = it["f0"] / FPS, it["f1"] / FPS
        micro = it.get("device") == "insert"
        three = lambda n: not micro and recent[-2:] == [n["words"]] * 2 and not it.get("reveal")   # noqa: E731
        ok = lambda n: not _early(n, it, t1)                                                         # noqa: E731
        hi = max(t1, t0 + 0.3)
        inside = [n for n in nouns if (t0 - 0.1 <= n["s"] < hi or n["s"] < t0 and n["e"] > t0 + 0.12)
                  and ok(n) and not three(n)]
        fresh = [n for n in inside if n["s"] >= t0 - 0.1] or inside           # said here first, else still being said
        pick = next((n for n in inside if _same(n["words"], it.get("noun", ""))), None)
        if pick is None:
            pick = next((n for n in fresh if not recent or n["words"] != recent[-1]), fresh[0] if fresh else None)
        if pick is None and it.get("reveal"):          # sample 10-14: a reveal shows the noun of its own phrase
            k0 = next((sent_of[x["i"]] for x in words if x["s"] >= t0 - 0.05 and x["i"] in sent_of), -1)
            ahead = [n for n in nouns if n["sent"] == k0 and t0 - 0.1 <= n["s"] < t1 + 1.2]
            pick = ahead[0] if ahead else None         # ("more than the entire German stock market" -> the exchange)
        nounless = False
        if pick is None:                               # the sentence being said in the shot's middle
            mid = (t0 + t1) / 2
            k = next((sent_of[x["i"]] for x in words if x["s"] <= mid < x["e"] and x["i"] in sent_of),
                     next((sent_of[x["i"]] for x in words if x["s"] >= mid and x["i"] in sent_of), -1))
            said = [n for n in nouns if n["sent"] == k and n["s"] < t0 and ok(n)]
            latest = said[-1] if said else None        # another piece of the noun this sentence just said
            if latest is not None and not latest["money"] and not three(latest):
                pick = latest
            elif it.get("device") == "landing" and k >= 0:   # sentence 2's first held shot: its first noun
                nx = [n for n in nouns if n["sent"] == k and n["s"] >= t1 and ok(n) and not n["money"]]
                pick = nx[0] if nx else None
            if pick is None:                           # the noun still being said, a 3rd piece in a row
                pick = next((n for n in nouns if (t0 - 0.1 <= n["s"] < hi or n["s"] < t0 and n["e"] > t0 + 0.12)
                             and ok(n)), None)
            # a plain picturable word said in this shot ("The silicon": not in the director's list), not a number,
            # not a reveal still to come, not a word of a director noun (those follow the rules above)
            st_ = {a for a, _ in sents}
            mine = [(T.score(words, j, st_), j) for j, x in enumerate(words) if t0 - 0.1 <= x["s"] < hi
                    and not re.search(r"[$€£¥\d]", x["w"]) and not any(n["i"] <= j <= n["i"] + 6 and
                                                                       _same(n["words"], x["w"]) for n in nouns)
                    and not any(ri == j and t1 <= rt - 0.02 for ri, rt, _w, _n in rvl)]
            sc, own = max(mine) if mine else (0, None)
            if pick is None and 3.6 <= sc < 7.0:
                it["noun"] = words[own]["c"]           # the word itself, not the rhythm's phrase ("silicon comes")
                hint = T._hint(it["noun"])[0]
                it["query"] = it["desc"] = it["noun"] + (f": {hint}" if hint else "")
                recent.append(it.get("noun", ""))
                continue
            if pick is None:
                nounless = it["kind"] == "body"        # folded away by timeline.resolve_nounless; the picture below
                fb = [n for n in said if not n["money"]]            # only when it cannot be (never money / a
                nx = [n for n in nouns if n["sent"] == k and t1 <= n["s"] < t1 + 1.2 and ok(n) and not n["money"]]
                old = [n for n in nouns if t0 - 6.0 <= n["s"] < t0 and ok(n) and not n["money"]]   # reveal early)
                pick = (fb or [None])[-1] or (nx or [None])[0] or (old or [None])[-1]
        if nounless:
            it["nounless"] = True
        if pick is None:
            continue
        dev = it.get("device") or ""
        if dev in ("flipbook", "money_macro") or (it["kind"] == "burst" and it.get("class") == "money"):
            if str(pick.get("class")).lower() != "money" or not MONEY_PIC.search(str(pick.get("desc"))):
                recent.append(pick["words"])           # a money flipbook keeps its identically framed banknotes
                continue
        v = used.get(pick["words"], 0)
        _set_pic(it, pick, v if it["kind"] != "burst" else 0)
        used[pick["words"]] = v + 1
        if not micro and not nounless:
            recent.append(pick["words"])
    for it in items:                                   # devices nobody else fills, as honest fallbacks
        if it.get("src") == "doc":                     # PAPER hook proof: the figure's own subject (no capture yet)
            it.update(src="footage", needs_media=True)
            it.pop("events", None)
        elif it.get("device") == "name_screen":        # the screen spelling the name -> the kit's title card
            it.update(src="kit:title_polarity", text=it.get("noun", ""))
        elif it.get("device") == "collage":
            it["needs_media"] = False
    T.resolve_nounless(pl, words)                      # fix-rhythm 10-14: fold the nounless shots away
    pl["director"] = {"family": d.get("family"), "accent": d.get("accent"), "hook": d.get("hook"),
                      "nouns": len(nouns), "nouns_unfound": sum(1 for n in d.get("nouns") or []
                                                                if not any(m is not None and m.get("words") == n.get("words")
                                                                           for m in nouns))}
    return pl


def _reveals(words: list, d: dict, total: float = 0.0) -> list:
    """the director's reveal words as word indexes — the cut lands on the figure / the name inside the phrase it gave
    ("worth over $4 trillion" -> "$4"); topped up with the rule finder's names / figures / records / eras when the
    director gave fewer than ~3 a minute (none inside the hook sentence)"""
    from fast import timeline as T
    out, cur = [], 0
    for r in d.get("reveals") or []:
        i = locate(words, r["words"], cur)
        if i < 0:
            continue
        kind = str(r.get("kind") or "thesis").lower()
        kind = kind if kind in ("name", "money", "record", "era", "count", "thesis") else "thesis"
        span = range(i, min(len(words), i + max(1, len(_toks(r["words"])))))
        if kind in ("money", "count", "record", "era"):
            i = next((k for k in span if re.search(r"\d", words[k]["w"])), i)
        elif kind == "name":                     # fix-graphics 10-14: "Its name: Nvidia" -> Nvidia, not "Its"
            i = next((k for k in span if words[k]["w"][:1].isupper() and _norm(words[k]["w"]) not in T.STOP), i)
        out.append({"i": i, "kind": kind, "hero": bool(r.get("hero"))})
        cur = i
    want = max(1, int(round(3.0 * max(total, words[-1]["e"]) / 60.0)))
    if len(out) < want:
        sents = T.sentences(words)
        after = words[sents[1][0]]["s"] if len(sents) > 1 else 3.0
        acro = lambda r: r["kind"] == "name" and words[r["at"]]["w"].strip(".,").isupper() and \
            len(words[r["at"]]["w"].strip(".,")) <= 3                                    # noqa: E731 - "AI", "CEO"
        for r in sorted(T.find_reveals(words, sents, None, after_t=after),
                        key=lambda r: (-int(r.get("pri", 0)), acro(r), words[r["at"]]["s"])):
            if len(out) >= want:
                break
            if r["kind"] in ("money", "name", "record", "era", "count") and \
                    all(abs(words[r["at"]]["s"] - words[o["i"]]["s"]) >= 2.5 for o in out):
                out.append({"i": r["at"], "kind": r["kind"], "hero": False})
    # sample 10-14: the timeline keeps reveals >= 2.5 s apart in time order, so "thirty days" (4.0 s) pushed the
    # director's HERO name "Nvidia" (5.6 s) out — and with it the hook's sub drop. The hero wins its 2.5 s.
    heroes = [o for o in out if o["hero"]]
    out = [o for o in out if o["hero"] or all(abs(words[o["i"]]["s"] - words[h["i"]]["s"]) >= 2.5 for h in heroes)]
    return sorted(out, key=lambda r: r["i"])


def _title(job: Path) -> str:
    try:
        return ((Path(job) / "title.txt").read_text(encoding="utf-8").strip().splitlines() or [Path(job).name])[0]
    except OSError:
        return Path(job).name


def _srt_of(job: Path) -> Path:
    return next((p for p in (job / "subs.srt", job / "voiceover.srt", job / "captions.srt") if p.exists()), None) \
        or next(job.glob("*.srt"))


def plan(engine, job: Path, srt: Path, style: str, cfg: dict = None, force: bool = False) -> dict:
    """job/fast/edl.json (the cut list + words + family) and job/fast_captions.json (the caption plan)"""
    from fast import timeline as T
    cfg = cfg or cfg_of(engine, style)
    job, root = Path(job), Path(job) / "fast"
    log = lambda m: _log(engine, m)                                  # noqa: E731
    total = float(engine._audio_dur(job / "audio.mp3"))
    words = T.norm_words(word_clock(engine, job, srt))
    if not words:
        raise RuntimeError("no narration to cut")
    d = direct(engine, words, _title(job), cfg, root, force, log=lambda m: (engine.log if hasattr(engine, "log")
                                                                              else print)(m))
    fam = str(cfg.get("family") or "auto").lower()
    family = fam if fam in ("glow", "paper") else ("paper" if str(d.get("family")).lower() == "paper" else "glow")
    voice_end = words[-1]["e"]
    kn = {"seed": cfg.get("seed") if cfg.get("seed") is not None else int(hashlib.sha1(_title(job).encode())
                                                                          .hexdigest()[:6], 16),
          "tail_s": max(0.04, total - voice_end),
          "cruise": bool(cfg.get("cruise")) and total > float(cfg.get("cruise_after_s") or 300),
          "clarity": cfg.get("clarity") is not False}                      # r3 10-14 (look.fast.clarity)
    if family == "glow":
        from fast import sound as S
        kn["beats"] = S.kick_grid(total, voice_end, S.TARGET["kick_bpm"], S.TARGET["kick_lead"])
        kn["kick_from"] = max(0.0, voice_end - S.TARGET["kick_lead"])
    stored = stored_reveals(job, words)                              # fix-wire 10-14: the list the voice was paced
    if stored is not None:                                           # on (after_voice) — pauses and cuts agree
        rv = [{"i": r["i"], "kind": r["kind"], "hero": bool(r.get("hero"))} for r in stored]
        paused = {r["i"] for r in stored if r.get("pause")}
    else:
        rv, paused = _reveals(words, d, total), set()
    snaps = snap_onsets(job / "audio.mp3", words, [r["i"] for r in rv], log)
    if snaps:
        log("reveal onsets on the voice: " + ", ".join(f"{w} {a:.2f}->{b:.2f}" for w, a, b in snaps))
        try:
            _store_onsets(engine, job, srt, words)
        except Exception as e:                                       # noqa: BLE001 - captions keep whisper's clock
            log(f"caption clock not updated — {type(e).__name__}: {str(e)[:120]}")
    pl = T.plan(words, None, rv or None, family=family, **kn)
    lost = paused - {r["i"] for r in pl["reveals"]}
    if lost:                                                         # a paused reveal the 2.5 s spacing dropped: its
        rv = [r for r in rv if r["i"] in paused or all(abs(words[r["i"]]["s"] - words[p]["s"]) >= 2.5 for p in lost)]
        pl = T.plan(words, None, rv or None, family=family, **kn)    # neighbours give way (a pause, no reveal = a
        lost = paused - {r["i"] for r in pl["reveals"]}              # dead spot)
        if lost:
            log(f"paused reveal(s) not placed: {', '.join(words[i]['w'] for i in sorted(lost))}")
    pl["reveal_pauses"] = [words[i]["w"] for i in sorted(paused)]
    pl["onset_snaps"] = snaps
    N = int(round(total * FPS))
    if pl["items"][-1]["f1"] != N:                                    # the film is exactly the voice's length
        pl["items"][-1]["f1"] = max(pl["items"][-1]["f0"] + 1, N)
        pl["items"][-1]["t1"] = round(pl["items"][-1]["f1"] / FPS, 3)
        pl["total_f"], pl["total_s"] = N, round(N / FPS, 3)
    try:                                         # fix-graphics 10-14: count montage, record slabs + triptych, G-HUD,
        from fast import devices as DV           # G4 giant letters, owned banknotes (fast/devices.py)
        DV.post_plan(pl, words, family, log=log)
    except Exception as e:                       # noqa: BLE001 - the plain cut list still renders
        log(f"devices skipped — {type(e).__name__}: {str(e)[:200]}")
    apply_director(pl, words, d)
    acc = str(cfg.get("accent") or d.get("accent") or "").lower()
    pl["accent"] = acc if acc in ACCENTS else ("olive" if family == "paper" else "")
    pl["words"] = [[x["w"], round(x["s"], 3), round(x["e"], 3)] for x in words]
    pl["validate"] = [r for r in T.validate(pl, words)] if hasattr(T, "validate") else []
    _wj(root / "edl.json", pl)
    cap = T.caption_plan(pl)
    cap["system"] = "shadow" if family == "paper" else "glow"
    _wj(job / "fast_captions.json", cap)
    st = T.stats(pl, words)
    log(f"plan — {family}, {len(pl['items'])} cuts, {len(pl['reveals'])} reveals, "
        f"{st.get('per_min', st.get('changes_per_min', '?'))} changes/min")
    return pl


# ── media: the supply, owned frames, the kit devices, honest fallbacks ──────────────────────────────────────────────
KIT = {"card_montage", "count_card", "life_stack", "photo_deck", "collage", "hero_word", "title_polarity",
       "scale_slabs", "triptych"}                 # fix-graphics 10-14: the record line's slabs + strips (surge/scale.js)
OWNED = Path.home() / ".frontier" / "fast_owned"


def _kit_dev(it: dict) -> str:
    src = str(it.get("src") or "")
    dev = src[4:] if src.startswith("kit:") else str(it.get("device") or "")
    return dev if dev in KIT else ""


def supply(engine, job: Path, pl: dict, cfg: dict, remember: bool = None) -> dict:
    """fast/sources.supply for the cut list's shots — kept (job/fast/supply_key.json) while the shots, the sources and
    the judge stay the same and every supplied file is still there, so a re-run never searches or judges again"""
    from fast import sources as SRC
    log = engine.log if engine is not None and hasattr(engine, "log") else print
    rem = cfg.get("remember", True) if remember is None else remember
    shots = SRC.shots_of({"items": pl["items"]})
    key = hashlib.sha1(json.dumps([[s["id"], s["t0"], s["t1"], s["noun"], s["desc"], s["cls"], s["n"], s["kind"]]
                                   for s in shots] + [sorted(cfg.get("sources") or []), bool(cfg.get("judge", True)),
                                                      getattr(SRC, "SRC_V", 0)]).encode()).hexdigest()[:16]
    work = Path(job) / "fast"
    old = _rj(work / "sources" / "supply.json", {}) or {}
    if (_rj(work / "supply_key.json", {}) or {}).get("key") == key and old.get("shots") and all(
            Path(m["path"]).exists() for o in old["shots"] for m in o.get("media", []) if m.get("path")):
        log("SURGE: footage — the supply of this cut list is kept (nothing searched again)")
        return {"shots": old["shots"], "report": _rj(work / "sources" / "report.json", {}) or {}}
    res = SRC.supply({"items": pl["items"]}, job, engine=engine, title=_title(job), budget=cfg.get("budget"),
                      sources=tuple(cfg.get("sources") or DEFAULTS["sources"]), judge_on=bool(cfg.get("judge", True)),
                      log=log, workers=3, remember=bool(rem),
                      card_ground="#130D11" if pl.get("family") != "paper" else "#FEFEFE")   # portraits -> cards
    _wj(work / "supply_key.json", {"key": key})
    return res


def _code_still(k: int) -> Path:
    """a licence-clean 'code rain' still (green digits on black), drawn once per variant"""
    from PIL import Image, ImageDraw, ImageFont
    OWNED.mkdir(parents=True, exist_ok=True)
    p = OWNED / f"code_{k % 6}.png"
    if p.exists():
        return p
    rnd = random.Random(1000 + k)
    im = Image.new("RGB", (1920, 1080), (2, 6, 3))
    d = ImageDraw.Draw(im)
    font = None
    for f in (HERE / "assets" / "fonts").glob("VT323*.ttf"):
        font = ImageFont.truetype(str(f), 34)
    for x in range(0, 1920, 30):
        y0 = rnd.randint(-900, 400)
        for j in range(rnd.randint(8, 30)):
            g = max(40, 255 - j * 9)
            d.text((x, y0 + j * 34), rnd.choice("0123456789ABCDEF"), fill=(g // 4, g, g // 2), font=font)
    im.save(p)
    return p


RUNON_MAX_F = 48                       # fix-v4: a run-on never makes a hold longer than 1.6 s (it keeps its weak picture)


def _audit_fallbacks(engine, pl: dict, res: dict) -> int:
    """fix-v4 10-14: the shots the sources' audit found NO picture for (every candidate unrelated or contradicting the
    words): an era / money reveal becomes its hero word ("1993", "$3 million" in the hero's type), a body shot is
    taken over by the picture before it when that one can run on (an image, or a clip long enough), else it keeps
    the noun judge's pick. Changes pl["items"] (and the supply's shots) in place; returns how many were changed."""
    shots = {o["id"]: o for o in (res or {}).get("shots", [])}
    items, n, k = pl["items"], 0, 0
    while k < len(items):
        it = items[k]
        o = shots.get(it.get("id"))
        fb = (o or {}).get("fallback")
        if not fb:
            k += 1
            continue
        if fb == "hero":
            fig = re.findall(r"[$€£]?\d[\d,.]*(?:\s+(?:thousand|million|billion|trillion))?", str(it.get("noun") or ""))
            it.update(src="kit:hero_word", device="hero_word", noun=fig[0] if fig else it.get("noun"), needs_media=False)
            _log(engine, f"audit fallback: {it['t0']:.2f} s '{it.get('words', '')}' -> hero word '{it['noun']}'")
            n, k = n + 1, k + 1
            continue
        pv = items[k - 1] if k else None
        po = shots.get(pv.get("id")) if pv else None
        pm = ((po or {}).get("media") or [None])[0]
        need = (it["f1"] - pv["f0"]) / FPS if pv else 0.0
        if pv is not None and it["kind"] == "body" and pv["kind"] in ("body", "hold", "reveal") and not _kit_dev(pv) \
                and (pv.get("noun") == it.get("noun") or o.get("runon_any")) \
                and (it["f1"] - pv["f0"] <= RUNON_MAX_F or o.get("runon_any")) \
                and len(pv.get("frames") or []) <= 1 and pm and (pm["type"] == "image" or float(pm.get("dur") or 0)
                                                                   >= need - 1.0 / FPS):
            if pm["type"] == "video":
                pm["in"] = round(max(0.0, min(float(pm.get("in") or 0), float(pm["dur"]) - need)) * FPS) / FPS
            pv["f1"], pv["t1"] = it["f1"], it["t1"]
            pv["words"] = f'{pv.get("words", "")} {it.get("words", "")}'.strip()
            po["t1"] = it["t1"]
            _log(engine, f"audit fallback: {it['t0']:.2f} s '{it.get('words', '')}' -> the picture before runs on")
            del items[k]
            n += 1
            continue
        o["media"], o["status"] = o.get("kept_media") or [], "kept"
        k += 1
    return n


FACTS_PROMPT = """A fast documentary titled "[TITLE]" puts a small label chip on screen the first time each name below
is shown: the name plus ONE short fact that tells the viewer who or what it is in this story. For each name give that
fact: at most 3 words and 24 characters, plain English, e.g. "Nvidia CEO", "chipmaker, Taiwan", "OpenAI's chatbot",
"Germany's exchange". Only facts that are certainly true and widely known (the narration below may help); when you
are not sure, answer "". Never repeat the name in its fact.
NARRATION: [TEXT]
NAMES: [NAMES]
Answer ONLY a JSON object {"<name>": "<fact>", ...}."""


def facts(engine, job: Path, pl: dict, res: dict, cfg: dict) -> dict:
    """fix-v4 10-14: {name: fact} for the label chips (review-v3: 3 of 4 chips were the name alone) — the EDL's named
    entities (not groups) and the people the supply's pictures show; one LLM call, cached in job/fast/facts.json"""
    root = Path(job) / "fast"
    names = {str(it.get("entity") or "").strip() for it in pl["items"]
             if str(it.get("class") or "").lower() in ("person", "company", "place", "product", "org", "brand")}
    names |= {n for o in (res or {}).get("shots", []) for m in o.get("media") or [] for n in m.get("who") or []}
    names = sorted(n for n in names if n and len(n) <= 32 and not re.search(r"[,;/]|\s(and|und)\s", n))
    if not names:
        return {}
    text = " ".join(str(w[0]) for w in pl.get("words") or [])[:2400]
    key = hashlib.sha1(json.dumps([names, text, _title(job)]).encode()).hexdigest()[:16]
    old = _rj(root / "facts.json", {}) or {}
    if old.get("key") == key:
        return old.get("facts") or {}
    prompt = FACTS_PROMPT.replace("[TITLE]", _title(job)).replace("[TEXT]", text).replace("[NAMES]", "; ".join(names))
    try:
        raw = engine.claude(prompt, cfg.get("model") or getattr(engine, "SCRIPT_MODEL", "") or "claude-sonnet-5",
                            max_tokens=800)
        got = _parse(raw)
    except Exception as e:                                         # noqa: BLE001 - chips keep the name alone
        _log(engine, f"chip facts skipped — {type(e).__name__}: {str(e)[:120]}")
        return {}
    out = {n: str(got.get(n) or "").strip()[:28] for n in names if isinstance(got, dict)}
    out = {n: f for n, f in out.items() if f and _norm(n) not in _norm(f)}
    _wj(root / "facts.json", {"key": key, "facts": out})
    _log(engine, "chip facts: " + ", ".join(f"{n} · {f}" for n, f in out.items()))
    return out


def media_for(engine, job: Path, pl: dict, res: dict, cfg: dict, kit: bool = True) -> tuple:
    """(render items, media map, caption-plan edits) for timeline.render_cuts"""
    from fast import sources as SRC
    root = Path(job) / "fast"
    family = pl["family"]
    canvas = CANVAS[family]
    media = SRC.media_map(res) if res else {}
    paths = {o["id"]: [m["path"] for m in o.get("media", []) if m.get("path")] for o in (res or {}).get("shots", [])}
    items = [dict(it) for it in pl["items"]]
    edits = {"mute_add": [], "mute_drop": [], "hero_drop": []}
    leak, energy_n = HERE / "assets" / "lightleak.mp4", 0
    for it in items:                                   # owned: energy (film-burn slices), code rain
        src = str(it.get("src") or "")
        if src == "owned:energy":
            media[it["id"]] = ({"path": str(leak), "type": "video", "ss": round(0.4 + 0.9 * energy_n, 2)}
                               if leak.exists() else {"type": "color", "color": "#F6EEDC"})
            energy_n += 1
        elif src == "owned:code":
            media[it["id"]] = {"path": str(_code_still(energy_n)), "type": "image"}
            energy_n += 1
    try:                                               # fix-graphics 10-14: warm tunnel open, owned banknote pool
        from fast import devices as DV
        DV.media(items, media, family, log=lambda m: _log(engine, m))
    except Exception as e:                             # noqa: BLE001
        _log(engine, f"owned device frames skipped — {type(e).__name__}: {str(e)[:160]}")
    hook_pics = [p for it in items if it["kind"] == "hook" for p in paths.get(it["id"], [])]
    kits = all_kits = [it for it in items if _kit_dev(it)]
    done = {}
    if kit and kits:
        def _coll(it):                                 # fix-v4 10-14: the collage shows what is SAID under it — the
            last = next((x.get("noun") for x in reversed(items) if x["kind"] == "hook" and x["f0"] < it["f0"]
                         and paths.get(x["id"])), None)        # hook's last noun ("$5 trillion": banknotes), not
            own = [p for x in items if x["kind"] == "hook" and x.get("noun") == last for p in paths.get(x["id"], [])]
            return own[-9:] if len(own) >= 3 else hook_pics[:9]   # Denny's sign under "$5 trillion." (v3)
        pics = {it["id"]: (_coll(it) if _kit_dev(it) == "collage" else paths.get(it["id"], [])) for it in kits}
        kits = [it for it in kits if _kit_dev(it) in ("hero_word", "title_polarity", "scale_slabs") or
                len(pics[it["id"]]) >= 3]
        try:
            from fast import graphics as G
            done = G.render_items([dict(it, device=_kit_dev(it)) for it in kits], pics, root / "kit", family,
                                  pl.get("accent") or "", log=lambda m: _log(engine, m)) or {}
        except Exception as e:                                     # noqa: BLE001 - stills / canvases instead
            _log(engine, f"kit devices skipped — {type(e).__name__}: {str(e)[:200]}")
            done = {}
    for it in all_kits:
        dev, n = _kit_dev(it), it["f1"] - it["f0"]
        if it["id"] in done:
            for j in range(len(it.get("frames") or [])):
                media.pop(f"{it['id']}.{j}", None)
            media[it["id"]] = {"path": done[it["id"]]["path"], "type": "video"}
            it["frames"], it["treatment"] = [n], {"move": "static"}
            if dev == "hero_word":
                edits["hero_drop"].append([it["t0"], it["t1"]])
                edits["mute_add"].append([it["t0"], it["t1"]])
        elif dev == "hero_word":
            media[it["id"]] = {"type": "color", "color": HERO_GROUND}
        elif dev == "title_polarity":
            media[it["id"]] = {"type": "color", "color": canvas}
            edits["mute_drop"].append([it["t0"], it["t1"]])
        elif dev == "collage":
            media[it["id"]] = ({"path": hook_pics[-1], "type": "image"} if hook_pics else
                               {"type": "color", "color": canvas})
    k = 1                                              # final 10-14: a body shot nothing was found for that is longer
    while k < len(items):                              # than a breath (> 10 f) is no black hole mid-sentence (the
        it, pv = items[k], items[k - 1]                # sample: 19 f of black under "Jensen Huang once") — the still
        pm = media.get(pv["id"])                       # before it runs on over it
        if it["kind"] == "body" and it["f1"] - it["f0"] > 10 and len(it.get("frames") or []) <= 1 and \
                it["id"] not in media and f"{it['id']}.0" not in media and str(it.get("src") or "") not in SKIP_SRC \
                and not _kit_dev(it) and pv["kind"] in ("body", "hold", "reveal") and not _kit_dev(pv) and \
                isinstance(pm, dict) and pm.get("type") == "image" and len(pv.get("frames") or []) <= 1:
            pv["f1"], pv["t1"] = it["f1"], it["t1"]
            if pv.get("frames"):
                pv["frames"] = [pv["f1"] - pv["f0"]]
            del items[k]
            continue
        k += 1
    missing = 0
    for it in items:                                   # nothing found: a breath canvas carries the caption (law 7)
        src = str(it.get("src") or "")
        if it["kind"] == "breath" or src in SKIP_SRC or it.get("device") in ("x8_slab", "x8_white", "x1_bleach",
                                                                             "x3_smear"):
            continue
        fr = it.get("frames") or []
        if len(fr) > 1 and it["id"] not in media:
            for j in range(len(fr)):
                if f"{it['id']}.{j}" not in media:
                    media[f"{it['id']}.{j}"] = {"type": "color", "color": canvas}
                    missing += 1
        elif it["id"] not in media and f"{it['id']}.0" not in media:
            k_ = items.index(it)                       # fix-v4 10-14: a hook flash nothing was found for holds the
            pv_ = items[k_ - 1] if k_ else None        # flash before it (v4 run 3: a 2-f dark canvas in the money burst)
            if it["kind"] == "hook" and pv_ is not None and pv_["kind"] == "hook" and \
                    isinstance(media.get(pv_["id"]), dict) and media[pv_["id"]].get("path"):
                media[it["id"]] = dict(media[pv_["id"]])
                continue
            media[it["id"]] = {"type": "color", "color": canvas}
            missing += 1
    edits["canvas_fallbacks"] = missing
    return items, media, edits


def _caption_edits(job: Path, edits: dict, bright: list) -> None:
    pf = Path(job) / "fast_captions.json"
    cap = _rj(pf, {}) or {}
    near = lambda a, b: abs(a[0] - b[0]) < 0.02 and abs(a[1] - b[1]) < 0.02   # noqa: E731
    cap["mute"] = [m for m in cap.get("mute") or [] if not any(near(m, x) for x in edits.get("mute_drop", []))] \
        + edits.get("mute_add", [])
    cap["hero"] = [h for h in cap.get("hero") or [] if not any(near([h["t0"], h["t1"]], x)
                                                              for x in edits.get("hero_drop", []))]
    cap["bright"] = [list(b) for b in bright or []]
    _wj(pf, cap)


def render_film(engine, job: Path, pl: dict, res: dict, cfg: dict) -> dict:
    """job/fast/threed_fast.mp4 — every frame of [0, total], checked; the caption plan gets the bright spans"""
    from fast import timeline as T
    root = Path(job) / "fast"
    if _audit_fallbacks(engine, pl, res):              # fix-v4 10-14: the cut list the sound / captions read
        _wj(root / "edl.json", pl)                     # changes with them
    facts(engine, job, pl, res, cfg)                   # fix-v4 10-14: the label chips' facts (job/fast/facts.json)
    items, media, edits = media_for(engine, job, pl, res, cfg, kit=bool(cfg.get("kit", True)))
    sc = float(cfg.get("scale") or 1.0)
    w, h = int(round(1920 * sc / 2)) * 2, int(round(1080 * sc / 2)) * 2
    film = root / FILM
    out = T.render_cuts({"items": items}, media, film, None, grade=pl["family"], label=bool(cfg.get("label")),
                        w=w, h=h, log=lambda m: _log(engine, m), chunk_s=float(cfg.get("chunk_s") or 0),
                        workdir=root / f"parts_{w}")
    N = items[-1]["f1"] - items[0]["f0"]
    if int(out.get("frames") or 0) != N:
        raise RuntimeError(f"the film has {out.get('frames')} of {N} frames")
    _caption_edits(job, edits, out.get("bright"))
    with open(film, "rb") as f:                        # named by its content: make_video keeps its plan and segments
        f.seek(0, 2)                                   # by the film's NAME, so a re-cut film must get a new one
        size = f.tell()
        f.seek(0)
        h_ = hashlib.sha1(f.read(1 << 20) + str(size).encode())
        f.seek(max(0, size - (1 << 20)))
        h_.update(f.read())
    named = root / f"threed_fast_{h_.hexdigest()[:10]}.mp4"
    os.replace(film, named)
    for old in root.glob("threed_fast_*.mp4"):
        if old != named:
            old.unlink(missing_ok=True)
    out["out"] = str(named)
    out.update(canvas_fallbacks=edits["canvas_fallbacks"], w=w, h=h)
    _wj(root / "render.json", {k: v for k, v in out.items() if k != "bright"})
    return out


# ── the voice: ~200 wpm (memory 'v4 pace + pause compression') ─────────────────────────────────────────────────────
def after_voice(mv, job: Path, mp3: Path, srt: Path, style: str) -> None:
    """make_video, right after the voice: the narration paced to look.fast.wpm (pauses found in the AUDIO cut to the
    refs' breaths, atempo <= 1.18, a 0.55 s pause kept before the likely reveals), subtitles and heard words moved
    with it, once per voice (job/fast/paced.json). Anything going wrong leaves the voice as it was."""
    if not enabled(mv, style):
        return
    cfg = cfg_of(mv, style)
    if not cfg.get("pace", True):
        return
    job, mp3, srt = Path(job), Path(mp3), Path(srt)
    stamp = job / "fast" / "paced.json"
    sig = lambda p: f"{p.stat().st_size}:{int(p.stat().st_mtime)}"   # noqa: E731
    if (_rj(stamp, {}) or {}).get("sig") == sig(mp3):
        return
    try:
        from fast import sound as S, timeline as T
        (job / "fast").mkdir(parents=True, exist_ok=True)
        mv._word_clock(job, srt)                                     # words_heard.json once
        heard = [list(x)[:3] for x in _rj(job / "words_heard.json", []) or []]
        heard = [r for r in heard if not re.fullmatch(r"\[[^\]]*\]", str(r[0]).strip())]   # as pace reads them
        if len(heard) < 8:
            return
        # fix-wire 10-14: the pauses go before the DIRECTOR's reveals — the list the cut list uses (reveals.json).
        # (v6 paused before the rule finder's "AI" + both heard "Villia" tokens: a reveal text matched every token)
        rev, knobs = None, {}
        try:
            words = T.norm_words(word_clock(mv, job, srt))
            sw = T.sentences(words)
            try:
                d = direct(mv, words, _title(job), cfg, job / "fast", log=lambda m: _log(mv, m))
            except Exception as e:                                   # noqa: BLE001 - the rule finder's reveals
                _log(mv, f"director not reached before the pace — {type(e).__name__}: {str(e)[:120]}")
                d = {}
            shared = shared_reveals(job, words, d, float(mv._audio_dur(mp3)),
                                    max(3.0, words[sw[1][0]]["s"] if len(sw) > 1 else 3.0))
            hs = [float(r[1]) for r in heard]
            tok = lambda s: min([h for h in range(len(hs)) if hs[h] >= s - 0.08] or range(len(hs)),   # noqa: E731
                                key=lambda h: abs(hs[h] - s))      # the heard token that starts the word, not one before
            rev = sorted({tok(words[r["i"]]["s"]) for r in shared if r["pause"]})
            knobs = {"reveal_gap": 0.0, "reveal_per_min": 1000.0}    # the subset is chosen: pace keeps every one
            _log(mv, f"reveals {', '.join(r['w'] for r in shared)} — a 0.55 s pause before "
                     f"{', '.join(r['w'] for r in shared if r['pause'])}")
        except Exception as e:                                       # noqa: BLE001 - the old rule finder
            _log(mv, f"shared reveals unavailable — {type(e).__name__}: {str(e)[:160]}")
            rev = None
        if rev is None:                                              # (the cut list then finds its own reveals)
            (job / "fast" / "reveals.json").unlink(missing_ok=True)
            nw = T.norm_words([{"w": w, "s": float(a), "e": float(b)} for w, a, b in heard])
            sents = T.sentences(nw)                                  # no placed pause inside the hook sentence
            hs = [float(r[1]) for r in heard]
            rev = sorted({min(range(len(hs)), key=lambda h: abs(hs[h] - nw[r["at"]]["s"])) for r in T.find_reveals(
                nw, sents, None, after_t=max(3.0, nw[sents[1][0]]["s"] if len(sents) > 1 else 3.0))
                if r["kind"] != "thesis"})
        wpm = float(cfg.get("wpm") or getattr(S, "WPM", {}).get(str(cfg.get("family")), 206.0))   # fix-sound: glow 210
        out, rows = S.pace(mp3, heard, wpm, out=job / "fast" / "voice_paced.wav",
                           reveals=rev, **knobs)
        rep = _rj(Path(out).with_suffix(".pace.json"), {}) or {}
        raw = job / "audio_raw.mp3"
        if not raw.exists():
            shutil.copy2(mp3, raw)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-c:a", "libmp3lame", "-b:a", "192k",
                        str(job / "audio.paced.mp3")], check=True, timeout=600)
        old = [float(r[1]) for r in heard]
        new = [float(r[1]) for r in rows]

        def move(t: float) -> float:                                 # piecewise-linear on the word starts
            import bisect
            k = bisect.bisect_right(old, t) - 1
            if k < 0:
                return t * (new[0] / old[0]) if old[0] > 0 else t
            if k >= len(old) - 1:
                return new[-1] + (t - old[-1]) / float(rep.get("tempo") or 1.0)
            a, b, c, d = old[k], old[k + 1], new[k], new[k + 1]
            return c + (t - a) * (d - c) / (b - a) if b > a else c
        import cinema
        cues = cinema._parse_srt(srt.read_text(encoding="utf-8"))
        for c in cues:
            c[0], c[1] = move(c[0]), move(max(c[0], c[1]))
        cinema._write_srt(srt, cues)
        _wj(job / "words_heard.json", [[r[0], round(float(r[1]), 3), round(float(r[2]), 3)] for r in rows])
        os.replace(job / "audio.paced.mp3", mp3)
        (job / "words.json").unlink(missing_ok=True)
        cinema._retime_srt(mv, job, srt)
        _wj(stamp, {"sig": sig(mp3), "report": rep})
        _log(mv, f"voice paced {rep.get('wpm_in')} -> {rep.get('wpm_out')} wpm (tempo {rep.get('tempo')}, "
                 f"{len(rep.get('reveal_pauses') or [])} reveal pauses)" + (f" — {rep['advice']}" if rep.get("advice")
                                                                          else ""))
    except Exception as e:                                           # noqa: BLE001 - the voice as it was
        _log(mv, f"voice pace skipped — {type(e).__name__}: {str(e)[:200]}")


# ── scene DLC entry (make_video._with_scene_dlcs, the last one: the film covers everything) ─────────────────────────
def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, workers: int = 1, engine=None) -> list:
    if engine is None:
        engine = sys.modules.get("__main__")
    if not enabled(engine, style):
        return segs
    cfg = cfg_of(engine, style)
    why = can_render(cfg)
    if why:
        _log(engine, f"no film this time — {why}; the video is made the usual way")
        return segs
    job = Path(job)
    if hasattr(engine, "step"):
        engine.step("SURGE film (Claude names the pictures, the sources are cut and judged, the film renders here)")
    t0 = time.time()
    try:
        with _Lock(job / "fast", engine):
            total = float(engine._audio_dur(job / "audio.mp3"))
            pl = plan(engine, job, srt, style, cfg, force=force)
            res = supply(engine, job, pl, cfg)
            out = render_film(engine, job, pl, res, cfg)
    except (Exception, SystemExit) as e:                           # noqa: BLE001 - the video is made the usual way
        _log(engine, f"skipped this time — {type(e).__name__}: {str(e)[:300]}")
        return segs
    el = int(time.time() - t0)
    rep = (res or {}).get("report") or {}
    _log(engine, f"film ready — {total:.1f} s, {len(pl['items'])} cuts, pictures {rep.get('pictures_supplied')}/"
                 f"{rep.get('picture_changes')} (literal {rep.get('literal')}), {out.get('canvas_fallbacks')} canvas "
                 f"fallbacks ({el // 60}:{el % 60:02d})")
    return [(0.0, str(out["out"]), total)]


def _job_engine(job: Path):
    import make_video as mv                                       # noqa: E402
    import motion                                                 # noqa: E402
    import styles                                                 # noqa: E402
    styles.apply_to_engine(mv, motion)
    st = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else "surge"
    mv._STYLE_NOW = st
    return mv, st, _srt_of(job)


def _main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="SURGE (FAST) film of one job")
    ap.add_argument("cmd", choices=("pace", "plan", "supply", "render", "all", "status"))
    ap.add_argument("job")
    ap.add_argument("--scale", type=float)
    ap.add_argument("--force", action="store_true", help="ask the director again")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--no-kit", action="store_true")
    ap.add_argument("--sources", help="comma list: yt,pexels,wiki,ia")
    ap.add_argument("--family", choices=("glow", "paper"))
    ap.add_argument("--label", action="store_true", help="debug labels on every shot")
    ap.add_argument("--remember", action="store_true", help="mark the pieces used (never again in another video)")
    a = ap.parse_args(argv)
    job = Path(a.job).resolve()
    root = job / "fast"
    if a.cmd == "status":
        for f in ("edl.json", "director.json", "sources/report.json", "render.json"):
            print(f, "yes" if (root / f).exists() else "-")
        r = _rj(root / "render.json", {})
        print(json.dumps(r, indent=1)[:1500] if r else "")
        return 0
    mv, st, srt = _job_engine(job)
    cfg = cfg_of(mv, st)
    if a.scale:
        cfg["scale"] = a.scale
    if a.no_judge:
        cfg["judge"] = False
    if a.sources:
        cfg["sources"] = [s.strip() for s in a.sources.split(",") if s.strip()]
    if a.family:
        cfg["family"] = a.family
    if a.label:
        cfg["label"] = True
    if a.cmd == "pace":
        after_voice(mv, job, job / "audio.mp3", srt, st)
        return 0
    with _Lock(root, mv):
        pl = plan(mv, job, srt, st, cfg, force=a.force) if a.cmd in ("plan", "all") or not (root / "edl.json").exists() \
            else _rj(root / "edl.json")
        if a.cmd == "plan":
            from fast import timeline as T
            print(json.dumps({k: v for k, v in T.stats(pl, [{"w": w, "s": s, "e": e} for w, s, e in pl["words"]])
                              .items() if k not in ("bursts", "holds")}, indent=1))
            return 0
        res = supply(mv, job, pl, cfg, remember=a.remember) if a.cmd in ("supply", "all") or not \
            (root / "sources" / "supply.json").exists() else {"shots": (_rj(root / "sources" / "supply.json") or {})
                                                               .get("shots", [])}
        if a.cmd == "supply":
            print(json.dumps((res or {}).get("report"), indent=1)[:3000])
            return 0
        t0 = time.time()
        out = render_film(mv, job, pl, res, cfg)
        print(json.dumps({k: v for k, v in out.items() if k != "bright"}, indent=1), f"{time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
