#!/usr/bin/env python3
"""soundbites.py — real interview clips with their own sound, and the name montage that opens a film.

A sports documentary lets the man speak. The script marks where ("[[clip: Martin on being laughed at for
driving a UPS truck]]" on its own line, cinema.split_chapters keeps them in clips_wanted.json), and this module:

    1. finds the interview on YouTube — the subject's own interviews, or people talking about them —
       and reads each video's word-timed captions (YouTube's json3 track, free);
    2. lets Claude choose the exact lines that say what the script wants, and cuts them out with their
       sound (yt-dlp downloads only those seconds);
    3. opens the narration there — silence cut into the voice, the subtitles moved with it (cinema.apply_pauses)
       — so the clip plays in the gap, and the narrator carries on after it.

The NAME MONTAGE (look.soundbites.montage): before the first word, three or four quick cuts of different people
saying the subject's name — a commentator, a coach, a host — the way the best channels open on a name.

A channel turns it on with `look.soundbites` in its style file:

    "soundbites": {"montage": true, "quotes": 2, "max_s": 9.0, "montage_max": 4}

Everything here is an extra: whatever goes wrong is logged, and the video is made without it.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _claude_kind(engine, kind: str, job=None):
    """Token diet: `with _claude_kind(engine, "<kind>"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without it."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    import contextlib
    return contextlib.nullcontext()


# ── token diet A/B (plan V5.4): a safety check on Claude Haiku 5.5 — default OFF, README-TOKENS.md ─────────────────────
# FRONTIER_TOKEN_AB_HAIKU_<KIND> (the check's claude_step kind in capitals, "." -> "_"; e.g. HAIKU_HEADLINES_CHECK,
# HAIKU_SOUNDBITES_CLEAN, HAIKU_SAME_PERSON) =1: that check asks claude-haiku-5-5. The API routes and Claude Code's text
# route take the model from the call; Claude Code's picture route takes it from the engine (make_video._cc_route, which
# reads the same switch where the engine says HAIKU_AB_PER_KIND, and FRONTIER_TOKEN_AB_HAIKU_CHECKS=1 for every check).
# On Claude Code older than 2.1.293 (no Haiku 5.5) the check keeps its model. A Haiku answer that raised or did not
# parse is asked again on today's model, so the check itself is never lost.
HAIKU_MODEL = "claude-haiku-5-5"
_AB_SAID: set = set()


def _token_ab(name: str) -> str:
    """A/B lever (make_video._token_ab): OFF unless FRONTIER_TOKEN_AB_<NAME> is set ("1"/"on" -> "1", any other word as
    it is, lower case); FRONTIER_TOKEN_DIET=0 = off. "" = off."""
    if os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() == "0":
        return ""
    v = (os.environ.get(f"FRONTIER_TOKEN_AB_{name}") or "").strip().lower()
    if v in ("", "0", "off", "no", "false"):
        return ""
    return "1" if v in ("1", "on", "yes", "true") else v


def _ab_haiku(engine, kind: str, vision: bool = False):
    """The model this safety check asks under FRONTIER_TOKEN_AB_HAIKU_<KIND>=1 (Claude Haiku 5.5), or None (its model,
    as before)."""
    flag = "HAIKU_" + re.sub(r"[^A-Z0-9]+", "_", str(kind).upper()).strip("_")
    if _token_ab(flag) != "1":
        return None
    say = getattr(engine, "log", print)
    if str(getattr(engine, "CLAUDE_PROVIDER", "") or "").lower() == "claudecode" and not getattr(engine, "_HANDOFF_DIR", None):
        try:
            feats = engine.cc_features() if callable(getattr(engine, "cc_features", None)) else {}
        except Exception:                                    # noqa: BLE001 - not known: not assumed
            feats = {}
        if not (isinstance(feats, dict) and feats.get("haiku55")):
            if flag not in _AB_SAID:
                _AB_SAID.add(flag)
                say(f"Claude: FRONTIER_TOKEN_AB_{flag} needs Claude Code 2.1.293 or newer for Haiku 5.5 (`claude update`) "
                    f"— this check keeps its model")
            return None
        if vision and not getattr(engine, "HAIKU_AB_PER_KIND", False) and _token_ab("HAIKU_CHECKS") != "1" \
                and flag + ":route" not in _AB_SAID:
            _AB_SAID.add(flag + ":route")
            say(f"Claude: FRONTIER_TOKEN_AB_{flag} — Claude Code's picture route takes its model from the engine, which "
                f"does not route this check by itself yet; FRONTIER_TOKEN_AB_HAIKU_CHECKS=1 sends every safety check "
                f"to Haiku 5.5")
    return HAIKU_MODEL


def _ab_ask(ask, model, parsed):
    """ask(extra keyword arguments) -> the reply: on `model` (Haiku, _ab_haiku) first when it is set — today's call when
    that raised or its reply does not parse; just today's call when model is None."""
    if model:
        try:
            raw = ask({"model": model})
            if parsed(raw):
                return raw
        except (Exception, SystemExit):                      # noqa: BLE001 - today's model below
            pass
    return ask({})


HERE = Path(__file__).resolve().parent
W, H, FPS = 1920, 1080, 30
SEARCH_N = 8                 # videos per search
VIDEOS_MAX = 14              # videos whose captions are read
QUOTE_PAD = (0.25, 0.4)      # seconds kept before the first word and after the last
NAME_PAD = (0.42, 0.55)      # ...for a name in the montage
MONTAGE_CLIP = (1.4, 4.4)    # a montage cut, shortest and longest (a whole sentence about the man may play)
# no colour tags: the rest of the timeline is untagged, and a BT.709-tagged clip next to untagged segments froze the
# finishing pass at that cut (the picture stuck on the montage's last frame for the whole video)
ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS)]

SUBJECT_PROMPT = """This is the opening of a documentary script titled "[INSERT TITLE HERE]":

[INSERT OPENING HERE]

Who is the main person the documentary is about? Return ONLY a JSON array with one object:
[{"subject": "the person's full name as commonly written", "aliases": ["surname", "nickname", "other spellings"],
  "sport": "the sport or field, in one or two words"}]"""

MONTAGE_PROMPT = """A sports documentary about [INSERT SUBJECT HERE] opens on a quick montage: different people on camera
saying his name — a commentator, a coach, a host, a teammate, the man himself — the way the best channels open on a
name. Below are moments from YouTube videos where the name is said, each with the words around it.

Choose up to [INSERT K HERE], best first, from DIFFERENT videos:
- best: a whole short sentence that introduces or praises him ("Spencer Haywood changed the game", "the great Spencer
  Haywood") — keep the sentence, it may run up to 4 seconds;
- good: the name said on its own with a breath either side;
- never: a sentence that says something negative, an advert, a list of many names, a sentence cut off mid-thought,
  or a moment about someone else who shares the name (a DJ, a streamer, another athlete) — only THIS person.
Return ONLY a JSON array: [{"n": 3, "why": "one short line"}, ...]  (n = the moment's number).

[INSERT MOMENTS HERE]"""

TALKING_PROMPT = """These are [INSERT N HERE] frames from video clips, numbered in the order the files were listed. A documentary
opens on people saying a name on camera. Which frames are FILMED PEOPLE in a setting where someone is speaking — an
interview, a podcast or radio desk (two hosts at microphones count), a studio, a press conference, a ceremony or a
stage, a news report with the person in shot, a speech at a podium? A wide shot of a desk or a stage is a yes.
Say no only for game action on the court, a still photograph, an animation, a drawing or a graphic, a title card or
logo screen, a screen recording, or an empty scene with nobody in it.
Answer ONLY with JSON: {"talking": [the numbers of the frames where someone is clearly speaking to camera or to a host],
"people": [the numbers of EVERY frame that shows filmed people in a talk setting — hosts at a desk, a guest in a chair,
a studio, a podium — whether or not a mouth is open]}"""

PICK_PROMPT = """You are the editor of a documentary about [INSERT SUBJECT HERE]. The narration says:

"[INSERT CONTEXT HERE]"

...and then the edit cuts to a real interview clip that should show: [INSERT WHAT HERE]

Below are the captions of YouTube videos, as numbered lines with minutes:seconds. Choose the ONE best stretch of one
video — at most [INSERT MAX HERE] seconds, a complete thought, someone speaking on camera (the subject themself is best;
a coach, a teammate, a commentator about them is fine) — that says it, or comes closest. Never a narrator reading a
script over footage, never music, never an advert, never someone else who shares the name.

[INSERT VIDEOS HERE]

Return ONLY a JSON array of up to three such stretches, best first (or [] when nothing fits):
[{"video": "the video id", "first_words": "the first 3 to 5 words of the stretch, copied exactly from the captions",
  "last_words": "the last 3 to 5 words, copied exactly", "why": "one short line"}]"""


def _log(mv, msg: str) -> None:
    (mv.log if mv is not None and hasattr(mv, "log") else print)(msg)


SMOOTH = {"on": False}         # XEDIT R5: this job's clips are conformed without repeated frames (settings() sets it)


def settings(mv, style: str) -> dict:
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    cfg = look.get("soundbites") if isinstance(look.get("soundbites"), dict) else {}
    import youtube as _yt
    xedit = _yt._xedit_look(look)
    SMOOTH["on"] = bool(xedit or ((look.get("youtube") or {}) if isinstance(look.get("youtube"), dict) else {}).get("smooth_fps"))
    if xedit:
        # XEDIT R5 (Robin 10-15): the cold open is the PAGES intro at 0.0 s — no name montage in front of it — and
        # every clip that plays with its own sound must be the SUBJECT or an era primary source (_speaker_ok)
        # R7: a primary-source clip is at most 6 s (Cuba v6: JFK's address ran 9.8 s in one piece); an XEDIT film whose
        # look carries no soundbites block still listens for its primary sources (Chernobyl v7 had none at all)
        cfg = dict(cfg or {"quotes": 2, "soundups": 1}, montage=False,
                   max_s=min(6.0, float((cfg or {}).get("max_s") or 9.0)))
    out = {"on": bool(cfg), "montage": bool(cfg.get("montage", True)), "quotes": int(cfg.get("quotes", 2) or 0),
            "speaker_gate": bool(xedit),
            "max_s": float(cfg.get("max_s") or 9.0), "montage_max": int(cfg.get("montage_max", 4) or 0),
            # "intro_min_s": the clip a script OPENS on (an intro of the person speaking) runs at least this long
            "intro_min_s": float(cfg.get("intro_min_s") or 0),
            # "soundups": footage moments in the hook that play with their OWN sound — a dunk, a roar, a buzzer — the
            # narration pausing for each, the way a great recap intro breathes: a line, a clip, a line
            "soundups": int(cfg.get("soundups", 0) or 0),
            # "broadcast": the clips are moments of a broadcast in another language — a state TV anchor, a speech, an
            # announcement — found by a video model watching the video (its sound included) instead of by English
            # captions, and quoted under the picture in the channel's own language
            "broadcast": bool(cfg.get("broadcast", False))}
    # ASKED mode (asked.py): the answers are cut before the script and placed by their "[[clip: #n]]" lines. The key
    # is only there for such a style, so every other style's settings stay exactly as they were
    if isinstance(look.get("asked"), dict) and look["asked"].get("on", True) is not False:
        out["asked"] = True
    return out


def _norm(w: str) -> str:
    s = unicodedata.normalize("NFKD", str(w).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if not unicodedata.combining(c)))


def _stamp(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


# ── captions with a time on every word ───────────────────────────────────────────
def words_of(vid: str, work: Path) -> list:
    """[(start, end, word)] — every word a video's English captions carry, on the video's clock. YouTube's json3
    track times each word; a manual track times each line, and its words are shared out by length. [] when the
    video has no English captions. Cached in work/words/<id>.json."""
    import requests
    import youtube
    out_f = work / "words" / f"{youtube._safe(vid)}.json"
    if out_f.exists():
        try:
            return [tuple(x) for x in json.loads(out_f.read_text(encoding="utf-8"))]
        except ValueError:
            pass
    # N10: a video this machine found without English captions lately is not probed again (youtube.known_empty)
    if hasattr(youtube, "known_empty") and youtube.known_empty("captions", vid) is not None:
        return []
    rows, bare_ = [], False
    try:
        youtube._source(vid, work)
        d = json.loads((work / "info" / f"{youtube._safe(vid)}.info.json").read_text(encoding="utf-8"))
        subs, auto = d.get("subtitles") or {}, d.get("automatic_captions") or {}
        fmt = None
        for table, key in ((auto, "en-orig"), (auto, "en"), (subs, "en"), (subs, "en-US"), (subs, "en-GB")):
            fmt = next((f for f in table.get(key) or [] if f.get("ext") == "json3"), None)
            if fmt:
                break
        bare_ = fmt is None                                # read its info, and it has no English track
        if fmt:
            r = requests.get(fmt["url"], timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            if r.ok:
                for e in r.json().get("events") or []:
                    t0 = float(e.get("tStartMs") or 0) / 1000.0
                    dur = float(e.get("dDurationMs") or 0) / 1000.0
                    segs = [x for x in (e.get("segs") or []) if str(x.get("utf8", "")).strip()]
                    if not segs:
                        continue
                    timed = [x for x in segs if x.get("tOffsetMs") is not None]
                    if len(timed) >= max(1, len(segs) - 1):
                        starts = [t0 + float(x.get("tOffsetMs") or 0) / 1000.0 for x in segs]
                        for i, x in enumerate(segs):
                            a = starts[i]
                            b = starts[i + 1] if i + 1 < len(segs) else min(t0 + dur, a + 0.9) if dur else a + 0.5
                            rows.append((round(a, 3), round(max(a + 0.05, b), 3), str(x["utf8"]).strip()))
                    else:
                        # one time for the whole line: its words by their letters
                        ws = " ".join(str(x["utf8"]) for x in segs).split()
                        weights = [len(w) + 1 for w in ws]
                        tot, acc = float(sum(weights) or 1), 0.0
                        for w, wt in zip(ws, weights):
                            a = t0 + dur * acc / tot
                            acc += wt
                            rows.append((round(a, 3), round(t0 + dur * acc / tot, 3), w))
    except Exception:                                      # noqa: BLE001 - no captions: nothing to cut
        rows = []
    rows = [r for r in rows if r[2] and not r[2].startswith("[")]
    if bare_ and hasattr(youtube, "remember_empty"):
        youtube.remember_empty("captions", vid, why="no English captions")
    out_f.parent.mkdir(parents=True, exist_ok=True)
    out_f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


def _lines(words: list, per: int = 12) -> list:
    """[(second, text)] — the words grouped into short lines, for Claude to read."""
    out, cur, t0 = [], [], 0.0
    for a, b, w in words:
        if not cur:
            t0 = a
        cur.append(w)
        if len(cur) >= per or re.search(r"[.!?]$", w):
            out.append((t0, " ".join(cur)))
            cur = []
    if cur:
        out.append((t0, " ".join(cur)))
    return out


# ── finding videos ─────────────────────────────────────────────────────────────
def search(q: str, n: int = SEARCH_N) -> list:
    """[{id, title, duration, channel}] — like youtube.search, but interviews, podcasts and talk shows are exactly
    what a soundbite wants, so nothing is skipped by its title."""
    import time
    import youtube
    rows = []
    # F5 / N10: the same search asked on this machine lately is answered from memory (youtube.search_memory)
    mem_ = youtube.search_memory("soundbites", q, n) if hasattr(youtube, "search_memory") else None
    key = youtube._env("ALGROW_API_KEY") if mem_ is None else ""
    said_ = False                                          # an engine answered: an empty answer is then the truth
    if mem_:
        rows = mem_
    if key:
        try:
            # Algrow's "too many" is waited out, not handed to yt-dlp's door (youtube.algrow_search, N1)
            got_ = youtube.algrow_search(q, n)
            said_ = got_ is not None
            for v in got_ or []:
                if v.get("type", "video") == "video" and v.get("video_id"):
                    rows.append({"id": v["video_id"], "title": v.get("title") or "",
                                 "duration": float(v.get("duration_seconds") or 0), "channel": v.get("channel_name") or ""})
        except Exception:                                  # noqa: BLE001 - yt-dlp's search below
            rows = []
    if not rows and mem_ is None and youtube.ytdlp():
        try:
            t_ = time.time()
            p = subprocess.run(youtube.ytdlp() + ["--flat-playlist", "--no-warnings", "-j", f"ytsearch{n}:{q}"],
                               capture_output=True, text=True, timeout=120)
            youtube._door_note("search", t_)
            said_ = p.returncode == 0 and not re.search(r"not a bot|sign in to confirm|429|too many requests",
                                                         p.stderr or "", re.I)
            for line in p.stdout.splitlines():
                try:
                    v = json.loads(line)
                except ValueError:
                    continue
                if v.get("id"):
                    rows.append({"id": v["id"], "title": v.get("title") or "", "duration": float(v.get("duration") or 0),
                                 "channel": v.get("channel") or v.get("uploader") or ""})
        except subprocess.TimeoutExpired:
            return []
    if mem_ is None and hasattr(youtube, "search_keep"):
        youtube.search_keep("soundbites", q, n, rows, sure_empty=said_)
    return [v for v in rows if not re.search(r"#shorts|\bmemes?\b|\blyrics\b", v["title"], re.I)]


NAMESAKE_PROMPT = """The documentary is about: [INSERT WHO HERE].
Below are YouTube videos found by searching that name. Which of them are about THIS person? Anyone else who shares the
name — a musician, a DJ, a streamer, a different athlete, a channel named after someone else — is out. Judge by the
title and the channel; when it cannot be told, keep it.
Return ONLY a JSON array of the numbers to keep, e.g. [1, 4, 5]

[INSERT VIDEOS HERE]"""


def _about(mv, vids: list, who: str) -> list:
    """The candidate videos that are about this person — a name shared with a DJ or a streamer once filled the
    montage with strangers saying the right name about the wrong man."""
    if not vids or not who:
        return vids
    rows = "\n".join(f"{k + 1}. {v.get('title', '')[:90]}  ({v.get('channel', '')[:40]})" for k, v in enumerate(vids))
    try:
        with _claude_kind(mv, "soundbites.namesakes"):
            ans = mv._json_items(NAMESAKE_PROMPT.replace("[INSERT WHO HERE]", who).replace("[INSERT VIDEOS HERE]", rows), max_tokens=200)
        keep = set()
        for x in ans:
            x = x.get("n") if isinstance(x, dict) else x
            if str(x).strip().isdigit() and 1 <= int(x) <= len(vids):
                keep.add(int(x) - 1)
    except (SystemExit, Exception):                        # noqa: BLE001 - unjudged, everything stays
        return vids
    if not keep:
        return vids
    out = [v for k, v in enumerate(vids) if k in keep]
    if len(out) < len(vids):
        _log(mv, f"soundbites: {len(vids) - len(out)} video(s) about someone else with the name left out")
    return out


def _who(job: Path, subject: str) -> str:
    """One line saying who the subject is, for the prompts: the name, the sport and the episode title."""
    sport = ""
    try:
        sport = str(json.loads((job / "soundbites" / "subject.json").read_text(encoding="utf-8")).get("sport") or "")
    except (OSError, ValueError):
        pass
    title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0] if (job / "title.txt").exists() else ""
    return f"{subject}" + (f" ({sport})" if sport else "") + (f" — the episode: \"{title}\"" if title else "")


def _candidates(mv, subject: str, extra: list, work: Path, who: str = "") -> list:
    """[{id, title, duration, channel, words}] — videos about the subject with English captions, most first:
    interviews and talk shows first, because the montage wants people saying the name to camera."""
    queries = [f"{subject} interview", f"{subject} podcast", f"{subject} talks", f"{subject} NBA", f"{subject} documentary"] + [q for q in extra if q]
    seen, vids = set(), []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for rows in ex.map(lambda q: search(q, SEARCH_N), queries):
            for v in rows:
                if v["id"] not in seen and 40 <= float(v.get("duration") or 0) <= 3600:
                    seen.add(v["id"])
                    vids.append(v)
    talk = re.compile(r"interview|podcast|talks|show|sits down|speaks|conversation|one on one|q&a|episode", re.I)
    vids = _about(mv, sorted(vids, key=lambda v: 0 if talk.search(v["title"]) else 1)[:VIDEOS_MAX + 6], who)[:VIDEOS_MAX]
    with ThreadPoolExecutor(max_workers=5) as ex:
        got = list(ex.map(lambda v: words_of(v["id"], work), vids))
    out = [dict(v, words=w) for v, w in zip(vids, got) if len(w) >= 40]
    _log(mv, f"soundbites: {len(out)} of {len(vids)} videos about {subject!r} have captions to read")
    return out


# ── cutting ────────────────────────────────────────────────────────────────────
def cut(vid: str, a: float, b: float, dest: Path, work: Path, zoom: float = 1.0, snap: bool = False,
        debar: bool = False, band: str = "") -> float:
    """The seconds [a, b] of a video, with sound: dest.mp4 (1920x1080, muted — the timeline joins pictures only)
    and dest.wav (its sound). Returns the length, 0.0 when nothing came. `snap`: move both edges to the nearest
    pause in the sound within a second — times read off a watching model are only good to about a second, and a
    clip that starts mid-syllable sounds cut."""
    import time
    import youtube
    pad = 1.0
    sa, sb = max(0.0, a - pad), b + pad
    sec = work / "sections" / f"{youtube._safe(vid)}_{sa:.1f}_{sb:.1f}_av.mp4"
    sec.parent.mkdir(parents=True, exist_ok=True)
    if not sec.exists():
        for attempt in range(2):
            src = youtube._source(vid, work) if attempt == 0 else [youtube._watch_url(vid)]
            t_ = time.time()
            subprocess.run(youtube.ytdlp() + ["-q", "--no-warnings", "-f",
                                              "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
                                              "--merge-output-format", "mp4",
                                              "--download-sections", f"*{sa:.2f}-{sb:.2f}", "--force-keyframes-at-cuts",
                                              "-o", str(sec.with_suffix("")) + ".%(ext)s"] + src,
                           capture_output=True, text=True, timeout=240)   # a 4 s section: a stalled read is not waited on for ten minutes
            youtube._door_note("soundbite_cut", t_)
            got = sorted(sec.parent.glob(sec.stem + ".*"))
            if got:
                if got[0] != sec:
                    got[0].rename(sec)
                break
    if not sec.exists():
        return 0.0
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(sec)],
                       capture_output=True, text=True)
    try:
        have = float(p.stdout.strip() or 0)
    except ValueError:
        have = 0.0
    start, length = a - sa, min(b - a, max(0.0, have - (a - sa)))
    if snap:
        start, length = _snap_to_pauses(sec, start, length, have)
    if length < 0.6:
        return 0.0
    dest.parent.mkdir(parents=True, exist_ok=True)
    z = max(1.0, float(zoom))
    # an old 4:3 broadcast inside a 16:9 upload carries black bars: they are cut off before the picture fills the frame
    bars = _active_area(sec, start, length) if debar else ""
    # someone else's subtitles in a band at the bottom (or top) of the picture: that band is cut off
    bars += {"bottom": "crop=iw:ih*0.74:0:0,", "top": "crop=iw:ih*0.74:0:ih*0.26,"}.get(band, "")
    conform = f"fps={FPS}"
    if SMOOTH.get("on"):                                  # XEDIT R5: 25 fps archive (Pathé) without repeated frames
        import youtube as _yt
        conform = _yt.smooth_conform(sec, FPS)
    vf = (bars + f"scale={int(W * z) // 2 * 2}:{int(H * z) // 2 * 2}:force_original_aspect_ratio=increase:flags=lanczos,"
          f"crop={W}:{H},setsar=1,{conform}")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(sec), "-an",
                    "-vf", vf] + ENC + [str(dest.with_suffix(".mp4"))], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(sec), "-vn",
                    "-ac", "2", "-ar", "48000",
                    # one level for every clip (a talk-show cut sat 20 dB under a Zoom interview), then the edge fades
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=in:d=0.04,afade=t=out:st=" + f"{max(0.0, length - 0.06):.3f}:d=0.06",
                    "-c:a", "pcm_s16le", str(dest.with_suffix(".wav"))], check=True, capture_output=True)
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(dest.with_suffix(".mp4"))], capture_output=True, text=True)
    try:
        return float(p.stdout.strip() or 0)
    except ValueError:
        return 0.0


# ── the name montage ───────────────────────────────────────────────────────────
def _name_hits(words: list, names: list) -> list:
    """[(start, end)] — where a name (a list of word lists) is said in a word stream."""
    toks = [_norm(w) for _, _, w in words]
    out = []
    for name in names:
        n = len(name)
        for i in range(len(toks) - n + 1):
            if toks[i:i + n] == name:
                out.append((words[i][0], words[i + n - 1][1], i))
    return out


def _sentence_around(words: list, i: int, n_name: int) -> tuple:
    """(start, end, text) — the short sentence the name sits in: out to the nearest breath (a gap of 0.35 s) or
    six words before and ten after, at most 4 seconds."""
    j0 = i
    while j0 > 0 and i - j0 < 6 and words[j0][0] - words[j0 - 1][1] < 0.35:
        j0 -= 1
    j1 = i + n_name - 1
    while j1 + 1 < len(words) and j1 - (i + n_name - 1) < 10 and words[j1 + 1][0] - words[j1][1] < 0.4:
        j1 += 1
    while words[j1][1] - words[j0][0] > 4.0 and j1 > i + n_name - 1:
        j1 -= 1
    while words[j1][1] - words[j0][0] > 4.0 and j0 < i:
        j0 += 1
    return float(words[j0][0]), float(words[j1][1]), " ".join(w for _, _, w in words[j0:j1 + 1])


def _talking(mv, cuts: list) -> set:
    """Which cuts show a person speaking on camera — Claude looks at the middle frame of each."""
    from PIL import Image
    files = []
    for k, (dest, dur, vid, title, text) in enumerate(cuts):
        f = dest.with_name(dest.stem + "_face.jpg")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{dur * 0.5:.2f}", "-i", str(dest.with_suffix(".mp4")),
                        "-frames:v", "1", "-vf", "scale=800:-2", "-q:v", "4", str(f)], capture_output=True)
        files.append(f)
    if not all(f.exists() for f in files):
        return set()                                       # a frame that cannot be read is not a yes
    try:
        with _claude_kind(mv, "soundbites.talking"):
            raw = mv.claude_vision(TALKING_PROMPT.replace("[INSERT N HERE]", str(len(files))), files, max_tokens=300)
        m = re.search(r"\{.*\}", raw or "", re.DOTALL)
        d = json.loads(m.group(0)) if m else {}
        idx = lambda key: {int(x) - 1 for x in (d.get(key) or []) if str(x).strip().isdigit() and 1 <= int(x) <= len(files)}
        talking, people = idx("talking"), idx("people")
        # a strict reading leaves a podcast desk out; anyone filmed in a talk setting still belongs in the montage
        return talking if len(talking) >= 3 else (talking | people)
    except Exception as e:                                 # noqa: BLE001 - nothing passes unseen
        _log(mv, f"  soundbites: the on-camera check did not run ({type(e).__name__}) — no cut passes unseen")
        return set()


ON_CAMERA_PROMPT = """These are 3 frames from ONE video clip, in order: frame 1 = the first frame, frame 2 = halfway through,
frame 3 = the last frame. Judge EACH frame on its own. A frame passes when it shows FILMED PEOPLE in a setting where
someone speaks — an interview, a podcast or radio desk (two hosts at microphones count), a studio, a press conference,
a ceremony or a stage, a video call, a news report with the person in shot, a speech at a podium; a wide shot of a desk
or a stage passes. A frame fails when it is game action on the court, a still photograph, an animation, a drawing or a
graphic, a title card or logo screen, a screen recording, or an empty scene with nobody in it. It also fails when a
large watermark, channel name or web address is burned across the picture ("Take2MarkTV on YouTube" over the person) —
a small logo in a corner is fine. Two frames that look the same get the same answer.
Answer ONLY with JSON: {"1": {"what": "<three words>", "pass": true|false}, "2": {...}, "3": {...}}"""


SUBJECT_SPEAKS_PROMPT = """These are 3 frames from ONE clip (start, middle, end) that is meant to open a documentary about
[INSERT WHO HERE] with that person speaking to camera in their own voice.
The clip comes from the video "[INSERT TITLE HERE]" (channel: [INSERT CHANNEL HERE]). What is said in it:
"[INSERT WORDS HERE]"
Is the person SPEAKING in this clip [INSERT WHO HERE] — or someone else: a talk-show or podcast host, an interviewer,
a presenter or reporter, another guest, a narrator? Do not judge by recognising a face. Judge by the context: a name
caption or lower third, the guest's chair against the host's desk, a show named after its host (on "The X Show" the
person speaking at the desk is usually X), and the words — a host introducing, welcoming or asking about the subject
("please welcome…", "tell us about…", the subject named in the third person) is NOT the subject. When it cannot be
told, answer false.
Answer ONLY with JSON: {"subject_speaks": true|false, "speaker": "who speaks, 3-8 words", "why": "short"}"""


def _subject_speaks(mv, dest: Path, got: float, v: dict, a: float, b: float, who: str) -> bool:
    """The opening clip (want "first") must be the SUBJECT talking: a Drew Barrymore Show clip opened a film with Drew
    Barrymore talking about the star (10-21). Reads the three frames _on_camera just wrote, with the source's title and
    channel and the words said. Unchecked = refused (the next candidate is tried)."""
    files = [dest.with_name(f"{dest.stem}_f{j}.jpg") for j in range(3)]
    files = [f for f in files if f.exists()]
    if not files or not who or not hasattr(mv, "claude_vision"):
        _log(mv, f"  soundbites: opening clip {v.get('id')} refused — cannot check who speaks")
        return False
    words = " ".join(str(w) for wa, _wb, w in (v.get("words") or []) if a - 0.05 <= wa <= b + 0.05)[:600]
    prompt = (SUBJECT_SPEAKS_PROMPT.replace("[INSERT WHO HERE]", who)
              .replace("[INSERT TITLE HERE]", str(v.get("title") or "?")[:120])
              .replace("[INSERT CHANNEL HERE]", str(v.get("channel") or "?")[:60])
              .replace("[INSERT WORDS HERE]", words))
    try:
        with _claude_kind(mv, "soundbites.subject_speaks"):
            raw = mv.claude_vision(prompt, files, max_tokens=300)
        m = re.search(r"\{.*\}", raw or "", re.DOTALL)
        d = json.loads(m.group(0)) if m else {}
    except Exception as e:                                 # noqa: BLE001 - unchecked = refused
        _log(mv, f"  soundbites: opening clip {v.get('id')} refused — the speaker check failed ({type(e).__name__})")
        return False
    ok = d.get("subject_speaks") is True
    _log(mv, f"  soundbites: opening clip {v.get('id')} {'kept' if ok else 'REFUSED'} — "
             f"{str(d.get('speaker') or '?')[:50]} ({str(d.get('why') or '')[:80]})")
    return ok


def _on_camera(mv, cuts: list) -> dict:
    """{k: (start, middle, end)} — whether each cut shows a filmed person at its first frame, halfway and at its
    last frame. One clip per look, three frames side by side: a single look at the middle frame of a dozen clips
    at once let a show's title graphic and a cut that drifts into B-roll through (and the numbering slipped)."""
    from concurrent.futures import ThreadPoolExecutor

    def one(c):
        dest, got, vid, title, text = c
        files = []
        for j, at in enumerate((0.15, got * 0.5, max(0.15, got - 0.15))):
            f = dest.with_name(f"{dest.stem}_f{j}.jpg")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(dest.with_suffix(".mp4")),
                            "-frames:v", "1", "-vf", "scale=800:-2", "-q:v", "4", str(f)], capture_output=True)
            files.append(f)
        if not all(f.exists() for f in files):
            return (False, False, False)                   # a frame that cannot be read is not a yes
        try:
            with _claude_kind(mv, "soundbites.on_camera"):
                raw = mv.claude_vision(ON_CAMERA_PROMPT, files, max_tokens=200)
            m = re.search(r"\{.*\}", raw or "", re.DOTALL)
            d = json.loads(m.group(0)) if m else {}
            ok = lambda k: bool((d.get(k) or {}).get("pass")) if isinstance(d.get(k), dict) else False
            return (ok("1"), ok("2"), ok("3"))
        except Exception as e:                             # noqa: BLE001 - nothing passes unseen
            _log(mv, f"  soundbites: the on-camera check did not run ({type(e).__name__}) — the cut does not pass")
            return (False, False, False)

    with ThreadPoolExecutor(max_workers=3) as ex:
        looks = list(ex.map(one, cuts))
    return {k: looks[k] for k in range(len(cuts))}


def montage(mv, subject: str, aliases: list, vids: list, work: Path, most: int, who: str = "") -> list:
    """Quick cuts of different people saying the subject's name to camera: [(dest stem, seconds, video, title, text)].
    Claude chooses the moments (a whole sentence that introduces or praises him first), each cut is checked to show
    a person speaking on camera, one cut per video, up to `most`."""
    full = [_norm(w) for w in subject.split() if _norm(w)]
    names = [full] if len(full) >= 2 else []
    for a in aliases:
        n = [_norm(w) for w in str(a).split() if _norm(w)]
        if n and (len(n) >= 2 or len(n[0]) >= 6) and n not in names:
            names.append(n)
    if not names:
        return []
    moments = []                                          # (video, start, end, text, title)
    for v in vids:
        seen_t = set()
        for a, b, i in _name_hits(v["words"], names):
            if any(abs(a - t) < 6.0 for t in seen_t) or a < 4.0:
                continue
            seen_t.add(a)
            s0, s1, text = _sentence_around(v["words"], i, len(full))
            moments.append((v["id"], s0, s1, text, v.get("title", "")))
            if len(seen_t) >= 3:
                break
    if not moments:
        return []
    rows = "\n".join(f"{k + 1}. [{m[4][:50]}] {_stamp(m[1])}: \"{m[3]}\"" for k, m in enumerate(moments[:40]))
    try:
        with _claude_kind(mv, "soundbites.montage"):
            ans = mv._json_items(MONTAGE_PROMPT.replace("[INSERT SUBJECT HERE]", who or subject).replace("[INSERT K HERE]", str(most * 3))
                                 .replace("[INSERT MOMENTS HERE]", rows), max_tokens=600)
        order = [int(x["n"]) - 1 for x in ans if isinstance(x, dict) and str(x.get("n", "")).strip().isdigit()]
        order = [k for k in order if 0 <= k < len(moments)]
    except (SystemExit, Exception):                        # noqa: BLE001 - the cleanest mentions, by ear
        order = list(range(min(len(moments), most * 3)))
    cuts, used = [], set()
    for k in order:
        if len(cuts) >= most * 2:
            break
        vid, a, b, text, title = moments[k]
        if vid in used:
            continue
        lo, hi = max(0.0, a - NAME_PAD[0]), b + NAME_PAD[1]
        hi = min(hi, lo + MONTAGE_CLIP[1])
        if hi - lo < MONTAGE_CLIP[0]:
            hi = lo + MONTAGE_CLIP[0]
        dest = work / "montage" / f"say_{k:02d}"
        try:
            got = cut(vid, lo, hi, dest, work, zoom=1.14)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            got = 0.0
        if got >= 1.0:
            used.add(vid)
            cuts.append((dest, got, vid, title, text))
    if not cuts:
        return []
    looks = _on_camera(mv, cuts)
    # the middle and the last frame have to show a filmed person; a cut that drifts into B-roll or a photo at its
    # end is cut back to three quarters and looked at again; a cut that opens on the show's title graphic is cut
    # back to just before the name (below) and looked at again
    for k, c in enumerate(cuts):
        if looks[k][0] and looks[k][1] and not looks[k][2]:
            dest, got, vid, title, text = c
            m = next((mm for mm in moments if mm[0] == vid), None)
            shorter = round(got * 0.75, 2)
            if m is None or shorter < MONTAGE_CLIP[0]:
                continue
            lo = max(0.0, m[1] - NAME_PAD[0])
            try:
                got2 = cut(vid, lo, lo + shorter, dest, work, zoom=1.14)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
                got2 = 0.0
            if got2 >= MONTAGE_CLIP[0] and _talking(mv, [(dest, max(0.3, 2 * (got2 - 0.15)), vid, title, text)]):
                cuts[k] = (dest, got2, vid, title, text)
                looks[k] = (True, True, True)
                _log(mv, f"  soundbites: montage cut from {title[:40]!r} drifted away at its end — cut to {got2:.1f} s")
    out = [c for k, c in enumerate(cuts) if looks[k][1] and looks[k][2]][:most]
    starts = {k for k, c in enumerate(out) if looks[cuts.index(c)][0]}
    trimmed = []
    for k, c in enumerate(out):
        if k in starts:
            trimmed.append(c)
            continue
        dest, got, vid, title, text = c
        m = next((mm for mm in moments if mm[0] == vid), None)
        if m is None:
            continue
        lo2 = max(0.0, m[1] - 0.25)
        for a, b, i in _name_hits(next(v["words"] for v in vids if v["id"] == vid), names):
            if abs(a - m[1]) < 6.0:
                lo2 = max(0.0, a - 0.25)
                break
        hi2 = lo2 + max(MONTAGE_CLIP[0], min(got - (lo2 - max(0.0, m[1] - NAME_PAD[0])), MONTAGE_CLIP[1]))
        try:
            got2 = cut(vid, lo2, hi2, dest, work, zoom=1.14)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            got2 = 0.0
        if got2 >= 1.0 and _talking(mv, [(dest, 0.3, vid, title, text)]):
            trimmed.append((dest, got2, vid, title, text))
            _log(mv, f"  soundbites: montage cut from {title[:40]!r} opened on a graphic — trimmed to the name")
        else:
            _log(mv, f"  soundbites: montage cut from {title[:40]!r} still opens on a graphic — left out")
    out = trimmed
    if not out:
        # Robin's rule: the opening is real people saying the name on camera, or nothing — never a cut that failed
        _log(mv, f"  soundbites: none of the {len(cuts)} cut(s) shows a person on camera all the way — no name montage")
        return []
    for dest, got, vid, title, text in out:
        _log(mv, f"  soundbites: montage — {title[:44]!r}: \"{text[:60]}\"")
    if len(out) < len(cuts):
        _log(mv, f"  soundbites: {len(cuts) - len(out)} cut(s) left out — not a person speaking on camera")
    return out


def _join_montage(parts: list, dest: Path, name: str) -> float:
    """The montage cuts joined — a hard cut between them, the subject's name in a box over the last one, and the
    picture and sound fading out over the last half second so the film can breathe before the first word."""
    lst = dest.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.with_suffix('.mp4').as_posix()}'\n" for p, _, _, _, _ in parts), encoding="utf-8")
    alst = dest.with_name(dest.stem + "_a.txt")
    alst.write_text("".join(f"file '{p.with_suffix('.wav').as_posix()}'\n" for p, _, _, _, _ in parts), encoding="utf-8")
    total = sum(d for _, d, _, _, _ in parts)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(alst), "-af",
                    f"afade=t=out:st={max(0.0, total - 0.6):.3f}:d=0.6", "-c:a", "pcm_s16le",
                    str(dest.with_suffix(".wav"))], check=True, capture_output=True)
    font = HERE / "assets" / "fonts" / "InterDisplay-Black.ttf"
    at = max(0.3, total - parts[-1][1] + 0.15)
    label = name.upper().replace("'", "").replace(":", "")
    draw = (f",drawtext=fontfile='{font.as_posix().replace(chr(58), chr(92) + chr(58))}':text='{label}':fontsize=84:fontcolor=white:"
            f"box=1:boxcolor=0xF26D21@0.96:boxborderw=22:x=(w-text_w)/2:y=h*0.62:enable='gte(t,{at:.2f})'") if font.exists() else ""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf",
                    f"fps={FPS},format=yuv420p{draw},fade=t=out:st={max(0.0, total - 0.5):.3f}:d=0.5"] + ENC +
                   ["-an", str(dest.with_suffix(".mp4"))], check=True, capture_output=True)
    lst.unlink(missing_ok=True)
    alst.unlink(missing_ok=True)
    return total


# ── sound-ups: the footage speaks for itself ───────────────────────────────────
SOUNDUP_PROMPT = """You are cutting the cold open of a sports documentary about [INSERT SUBJECT HERE]. The narration of the
first minute:

"[INSERT HOOK HERE]"

Between its sentences the film breathes: a real clip plays with ITS OWN SOUND — a dunk with the arena roaring, a
buzzer, a trophy lift, a fight, a coach screaming, a crowd chanting — 1.6 to 2.8 seconds, then the narration goes
on. Below are shots the footage watcher logged in the videos found for this story, with their seconds.

Choose up to [INSERT K HERE], best first, from DIFFERENT videos: the moments where the footage itself carries emotion
and where its sound will carry (a game broadcast, an arena, a ceremony). Never a talking head, an interview, a
studio, a still photo, a graphic, a title, music-only montage. Give the exact seconds inside the shot (end - start
between 1.6 and 2.8).
Return ONLY a JSON array: [{"video": "id", "start": 83.2, "end": 85.6, "why": "one short line"}, ...]

[INSERT SHOTS HERE]"""


def _mmss(v) -> float:
    try:
        parts = str(v).split(":")
        return float(parts[-1]) + 60 * float(parts[-2]) if len(parts) > 1 else float(parts[0])
    except (ValueError, TypeError):
        return 0.0


def soundups(mv, subject: str, job: Path, srt: Path, work: Path, most: int, who: str = "") -> list:
    """[(dest stem, seconds, video id, why)] — up to `most` footage moments cut WITH their sound for the hook, chosen
    by Claude from the shot logs (youtube/catalog). Nothing when the logs hold no electric moment."""
    import youtube
    logs = []
    for f in sorted((job / "youtube" / "catalog").glob("*.json")) if (job / "youtube" / "catalog").is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        vid = str(d.get("id") or f.stem)
        for sh in d.get("shots") or []:
            a, b = _mmss(sh.get("start")), _mmss(sh.get("end"))
            # the same bar the footage pick sets: no captions or titles burned over the picture, no watermark, no
            # compilation with its own subtitles — a sound-up is the raw moment
            if (b - a < 1.8 or str(sh.get("kind") or "") not in ("archive", "event", "game", "news", "modern")
                    or int(sh.get("quality") or 0) < 3 or str(sh.get("text") or "none") not in ("none", "small")):
                continue
            logs.append((vid, str(d.get("video") or "")[:70], a, b, str(sh.get("shows") or "")[:120], str(sh.get("kind") or "")))
    if not logs:
        return []
    logs = logs[:160]
    try:
        entries = mv._parse_srt_full(srt.read_text(encoding="utf-8"))
    except (OSError, AttributeError):
        entries = []
    hook = " ".join(e[2] for e in entries if float(e[0]) < 60.0)
    rows = "\n".join(f"{vid} [{title}] {a:.1f}-{b:.1f}s ({kind}): {shows}" for vid, title, a, b, shows, kind in logs)
    try:
        prompt_ = SOUNDUP_PROMPT
        if SMOOTH.get("on"):                     # XEDIT R6: a history film — the era's own sound, not an arena
            prompt_ = prompt_.replace("cold open of a sports documentary", "cold open of a history documentary")
            prompt_ = re.sub(r"a\s+dunk\s+with\s+the\s+arena\s+roaring,\s+a\s+buzzer,\s+a\s+trophy\s+lift,\s+a\s+fight,"
                             r"\s+a\s+coach\s+screaming,\s+a\s+crowd\s+chanting", "a crowd cheering a speech, a newsreel announcer's "
                             "line, a ship's horn, a military band, a launch, sirens — recorded AT THE TIME", prompt_)
            prompt_ = re.sub(r"\(a game broadcast,\s+an arena,\s+a ceremony\)",
                             "(a newsreel or broadcast of the time, a ceremony)", prompt_)
        with _claude_kind(mv, "soundbites.soundup"):
            ans = mv._json_items(prompt_.replace("[INSERT SUBJECT HERE]", who or subject).replace("[INSERT HOOK HERE]", hook[:1200])
                                 .replace("[INSERT K HERE]", str(most)).replace("[INSERT SHOTS HERE]", rows), max_tokens=500)
    except (SystemExit, Exception):                        # noqa: BLE001
        return []
    out, used = [], set()
    for x in ans if isinstance(ans, list) else []:
        if not isinstance(x, dict) or not x.get("video") or str(x["video"]) in used:
            continue
        try:
            a, b = float(x.get("start")), float(x.get("end"))
        except (TypeError, ValueError):
            continue
        b = min(b, a + 2.8)
        if b - a < 1.4:
            b = a + 1.8
        dest = work / f"soundup_{len(out):02d}"
        try:
            got = cut(str(x["video"]), a, b, dest, work, zoom=1.0)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            got = 0.0
        if got < 1.2:
            continue
        used.add(str(x["video"]))
        out.append((dest, got, str(x["video"]), str(x.get("why") or "")))
        if len(out) >= most:
            break
    return out


def _sentence_ends(mv, srt: Path, lo: float, hi: float) -> list:
    """The seconds where a sentence ends in the narration between lo and hi: from the heard words (they carry the
    script's punctuation), else from the subtitle cues."""
    out = []
    try:
        heard = json.loads((srt.parent / "words_heard.json").read_text(encoding="utf-8"))
        out = [float(w[2]) for w in heard if len(w) >= 3 and re.search(r"[.!?…]$", str(w[0]).strip()) and lo <= float(w[2]) <= hi]
    except (OSError, ValueError, TypeError, IndexError):
        out = []
    if out:
        return out
    try:
        entries = mv._parse_srt_full(srt.read_text(encoding="utf-8"))
    except (OSError, AttributeError):
        return []
    return [float(e[1]) for e in entries if lo <= float(e[1]) <= hi and re.search(r"[.!?…]\s*$", str(e[2]).strip())]


# ── the interview quotes ────────────────────────────────────────────────────────
OPENING_TRIES = ("in a TV interview talking about their life", "talk show interview", "interview speaking on camera",
                 "speaks in a news interview")


def quote(mv, subject: str, want: dict, vids: list, work: Path, max_s: float, k: int, who: str = "") -> tuple:
    """One interview clip that says what the script wants. The OPENING clip (want "first") never gives up after one
    refused candidate (Marie Osmond 10-28: one co-guest clip refused, the film opened on a photo): it searches again
    with plainer requests until the subject is found speaking (OPENING_TRIES, SOUNDBITE_OPENING_TRIES)."""
    got = _quote_one(mv, subject, want, vids, work, max_s, k, who)
    if got or not want.get("first"):
        return got
    tries = int(os.environ.get("SOUNDBITE_OPENING_TRIES") or len(OPENING_TRIES))
    for n, what in enumerate(OPENING_TRIES[:tries]):
        _log(mv, f"  soundbites: no opening clip yet — searching again ({n + 2}/{tries + 1}): {subject} {what}")
        got = _quote_one(mv, subject, dict(want, what=what), vids, work, max_s, k, who)
        if got:
            return got
    _log(mv, f"  soundbites: ⚠ NO OPENING CLIP of {subject} speaking after {tries + 1} searches")
    return None


def _quote_one(mv, subject: str, want: dict, vids: list, work: Path, max_s: float, k: int, who: str = "") -> tuple:
    """One interview clip that says what the script wants: (dest stem, seconds, video id) or None."""
    import youtube
    extra = search(f"{subject} {want.get('what', '')}"[:90], 5)
    seen = {v["id"] for v in vids}
    more = _about(mv, [v for v in extra if v["id"] not in seen and 40 <= float(v.get("duration") or 0) <= 3600][:5], who)[:3]
    with ThreadPoolExecutor(max_workers=3) as ex:
        got = list(ex.map(lambda v: words_of(v["id"], work), more))
    pool = vids + [dict(v, words=w) for v, w in zip(more, got) if len(w) >= 40]
    if not pool:
        return None
    blocks = []
    for v in pool[:8]:
        lines = _lines(v["words"])
        if len(lines) > 220:
            # a long video: the stretches whose words touch the request, with room around them
            keys = {_norm(w) for w in re.findall(r"[a-zA-Z']+", want.get("what", "")) if len(w) > 3}
            score = [sum(1 for w in txt.split() if _norm(w) in keys) for _, txt in lines]
            keep = set()
            for i, sc in enumerate(score):
                if sc:
                    keep.update(range(max(0, i - 25), min(len(lines), i + 25)))
            lines = [ln for i, ln in enumerate(lines) if i in keep] or lines[:220]
        blocks.append(f"VIDEO {v['id']} — {v.get('title', '')[:80]}\n" +
                      "\n".join(f"  [{_stamp(t)}] {txt}" for t, txt in lines[:260]))
    prompt = (PICK_PROMPT.replace("[INSERT SUBJECT HERE]", who or subject).replace("[INSERT CONTEXT HERE]", str(want.get("after") or ""))
              .replace("[INSERT WHAT HERE]", str(want.get("what") or "") + (
                  f" — a stretch of {float(want['min_s']):.0f} to {max_s:.0f} seconds" if want.get("min_s") else ""))
              .replace("[INSERT MAX HERE]", f"{max_s:.0f}")
              .replace("[INSERT VIDEOS HERE]", "\n\n".join(blocks)))
    try:
        with _claude_kind(mv, "soundbites.quote"):
            ans = mv._json_items(prompt, max_tokens=600)
    except SystemExit:
        return None
    picks = [x for x in ans if isinstance(x, dict) and x.get("video")][:5 if want.get("first") else 3]
    if not picks:
        return None
    chosen = None
    for n, pick in enumerate(picks):
        v = next((x for x in pool if x["id"] == str(pick["video"])), None)
        if v is None:
            continue
        a, b = _span(v["words"], str(pick.get("first_words") or ""), str(pick.get("last_words") or ""))
        if a is None:
            continue
        if b - a > max_s:
            b = a + max_s
        min_s = float(want.get("min_s") or 0)
        if min_s and b - a < min_s:
            # too short for the opening: the person's next words carry it to the minimum (never past max_s)
            later = [wb for wa, wb, _w in v["words"] if wa >= b - 0.05 and wb - a <= max_s]
            b = max(b, next((wb for wb in later if wb - a >= min_s), later[-1] if later else b))
        dest = work / f"quote_{k:02d}_{n}"
        lo = max(0.0, a - QUOTE_PAD[0])
        try:
            got = cut(v["id"], lo, b + QUOTE_PAD[1], dest, work)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            got = 0.0
        if got < 1.2:
            continue
        # the clip has to SHOW the person speaking all the way through: a documentary's voice over old photos is
        # not an interview, and a talking head that drifts into B-roll is cut where it drifts
        look = _on_camera(mv, [(dest, got, v["id"], v.get("title", ""), "")])[0]
        if look[0] and look[1] and not look[2]:
            shorter = round(got * 0.72, 2)
            if shorter >= 3.0 and _talking(mv, [(dest, max(0.3, 2 * (shorter - 0.15)), v["id"], v.get("title", ""), "")]):
                try:
                    got = cut(v["id"], lo, lo + shorter, dest, work)
                    b = min(b, lo + shorter - QUOTE_PAD[1])
                    _log(mv, f"  soundbites: clip {k} candidate {n + 1} drifts into B-roll — cut to {got:.1f} s")
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
                    got = 0.0
                look = (True, True, got > 0)
        if not (look[0] and look[1] and look[2]):
            _log(mv, f"  soundbites: clip {k} candidate {n + 1} is not a person on camera — next")
            continue
        if want.get("first") and not _subject_speaks(mv, dest, got, v, a, b, who or subject):
            # the film opens on this clip: a talk-show host introducing the subject is not the subject speaking
            continue
        chosen = (v, a, b, dest, lo, got, pick)
        break
    if chosen is None:
        return None
    v, a, b, dest, lo, got, pick = chosen
    # what is said, in lines of a few words, on the clip's own clock (the captions quote them)
    lines, cur, t0 = [], [], None
    for wa, wb, w in v["words"]:
        if wa < a - 0.05 or wa > b + 0.05:
            continue
        if not cur:
            t0 = wa
        cur.append(w)
        if len(cur) >= 7 or re.search(r"[.!?,]$", w):
            lines.append([round(t0 - lo, 3), round(wb - lo, 3), " ".join(cur)])
            cur = []
    if cur:
        lines.append([round(t0 - lo, 3), round(min(b, t0 + 3.0) - lo, 3), " ".join(cur)])
    _log(mv, f"  soundbites: clip {k} — {v.get('title', '')[:50]!r} {_stamp(a)}-{_stamp(b)}: {pick.get('why', '')}")
    return dest, got, v["id"], lines


# ── moments of a broadcast (another language, found by watching) ──────────────
BROADCAST_PROMPT = """You are cutting a documentary. Find in this video the moment described here:

"[INSERT WHAT HERE]"

It must play with its OWN ORIGINAL SOUND: the broadcast itself — its anchor, announcer or speaker talking, or its
own music — with nobody else (no reporter, narrator, translator or interviewer) talking over it, and it must be
that very moment, not a different broadcast that merely looks alike. The PICTURE must be the broadcast too: no
reporter's graphics, no split screen — the broadcaster's own logo and its own on-screen text are fine, and
subtitles someone else burned in are tolerated only in a band at the bottom or the top (they will be cropped
off). Choose ONE continuous stretch of
[INSERT MIN HERE] to [INSERT MAX HERE] seconds that starts where a sentence starts and ends where one ends — the
most recognisable part of that moment. The picture must stay on that broadcast's own images for the whole stretch:
an uploader's cut-away to other footage (another year, another event) under the sound is not allowed, so pick a
shorter stretch that has none.

ALL TIMES are strings "MM:SS.s" from the start of the video.
Return ONLY JSON:
{"found": true or false, "start": "MM:SS.s", "end": "MM:SS.s",
 "shows": "what is on screen, at most 20 words",
 "voiceover": true or false (is anyone other than the broadcast itself heard in the stretch),
 "overlay": "another channel's logo or watermark in a corner — or empty",
 "subtitles": "none", "bottom", "top" or "middle" (where captions or subtitles that are NOT the broadcaster's
   own are burned into the picture during the stretch),
 "cutaway": true or false (the picture cuts away to other footage within the stretch),
 "lines": [{"start": "MM:SS.s", "end": "MM:SS.s", "english": "what is said, in English — word for word when it is spoken in
   English, an accurate translation otherwise; names, brands and places spelled as in the description above (a
   "Roland" is never "rolling")"}] — ONLY words someone actually says: when the stretch is music, applause or
   ambient sound, "lines" is an empty array. Never describe the picture there: the lines are shown on screen in
   quotation marks as the speaker's own words,
 "sure": 1 to 5 (5 = certain this is exactly the moment described)}"""

TRANSLATE_PROMPT = """Translate these subtitle lines of a [INSERT FROM HERE] broadcast into natural [INSERT LANG HERE] for a
documentary. Keep the meaning and the tone exactly (official, solemn, triumphant — whatever it is), keep every
line short, do not add or drop information.
Return ONLY a JSON array with one object per line, in the same order: [{"t": "..."}]

[INSERT LINES HERE]"""


def _active_area(sec: Path, start: float, length: float) -> str:
    """"crop=w:h:x:y," for the picture inside black bars (ffmpeg cropdetect over the stretch), or "" when the
    picture already fills the frame."""
    try:
        p = subprocess.run(["ffmpeg", "-v", "info", "-nostdin", "-ss", f"{start:.2f}", "-t", f"{max(1.0, length):.2f}",
                            "-i", str(sec), "-an", "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=120)
        q = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(sec)], capture_output=True, text=True, timeout=60)
        fw, fh = [int(x) for x in q.stdout.strip().split(",")[:2]]
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return ""
    found = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", p.stderr)
    if not found:
        return ""
    w, h, x, y = [int(v) for v in found[-1]]
    if w < fw * 0.4 or h < fh * 0.4 or (w >= fw * 0.94 and h >= fh * 0.94):
        return ""
    return f"crop={w}:{h}:{x}:{y},"


CLEAN_PROMPT = """These are three frames of a clip that a documentary will show full screen, quoting in its own subtitles
what is said. The clip should show: [INSERT WHAT HERE]

Is the picture unusable? It is when: subtitles or captions in any language were burned in by someone other than the
original broadcaster (a news outlet's translation, a YouTuber's captions); a reporter, presenter or studio of a
DIFFERENT channel is on screen; any logo or watermark of another channel that is not one small mark tucked in a
corner (two or more marks, or one over the picture, means unusable); any line or fragment of text along the bottom
or top edge that the original broadcast would not carry; or it is plainly not the moment described. The original
broadcaster's own logo, clock or on-screen text is fine, and so is ONE small agency credit in a corner.
Return ONLY JSON: [{"unusable": true or false, "why": "one short reason"}]"""


def _first(d):
    """A verdict list's first item (the clean-picture answer is a one-item list), else the value itself."""
    return d[0] if isinstance(d, list) and d else d


def _clean_picture(mv, mp4: Path, dur: float, what: str) -> str:
    """"" when the clip's picture can go on screen, else why not — Claude looks at three frames."""
    frames = []
    for i, t in enumerate((0.15, 0.5, 0.85)):
        f = mp4.with_name(f"{mp4.stem}_look{i}.jpg")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{dur * t:.2f}", "-i", str(mp4),
                        "-frames:v", "1", "-vf", "scale=960:-2", str(f)], capture_output=True)
        if f.exists():
            frames.append(f)
    if not frames:
        return "no frames"
    try:
        import youtube
        with _claude_kind(mv, "soundbites.clean"):           # token diet A/B: Haiku with HAIKU_SOUNDBITES_CLEAN
            text = _ab_ask(lambda kw: mv.claude_vision(CLEAN_PROMPT.replace("[INSERT WHAT HERE]", what[:300]),
                                                       [str(f) for f in frames], max_tokens=300, **kw),
                           _ab_haiku(mv, "soundbites.clean", vision=True),
                           lambda r: isinstance(_first(youtube._json_in(r)), dict))
        d = youtube._json_in(text)
        d = d[0] if isinstance(d, list) and d else d
        return str(d.get("why") or "not usable") if isinstance(d, dict) and d.get("unusable") else ""
    except Exception:                                      # noqa: BLE001 - the watcher's own word stands
        return ""


def _snap_to_pauses(sec: Path, start: float, length: float, have: float) -> tuple:
    """(start, length) with each edge moved to the nearest pause within 0.9 s: the start to where a silence ends,
    the end to where one begins. Unchanged where the sound has no pause there (music under the whole stretch)."""
    try:
        p = subprocess.run(["ffmpeg", "-v", "info", "-nostdin", "-i", str(sec), "-vn", "-af",
                            "silencedetect=noise=-32dB:d=0.18", "-f", "null", "-"], capture_output=True, text=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError):
        return start, length
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", p.stderr)]
    begs = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", p.stderr)]
    end = start + length
    near_a = [e for e in ends if abs(e - start) <= 0.9]
    near_b = [g for g in begs if abs(g - end) <= 0.9 and g > start + 1.5]
    a2 = max(0.0, min(near_a, key=lambda e: abs(e - start)) - 0.12) if near_a else start
    b2 = min(have, min(near_b, key=lambda g: abs(g - end)) + 0.18) if near_b else end
    return (a2, b2 - a2) if b2 - a2 >= 1.5 else (start, length)


def _translate_lines(mv, lines: list, lang: str) -> list:
    """The clip's English lines in the channel's language; the English stays when the translation fails."""
    if not lines or not lang or lang.lower().startswith("english"):
        return lines
    body = "\n".join(f"{i + 1}. {ln[2]}" for i, ln in enumerate(lines))
    try:
        with _claude_kind(mv, "soundbites.translate"):
            got = mv._json_items(TRANSLATE_PROMPT.replace("[INSERT FROM HERE]", "foreign").replace("[INSERT LANG HERE]", lang)
                                 .replace("[INSERT LINES HERE]", body), max_tokens=900)
    except (SystemExit, Exception):                        # noqa: BLE001 - English beats no quote
        return lines
    out = [x.get("t") if isinstance(x, dict) else x for x in got]
    if len(out) != len(lines) or not all(isinstance(t, str) and t.strip() for t in out):
        return lines
    return [[a, b, t.strip()] for (a, b, _), t in zip(lines, out)]


def _split_long(lines: list, most: int = 52) -> list:
    """A line too long for one row under the picture becomes several, each on its share of the seconds."""
    out = []
    for a, b, t in lines:
        words = t.split()
        if len(t) <= most or len(words) < 2:
            out.append([a, b, t])
            continue
        half, acc = len(t) / 2, 0
        for i, w in enumerate(words[:-1]):
            acc += len(w) + 1
            if acc >= half:
                break
        one, two = " ".join(words[:i + 1]), " ".join(words[i + 1:])
        mid = round(a + (b - a) * len(one) / max(1, len(t)), 3)
        out += _split_long([[a, mid, one], [mid, b, two]], most)
    return out


_WHISPER = None


def _spoken_words(wav: Path) -> int:
    """How many words a speech recogniser hears in a clip once music and noise are filtered out (voice activity
    detection) — 99 when it cannot tell, so a missing recogniser never throws real quotes away."""
    global _WHISPER
    try:
        from faster_whisper import WhisperModel
        if _WHISPER is None:
            _WHISPER = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = _WHISPER.transcribe(str(wav), vad_filter=True, vad_parameters={"min_speech_duration_ms": 300})
        return sum(len(x.text.split()) for x in segs if x.no_speech_prob < 0.6)
    except Exception:                                      # noqa: BLE001
        return 99


def heard_lines(wav: Path, words_per_line: int = 7) -> list:
    """XEDIT R6: a sound-up that SPEAKS is captioned like a quote — [[t0, t1, text]] from the speech recogniser's
    word times (voice activity only); [] for a crowd, a horn, music."""
    global _WHISPER
    try:
        from faster_whisper import WhisperModel
        if _WHISPER is None:
            _WHISPER = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = _WHISPER.transcribe(str(wav), vad_filter=True, word_timestamps=True,
                                      vad_parameters={"min_speech_duration_ms": 300})
        words = [w for sg in segs if sg.no_speech_prob < 0.6 for w in (sg.words or [])]
    except Exception:                                      # noqa: BLE001
        return []
    out = []
    for i in range(0, len(words), words_per_line):
        chunk = words[i:i + words_per_line]
        text = " ".join(w.word.strip() for w in chunk).strip()
        if text:
            out.append([round(float(chunk[0].start), 3), round(float(chunk[-1].end), 3), text])
    return out


def _watch_broadcast(url: str, prompt: str) -> dict:
    """The video model's answer for one YouTube video: Gemini's own API first (free tier), OpenLux next."""
    import youtube
    last = None
    for relay in ((False, True) if youtube._env("GEMINI_API_KEY") else (True,)):
        if relay and not youtube._env("OPENLUX_API_KEY"):
            continue
        try:
            # through the provider's breaker (shared with the watcher): a refused key or a relay outage is not asked again
            d = youtube._json_in(youtube.through("openlux" if relay else "gemini",
                                                 lambda: youtube._gemini_log(url, prompt, relay=relay)))
            if isinstance(d, dict):
                return d
        except Exception as e:                             # noqa: BLE001 - the next watcher may answer
            last = e
    raise last or RuntimeError("no GEMINI_API_KEY or OPENLUX_API_KEY for watching a broadcast")


QUERY_PROMPT = """A documentary needs a real clip of this broadcast moment, with its original sound:

"[INSERT WHAT HERE]"

Write 3 YouTube searches that would find a video containing it: short (3 to 8 words), the words a news channel or
an uploader would put in the title — the first in English, the second in English with the year, the third in the
broadcast's own language (e.g. Korean for North Korean TV). Return ONLY a JSON array of 3 strings."""


def _bcast_queries(mv, what: str, work: Path) -> list:
    """Short YouTube searches for a described moment — a long description finds nothing. Cached per moment."""
    f = work / "queries.json"
    try:
        known = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if what in known:
        return known[what]
    qs = []
    try:
        with _claude_kind(mv, "soundbites.query"):
            got = mv._json_items(QUERY_PROMPT.replace("[INSERT WHAT HERE]", what), max_tokens=300)
        qs = [str(x).strip() for x in got if isinstance(x, str) and 2 <= len(str(x).split()) <= 10][:3]
    except (SystemExit, Exception):                        # noqa: BLE001 - the plain words below
        qs = []
    if not qs:
        core = re.sub(r"\([^)]*\)|,.*$", "", what)
        qs = [" ".join(core.split()[:8])]
    known[what] = qs
    try:
        f.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return qs


def broadcast_clip(mv, want: dict, work: Path, max_s: float, k: int, lang: str) -> tuple:
    """One moment of a broadcast with its own sound, for a [[clip: …]] line: (dest stem, seconds, video id, lines)
    or None. The script names the moment in English (who says what, where, when); YouTube is searched for it, a
    video model watches the shortest candidates with their sound and points at the stretch, the edges are snapped to
    the pauses, and what is said is quoted under the picture in the channel's language."""
    import youtube
    what = re.sub(r"\s+", " ", str(want.get("what") or "")).strip()
    if not what:
        return None
    seen, cands = set(), []
    # videos the job names for its clips (soundbites/seeds.json: [{"id", "title"}]) come first, the ones whose
    # titles share the most words with the request
    try:
        seeds = json.loads((work / "seeds.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seeds = []
    keys = {_norm(w) for w in re.findall(r"[\w'-]+", what) if len(w) > 3}
    ranked = sorted(((sum(1 for w in re.findall(r"[\w'-]+", str(x.get("title") or "")) if _norm(w) in keys), x)
                     for x in seeds if isinstance(x, dict) and x.get("id")), key=lambda t: -t[0])
    exact = [x for x in seeds if isinstance(x, dict) and x.get("id") and _norm(str(x.get("what") or "")) == _norm(what)]
    for x in exact:                                        # a video already known to hold this very moment
        if x["id"] not in seen:
            seen.add(x["id"])
            cands.append({"id": x["id"], "title": str(x.get("title") or ""), "duration": float(x.get("duration") or 300),
                          "seed": True})
    for score, x in ranked[:3]:
        if score >= 2 and x["id"] not in seen:
            seen.add(x["id"])
            cands.append({"id": x["id"], "title": str(x.get("title") or ""), "duration": float(x.get("duration") or 300),
                          "seed": True})
    for q in _bcast_queries(mv, what, work):
        for v in search(q, 6):
            d = float(v.get("duration") or 0)
            if v["id"] not in seen and 15 <= d <= 1500:
                seen.add(v["id"])
                cands.append(v)
    cands.sort(key=lambda v: (not v.get("seed"), float(v.get("duration") or 0) > 480))   # seeds, then short videos
    prompt = (BROADCAST_PROMPT.replace("[INSERT WHAT HERE]", what).replace("[INSERT MIN HERE]", "4")
              .replace("[INSERT MAX HERE]", f"{max_s:.0f}"))
    for n, v in enumerate(cands[:8]):
        try:
            ans = _watch_broadcast(youtube._watch_url(v["id"]), prompt)
        except Exception as e:                             # noqa: BLE001
            _log(mv, f"  soundbites: clip {k} — {v['id']} not watched ({str(e)[:80]})")
            continue
        try:
            sure = float(ans.get("sure") or 0)
        except (TypeError, ValueError):
            sure = 0.0
        subs_at = str(ans.get("subtitles") or "none").strip().lower()
        subs_at = "none" if subs_at in ("false", "no", "") else ("middle" if subs_at == "true" else subs_at)
        if (not ans.get("found") or ans.get("voiceover") is True or ans.get("cutaway") is True or subs_at == "middle"
                or sure < 4):
            _log(mv, f"  soundbites: clip {k} candidate {n + 1} {v['id']} passed over — found {bool(ans.get('found'))}, "
                     f"voice-over {ans.get('voiceover')}, cut-away {ans.get('cutaway')}, subtitles {ans.get('subtitles')}, "
                     f"sure {sure:.0f}: "
                     f"{str(ans.get('shows') or '')[:60]}")
            continue
        a, b = _mmss(ans.get("start")), _mmss(ans.get("end"))
        if not 0 <= a < b:
            continue
        b = min(b, a + max_s)
        if b - a < 2.5:
            continue
        dest = work / f"bcast_{k:02d}_{n}"
        try:
            # another channel's corner logo is pushed out of frame by a slight zoom
            got = cut(v["id"], a, b, dest, work, zoom=1.1 if str(ans.get("overlay") or "").strip() else 1.0, snap=True,
                      debar=True, band=subs_at if subs_at in ("bottom", "top") else "")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            got = 0.0
        if got < 2.0:
            continue
        why = _clean_picture(mv, dest.with_suffix(".mp4"), got, what)
        if why:
            _log(mv, f"  soundbites: clip {k} candidate {n + 1} refused — {why[:90]}")
            continue
        lines = []
        for ln in ans.get("lines") or []:
            if not isinstance(ln, dict):
                continue
            la, lb, text = _mmss(ln.get("start")) - a, _mmss(ln.get("end")) - a, str(ln.get("english") or "").strip()
            if text and lb > 0.3 and la < got - 0.3:
                lines.append([round(max(0.0, la), 3), round(min(got, max(lb, la + 1.0)), 3), text])
        if lines and _spoken_words(dest.with_suffix(".wav")) < 3:
            # nobody really speaks in it (the anthem, applause): what came back describes the picture, and a
            # description in quotation marks would put words in someone's mouth
            _log(mv, f"  soundbites: clip {k} has no speech — no quoted lines")
            lines = []
        lines = _split_long(_translate_lines(mv, lines, lang))
        _log(mv, f"  soundbites: clip {k} — {v.get('title', '')[:50]!r} {_stamp(a)}-{_stamp(b)} ({got:.1f} s): "
                 f"{str(ans.get('shows') or '')[:70]}")
        return dest, got, v["id"], lines
    return None


def _span(words: list, first: str, last: str):
    """(start, end) seconds of the stretch that begins with `first` and ends with `last`, or (None, None)."""
    toks = [_norm(w) for _, _, w in words]
    f = [_norm(w) for w in first.split() if _norm(w)][:5]
    l = [_norm(w) for w in last.split() if _norm(w)][-5:]
    if not f or not l:
        return None, None

    def find(seq, from_i=0):
        n = len(seq)
        for i in range(from_i, len(toks) - n + 1):
            if toks[i:i + n] == seq:
                return i
        # allow one word off
        for i in range(from_i, len(toks) - n + 1):
            if sum(1 for x, y in zip(toks[i:i + n], seq) if x == y) >= max(2, n - 1):
                return i
        return -1
    i = find(f)
    if i < 0:
        return None, None
    j = find(l, i)
    if j < 0 or j < i:
        j = min(len(toks) - len(l), i + 40)
    return float(words[i][0]), float(words[j + len(l) - 1][1])


# ── N8 (Frontier 6): the script-only half while the voice is being recorded ─────────────────────────────────────────
# Measured 2026-10-11: this pass ran in cinema.after_voice, after the voice and before the director's plan and the
# scene prewarm — 18 min on the DE run. Who the film is about, the videos that say it, the montage cuts and every
# quote / broadcast cut need only the script (clips_wanted.json); only where a clip lands needs the finished voice.
# early() runs that half in a thread that starts with the footage (youtube.fetch_clips); after_voice() waits for it,
# takes what it found (made from this very script and want list, its files still there) and places the clips.
# FRONTIER_FAST_SOUNDBITES_EARLY=0: after_voice does it all, as before.
_EARLY: dict = {}                 # str(job) -> the early() thread, or the time after_voice began on it
_EARLY_LOCK = threading.Lock()


def _early_on() -> bool:
    return (os.environ.get("FRONTIER_FAST_SOUNDBITES_EARLY") or "").strip().lower() not in ("0", "false", "no", "off")


def _with_min(want: dict, cfg: dict) -> dict:
    """look.soundbites.intro_min_s: the clip the script opens on ("first") asks for at least that many seconds."""
    if want.get("first") and cfg.get("intro_min_s", 0) > 0:
        return dict(want, min_s=cfg["intro_min_s"])
    return want


def _wants(job: Path, cfg: dict) -> list:
    try:
        return json.loads((job / "clips_wanted.json").read_text(encoding="utf-8"))[:cfg["quotes"]]
    except (OSError, ValueError, TypeError):
        return []


def _early_sig(job: Path, cfg: dict, wanted: list) -> str:
    """What the early half was made from: the title, the script, the clips wanted and this style's settings."""
    import hashlib
    read = lambda n: (job / n).read_text(encoding="utf-8") if (job / n).exists() else ""
    return hashlib.sha1(json.dumps([read("title.txt"), read("script.txt"), wanted, cfg], sort_keys=True,
                                   ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def reached(mv, style: str) -> bool:
    """Whether after_voice runs for this style at all: its one caller is cinema.after_voice, which returns at once for
    a look without a cinema block (the built-in documentary style has look.soundbites but no look.cinema)."""
    if not (HERE / "cinema.py").exists():
        return False
    try:
        import cinema
        return bool(cinema.settings(mv, style).get("on"))
    except Exception:                                      # noqa: BLE001 - cannot tell: nothing is started early
        return False


def early(mv, job, style: str) -> bool:
    """N8 — start the script-only half of the pass in a background thread (once per job in a process). False: not
    started (switched off, no soundbites in this look, after_voice never reached for this style, nothing wanted, this
    voice already has its clips, or after_voice has begun)."""
    if not _early_on():
        return False
    job = Path(job)
    cfg = settings(mv, style)
    if not cfg["on"] or not reached(mv, style):
        return False
    if cfg.get("asked"):
        return False                     # ASKED: the answers were cut before the script
    wanted = _wants(job, cfg)
    if not wanted and (cfg["broadcast"] or not cfg["montage"]):
        return False
    if (job / "soundbites" / "applied.json").exists():
        return False                     # a re-run: this voice may have its clips already — after_voice decides
    with _EARLY_LOCK:
        was = _EARLY.get(str(job))
        if isinstance(was, threading.Thread) or (isinstance(was, float) and time.time() - was < 6 * 3600):
            return False                 # started already, or after_voice is at work in this folder
        t = threading.Thread(target=_early_run, args=(mv, job, style, cfg, wanted), name="soundbites-early",
                             daemon=True)
        _EARLY[str(job)] = t
    t.start()
    _log(mv, "soundbites: looking for the interview clips while the voice is recorded")
    return True


def _early_run(mv, job: Path, style: str, cfg: dict, wanted: list) -> None:
    """The early half: subject, candidates, the montage cuts and one cut per wanted clip, written to
    soundbites/early.json. Never raises (after_voice does whatever is missing)."""
    t0 = time.time()
    work = job / "soundbites"
    out = {"sig": _early_sig(job, cfg, wanted), "clips": {}}
    parts = []
    try:
        work.mkdir(parents=True, exist_ok=True)
        lang = str(((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("language") or "English")
        subject, aliases, who, vids = "", [], "", []
        if not cfg["broadcast"]:
            subject, aliases = _subject(mv, job)
            out.update(subject=subject, aliases=list(aliases))
            if not subject:
                out["none"] = "no subject in the script"
                return
            who = _who(job, subject)
            out["who"] = who
            vids = _candidates(mv, subject, [w.get("what", "") for w in wanted], work, who)
            if cfg["montage"] and cfg["montage_max"] > 0:
                try:
                    parts = montage(mv, subject, aliases, vids, work, cfg["montage_max"], who)
                    out["parts"] = [[str(x[0]), float(x[1]), str(x[2]), str(x[3]), str(x[4])] for x in parts]
                except Exception as e:                     # noqa: BLE001 - after_voice tries it again
                    out["montage_err"] = f"{type(e).__name__}: {str(e)[:120]}"
        for k, want in enumerate(wanted):
            try:
                got = (broadcast_clip(mv, want, work, cfg["max_s"], k, lang) if cfg["broadcast"]
                       else quote(mv, subject, _with_min(want, cfg), vids, work, cfg["max_s"], k, who))
                out["clips"][str(k)] = [str(got[0]), float(got[1]), str(got[2]), got[3]] if got else None
            except Exception as e:                         # noqa: BLE001 - after_voice tries it again
                out["clips"][str(k)] = {"err": f"{type(e).__name__}: {str(e)[:120]}"}
    except Exception as e:                                 # noqa: BLE001 - after_voice does it all
        out["err"] = f"{type(e).__name__}: {str(e)[:160]}"
    finally:
        out["s"] = round(time.time() - t0, 1)
        try:
            work.mkdir(parents=True, exist_ok=True)
            tmp = work / f"early.json.{os.getpid()}.tmp"
            tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(work / "early.json")
        except OSError:
            pass
        try:
            import youtube
            youtube._event("soundbites_early", job, s=out["s"], parts=len(parts),
                           clips=sum(1 for v in out["clips"].values() if isinstance(v, list)), err=out.get("err", ""))
        except Exception:                                  # noqa: BLE001
            pass


def _early_take(mv, job: Path, cfg: dict, wanted: list):
    """after_voice's side: waits for this job's early() thread, then returns what it found when it was made from this
    very script and want list (also an earlier process's early.json); None: after_voice finds everything now."""
    if not _early_on():
        return None
    with _EARLY_LOCK:
        t = _EARLY.get(str(job))
        _EARLY[str(job)] = time.time()                     # an early() call from now on keeps out of this folder
    if isinstance(t, threading.Thread) and t.is_alive():
        t0 = time.time()
        _log(mv, "soundbites: waiting for the clips found while the voice was recorded...")
        t.join()
        _log(mv, f"  soundbites: ready after {time.time() - t0:.0f} s more")
    try:
        d = json.loads((job / "soundbites" / "early.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("err") or d.get("sig") != _early_sig(job, cfg, wanted):
        return None
    return d


def _early_parts(pre):
    """The montage cuts early() made — None when it has to be made now (not made, or a file is gone)."""
    if not pre or pre.get("montage_err") or "parts" not in pre:
        return None
    parts = []
    for x in pre["parts"]:
        stem = Path(x[0])
        if not (stem.with_suffix(".mp4").exists() and stem.with_suffix(".wav").exists()):
            return None
        parts.append((stem, float(x[1]), x[2], x[3], x[4]))
    return parts


def _early_clip(pre, k: int):
    """The cut early() made for wanted clip k: the (dest, seconds, video, lines) tuple, None when early() found
    nothing for it, False when it has to be found now (not tried, an error, or a file is gone)."""
    if not pre:
        return False
    v = (pre.get("clips") or {}).get(str(k), False)
    if v is None:
        return None
    if not isinstance(v, list) or len(v) < 4:
        return False
    dest = Path(v[0])
    if not (dest.with_suffix(".mp4").exists() and dest.with_suffix(".wav").exists()):
        return False
    return dest, float(v[1]), str(v[2]), v[3]


# ── the whole pass ─────────────────────────────────────────────────────────────
def _subject(mv, job: Path) -> tuple:
    f = job / "soundbites" / "subject.json"
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            return d["subject"], d.get("aliases") or []
        except (OSError, ValueError, KeyError):
            pass
    title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0] if (job / "title.txt").exists() else ""
    script = (job / "script.txt").read_text(encoding="utf-8") if (job / "script.txt").exists() else ""
    with _claude_kind(mv, "soundbites.subject"):
        ans = mv._json_items(SUBJECT_PROMPT.replace("[INSERT TITLE HERE]", title)
                             .replace("[INSERT OPENING HERE]", " ".join(script.split()[:220])), max_tokens=300)
    d = next((x for x in ans if isinstance(x, dict) and x.get("subject")), None)
    if not d:
        return "", []
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return str(d["subject"]), [str(a) for a in (d.get("aliases") or [])]


PRIMARY_PROMPT = """A documentary script titled "{title}". The film may let a PRIMARY SOURCE be heard with its own
sound: the real RECORDED voice of a person at the time of the events (a broadcast address, a speech, a press
conference, a session of the UN) — never a modern presenter, narrator, historian, interviewee or reenactor. Pick up to
{n} moments where the narration introduces such a recording, best first (none if the story has no recorded voice).
For each: "speaker" (the person's name), "what" (their actual words or the topic of the line wanted, 6-20 words),
"lead" (4-10 words copied VERBATIM from the script: the end of the sentence after which the recording plays) and
"search" (a YouTube search that finds the ORIGINAL recording, e.g. "JFK Cuban Missile Crisis address October 22 1962").
SCRIPT:
{script}
Return JSON only: [{{"speaker": "...", "what": "...", "lead": "...", "search": "..."}}]"""


def primary_wanted(mv, job: Path, work: Path, cfg: dict) -> list:
    """XEDIT R6: up to 2 primary-source recordings the script introduces (one Claude call), each with the videos of
    its own search (captions read) — the quote picker and the speaker gate do the rest."""
    title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0] if (job / "title.txt").exists() else ""
    script = (job / "script.txt").read_text(encoding="utf-8") if (job / "script.txt").exists() else ""
    if not script:
        return []
    n = max(1, min(2, int(cfg.get("quotes") or 2)))
    with _claude_kind(mv, "soundbites.primary"):
        ans = mv._json_items(PRIMARY_PROMPT.format(title=title, n=n, script=script[:6000]), max_tokens=600)
    out = []
    work.mkdir(parents=True, exist_ok=True)
    for d in [x for x in ans if isinstance(x, dict) and x.get("speaker") and x.get("lead") and x.get("search")][:n]:
        rows = [v for v in search(str(d["search"])[:100], 6) if 30 <= float(v.get("duration") or 0) <= 3600]
        with ThreadPoolExecutor(max_workers=4) as ex:
            got = list(ex.map(lambda v: words_of(v["id"], work), rows))
        vids = [dict(v, words=w) for v, w in zip(rows, got) if len(w) >= 40]
        _log(mv, f"soundbites: primary source — {d['speaker']}: {str(d.get('what', ''))[:60]!r} after "
                 f"{str(d['lead'])[:40]!r} ({len(vids)} recording(s) with captions)")
        if vids:
            out.append({"speaker": str(d["speaker"]), "what": str(d.get("what") or ""), "lead": str(d["lead"]),
                        "after": str(d["lead"]), "search": str(d["search"]), "_vids": vids})
    return out


SPEAKER_PROMPT = """These {n} frames are from a clip that will play WITH ITS OWN SOUND in a documentary titled "{title}"
about {subject} ({era}). Its source video: "{vtitle}" (channel: {channel}).
Allowed: (a) {subject} themself speaking; or (b) an ERA PRIMARY SOURCE — footage recorded at the time of the events
({era}): the subject's own address, a newsreel of the time and its announcer, an official or witness filmed then, a
crowd / ships / machines filmed then. NOT allowed: a modern TV presenter, a documentary narrator or host, a talk-show
or podcast host, a historian or expert interviewed recently, a reenactor or actor, a modern news studio — unless the
documentary is about that person. Judge the picture (period film / B&W / 4:3 newsreel vs a modern colour studio,
modern graphics) and the source. Also say whether a broadcaster / archive / channel LOGO, watermark or bug (PATHE,
REUTERS, AP, a TV channel mark, a corner logo) or a burned-in name caption / lower third is visible anywhere.
Return JSON only: {{"ok": true|false, "speaker": "who speaks, 4-8 words", "era": "year or decade the footage was
filmed", "logo": true|false, "caption": true|false, "why": "short"}}"""


def _speaker_ok(mv, job: Path, subject: str, vid: str, dest: Path, vids=None) -> bool:
    """XEDIT R5 gate for a clip with its own sound (Cuba v4 opened on a modern presenter saying "John F Kennedy was
    famous for…" and a soundup carried the PATHE bug): Claude looks at three frames + the source's title / channel —
    the subject or an era primary source only, no logo, no burned-in caption. Without vision: refused (an unchecked
    stranger never opens a film)."""
    import tempfile
    mp4 = Path(str(dest)).with_suffix(".mp4")
    meta = next((v for v in (vids or []) if isinstance(v, dict) and v.get("id") == vid), {}) or {}
    try:
        title = (Path(job) / "title.txt").read_text(encoding="utf-8").strip()
    except OSError:
        title = ""
    try:
        script = (Path(job) / "script.txt").read_text(encoding="utf-8")[:4000]
    except OSError:
        script = ""
    years = sorted({int(y) for y in re.findall(r"\b(1[89]\d\d|20[0-4]\d)\b", f"{title} {script}")})
    era = f"{years[0]}" + (f"-{years[-1]}" if years and years[-1] != years[0] else "") if years else "the events"
    if not hasattr(mv, "claude_vision"):
        _log(mv, f"  soundbites: {vid} refused — no vision to check who speaks")
        return False
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(mp4)], capture_output=True, text=True, timeout=30).stdout.strip() or 0)
        with tempfile.TemporaryDirectory(prefix="sbgate_") as td:
            files = []
            for k, f in enumerate((0.2, 0.5, 0.8)):
                out = Path(td) / f"f{k}.jpg"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{dur * f:.2f}", "-i", str(mp4), "-frames:v", "1",
                                "-vf", "scale=960:-2", str(out)], capture_output=True, timeout=60)
                if out.exists():
                    files.append(out)
            if not files:
                return False
            prompt = SPEAKER_PROMPT.format(n=len(files), title=title[:120], subject=subject or "its subject", era=era,
                                           vtitle=str(meta.get("title") or "?")[:120],
                                           channel=str(meta.get("channel") or "?")[:60])
            from xedit import vision as _V          # XEDIT R7: downscaled, cached, the cheap model
            raw = _V.look(mv, prompt, files, kind="soundbites.speaker", max_tokens=300)
        m = re.search(r"\{.*\}", str(raw or ""), re.S)
        d = json.loads(m.group(0)) if m else {}
    except Exception as e:                                       # noqa: BLE001 - unchecked = refused
        _log(mv, f"  soundbites: {vid} refused — the speaker check failed ({type(e).__name__})")
        return False
    ok = bool(d.get("ok")) and not d.get("logo") and not d.get("caption")
    _log(mv, f"  soundbites: {vid} {'kept' if ok else 'REFUSED'} — {str(d.get('speaker') or '?')[:50]}, "
             f"{str(d.get('era') or '?')[:20]}" + (", logo" if d.get("logo") else "") + (", caption" if d.get("caption") else "")
             + f" ({str(d.get('why') or '')[:80]})")
    return ok


def after_voice(mv, job: Path, mp3: Path, srt: Path, style: str) -> bool:
    """Interview clips and the name montage cut into the voice. Returns True when the voice was changed."""
    import cinema
    cfg = settings(mv, style)
    if not cfg["on"]:
        return False
    work = job / "soundbites"
    done = work / "applied.json"
    sig = f"{mp3.stat().st_size}:{int(mp3.stat().st_mtime)}"
    if done.exists():
        try:
            if json.loads(done.read_text(encoding="utf-8")).get("sig") == sig:
                return False
        except (OSError, ValueError):
            pass
    wanted = []
    if (job / "clips_wanted.json").exists():
        try:
            wanted = json.loads((job / "clips_wanted.json").read_text(encoding="utf-8"))[:cfg["quotes"]]
        except (OSError, ValueError):
            wanted = []
    broadcast = cfg["broadcast"]
    if not wanted and cfg.get("speaker_gate") and not broadcast:
        # XEDIT R6: no montage, but the film's PRIMARY SOURCES are heard — the real recorded voices of the time
        # (JFK's own 22 Oct 1962 address, the UN exchange), each through the speaker gate, captioned
        try:
            wanted = primary_wanted(mv, job, work, cfg)
        except Exception as e:                                # noqa: BLE001 - the film without them
            _log(mv, f"soundbites: primary sources skipped — {type(e).__name__}: {str(e)[:120]}")
            wanted = []
    if not wanted and (broadcast or not cfg["montage"]):
        return False
    lang = str(((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("language") or "English")
    pre = _early_take(mv, job, cfg, wanted)      # N8: what early() found while the voice was recorded (None: now)
    if broadcast:
        subject, aliases, who, vids = "", [], "", []
        work.mkdir(parents=True, exist_ok=True)
        _log(mv, f"soundbites: looking for {len(wanted)} broadcast moment(s) that play with their own sound...")
    else:
        subject, aliases = (str(pre.get("subject") or ""), list(pre.get("aliases") or [])) if pre else _subject(mv, job)
        if not subject:
            _log(mv, "soundbites: no subject found in the script — no clips")
            return False
        work.mkdir(parents=True, exist_ok=True)
        _log(mv, f"soundbites: {'placing' if pre else 'looking for'} {subject!r} on camera ({len(wanted)} clip(s) wanted"
                 f"{', and a name montage' if cfg['montage'] else ''})...")
        who = str(pre.get("who") or "") if pre else _who(job, subject)
        who = who or _who(job, subject)
        # (early() found the videos already: they are read again only for a cut it could not make)
        vids = [] if cfg.get("asked") else None if pre else _candidates(mv, subject, [w.get("what", "") for w in wanted], work, who)
    the_vids = lambda: vids if vids is not None else _candidates(mv, subject, [w.get("what", "") for w in wanted],
                                                                  work, who)
    rows, cuts = [], []
    if cfg["montage"] and cfg["montage_max"] > 0 and not broadcast:
        try:
            parts = _early_parts(pre)
            if parts is None:
                vids = the_vids()
                parts = montage(mv, subject, aliases, vids, work, cfg["montage_max"], who)
            if len(parts) >= 2:
                dest = work / "montage"
                total = _join_montage(parts, dest, subject)
                # the sentences said in the montage, as lines the captions can quote
                lines, t_acc = [], 0.0
                for p_, d_, _v, _t, text in parts:
                    if len(text.split()) >= 4:
                        lines.append([round(t_acc + 0.1, 3), round(t_acc + d_ - 0.15, 3), text])
                    t_acc += d_
                rows.append({"kind": "montage", "t": 0.0, "dur": round(total, 3), "mp4": str(dest.with_suffix(".mp4")),
                             "wav": str(dest.with_suffix(".wav")), "videos": [p[2] for p in parts], "lines": lines})
                cuts.append((0.0, total + 0.5))
                # a hit on the first frame and on every cut; the riser climbs into the last cut and lands as the name does
                starts = [round(sum(d for _, d, _, _, _ in parts[:i]), 3) for i in range(len(parts))]
                marks = [[0.0, "hit_file", -3.0]] + [[st, "hit", -6.0] for st in starts[1:]]
                marks += [[max(0.0, starts[-1] - 0.2), "riser_file", -5.0], [round(starts[-1] + 0.15, 3), "hit_file", -2.0]]
                dest.with_suffix(".sfx.json").write_text(json.dumps(marks), encoding="utf-8")
        except Exception as e:                                # noqa: BLE001
            _log(mv, f"  soundbites: no montage — {type(e).__name__}: {str(e)[:120]}")
    heard_f = job / "words_heard.json"
    heard = [list(x) for x in json.loads(heard_f.read_text(encoding="utf-8"))] if heard_f.exists() else []
    pos = 0
    for k, want in enumerate(wanted):
        try:
            got = (__import__("asked").take(mv, job, want) if cfg.get("asked")
                   else _early_clip(pre, k) if not want.get("speaker") else False)
            if got is False:
                if want.get("speaker"):                         # XEDIT R6: a primary source — its own speaker and
                    got = quote(mv, want["speaker"], want, want.get("_vids") or [], work,   # its own search
                                cfg["max_s"], k, want["speaker"])
                else:
                    if not broadcast:
                        vids = the_vids()
                    got = (broadcast_clip(mv, want, work, cfg["max_s"], k, lang) if broadcast
                           else quote(mv, subject, _with_min(want, cfg), vids, work, cfg["max_s"], k, who))
        except Exception as e:                                # noqa: BLE001
            _log(mv, f"  soundbites: clip {k} skipped — {type(e).__name__}: {str(e)[:120]}")
            got = None
        if not got:
            _log(mv, f"  soundbites: nothing on camera for {want.get('what', '')!r}")
            continue
        dest, dur, vid, lines = got
        if cfg.get("speaker_gate") and not _speaker_ok(mv, job, want.get("speaker") or subject, vid, dest,
                                                       want.get("_vids") or vids):
            continue
        if want.get("first"):
            # the script opens on the clip (an intro of the person speaking): it plays before the narrator's first word
            pos = 0
            rows.append({"kind": "quote", "t": 0.0, "dur": round(dur, 3), "mp4": str(dest.with_suffix(".mp4")),
                         "wav": str(dest.with_suffix(".wav")), "video": vid, "what": want.get("what", ""), "lines": lines})
            cuts.append((0.0, dur + 0.3))
            dest.with_suffix(".sfx.json").write_text(json.dumps([]), encoding="utf-8")
            continue
        at = cinema._lead_in_captions(mv, job, srt, want.get("lead", ""), 0.0)
        i = cinema._heard_at(heard, at, pos) if at is not None and heard else -1
        if i <= 0 and heard:
            i = cinema._find_lead(heard, want.get("lead", ""), pos)
        if i <= 0:
            _log(mv, f"  soundbites: clip {k} has no place in the voice ({want.get('lead', '')[:40]!r})")
            continue
        cut_at = cinema._cut_between(heard, i)
        # a clip written right before a chapter heading lands inside the chapter's own pause: it goes in front of the
        # chapter instead, and the chapter (card and all) moves after it
        try:
            for ch in json.loads((job / "chapters.json").read_text(encoding="utf-8")):
                if ch.get("t") is not None and float(ch["t"]) - 0.3 <= cut_at <= float(ch["t"]) + float(ch.get("pause") or 1.6) + 0.3:
                    cut_at = float(ch["t"])
        except (OSError, ValueError):
            pass
        pos = i + 1
        rows.append({"kind": "quote", "t": cut_at, "dur": round(dur, 3), "mp4": str(dest.with_suffix(".mp4")),
                     "wav": str(dest.with_suffix(".wav")), "video": vid, "what": want.get("what", ""), "lines": lines})
        cuts.append((cut_at, dur + 0.3))
        dest.with_suffix(".sfx.json").write_text(json.dumps([[0.0, "static", -14.0]]), encoding="utf-8")
    if not rows and not (cfg.get("speaker_gate") and cfg["soundups"] > 0):
        done.write_text(json.dumps({"sig": sig, "rows": []}), encoding="utf-8")
        return False
    if cfg["soundups"] > 0 and not broadcast:
        # the hook breathes: after a sentence of narration a clip plays with its own sound, then the next sentence
        try:
            got = soundups(mv, subject, job, srt, work, cfg["soundups"], who)
            ends = _sentence_ends(mv, srt, 4.0, 58.0)
            busy = [(a, a + d) for a, d in cuts]
            placed_at = []
            for dest, dur, vid, why in got:
                if cfg.get("speaker_gate") and not _speaker_ok(mv, job, subject, vid, dest, vids):
                    continue
                spot = next((e for e in ends if all(e + dur + 0.5 < a or e - 0.5 > b for a, b in busy)
                             and all(abs(e - q) > 9.0 for q in placed_at)), None)
                if spot is None:
                    continue
                placed_at.append(spot)
                busy.append((spot, spot + dur + 0.3))
                rows.append({"kind": "soundup", "t": round(spot, 3), "dur": round(dur, 3), "mp4": str(dest.with_suffix(".mp4")),
                             "wav": str(dest.with_suffix(".wav")), "video": vid, "what": why,
                             "lines": heard_lines(dest.with_suffix(".wav")) if cfg.get("speaker_gate") else [],
                             "gain_db": -2.0})
                cuts.append((spot, dur + 0.3))
                dest.with_suffix(".sfx.json").write_text(json.dumps([[0.0, "whoosh", -10.0], [max(0.0, dur - 0.05), "hit_file", -6.0]]), encoding="utf-8")
                _log(mv, f"  soundbites: sound-up {_stamp(spot)} — {vid} {dur:.1f} s: {why[:70]}")
            if got and not placed_at:
                _log(mv, "  soundbites: sound-ups found but no sentence end free for them in the hook")
        except Exception as e:                             # noqa: BLE001 - an extra, never the video
            _log(mv, f"  soundbites: sound-ups skipped — {type(e).__name__}: {str(e)[:120]}")
    if not rows:                                  # (XEDIT: no quote and no sound-up passed the speaker gate)
        done.write_text(json.dumps({"sig": sig, "rows": []}), encoding="utf-8")
        return False
    cinema.apply_pauses(job, mp3, srt, cuts)
    if cfg.get("speaker_gate"):                   # XEDIT: the voice pace must not cut these pauses out on a re-run
        try:
            from xedit import pace as _xp
            pm = job / "audio.paced.json"
            d = json.loads(pm.read_text(encoding="utf-8")) if pm.exists() else {}
            d["md5"] = _xp._md5(mp3)
            d["soundbite_pauses"] = len(cuts)
            pm.write_text(json.dumps(d, indent=1), encoding="utf-8")
        except Exception:                         # noqa: BLE001
            pass
    # the chapter pauses were cut into this same voice: their record follows the new file, or a second run
    # would cut them in again
    ca = job / "chapters_applied.json"
    if ca.exists():
        try:
            d = json.loads(ca.read_text(encoding="utf-8"))
            d["sig"] = f"{mp3.stat().st_size}:{int(mp3.stat().st_mtime)}"
            ca.write_text(json.dumps(d), encoding="utf-8")
        except (OSError, ValueError):
            pass
    # where each clip lands once the pauses before it have moved the voice
    for r in rows:
        r["t"] = round(float(r["t"]) + sum(p for c, p in cuts if c < float(r["t"]) - 1e-6), 3)
    rows.sort(key=lambda r: r["t"])
    if cfg.get("asked"):                          # ASKED: the speaker's name and role on each answer
        import asked
        asked.tag_rows(job, rows)
    (job / "soundbites.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    done.write_text(json.dumps({"sig": f"{mp3.stat().st_size}:{int(mp3.stat().st_mtime)}", "rows": rows}), encoding="utf-8")
    _log(mv, f"soundbites: {len(rows)} clip(s) cut into the voice — " +
         ", ".join(f"{r['kind']} {_stamp(r['t'])} ({r['dur']:.1f} s)" for r in rows))
    return True


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["find"]:
        # python soundbites.py find "Spencer Haywood"  -> which videos have word-timed captions, and where they say the name
        class _MV:
            log = print
        work = Path(tempfile.mkdtemp(prefix="bites_"))
        name = " ".join(sys.argv[2:])
        vids = _candidates(_MV, name, [], work)
        for v in vids:
            hits = _name_hits(v["words"], [[_norm(w) for w in name.split()]])
            print(f"  {v['id']}  {v['title'][:60]!r}  {len(v['words'])} words, name said {len(hits)}x"
                  + (f" (first at {_stamp(hits[0][0])})" if hits else ""))
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(__doc__)
