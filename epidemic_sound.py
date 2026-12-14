#!/usr/bin/env python3
"""epidemic_sound.py — a video's own sound design from Epidemic Sound.

Two things, both from your own Epidemic Sound account (EPIDEMIC_API_KEY — the licence is yours, and what it
downloads is for your videos only):

    sound effects   a fresh kit for the cues the edit already places (whoosh, hit, riser, paper, shutter…), found
                    by search, measured, trimmed onto their attack and levelled. One kit per channel per day, so
                    every video of a batch shares the same sound palette, the way a real show does.
    music           one track per chapter, chosen by the chapter's mood and cut by Epidemic's own editor to the
                    chapter's exact length with a natural ending, crossfaded into one bed under the narration.

Every channel uses it by default once EPIDEMIC_API_KEY is set (default_settings: a track per chapter by its mood,
short search phrases, and the effects kit). A channel names its own phrases in look.sound.epidemic, e.g.

    "epidemic": {"music": {"dramatic": "dark cinematic", "quiet": "melancholic piano",
                           "inspiring": "hopeful cinematic", "": "reflective documentary"},
                 "sfx_flavor": "cinematic documentary", "avoid": ["comedy", "trap", "edm"]}

— or keeps its own music with "epidemic": false. Off for a video: untick Options → Sound design; off everywhere:
EPIDEMIC=0 in .env. Without a key nothing here runs. Keep the phrases short (two or three words: "space wonder"):
a long sentence has found nothing before, and then the video had no Epidemic music.

Nothing here can fail a video: every error is logged and sfx.py falls back to the sound it always had.

    prepare_sfx(style, look, job, log)       — sound effects into job/sound/sfx/ (run it once the job exists)
    ensure_music(job, look, total, log)      — music plan + edited tracks into job/sound/music/ (at the final mix,
                                               when the chapters sit on their final times); returns the bed file
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MCP_URL = "https://www.epidemicsound.com/a/mcp-service/mcp"
SR = 48000
UA = {"User-Agent": "Mozilla/5.0 (Frontier)"}

# the cues the edit places (sfx.cues / kit sound marks) that a recording can replace; instrument voices such as the
# 808 kit stay synthesised. role: (search phrases, min s, max s, kind)
SFX_ROLES = {
    "whoosh":     (["fast cinematic whoosh transition", "short air whoosh swish"], 0.35, 2.2, "whoosh"),
    "whoosh_out": (["soft whoosh away gentle", "subtle swoosh out airy"], 0.35, 2.0, "whoosh"),
    "hit":        (["deep cinematic impact hit", "low boom hit documentary"], 0.8, 5.0, "hit"),
    "riser":      (["cinematic tension riser short", "suspense swell riser"], 1.2, 4.5, "riser"),
    "sting":      (["dramatic short orchestral sting", "suspense stinger hit"], 0.6, 3.5, "hit"),
    "tap":        (["soft wooden tap click", "subtle tick tap"], 0.04, 0.7, "tick"),
    "click":      (["mechanical switch click", "small mechanical click"], 0.04, 0.7, "tick"),
    "typekey":    (["single typewriter key strike", "typewriter key hit"], 0.04, 0.6, "tick"),
    "shutter":    (["vintage camera shutter click", "film camera shutter"], 0.08, 1.2, "tick"),
    "paper":      (["newspaper page turn rustle", "paper sheet slide swipe"], 0.25, 2.0, "whoosh"),
    "ping":       (["soft bell ping notification", "gentle chime ping"], 0.25, 3.0, "hit"),
    "pop":        (["soft pop ui", "small bubble pop"], 0.04, 0.7, "tick"),
    "static":     (["tv static burst short", "radio static noise burst"], 0.25, 1.8, "whoosh"),
    "tape":       (["tape stop rewind short", "cassette tape rewind"], 0.35, 2.5, "whoosh"),
    "cash":       (["cash register ding", "old cash register bell"], 0.25, 2.0, "hit"),
    "crackle":    (["film projector crackle", "old film crackle noise"], 1.5, 6.0, "bed"),
    "hum":        (["low electrical hum", "tube amplifier hum"], 1.5, 6.0, "bed"),
    "crowd":      (["large crowd cheering", "stadium crowd applause"], 2.0, 10.0, "bed"),
}
KEEP_PER_ROLE = 3
MOOD_DEFAULT = {"dramatic": "dark cinematic documentary tension", "quiet": "melancholic ambient piano documentary",
                "inspiring": "hopeful emotional cinematic documentary", "": "cinematic documentary underscore"}
SECTION_MAX_S = 285.0            # Epidemic edits a recording to at most 300 s
SECTION_MIN_S = 25.0
XFADE_S = 1.5
# the sound design of a channel whose style names none (Robin, 2026-10-05: Epidemic by default for everyone with a key,
# off only when they say so). Short phrases, each checked live to find recordings: dramatic / quiet / inspiring are
# the chapter moods most scripts write, "" is the neutral bed (and every chapter's, on a channel without moods)
DEFAULT_MUSIC = {"dramatic": "dark cinematic", "quiet": "melancholic piano", "inspiring": "hopeful cinematic",
                 "": "reflective documentary"}
MOOD_PHRASES = {"tension": "suspense tension", "suspense": "suspense tension", "dark": "dark cinematic",
                "eerie": "eerie drone", "drone": "dark drone", "mystery": "mysterious documentary",
                "mysterious": "mysterious documentary", "pulse": "suspense pulses", "wonder": "cinematic wonder",
                "epic": "epic orchestral", "action": "action percussion", "adventure": "adventure orchestral",
                "hopeful": "hopeful cinematic", "triumph": "triumphant orchestral", "finale": "uplifting orchestral",
                "closing": "hopeful cinematic", "sad": "sad piano", "ambient": "cinematic ambient",
                "calm": "cinematic ambient", "reflective": "reflective documentary"}
DEFAULT_SKIP = ("whoosh", "whoosh_out")   # stay synthesised: their peak lands on the cut (a recording's key is its start)
_VOCAL_WORDS = {"vocal", "vocals", "no vocals"}   # never an avoid word: nearly every instrumental is tagged "no vocals"
_STOP_WORDS = {"a", "an", "the", "of", "for", "and", "or", "to", "in", "on", "with", "about", "at", "by", "from"}


def available() -> bool:
    """An Epidemic key is set and EPIDEMIC=0 (off / false / no) does not switch it off."""
    if str(os.environ.get("EPIDEMIC") or "").strip().lower() in ("0", "off", "false", "no"):
        return False
    return bool((os.environ.get("EPIDEMIC_API_KEY") or "").strip())


def settings(look: dict) -> dict:
    """The channel's look.sound.epidemic. A channel that does not mention it takes default_settings() whenever a key
    is set; {} (Frontier's own sounds) without a key, with EPIDEMIC=0, or when the channel says "epidemic": false."""
    snd = (look or {}).get("sound") if isinstance(look, dict) else None
    cfg = snd.get("epidemic") if isinstance(snd, dict) else None
    if cfg is None:
        return default_settings(look) if available() else {}
    return dict(cfg) if isinstance(cfg, dict) else (default_settings(look) if cfg else {})


def default_settings(look: dict = None) -> dict:
    """The default for a channel that names no Epidemic phrases: a track per chapter by the chapter's mood (the
    moods above; on a channel without chapter moods every chapter reads "dramatic", so that one is the neutral bed
    too — a different track per chapter all the same), and the effects kit with the whooshes kept synthesised."""
    snd = (look or {}).get("sound") if isinstance(look, dict) else None
    music = dict(MOOD_PHRASES)
    music.update(DEFAULT_MUSIC)
    if not (isinstance(snd, dict) and snd.get("moods")):
        music["dramatic"] = DEFAULT_MUSIC[""]
    return {"music": music, "sfx": True, "skip": list(DEFAULT_SKIP), "default": True}


def _short_forms(phrase: str) -> list:
    """The phrase, then shorter forms of it (its first two words, its last two, its first) — tried in turn when a
    search finds nothing, because a long sentence can come back empty where two of its words find the shelf."""
    full = " ".join(str(phrase or "").split())
    words = [w for w in full.split() if w.lower() not in _STOP_WORDS] or full.split()
    out = [full]
    for part in (words[:2], words[-2:], words[:1]):
        s = " ".join(part)
        if s and s not in out:
            out.append(s)
    return out


# ── the MCP connection ───────────────────────────────────────────────────────────────────────────────────────────
class _MCP:
    """Epidemic Sound's MCP server over streamable HTTP: initialize once, then tools/call."""

    def __init__(self):
        self.key = (os.environ.get("EPIDEMIC_API_KEY") or "").strip()
        self.sid, self.n = None, 0
        self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "frontier", "version": "5"}})
        self._rpc("notifications/initialized", notify=True)

    def _rpc(self, method, params=None, notify=False):
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notify:
            self.n += 1
            body["id"] = self.n
        h = {"Authorization": "Bearer " + self.key, "Content-Type": "application/json",
             "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(MCP_URL, data=json.dumps(body).encode(), headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=120) as r:
            self.sid = r.headers.get("Mcp-Session-Id") or self.sid
            raw = r.read().decode("utf-8", "replace")
            ctype = r.headers.get("Content-Type", "")
        if notify or not raw.strip():
            return None
        if "text/event-stream" in ctype:
            msgs = [json.loads(ln[5:].strip()) for ln in raw.splitlines() if ln.startswith("data:") and ln[5:].strip()]
            for m in msgs:
                if m.get("id") == body.get("id"):
                    return m
            return msgs[-1] if msgs else None
        return json.loads(raw)

    def call(self, tool: str, args: dict, tries: int = 3) -> dict:
        """The tool's `data` object. Transient failures are retried; a tool error raises."""
        last = ""
        for k in range(tries):
            try:
                r = self._rpc("tools/call", {"name": tool, "arguments": args}) or {}
                res = r.get("result") or {}
                txt = ((res.get("content") or [{}])[0]).get("text", "")
                if res.get("isError"):
                    last = txt[:240]
                else:
                    data = (json.loads(txt) if txt else {}).get("data")
                    if data:
                        return data
                    last = txt[:240] or "empty result"
            except Exception as e:                      # noqa: BLE001 - network blips are retried
                last = f"{type(e).__name__}: {str(e)[:200]}"
            time.sleep(2 + 3 * k)
        raise RuntimeError(f"epidemic {tool}: {last}")


def _fetch(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r, tmp.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(dest)
    return dest


def _decode(path: Path, channels: int = 2) -> np.ndarray:
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", str(channels), "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    x = np.frombuffer(p.stdout[: len(p.stdout) // (4 * channels) * (4 * channels)], np.float32)
    return x.reshape(-1, channels).copy()


def _write_wav(path: Path, x: np.ndarray) -> None:
    import wave
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


# ── sound effects ────────────────────────────────────────────────────────────────────────────────────────────────
def _shape(x: np.ndarray, kind: str, dmax: float):
    """Trimmed onto its attack (≤10 ms before it), cut to dmax, peak at -3 dBFS, tail faded. None if unusable."""
    if len(x) < SR // 25:
        return None
    mono = np.abs(x).max(axis=1)
    peak = float(mono.max())
    if peak < 1e-4:
        return None
    if kind in ("whoosh", "riser", "bed"):
        above = np.where(mono > peak * 0.02)[0]                  # these swell in: keep the swell, drop dead air only
    else:
        above = np.where(mono > peak * 0.05)[0]                  # -26 dB of peak: the attack
    if not len(above):
        return None
    a = max(0, int(above[0]) - int(0.010 * SR))
    b = min(len(x), a + int(dmax * SR))
    tail = np.where(mono[a:b] > peak * 0.003)[0]
    if len(tail):
        b = min(b, a + int(tail[-1]) + int(0.05 * SR))
    y = x[a:b].copy()
    if len(y) < SR // 25:
        return None
    if kind == "tick" and np.argmax(np.abs(y).max(axis=1)) > int(0.08 * SR):
        return None                                              # a click whose hit comes late lands late
    y *= (10 ** (-3 / 20)) / (np.abs(y).max() + 1e-9)
    k = min(len(y), int(0.012 * SR))
    y[-k:] *= np.linspace(1, 0, k)[:, None]
    if kind == "bed":
        k2 = min(len(y) // 4, int(0.25 * SR))
        y[:k2] *= np.linspace(0, 1, k2)[:, None]
    return y


def _kit_dir(style: str, look: dict = None) -> Path:
    import sys
    v2 = look is not None and _sfx_v2(look)
    root = None
    for name in ("__main__", "make_video"):             # the running engine (make_video is __main__ in a render;
        m = sys.modules.get(name)                       # importing it again would load a second copy of it)
        if m is not None and getattr(m, "OUTPUT_ROOT", None) and hasattr(m, "STYLE_INFO"):
            root = Path(m.OUTPUT_ROOT)
            break
    if root is None:
        try:
            import make_video as mv
            root = Path(mv.OUTPUT_ROOT)
        except Exception:                               # noqa: BLE001
            root = HERE / "output"
    if v2:                                              # autostyle v2: one kit per look (its flavour), per day
        return root / style / "_work" / "_epidemic" / f"sfx_{datetime.date.today():%Y%m%d}_{look_hash(look, 'sfx')}"
    return root / style / "_work" / "_epidemic" / f"sfx_{datetime.date.today():%Y%m%d}"


def build_kit(style: str, look: dict, log=print, budget_s: float = None) -> Path:
    """This channel's effects for today, found once and reused by every video of the batch. The channel's "skip"
    roles stay synthesised; with budget_s the roles still left when it runs out stay synthesised too."""
    cfg = settings(look)
    kit = _kit_dir(style)
    done = kit / "kit.json"
    if done.exists():
        return kit
    flavor = str(cfg.get("sfx_flavor") or "").strip()
    extra_terms = cfg.get("sfx_terms") or {}
    skip = {str(r) for r in cfg.get("skip") or []}
    mcp = _MCP()                                        # before the folder: a refused key leaves no empty kit behind
    kit.mkdir(parents=True, exist_ok=True)
    index, tmp = {}, Path(tempfile.mkdtemp(prefix="episfx_"))
    deadline = time.time() + float(budget_s) if budget_s else None
    try:
        for role, (terms, dmin, dmax, kind) in SFX_ROLES.items():
            if role in skip:
                continue
            if deadline is not None and time.time() > deadline:
                log(f"    epidemic: kit time budget used — '{role}' and the roles after it stay synthesised")
                break
            phrases = list(extra_terms.get(role) or []) + [f"{t} {flavor}".strip() for t in terms[:1]] + list(terms)
            seen, got = set(), []
            for ph in phrases:
                if len(got) >= KEEP_PER_ROLE:
                    break
                try:
                    data = mcp.call("SearchSoundEffects", {"query": {"term": ph}, "first": 12,
                                                          "filter": {"duration": {"min": int(dmin * 1000),
                                                                                  "max": int(dmax * 3000)}}})
                except RuntimeError as e:
                    log(f"    epidemic: {role} search failed — {str(e)[:90]}")
                    continue
                for node in (data.get("soundEffects") or {}).get("nodes") or []:
                    se = node.get("soundEffect") or node
                    sid = se.get("id")
                    title = str(se.get("title") or "")
                    if not sid or sid in seen or re.search(r"cartoon|comic|funny|kids|game over|8.?bit", title, re.I):
                        continue
                    seen.add(sid)
                    try:
                        dl = mcp.call("DownloadSoundEffect", {"id": sid, "options": {"fileType": "WAV"}})
                        url = (dl.get("soundEffectDownload") or next(iter(dl.values())))["assetUrl"]
                        src = _fetch(url, tmp / f"{sid}.wav")
                        y = _shape(_decode(src), kind, dmax)
                    except Exception as e:              # noqa: BLE001 - try the next one
                        log(f"    epidemic: {role} '{title[:40]}' skipped — {str(e)[:80]}")
                        continue
                    if y is None or len(y) < dmin * SR * 0.5:
                        continue
                    n = len(got) + 1
                    _write_wav(kit / f"{role}_{n}.wav", y)
                    got.append({"file": f"{role}_{n}.wav", "id": sid, "title": title, "seconds": round(len(y) / SR, 2)})
                    if len(got) >= KEEP_PER_ROLE:
                        break
            index[role] = got
            log(f"    epidemic: {role:<10} {len(got)} effect(s)" + (f" — {got[0]['title'][:44]}" if got else ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not sum(len(v) for v in index.values()):         # no kit of the day that holds no sound: the next video retries
        try:
            kit.rmdir()
        except OSError:
            pass
        raise RuntimeError("no effects found")
    done.write_text(json.dumps({"style": style, "made": time.strftime("%Y-%m-%d %H:%M"), "roles": index},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    return kit


def prepare_sfx(style: str, look: dict, job: Path, log=print, budget_s: float = None) -> int:
    """Copy the channel's kit of the day into job/sound/sfx/. Returns how many effects the job now has."""
    if not available() or not settings(look):
        return 0
    if _sfx_v2(look):                                   # an autostyle v2 look: its own kit (see the v2 block)
        return _prepare_sfx_v2(style, look, job, log)
    if not (_kit_dir(style) / "kit.json").exists():     # nothing cached today: a free check that Epidemic answers first
        ok, why = preflight()
        if not ok:
            log(f"  epidemic: no sound-effect kit — Epidemic Sound is not answering ({why}); synthesised effects")
            return 0
    try:
        kit = build_kit(style, look, log, budget_s=budget_s)
    except Exception as e:                              # noqa: BLE001 - the stock sounds stay
        log(f"  epidemic: no sound-effect kit — {type(e).__name__}: {str(e)[:120]}")
        return 0
    dest = job / "sound" / "sfx"
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in kit.glob("*.wav"):
        if f.name.startswith("."):                      # an exFAT drive's AppleDouble twin, not a sound
            continue
        shutil.copy2(f, dest / f.name)
        n += 1
    shutil.copy2(kit / "kit.json", dest / "kit.json")
    log(f"  epidemic: {n} sound effects for this video (kit {kit.name})")
    return n


# ── music ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _sections(job: Path, total: float) -> list:
    """[(t0, t1, mood, title)] — the chapters on their final times, long ones split at a sentence start."""
    chapters = []
    try:
        chapters = [c for c in json.loads((job / "chapters.json").read_text(encoding="utf-8")) if c.get("t") is not None]
    except (OSError, ValueError):
        pass
    starts = sorted({0.0} | {round(float(c["t"]), 2) for c in chapters if 0 < float(c["t"]) < total - SECTION_MIN_S})
    mood_at = {round(float(c["t"]), 2): str(c.get("mood") or "") for c in chapters}
    title_at = {round(float(c["t"]), 2): str(c.get("title") or "") for c in chapters}
    first_mood = str((chapters[0].get("mood") if chapters else "") or "dramatic")
    # the script's own "[[mood: x]]" lines, placed on the voice (moods.json): one at the very top sets the opening's
    # music, one inside a chapter turns the music there
    try:
        turns = json.loads((job / "moods.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        turns = []
    for r in turns if isinstance(turns, list) else []:
        try:
            t, m = round(float(r.get("t")), 2), str(r.get("mood") or "")
        except (TypeError, ValueError, AttributeError):
            continue
        if not m:
            continue
        if t < SECTION_MIN_S and all(s <= 0 or s > t for s in starts):
            mood_at[0.0] = m
        elif t < total - SECTION_MIN_S and all(abs(t - s) >= SECTION_MIN_S for s in starts):
            starts = sorted(starts + [t])
            mood_at[t] = m
    # sentence starts on the voice's own clock, to split a long chapter where a sentence begins
    cuts = []
    try:
        words = json.loads((job / "words_heard.json").read_text(encoding="utf-8"))
        prev = ""
        for w in words:
            text, t = (str(w[0]), float(w[1])) if isinstance(w, (list, tuple)) else (str(w.get("w")), float(w.get("s")))
            if prev.rstrip().endswith((".", "!", "?", "…")):
                cuts.append(t)
            prev = text
    except (OSError, ValueError, TypeError, IndexError):
        pass
    out = []
    bounds = starts + [total]
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        mood = mood_at.get(round(a, 2), first_mood if i == 0 else "") or (out[-1][2] if out else first_mood)
        title = title_at.get(round(a, 2), "Intro" if i == 0 else "")
        pieces = max(1, int(np.ceil((b - a) / SECTION_MAX_S)))
        edges = [a]
        for k in range(1, pieces):
            want = a + (b - a) * k / pieces
            near = [c for c in cuts if edges[-1] + SECTION_MIN_S < c < b - SECTION_MIN_S]
            edges.append(min(near, key=lambda c: abs(c - want)) if near else want)
        edges.append(b)
        for k in range(len(edges) - 1):
            out.append([edges[k], edges[k + 1], mood, title])
    merged = []
    for s in out:                                       # a sliver of music is worse than a longer piece
        if merged and s[1] - s[0] < SECTION_MIN_S and merged[-1][1] - merged[-1][0] + (s[1] - s[0]) <= SECTION_MAX_S:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    return [tuple(s) for s in merged]


def _pick(mcp: _MCP, phrase: str, need_s: float, avoid: set, salt: int, bad_words: list) -> dict:
    """The best recording for one section: no vocals, long enough to edit, not used yet in this video. A phrase that
    finds nothing is tried again shorter ("dark cinematic documentary tension" -> "dark cinematic")."""
    bad_words = [w for w in bad_words if str(w).strip().lower() not in _VOCAL_WORDS]   # "no vocals" is on them all
    for term in _short_forms(phrase):
        data = mcp.call("SearchRecordings", {"query": {"term": term}, "first": 25,
                                             "filter": {"vocals": False,
                                                        "duration": {"min": int(min(need_s, 150) * 1000)}}})
        cands = []
        for node in (data.get("recordings") or {}).get("nodes") or []:
            r = node.get("recording") or node
            if not r.get("id") or r["id"] in avoid:
                continue
            tags = " ".join(t.get("displayName", "") for t in r.get("tags") or []).lower()
            if any(w in tags or w in str(r.get("title", "")).lower() for w in bad_words):
                continue
            cands.append(r)
        if cands:
            # the top of the list is the best match; the job's own salt spreads a batch over the next few
            return cands[salt % min(4, len(cands))]
    raise RuntimeError(f"no recording for '{phrase}'")


def _edit(mcp: _MCP, rec_id: str, ms: int, dest: Path) -> Path:
    data = mcp.call("EditRecording", {"id": rec_id, "input": {"targetDurationMs": int(ms), "forceDuration": True,
                                                                "downloadAudioFormat": "MP3", "skipStems": True,
                                                                "maxResults": 1}})
    job_id = (data.get("recordingEdit") or {}).get("id")
    if not job_id:
        raise RuntimeError("no edit job")
    j = {}
    for _ in range(90):
        j = mcp.call("PollEditRecordingJob", {"id": job_id}).get("recordingEditJob") or {}
        if j.get("status") in ("COMPLETED", "FAILED"):
            break
        time.sleep(4)
    if j.get("status") != "COMPLETED":
        raise RuntimeError(f"edit {j.get('status') or 'timed out'}")
    edit_id = (j.get("edit") or {}).get("id")
    if not edit_id:
        raise RuntimeError("edit has no id")
    for k in range(8):                                  # "edit not found" for a few seconds after it completes
        try:
            d = mcp.call("DownloadRecordingEdit", {"input": {"jobId": job_id, "editId": edit_id}}, tries=1)
            return _fetch(d["recordingEditDownload"]["assetUrl"], dest)
        except (RuntimeError, KeyError):
            time.sleep(3 + 2 * k)
    raise RuntimeError("edit could not be downloaded")


def _full_cut(mcp: _MCP, rec_id: str, ms: int, dest: Path) -> Path:
    """When Epidemic's editor fails: the whole track, cut to length here (looped if it is too short) with a fade."""
    d = mcp.call("DownloadRecording", {"id": rec_id, "options": {"fileType": "MP3", "stemType": "FULL"}})
    url = next((v.get("assetUrl") for v in d.values() if isinstance(v, dict) and v.get("assetUrl")), None)
    if not url:
        raise RuntimeError("no full download")
    full = _fetch(url, dest.with_suffix(".full.mp3"))
    s = ms / 1000.0
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(full), "-t", f"{s:.3f}",
                    "-af", f"afade=t=out:st={max(0.0, s - 3.0):.3f}:d=3", "-c:a", "libmp3lame", "-q:a", "2",
                    str(dest)], check=True)
    full.unlink(missing_ok=True)
    return dest


def _bed(job: Path, plan: list, total: float) -> Path:
    """The section tracks crossfaded into one file of the video's length."""
    out = job / "sound" / "_bed.flac"
    sig = hashlib.sha1(json.dumps([plan, round(total, 2)]).encode()).hexdigest()[:12]
    stamp = job / "sound" / "_bed.sig"
    if out.exists() and stamp.exists() and stamp.read_text().strip() == sig:
        return out
    ins, chain = [], []
    for i, p in enumerate(plan):
        ins += ["-i", str(job / "sound" / "music" / p["file"])]
    if len(plan) == 1:
        filt = "[0:a]aresample=48000,apad[o]"
    else:
        filt, prev = "", "[0:a]"
        for i in range(1, len(plan)):
            lab = f"[x{i}]"
            filt += f"{prev}[{i}:a]acrossfade=d={XFADE_S}:c1=tri:c2=tri{lab};"
            prev = lab
        filt += f"{prev}aresample=48000,apad[o]"
    cmd = ["ffmpeg", "-v", "error", "-y"] + ins + ["-filter_complex", filt, "-map", "[o]", "-t", f"{total:.3f}",
                                                  "-ac", "2", "-ar", str(SR), "-c:a", "flac", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    stamp.write_text(sig)
    return out


def ensure_music(job: Path, look: dict, total: float, log=print):
    """The bed for this video, made once its chapters sit on their final times. None when not asked for or failed."""
    if is_v2(look):                                     # an autostyle v2 look: music by its vibe (see the v2 block)
        return _ensure_music_v2(job, look, total, log)
    cfg = settings(look)
    if not available() or not cfg or cfg.get("music") is False:
        return None
    try:
        sections = _sections(job, total)
        sig = hashlib.sha1(json.dumps([[round(a, 2), round(b, 2), m] for a, b, m, _ in sections]).encode()).hexdigest()[:12]
        plan_f = job / "sound" / "music_plan.json"
        plan = None
        if plan_f.exists():
            got = json.loads(plan_f.read_text(encoding="utf-8"))
            if got.get("sig") == sig and all((job / "sound" / "music" / p["file"]).exists() for p in got["tracks"]):
                plan = got["tracks"]
        if plan is None:
            if cfg.get("default"):
                log("  music: Epidemic Sound by default — the channel names no phrases, so a track per chapter by its "
                    "mood (\"epidemic\": false in a style keeps its own music)")
            moods = dict(MOOD_DEFAULT)
            moods.update({k: str(v) for k, v in (cfg.get("music") or {}).items() if isinstance(v, str)})
            bad = [str(w).lower() for w in (cfg.get("avoid") or ["comedy", "funny", "quirky", "cartoon", "kids",
                                                                   "trap", "edm", "christmas", "happy"])]
            salt = int(hashlib.sha1(job.name.encode("utf-8")).hexdigest(), 16)
            mcp = _MCP()
            used, picks = set(), []
            for i, (a, b, mood, title) in enumerate(sections):
                phrase = moods.get(mood) or moods[""]
                rec = _pick(mcp, phrase, b - a, used, salt + i * 7, bad)
                used.add(rec["id"])
                picks.append((i, a, b, mood, title, rec))
            (job / "sound" / "music").mkdir(parents=True, exist_ok=True)

            def one(p):
                i, a, b, mood, title, rec = p
                # every section but the last runs XFADE_S longer: the crossfade eats that much of each join
                ms = int(round(((b - a) + (XFADE_S if i < len(sections) - 1 else 0.0)) * 1000))
                f = f"{i + 1:02d}_{re.sub(r'[^a-z0-9]+', '_', str(rec.get('title', 'track')).lower())[:40]}.mp3"
                try:
                    _edit(_MCP(), rec["id"], ms, job / "sound" / "music" / f)
                except Exception as e:                  # noqa: BLE001 - one track must not cost the whole bed
                    log(f"  epidemic: the editor failed on '{rec.get('title')}' ({type(e).__name__}) — cut here")
                    _full_cut(_MCP(), rec["id"], ms, job / "sound" / "music" / f)
                artists = ", ".join(c["artist"]["name"] for c in rec.get("credits") or []
                                    if c.get("role") == "MAIN_ARTIST" and c.get("artist"))
                return {"t0": round(a, 2), "t1": round(b, 2), "mood": mood, "chapter": title, "file": f,
                        "id": rec["id"], "title": rec.get("title"), "artist": artists, "bpm": rec.get("bpm")}

            with ThreadPoolExecutor(max_workers=4) as ex:
                plan = list(ex.map(one, picks))
            plan_f.parent.mkdir(parents=True, exist_ok=True)
            plan_f.write_text(json.dumps({"sig": sig, "tracks": plan}, ensure_ascii=False, indent=1), encoding="utf-8")
            for p in plan:
                log(f"  music {p['t0']/60:5.1f}–{p['t1']/60:5.1f} min [{p['mood'] or '-'}] "
                    f"{p['title']} — {p['artist']}")
        return _bed(job, plan, total)
    except Exception as e:                              # noqa: BLE001 - the channel's usual music stays
        log(f"  epidemic: music not made — {type(e).__name__}: {str(e)[:140]}")
        return None


def job_sounds(job: Path) -> dict:
    """{role: [files]} — the effects job/sound/sfx/ holds for sfx.mix."""
    d = job / "sound" / "sfx"
    out = {}
    if d.is_dir():
        for f in sorted(d.glob("*.wav")):
            if f.name.startswith("."):
                continue
            role = re.sub(r"_\d+$", "", f.stem)
            out.setdefault(role, []).append(f)
    return out


def credits(job: Path) -> str:
    """One line per track for the description."""
    try:
        plan = json.loads((job / "sound" / "music_plan.json").read_text(encoding="utf-8"))["tracks"]
    except (OSError, ValueError, KeyError):
        return ""
    seen, lines = set(), []
    for p in plan:
        if p.get("epidemic") is False:                  # a library track of unknown source (v2 local fallback)
            continue
        k = (p.get("title"), p.get("artist"))
        if k not in seen:
            seen.add(k)
            lines.append(f"- {p.get('title')} — {p.get('artist') or 'Epidemic Sound'} (Epidemic Sound)")
    return "\n".join(lines)


# ── autostyle v2 (sound workstream, 2026-10-03) ──────────────────────────────────────────────────────────────────────
# A look made by autostyle v2 carries look.sound.vibe next to look.sound.epidemic (lookreg/sound.py adapt). For such a
# look only (every other style takes the code above, unchanged):
#   music  per-act phrases with Epidemic mood slugs, genre exclusions, whole-word avoid words and a soft bpm band;
#          chapter times from chapters.json "t", else found on the voice from the chapter leads or the script's
#          "## Title | mood" headings; chapter_turn "stop" ends each chapter's edit at the turn (its natural ending)
#          and the chapter pause stays silent; a free preflight first — when Epidemic does not answer: a LOUD log, a
#          bed from the local library (assets/music/catalog.json) chosen by the vibe, and "fallback": true in
#          job/sound/music_plan.json. The plan's signature carries the look's hash, so a new look plans again.
#   sfx    a kit per style + look hash + day, built in a ".part" folder that is renamed only when it holds sounds
#          (no empty dated folders on a 401), with the flavour's phrase and extra onset roles; whoosh / whoosh_out
#          stay synthesised (their peak lands on the cut; a recording's key is its start).
# CLI: python epidemic_sound.py preflight | catalog [--no-epidemic] | dry [vibe ...] [--search]
V2_SKIP_ROLES = ("whoosh", "whoosh_out")
SFX_ROLES_V2 = {
    "glitch":     (["digital glitch short", "data glitch stutter"], 0.1, 1.2, "tick"),
    "sub_drop":   (["sub drop bass boom", "deep sub bass drop impact"], 0.6, 3.5, "hit"),
    "braam":      (["cinematic braam", "trailer brass braam hit"], 1.5, 5.0, "hit"),
    "stamp_thud": (["rubber stamp hit paper", "stamp on desk thud"], 0.08, 1.0, "tick"),
    "film_burn":  (["film projector burn flicker", "old film reel burn"], 0.6, 3.0, "bed"),
    "radio_tune": (["radio tuning static", "shortwave radio tuning"], 0.4, 2.5, "whoosh"),
    "teletype":   (["teletype machine printing", "telex printer clatter"], 0.4, 3.0, "bed"),
    "flash":      (["camera flash pop", "flash bulb pop"], 0.1, 1.5, "hit"),
    "clock_tick": (["clock tick single", "mechanical clock tick"], 0.04, 0.6, "tick"),
    "heartbeat":  (["heartbeat single beat", "heart beat thump"], 0.4, 2.0, "hit"),
}
KIT_BUDGET_S = 300.0                 # one look's recorded kit may take this long; later roles stay synthesised
PREFLIGHT_TTL_S = 600.0
_PREFLIGHT: dict = {}
MUSIC_DIR = HERE / "assets" / "music"
CATALOG = MUSIC_DIR / "catalog.json"
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".flac")
STOP_TAIL_S, STOP_LEAD_S, STOP_MIN_PAUSE_S = 0.35, 0.8, 0.6
# Epidemic mood tags -> the three act bases (local library); shelf folder names -> base
_BASE_MOODS = {"dramatic": {"dark", "suspense", "mysterious", "fear", "scary", "heavy & ponderous", "epic",
                            "busy & frantic", "restless", "sneaking", "angry", "chasing"},
               "quiet": {"sad", "sentimental", "peaceful", "relaxing", "dreamy", "floating", "laid back"},
               "inspiring": {"hopeful", "euphoric", "epic", "happy", "glamorous"}}
_SHELF_BASE = {"dramatic": "dramatic", "quiet": "quiet", "inspiring": "inspiring", "drone": "dramatic",
               "pulse": "dramatic", "wonder": "inspiring", "ambient": "quiet", "closing": "inspiring"}


def is_v2(look) -> bool:
    """An autostyle v2 look (look.sound.vibe + look.sound.epidemic)."""
    snd = look.get("sound") if isinstance(look, dict) else None
    return isinstance(snd, dict) and bool(snd.get("vibe")) and isinstance(snd.get("epidemic"), dict)


def _sfx_v2(look) -> bool:
    return is_v2(look) and bool((look.get("sound") or {}).get("sfx_flavor"))


def look_hash(look, part: str = "music") -> str:
    """The part of the look a cache depends on, hashed: "music" (vibe, chapter turn, phrases …) or "sfx" (flavour)."""
    snd = (look or {}).get("sound") if isinstance(look, dict) else {}
    snd = snd if isinstance(snd, dict) else {}
    ep = snd.get("epidemic") if isinstance(snd.get("epidemic"), dict) else {}
    if part == "sfx":
        key = {"flavor": snd.get("sfx_flavor"), "phrase": ep.get("sfx_flavor"), "terms": ep.get("sfx_terms"),
               "roles": ep.get("sfx_roles")}
    else:
        key = {"vibe": snd.get("vibe"), "turn": snd.get("chapter_turn"),
               "ep": {k: v for k, v in ep.items() if not str(k).startswith("sfx")}}
    return hashlib.sha1(json.dumps(key, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:10]


def _loud(log, *lines) -> None:
    bar = "  " + "!" * 100
    log(bar)
    for ln in lines:
        log(f"  !! {ln}")
    log(bar)


def preflight(log=None, force: bool = False) -> tuple:
    """(ok, why) — does Epidemic answer? A free MCP initialize and one 1-result search (no download, no edit).
    Remembered for 10 minutes in this process. A failure is logged LOUDLY when `log` is given."""
    now = time.time()
    if not force and _PREFLIGHT and now - _PREFLIGHT.get("t", 0) < PREFLIGHT_TTL_S:
        ok, why = _PREFLIGHT["ok"], _PREFLIGHT["why"]
    else:
        if not available():
            off = bool((os.environ.get("EPIDEMIC_API_KEY") or "").strip())     # a key, switched off by EPIDEMIC=0
            ok, why = False, "no EPIDEMIC_API_KEY" + (" (EPIDEMIC=0)" if off else "")
        else:
            try:
                d = _MCP().call("SearchRecordings", {"query": {"term": "documentary"}, "first": 1}, tries=1)
                ok = bool((d.get("recordings") or {}).get("nodes"))
                why = "" if ok else "a search returned nothing"
            except Exception as e:                              # noqa: BLE001 - 401, DNS, timeout: all "not answering"
                code = getattr(e, "code", None)
                ok, why = False, (f"HTTP {code}" if code else f"{type(e).__name__}: {str(e)[:120]}")
        _PREFLIGHT.update({"t": now, "ok": ok, "why": why})
    if not ok and log is not None:
        _loud(log, f"EPIDEMIC SOUND IS NOT ANSWERING ({why}) — music and recorded effects fall back to the local "
                   "library and the synthesised sounds.")
    return ok, why


# ── v2 sound effects ────────────────────────────────────────────────────────────────────────────────────────────
_FLAVOR_ROLES = ("hit", "riser", "sting", "tap", "click", "pop", "ping", "static", "glitch", "sub_drop", "braam")


def _find_role(mcp, role, terms, dmin, dmax, kind, flavor, extra_terms, tmp: Path, dest: Path, log) -> list:
    """Up to KEEP_PER_ROLE shaped recordings of one role into dest/<role>_<n>.wav (as build_kit does). The flavour
    phrase steers only the abstract cues (hits, risers, UI ticks): appended to "cash register ding" it found data
    beeps — a cash register, a crowd, a projector stay themselves."""
    flavored = [f"{t} {flavor}".strip() for t in terms[:1]] if role in _FLAVOR_ROLES else []
    phrases = list(extra_terms.get(role) or []) + flavored + list(terms)
    seen, got = set(), []
    for ph in phrases:
        if len(got) >= KEEP_PER_ROLE:
            break
        try:
            data = mcp.call("SearchSoundEffects", {"query": {"term": ph}, "first": 12,
                                                  "filter": {"duration": {"min": int(dmin * 1000),
                                                                          "max": int(dmax * 3000)}}})
        except RuntimeError as e:
            log(f"    epidemic: {role} search failed — {str(e)[:90]}")
            continue
        for node in (data.get("soundEffects") or {}).get("nodes") or []:
            se = node.get("soundEffect") or node
            sid, title = se.get("id"), str(se.get("title") or "")
            if not sid or sid in seen or re.search(r"cartoon|comic|funny|kids|game over|8.?bit", title, re.I):
                continue
            seen.add(sid)
            try:
                dl = mcp.call("DownloadSoundEffect", {"id": sid, "options": {"fileType": "WAV"}})
                url = (dl.get("soundEffectDownload") or next(iter(dl.values())))["assetUrl"]
                y = _shape(_decode(_fetch(url, tmp / f"{sid}.wav")), kind, dmax)
            except Exception as e:                              # noqa: BLE001 - try the next one
                log(f"    epidemic: {role} '{title[:40]}' skipped — {str(e)[:80]}")
                continue
            if y is None or len(y) < dmin * SR * 0.5:
                continue
            n = len(got) + 1
            _write_wav(dest / f"{role}_{n}.wav", y)
            got.append({"file": f"{role}_{n}.wav", "id": sid, "title": title, "seconds": round(len(y) / SR, 2)})
            if len(got) >= KEEP_PER_ROLE:
                break
    return got


def _build_kit_v2(style: str, look: dict, kit: Path, log=print) -> Path:
    """This look's recorded effects for today in `kit` (= _kit_dir(style, look)); raises when nothing was found."""
    ok, why = preflight()
    if not ok:
        raise RuntimeError(f"Epidemic is not answering ({why})")
    cfg = settings(look)
    flavor = str(cfg.get("sfx_flavor") or "").strip()
    extra_terms = cfg.get("sfx_terms") if isinstance(cfg.get("sfx_terms"), dict) else {}
    roles = {k: v for k, v in SFX_ROLES.items() if k not in V2_SKIP_ROLES}
    for r in cfg.get("sfx_roles") or []:
        if r in SFX_ROLES_V2:
            roles[r] = SFX_ROLES_V2[r]
    part = kit.with_name(kit.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True, exist_ok=True)
    index, tmp = {}, Path(tempfile.mkdtemp(prefix="episfx_"))
    deadline = time.time() + KIT_BUDGET_S
    try:
        mcp = _MCP()
        for role, (terms, dmin, dmax, kind) in roles.items():
            if time.time() > deadline:
                log(f"    epidemic: kit time budget used — '{role}' and the roles after it stay synthesised")
                break
            index[role] = _find_role(mcp, role, terms, dmin, dmax, kind, flavor, extra_terms, tmp, part, log)
            got = index[role]
            log(f"    epidemic: {role:<11} {len(got)} effect(s)" + (f" — {got[0]['title'][:44]}" if got else ""))
    except Exception:
        shutil.rmtree(part, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not sum(len(v) for v in index.values()):
        shutil.rmtree(part, ignore_errors=True)
        raise RuntimeError("no effects found")
    (part / "kit.json").write_text(json.dumps({"style": style, "look": look_hash(look, "sfx"), "flavor": flavor,
                                               "made": time.strftime("%Y-%m-%d %H:%M"), "roles": index},
                                              ensure_ascii=False, indent=1), encoding="utf-8")
    if kit.exists():                                    # another run finished it first
        shutil.rmtree(part, ignore_errors=True)
        return kit
    part.replace(kit)
    return kit


def _clear_job_kit(dest: Path, keep_look: str = None) -> None:
    """Remove a job's copied kit (job/sound/sfx) unless it was made for `keep_look`."""
    if not dest.is_dir():
        return
    try:
        have = json.loads((dest / "kit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = {}
    if keep_look and isinstance(have, dict) and have.get("look") == keep_look:
        return
    for f in list(dest.glob("*.wav")) + [dest / "kit.json"]:
        try:
            f.unlink()
        except OSError:
            pass


KIT_KEEP_DAYS = 3


def _prune_kits(folder: Path, keep: Path = None) -> None:
    """Per-look kits (sfx_YYYYMMDD_<hash>, ~17 MB each) older than KIT_KEEP_DAYS and ".part" leftovers older than
    6 hours go; the classic per-channel kits (sfx_YYYYMMDD) are left as they always were."""
    if not folder.is_dir():
        return
    cut = (datetime.date.today() - datetime.timedelta(days=KIT_KEEP_DAYS)).strftime("%Y%m%d")
    for d in folder.iterdir():
        m = re.fullmatch(r"sfx_(\d{8})_[0-9a-f]{10}(\.part)?", d.name)
        if not m or d == keep or not d.is_dir():
            continue
        try:
            stale = m.group(1) < cut or (m.group(2) and time.time() - d.stat().st_mtime > 6 * 3600)
        except OSError:
            continue
        if stale:
            shutil.rmtree(d, ignore_errors=True)


def _prepare_sfx_v2(style: str, look: dict, job: Path, log=print) -> int:
    """prepare_sfx for a flavoured v2 look: the look's kit of the day into job/sound/sfx/ (whoosh roles excluded).
    A job that already holds this look's effects keeps them (a re-render on a later day neither re-downloads nor
    changes its sounds)."""
    cfg = settings(look)
    if cfg.get("sfx") is False:
        return 0
    dest = job / "sound" / "sfx"
    want = look_hash(look, "sfx")
    try:
        have = json.loads((dest / "kit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = {}
    if isinstance(have, dict) and have.get("look") == want and have.get("dir"):
        n = sum(1 for f in dest.glob("*.wav") if not f.name.startswith("."))
        if n:
            log(f"  epidemic: {n} recorded effects kept for this look (kit {have.get('dir')})")
            return n
    kit = _kit_dir(style, look)
    try:
        _prune_kits(kit.parent, kit)
    except Exception:                                   # noqa: BLE001 - housekeeping only
        pass
    try:
        if not (kit / "kit.json").exists():
            kit = _build_kit_v2(style, look, kit, log)
    except Exception as e:                              # noqa: BLE001 - the synthesised sounds stay
        _clear_job_kit(dest, want)
        log(f"  epidemic: no recorded effects for this look — {type(e).__name__}: {str(e)[:120]} "
            "(synthesised effects)")
        return 0
    try:
        have = json.loads((dest / "kit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = {}
    if not isinstance(have, dict) or have.get("dir") != kit.name:
        _clear_job_kit(dest, None)
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(kit.glob("*.wav")):
        if f.name.startswith(".") or re.sub(r"_\d+$", "", f.stem) in V2_SKIP_ROLES:
            continue
        shutil.copy2(f, dest / f.name)
        n += 1
    try:
        meta = json.loads((kit / "kit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    meta = meta if isinstance(meta, dict) else {}
    meta.update({"dir": kit.name, "look": want})
    (dest / "kit.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"  epidemic: {n} recorded effects for this look (kit {kit.name})")
    return n


# ── v2 music: chapters on the voice, sections, windows ─────────────────────────────────────────────────────────
def _mood(v) -> str:
    return re.sub(r"[^a-z]", "", str(v or "").lower())


def _heard(job: Path) -> list:
    """job/words_heard.json as [[word, start, end], ...]."""
    try:
        rows = json.loads((job / "words_heard.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for w in rows if isinstance(rows, list) else []:
        try:
            if isinstance(w, (list, tuple)):
                out.append([str(w[0]), float(w[1]), float(w[2]) if len(w) > 2 else float(w[1])])
            elif isinstance(w, dict):
                out.append([str(w.get("w")), float(w.get("s")), float(w.get("e") or w.get("s"))])
        except (TypeError, ValueError, IndexError):
            continue
    return out


def _script_chapters(job: Path) -> list:
    """[{title, mood, lead}] from the script's "## Title | mood" headings (script.chapters.txt, else script.txt)."""
    for name in ("script.chapters.txt", "script.txt"):
        try:
            text = (job / name).read_text(encoding="utf-8")
        except OSError:
            continue
        if "\n## " not in "\n" + text:
            continue
        out, cur = [], None
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("## "):
                title, _, mood = s[3:].partition("|")
                cur = {"title": title.strip(), "mood": _mood(mood), "text": ""}
                out.append(cur)
            elif cur is not None and s and not s.startswith(("[[", "#")) and len(cur["text"].split()) < 60:
                cur["text"] = (cur["text"] + " " + re.sub(r"\[\[.*?\]\]", " ", s)).strip()
        for c in out:                       # the first words, and the second sentence's (a number read out as words
            words = c.pop("text").split()   # is heard as digits, so the first sentence alone can miss)
            c["lead"] = " ".join(words[:14])
            rest = re.split(r"(?<=[.!?])\s+", " ".join(words), maxsplit=1)
            c["lead_alt"] = " ".join(rest[1].split()[:12]) if len(rest) > 1 else ""
        return [c for c in out if c["lead"]]
    return []


def _find_lead_simple(heard: list, lead: str, from_i: int = 0) -> int:
    """Index in `heard` where `lead` is spoken, or -1 (the first 6 words, spelled alike or close)."""
    import difflib
    norm = lambda w: re.sub(r"[^\w]", "", str(w).lower(), flags=re.UNICODE)
    want = [w for w in (norm(x) for x in str(lead).split()) if w and not w.isdigit()][:6]
    if len(want) < 3:
        return -1
    toks = [norm(h[0]) for h in heard]
    best, best_i = 0.0, -1
    for i in range(max(0, from_i), len(toks)):
        win = [t for t in toks[i:i + len(want) + 3] if t and not t.isdigit()][:len(want)]
        if not win or not (win[0] == want[0] or difflib.SequenceMatcher(None, win[0], want[0]).ratio() >= 0.7):
            continue
        sc = sum(1 for a, b in zip(win, want)
                 if a == b or (len(a) > 3 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)) / len(want)
        if sc > best:
            best, best_i = sc, i
            if best >= 0.99:
                break
    return best_i if best >= 0.6 else -1


def _chapters_v2(job: Path, total: float) -> tuple:
    """([{t, mood, title, pause}], where the times came from). chapters.json "t" (cinema's chapter pauses) when
    present; else each chapter's lead (chapters.json, or the script's headings) found on the voice."""
    try:
        rows = json.loads((job / "chapters.json").read_text(encoding="utf-8"))
        rows = [c for c in rows if isinstance(c, dict)] if isinstance(rows, list) else []
    except (OSError, ValueError):
        rows = []
    timed = [c for c in rows if c.get("t") is not None]
    if timed:
        out = []
        for c in timed:
            try:
                out.append({"t": float(c["t"]), "mood": _mood(c.get("mood")), "title": str(c.get("title") or ""),
                            "pause": float(c.get("pause") or 0.0)})
            except (TypeError, ValueError):
                continue
        return out, "chapters.json"
    src = "chapter leads on the voice"
    if not rows:
        rows, src = _script_chapters(job), "script headings on the voice"
    if not rows:
        return [], "none"
    heard = _heard(job)
    if not heard:
        return [], "none (no words_heard.json)"
    try:
        import cinema
        find = cinema._find_lead
    except Exception:                                   # noqa: BLE001
        find = _find_lead_simple
    out, pos = [], 0
    for c in rows:
        i = -1
        for lead in (c.get("lead"), c.get("lead_alt")):
            if not lead:
                continue
            try:
                i = int(find(heard, str(lead), pos))
            except Exception:                           # noqa: BLE001
                i = _find_lead_simple(heard, str(lead), pos)
            if i >= 0:
                break
        if i < 0:
            continue
        t = 0.0 if i == 0 else float(heard[i][1])
        if t < total:
            out.append({"t": round(t, 3), "mood": _mood(c.get("mood")), "title": str(c.get("title") or ""),
                        "pause": 0.0})
            pos = i + 1
    return out, src


def _sentence_starts(job: Path) -> list:
    out, prev = [], ""
    for w in _heard(job):
        if prev.rstrip().endswith((".", "!", "?", "…")):
            out.append(w[1])
        prev = w[0]
    return out


def _sections_v2(job: Path, total: float, cfg: dict) -> tuple:
    """([(t0, t1, mood, title)], info) — one section per chapter (the cold open its own when it is long enough),
    "[[mood: x]]" turns, long chapters split at a sentence start, slivers joined."""
    chs, src = _chapters_v2(job, total)
    opening = _mood(cfg.get("opening"))
    arc = _arc(cfg)
    if arc and chs and not all(c["mood"] for c in chs):
        # chapters without a mood ("## Title" with no "| mood"): the vibe's act arc in story order, not the opening
        # act everywhere — a cold open long enough to be its own section keeps the opening act, the chapters spread
        # over the rest (first chapter -> first of them, last chapter -> the last act)
        span = arc[1:] if chs[0]["t"] >= SECTION_MIN_S and len(arc) > 1 else arc
        n = len(chs)
        for k, c in enumerate(chs):
            if not c["mood"]:
                c["mood"] = span[int(k * (len(span) - 1) / (n - 1) + 0.5)] if n > 1 else span[0]
    starts = sorted({0.0} | {round(c["t"], 2) for c in chs if 0 < c["t"] < total - SECTION_MIN_S})
    mood_at = {round(c["t"], 2): c["mood"] for c in chs}
    title_at = {round(c["t"], 2): c["title"] for c in chs}
    if not chs or chs[0]["t"] > 0.5:
        mood_at[0.0] = opening or (chs[0]["mood"] if chs else "")
        title_at[0.0] = "Cold open" if chs else "Intro"
    try:
        turns = json.loads((job / "moods.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        turns = []
    for r in turns if isinstance(turns, list) else []:
        try:
            t, m = round(float(r.get("t")), 2), _mood(r.get("mood"))
        except (TypeError, ValueError, AttributeError):
            continue
        if not m:
            continue
        if t < SECTION_MIN_S and all(s <= 0 or s > t for s in starts):
            mood_at[0.0] = m
        elif t < total - SECTION_MIN_S and all(abs(t - s) >= SECTION_MIN_S for s in starts):
            starts = sorted(starts + [t])
            mood_at[t] = m
    cuts = _sentence_starts(job)
    out, bounds = [], starts + [total]
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        mood = mood_at.get(round(a, 2)) or (out[-1][2] if out else opening)
        title = title_at.get(round(a, 2)) or (out[-1][3] if out else "Intro")
        pieces = max(1, int(np.ceil((b - a) / SECTION_MAX_S)))
        edges = [a]
        for k in range(1, pieces):
            want = a + (b - a) * k / pieces
            near = [c for c in cuts if edges[-1] + SECTION_MIN_S < c < b - SECTION_MIN_S]
            edges.append(min(near, key=lambda c: abs(c - want)) if near else want)
        edges.append(b)
        for k in range(len(edges) - 1):
            out.append([edges[k], edges[k + 1], mood, title])
    merged = []
    for s in out:
        if merged and merged[-1][1] - merged[-1][0] < SECTION_MIN_S \
                and merged[-1][1] - merged[-1][0] + (s[1] - s[0]) <= SECTION_MAX_S:
            merged[-1] = [merged[-1][0], s[1], s[2], s[3]]          # a short cold open joins chapter 1's music
        elif merged and s[1] - s[0] < SECTION_MIN_S and merged[-1][1] - merged[-1][0] + (s[1] - s[0]) <= SECTION_MAX_S:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    info = {"turns": [round(c["t"], 2) for c in chs], "pauses": {round(c["t"], 2): c["pause"] for c in chs},
            "src": src, "chapters": len(chs)}
    return [tuple(s) for s in merged], info


def _windows(sections: list, info: dict, total: float, turn: str) -> list:
    """Where each section's music plays: [{"s", "e", "in", "out"}]. "x" = a crossfade (the track runs XFADE_S past
    the boundary, as the classic bed does), "stop" = it ends STOP_TAIL_S after a chapter turn whose pause is long
    enough and the next starts STOP_LEAD_S before the voice comes back."""
    out, s = [], 0.0
    pauses = info.get("pauses") or {}
    for i, (a, b, _mood_, _title) in enumerate(sections):
        pz = next((float(p) for t, p in pauses.items() if abs(float(t) - b) < 0.06), 0.0)
        if i == len(sections) - 1:
            e, nxt, kind = total, total, "end"
        elif turn == "stop" and pz >= STOP_MIN_PAUSE_S:
            e = b + STOP_TAIL_S
            nxt, kind = max(e + 0.4, b + pz - STOP_LEAD_S), "stop"
        else:
            e, nxt, kind = b + XFADE_S, b, "x"
        out.append({"s": round(s, 3), "e": round(min(e, total), 3), "in": out[-1]["out"] if out else "start",
                    "out": kind})
        s = nxt
    return out


# ── v2 music: Epidemic picks ────────────────────────────────────────────────────────────────────────────────────
def _avoid_rx(cfg: dict):
    """Whole-word matcher of the look's avoid words (minus its allow words; never "vocals": the search already
    asks for none, and "no vocals" is a tag on every instrumental)."""
    allow = {str(w).lower().strip() for w in cfg.get("allow") or []}
    words = sorted({str(w).lower().strip() for w in cfg.get("avoid") or [] if str(w).strip()}
                   - allow - {"vocals", "vocal", "no vocals"}, key=len, reverse=True)
    if not words:
        return None
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(w) for w in words) + r")(?![a-z0-9])")


def _rec_text(r: dict) -> str:
    return (str(r.get("title") or "") + " | " + " | ".join(str(t.get("displayName") or "")
                                                            for t in r.get("tags") or [])).lower()


# a mood word the look does not know (the script writer's own) -> the act base its word suggests
_BASE_STEMS = {"quiet": ("sad", "grie", "loss", "mourn", "elegy", "reflect", "aftermath", "memor", "quiet", "calm",
                         "melanchol", "cost", "silen", "fade", "lament", "requiem", "farewell", "declin", "thaw",
                         "lonel", "sorrow", "tender", "peace"),
               "inspiring": ("hope", "wonder", "triumph", "rise", "rising", "resolv", "legacy", "discover",
                             "breakthrough", "future", "glory", "rebuil", "ascen", "dawn", "victor", "uplift",
                             "inspir", "awe", "renew")}


def _mood_key(cfg: dict, mood) -> str:
    """The key whose base and mood slugs a section's mood uses: the mood itself when the look knows it; a mood the
    script writer added later (autostyle.bind gives it its nearest act's phrase) takes that act's; else the base
    its word suggests ("grief" -> quiet); else "" (the opening act's, as before)."""
    bases = cfg.get("bases") if isinstance(cfg.get("bases"), dict) else {}
    m = _mood(mood)
    if m in bases:
        return m
    music = cfg.get("music") if isinstance(cfg.get("music"), dict) else {}
    ph = music.get(m)
    if ph:
        for k, v in music.items():
            if k and k != m and v == ph and k in bases and k not in ("dramatic", "quiet", "inspiring"):
                return k
    for base, stems in _BASE_STEMS.items():
        if m and m.startswith(stems):
            return base if base in bases else ""
    return ""


def _arc(cfg: dict) -> list:
    """The look's act moods in story order (look.sound.epidemic.arc; a look made before 1.1: the act moods of
    look.sound.epidemic.music in their order)."""
    arc = [_mood(m) for m in (cfg.get("arc") or []) if _mood(m)]
    if not arc:
        arc = [_mood(m) for m in (cfg.get("music") or {}) if _mood(m) and m not in ("dramatic", "quiet", "inspiring")]
    return arc


def _in_band(bpm, cfg: dict) -> bool:
    """Inside the look's bpm band (a bed without a tempo, bpm 0, always is)."""
    try:
        lo, hi = [int(x) for x in (cfg.get("bpm") or [])][:2]
        b = int(bpm or 0)
    except (TypeError, ValueError):
        return True
    return not b or lo <= b <= hi


# ── v2 music: what this channel used lately (so one vibe's videos do not repeat the same recordings) ───────────
USED_KEEP = 40
USED_FILE = "_epidemic_used.json"


def _used_load(job: Path) -> dict:
    try:
        got = json.loads((job.parent / USED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _recent_picks(job: Path) -> set:
    """Recordings this channel's other videos used lately (next to the channel's jobs, like sfx._vary's memory);
    a re-plan of the same job may take its own again."""
    h = _used_load(job)
    own = set((h.get("jobs") or {}).get(job.name) or [])
    return {str(x) for x in (h.get("recent") or []) if x and x not in own}


def _remember_picks(job: Path, ids: list) -> None:
    ids = [str(x) for x in ids if x]
    if not ids:
        return
    h = _used_load(job)
    recent = [str(x) for x in (h.get("recent") or []) if x and x not in ids] + ids
    jobs = {k: v for k, v in (h.get("jobs") or {}).items() if k != job.name}
    jobs[job.name] = ids
    data = {"recent": recent[-USED_KEEP:], "jobs": dict(list(jobs.items())[-60:])}
    f = job.parent / USED_FILE
    try:
        tmp = f.with_name(f.name + ".part")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        pass


def _pick_v2(mcp, phrase: str, need_s: float, used: set, salt: int, cfg: dict, mood: str, recent=()) -> dict:
    """The best recording for one section of a v2 look: no vocals, long enough to edit, not used yet, no avoid word,
    the act's mood slugs and the vibe's genre exclusions first (relaxed when they leave too few). The bpm band
    holds: a track outside it only when no candidate is inside (bpm 0 = a bed without a tempo, inside); a track
    this channel used lately (`recent`) only when nothing fresh is left."""
    base = {"vocals": False, "duration": {"min": int(min(need_s, 150) * 1000)}}
    sl = cfg.get("slugs") if isinstance(cfg.get("slugs"), dict) else {}
    slugs = [s for s in (sl.get(_mood_key(cfg, mood)) or sl.get(mood) or sl.get("") or []) if s]
    nots = [s for s in cfg.get("genres_not") or [] if s]
    tries = []
    if slugs or nots:
        f = dict(base)
        if slugs:
            f["moodSlugs"] = {"matchType": "ANY", "values": list(slugs)}
        if nots:
            f["taxonomySlugs"] = {"matchType": "NOT_ANY", "values": list(nots)}
        tries.append(f)
    if slugs and nots:
        tries.append(dict(base, taxonomySlugs={"matchType": "NOT_ANY", "values": list(nots)}))
    tries.append(base)
    rx = _avoid_rx(cfg)
    cands, seen = [], set()
    try:
        lo, hi = [int(x) for x in (cfg.get("bpm") or [])][:2]
    except (TypeError, ValueError):
        lo, hi = 0, 999
    in_band = lambda r: not r.get("bpm") or lo <= int(r.get("bpm") or 0) <= hi

    def take(flt, term: str = None) -> None:
        try:
            data = mcp.call("SearchRecordings", {"query": {"term": term or phrase}, "first": 25, "filter": flt})
        except RuntimeError:
            return
        for node in (data.get("recordings") or {}).get("nodes") or []:
            r = node.get("recording") or node
            rid = r.get("id")
            if not rid or rid in used or rid in seen:
                continue
            seen.add(rid)
            if rx is not None and rx.search(_rec_text(r)):
                continue
            cands.append(r)

    for flt in tries:
        take(flt)
        if len(cands) >= 4:
            break
    if sum(1 for r in cands if in_band(r) and r.get("id") not in recent) < 3 and 0 < lo < hi < 999:
        take(dict(tries[0], bpm={"min": lo, "max": hi}))          # the tempo asked for, when the term alone missed it
    for term in _short_forms(phrase)[1:] if not cands else ():     # nothing at all: the phrase shorter, plain filter
        take(base, term)
        if cands:
            break
    if not cands:
        raise RuntimeError(f"no recording for '{phrase}'")
    cands = [r for r in cands if in_band(r)] or cands               # out of the band: a last resort only
    cands = [r for r in cands if r.get("id") not in recent] or cands  # used lately on this channel: the same
    # rank by the act's mood tags, the vibe's taste (local want / shun words) and the tempo band; Epidemic's own
    # relevance order breaks ties (stable sort); the job's salt turns over the close best few
    local = cfg.get("local") if isinstance(cfg.get("local"), dict) else {}
    want = local.get("want") if isinstance(local.get("want"), dict) else {}
    shun = [str(s).lower() for s in local.get("shun") or []]
    key = lambda s: re.sub(r"[^a-z]", "", str(s).lower())
    slugk = {key(s) for s in slugs}

    def score(r) -> float:
        tags = [str(t.get("displayName") or "").lower() for t in r.get("tags") or []]
        sc = sum(1.0 for t in tags if key(t) in slugk)
        sc += 0.3 * sum(float(v) for k, v in want.items() if str(k).lower() in tags)
        sc -= 2.0 * sum(1 for s in shun if s in tags)
        return sc + (0.5 if in_band(r) else -1.0)

    ranked = sorted(cands, key=lambda r: -score(r))
    pool = [r for r in ranked[:4] if score(r) >= score(ranked[0]) - 1.5]
    return pool[salt % len(pool)]


def _plan_epidemic_v2(job: Path, cfg: dict, sections: list, wins: list, log) -> list:
    moods = dict(MOOD_DEFAULT)
    moods.update({str(k): str(v) for k, v in (cfg.get("music") or {}).items() if isinstance(v, str) and v.strip()})
    salt = int(hashlib.sha1(job.name.encode("utf-8")).hexdigest(), 16)
    mcp = _MCP()
    used, picks = set(), []
    recent = _recent_picks(job)
    for i, ((a, b, mood, title), w) in enumerate(zip(sections, wins)):
        phrase = moods.get(mood) or moods.get(_mood_key(cfg, mood)) or moods.get("") or MOOD_DEFAULT[""]
        rec = _pick_v2(mcp, phrase, w["e"] - w["s"], used, salt + i * 7, cfg, mood, recent)
        used.add(rec["id"])
        picks.append((i, a, b, mood, title, phrase, w, rec))
    _remember_picks(job, [p[7]["id"] for p in picks])
    (job / "sound" / "music").mkdir(parents=True, exist_ok=True)

    def one(p):
        i, a, b, mood, title, phrase, w, rec = p
        ms = int(round((w["e"] - w["s"]) * 1000))
        f = f"{i + 1:02d}_{re.sub(r'[^a-z0-9]+', '_', str(rec.get('title', 'track')).lower())[:40]}.mp3"
        try:
            _edit(_MCP(), rec["id"], ms, job / "sound" / "music" / f)
        except Exception as e:                          # noqa: BLE001 - one track must not cost the whole bed
            log(f"  epidemic: the editor failed on '{rec.get('title')}' ({type(e).__name__}) — cut here")
            _full_cut(_MCP(), rec["id"], ms, job / "sound" / "music" / f)
        artists = ", ".join(c["artist"]["name"] for c in rec.get("credits") or []
                            if c.get("role") == "MAIN_ARTIST" and c.get("artist"))
        return {"t0": round(a, 2), "t1": round(b, 2), "s": w["s"], "e": w["e"], "in": w["in"], "out": w["out"],
                "mood": mood, "chapter": title, "phrase": phrase, "file": f, "id": rec["id"],
                "title": rec.get("title"), "artist": artists, "bpm": rec.get("bpm"),
                "tags": [t.get("displayName") for t in rec.get("tags") or []][:8]}

    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(one, picks))


def _bed_v2(job: Path, plan: list, total: float, name: str = "_bed.flac", library: bool = False) -> Path:
    """The plan's tracks placed on their windows (adelay) with their crossfades / stops, one file of the video's
    length. library=True: whole local tracks — looped as needed, levelled (loudnorm -20), faded at the window ends."""
    out = job / "sound" / name
    sig = hashlib.sha1(json.dumps([plan, round(total, 2), "v2", library], sort_keys=True,
                                  default=str).encode()).hexdigest()[:12]
    stamp = out.with_suffix(".sig")
    if out.exists() and stamp.exists() and stamp.read_text().strip() == sig:
        return out
    ins, fc = [], []
    for i, p in enumerate(plan):
        src = Path(p["path"]) if p.get("path") else job / "sound" / "music" / p["file"]
        span = max(0.5, float(p["e"]) - float(p["s"]))
        if library:
            seconds = float(p.get("seconds") or 0) or max(1.0, float(_probe_seconds(src)))
            ins += ["-stream_loop", str(int(span // max(1.0, seconds - 1.0)) + 1), "-i", str(src)]
            ch = f"[{i}:a]loudnorm=I=-20:TP=-2:LRA=7,"
        else:
            ins += ["-i", str(src)]
            ch = f"[{i}:a]"
        ch += f"aresample={SR},aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:{span:.3f},asetpts=PTS-STARTPTS"
        if p.get("in") == "x":
            ch += f",afade=t=in:st=0:d={XFADE_S}"
        elif p.get("in") == "stop":
            ch += ",afade=t=in:st=0:d=0.04"
        tail = {"x": XFADE_S, "stop": 2.5 if library else 0.25, "end": 4.0 if library else 0.0}.get(p.get("out"), 0.0)
        if tail > 0:
            tail = min(tail, span / 2)
            ch += f",afade=t=out:st={span - tail:.3f}:d={tail:.3f}"
        ms = int(round(float(p["s"]) * 1000))
        fc.append(ch + f",adelay={ms}|{ms}[s{i}]")
    if len(plan) == 1:
        fc.append("[s0]apad[o]")
    else:
        fc.append("".join(f"[s{i}]" for i in range(len(plan)))
                  + f"amix=inputs={len(plan)}:duration=longest:normalize=0,apad[o]")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part" + out.suffix)
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + ins + ["-filter_complex", ";".join(fc), "-map", "[o]",
                                                           "-t", f"{total:.3f}", "-ac", "2", "-ar", str(SR),
                                                           "-c:a", "flac", str(tmp)],
                   check=True, capture_output=True, timeout=1800)
    tmp.replace(out)
    stamp.write_text(sig)
    return out


def _probe_seconds(path: Path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip() or 0)
    except ValueError:
        return 0.0


def _write_plan(job: Path, data: dict) -> None:
    f = job / "sound" / "music_plan.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def _ensure_music_v2(job: Path, look: dict, total: float, log=print):
    """ensure_music for a v2 look (see the block comment). Returns the bed file, or None (the channel's music)."""
    cfg = settings(look)
    if not cfg or cfg.get("music") is False:
        return None
    snd = look.get("sound") or {}
    turn = "stop" if str(snd.get("chapter_turn") or "").lower() == "stop" else "carry"
    lh = look_hash(look)
    try:
        sections, info = _sections_v2(job, total, cfg)
    except Exception as e:                              # noqa: BLE001 - one piece then
        log(f"  music: no sections ({type(e).__name__}: {str(e)[:80]}) — one piece")
        sections, info = [(0.0, total, _mood(cfg.get("opening")), "Intro")], {"src": "none", "pauses": {}}
    wins = _windows(sections, info, total, turn)
    sig = hashlib.sha1(json.dumps([[[round(a, 2), round(b, 2), m] for a, b, m, _ in sections],
                                   [[w["s"], w["e"], w["out"]] for w in wins], lh]).encode()).hexdigest()[:12]
    plan = None
    try:
        got = json.loads((job / "sound" / "music_plan.json").read_text(encoding="utf-8"))
        if got.get("sig") == sig and not got.get("fallback") and got.get("tracks") and \
                all((job / "sound" / "music" / p["file"]).exists() for p in got["tracks"]):
            plan = got["tracks"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    if plan is None:
        ok, why = preflight()
        if ok:
            try:
                plan = _plan_epidemic_v2(job, cfg, sections, wins, log)
            except Exception as e:                      # noqa: BLE001
                why = f"{type(e).__name__}: {str(e)[:140]}"
        if plan is None:
            return _local_music(job, look, total, sections, wins, info, cfg, lh, turn, why, log)
        _write_plan(job, {"v": 2, "sig": sig, "look": lh, "vibe": snd.get("vibe"), "turn": turn, "fallback": False,
                          "chapters_from": info.get("src"), "phrases": cfg.get("music") or {}, "tracks": plan})
        log(f"  music: vibe {snd.get('vibe')}, {len(plan)} section(s), chapters from {info.get('src')}, "
            f"chapter turns {turn}")
        for p in plan:
            log(f"  music {p['t0'] / 60:5.1f}–{p['t1'] / 60:5.1f} min [{p['mood'] or '-'}] {p['title']} — "
                f"{p['artist']}" + ("  (ends at the chapter turn)" if p.get("out") == "stop" else ""))
    try:
        return _bed_v2(job, plan, total)
    except Exception as e:                              # noqa: BLE001
        log(f"  epidemic: the music bed was not joined — {type(e).__name__}: {str(e)[:140]}")
        return None


# ── v2 music: the local library (assets/music/catalog.json) ─────────────────────────────────────────────────────
def _bases_of(moods, shelves) -> list:
    ms = {str(m).lower() for m in moods or []}
    got = {b for b, want in _BASE_MOODS.items() if ms & want}
    got |= {_SHELF_BASE[s] for s in (str(x).lower() for x in shelves or []) if s in _SHELF_BASE}
    return sorted(got) or ["dramatic", "inspiring", "quiet"]


def _dataless(p) -> bool:
    """An iCloud-evicted file (macOS SF_DATALESS): reading it downloads it first. False everywhere else."""
    try:
        return bool(getattr(os.stat(p), "st_flags", 0) & 0x40000000)
    except OSError:
        return False


def _norm_title(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower().replace("\\'", "").replace("'", "")).strip()


def _probe_tags(p: Path) -> dict:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags", "-of", "json",
                            str(p)], capture_output=True, text=True, timeout=180)
        f = json.loads(r.stdout or "{}").get("format") or {}
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return {}
    tags = {str(k).lower(): str(v) for k, v in (f.get("tags") or {}).items()}
    try:
        secs = round(float(f.get("duration") or 0), 2)
    except (TypeError, ValueError):
        secs = 0.0
    return {"seconds": secs, "title": tags.get("title", "").replace("\\'", "'"), "artist": tags.get("artist", ""),
            "genre": tags.get("genre", "")}


def _epidemic_meta(mcp, title: str, artist: str) -> dict:
    """Epidemic's own id, bpm, mood / genre / production tags of a library track found by its title (free search)."""
    try:
        d = mcp.call("SearchRecordings", {"query": {"term": title}, "first": 15}, tries=2)
    except RuntimeError:
        return {}
    best = None
    aw = set(_norm_title(artist).split())
    for node in (d.get("recordings") or {}).get("nodes") or []:
        r = node.get("recording") or node
        if _norm_title(r.get("title")) != _norm_title(title):
            continue
        arts = set(" ".join(_norm_title(c["artist"]["name"]) for c in r.get("credits") or []
                            if c.get("artist")).split())
        sc = len(aw & arts)
        if best is None or sc > best[0]:
            best = (sc, r)
    if best is None:
        return {}
    r = best[1]
    tags = [(t.get("displayName"), (t.get("dimension") or {}).get("name")) for t in r.get("tags") or []]
    return {"epidemic_id": r.get("id"), "bpm": r.get("bpm") or 0,
            "moods": [n for n, d_ in tags if d_ == "mood"], "genres": [n for n, d_ in tags if d_ == "genre"],
            "prod": [n for n, d_ in tags if d_ == "production genre"]}


def build_catalog(log=print, epidemic: bool = True) -> Path:
    """assets/music/catalog.json from what the library holds: one row per recording (copies in other shelves
    deduplicated by size), its file + copies, title / artist / seconds / genre (ID3, read from a local copy when
    there is one), the shelves it sits on, and — when Epidemic answers — its Epidemic id, bpm and mood / genre /
    production tags; "bases" (dramatic / quiet / inspiring) from those. Rows of an earlier catalogue are reused
    (no file is read twice)."""
    files = sorted(p for p in MUSIC_DIR.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_EXT
                   and not p.name.startswith(".")) if MUSIC_DIR.is_dir() else []
    try:
        old = {int(r["bytes"]): r for r in json.loads(CATALOG.read_text(encoding="utf-8")).get("tracks") or []
               if isinstance(r, dict) and r.get("bytes")}
    except (OSError, ValueError, AttributeError, TypeError):
        old = {}
    groups = {}
    for p in files:
        groups.setdefault(p.stat().st_size, []).append(p)
    mcp = None
    if epidemic and preflight(log)[0]:
        mcp = _MCP()
    tracks = []
    for size, copies in sorted(groups.items()):
        copies = sorted(copies, key=lambda c: (_dataless(c), c.as_posix()))
        rel = [c.relative_to(MUSIC_DIR).as_posix() for c in copies]
        prev = old.get(size) or {}
        meta = {k: prev[k] for k in ("seconds", "title", "artist", "genre") if prev.get(k)}
        if not meta.get("title") or not meta.get("seconds"):
            meta.update({k: v for k, v in _probe_tags(copies[0]).items() if v})
        title = meta.get("title") or re.sub(r"\s*\([^)]*\)", "", re.sub(r"^ES_", "", copies[0].stem)).split(" - ")[0].strip()
        epi = {k: prev[k] for k in ("epidemic_id", "bpm", "moods", "genres", "prod") if k in prev}
        if mcp is not None and not epi.get("epidemic_id"):
            epi = _epidemic_meta(mcp, title, meta.get("artist", "")) or epi
        shelves = sorted({part.lower() for r in rel for part in Path(r).parts[:-1]})
        tracks.append({"rec": epi.get("epidemic_id") or f"{_norm_title(title)}|{_norm_title(meta.get('artist'))}",
                       "file": rel[0], "copies": rel[1:], "bytes": size, "title": title,
                       "artist": meta.get("artist", ""), "seconds": meta.get("seconds") or 0.0,
                       "genre": meta.get("genre", ""), "epidemic_id": epi.get("epidemic_id"), "bpm": epi.get("bpm") or 0,
                       "moods": epi.get("moods") or [], "genres": epi.get("genres") or [], "prod": epi.get("prod") or [],
                       "shelves": shelves, "bases": _bases_of(epi.get("moods"), shelves)})
        log(f"  {title[:30]:<30} {', '.join(tracks[-1]['moods'][:3]) or '-':<34} {len(rel)} file(s)")
    data = {"v": 1, "built": time.strftime("%Y-%m-%d %H:%M"),
            "note": "Made by `python epidemic_sound.py catalog` (autostyle v2 local music fallback). One row per "
                    "recording; tags are Epidemic Sound's own (found by title) — nothing here was listened to.",
            "tracks": tracks}
    CATALOG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CATALOG.with_name(CATALOG.name + ".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CATALOG)
    log(f"catalog: {len(tracks)} recordings from {len(files)} files -> {CATALOG}")
    return CATALOG


def load_catalog() -> list:
    """The local library as catalogue rows whose file exists (a local copy before an iCloud-evicted one), plus every
    audio file the catalogue does not know (a buyer's own tracks: their folder names are their tags)."""
    try:
        rows = json.loads(CATALOG.read_text(encoding="utf-8")).get("tracks") or []
    except (OSError, ValueError, AttributeError):
        rows = []
    out, known = [], set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        names = [n for n in [r.get("file")] + list(r.get("copies") or []) if n]
        known.update(names)
        paths = sorted((MUSIC_DIR / n for n in names if (MUSIC_DIR / n).is_file()), key=_dataless)
        if paths:
            out.append(dict(r, path=str(paths[0])))
    by_rec = {}                                         # one recording, two files (a full track and its edit): the longer
    for r in out:
        k = r.get("rec")
        if k in by_rec:
            a, b = by_rec[k], r
            keep, other = (a, b) if float(a.get("seconds") or 0) >= float(b.get("seconds") or 0) else (b, a)
            by_rec[k] = dict(keep, artist=keep.get("artist") or other.get("artist") or "")
        else:
            by_rec[k] = r
    out = list(by_rec.values())
    if MUSIC_DIR.is_dir():
        for p in sorted(MUSIC_DIR.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in AUDIO_EXT or p.name.startswith("."):
                continue
            rel = p.relative_to(MUSIC_DIR).as_posix()
            if rel in known:
                continue
            shelves = [x.lower() for x in Path(rel).parts[:-1]]
            out.append({"rec": rel, "file": rel, "title": p.stem, "artist": "", "seconds": 0.0, "bpm": 0,
                        "moods": [], "genres": [], "prod": [], "shelves": shelves, "bases": _bases_of([], shelves),
                        "path": str(p), "epidemic": False})
    return out


def _local_score(e: dict, cfg: dict, base: str):
    local = cfg.get("local") if isinstance(cfg.get("local"), dict) else {}
    words = {str(w).lower() for w in list(e.get("moods") or []) + list(e.get("genres") or [])
             + list(e.get("prod") or []) + list(e.get("shelves") or [])}
    shunned = any(str(s).lower() in words for s in local.get("shun") or [])
    sc = sum(float(v) for k, v in (local.get("want") or {}).items() if str(k).lower() in words)
    sc += 2.0 if base in (e.get("bases") or []) else -1.5
    if e.get("bpm"):                                    # out of the band costs more than the pick tolerance (2.0)
        sc += 0.5 if _in_band(e.get("bpm"), cfg) else -3.0
    return sc - (8.0 if shunned else 0.0), shunned


def _local_pick(cat: list, cfg: dict, base: str, used: set, salt: int, prev, recent=()) -> tuple:
    """(row, score) — the library track that fits this act best and was not used yet (never the previous one);
    inside the bpm band unless no track is; one this channel used lately only when nothing fresh is left; the
    job's salt turns over the best few so two videos of one vibe do not open alike."""
    scored = sorted(((_local_score(e, cfg, base), e) for e in cat), key=lambda x: -x[0][0])
    ok = [x for x in scored if not x[0][1]] or scored
    ok = [x for x in ok if _in_band(x[1].get("bpm"), cfg)] or ok
    fresh = [x for x in ok if x[1]["rec"] not in used and x[1]["rec"] != prev] or \
            [x for x in ok if x[1]["rec"] != prev] or ok
    fresh = [x for x in fresh if x[1]["rec"] not in recent] or fresh
    top = [x for x in fresh[:3] if x[0][0] >= fresh[0][0][0] - 2.0]
    (sc, _shunned), e = top[salt % len(top)]
    return e, sc


def _local_music(job: Path, look: dict, total: float, sections: list, wins: list, info: dict, cfg: dict, lh: str,
                 turn: str, why: str, log):
    """The fallback bed: one library track per act, chosen by the vibe, on the same windows; music_plan.json says
    "fallback": true. None when there is no library either (the channel's usual music then)."""
    snd = look.get("sound") or {}
    vibe = str(snd.get("vibe") or "")
    cat = load_catalog()
    bases = cfg.get("bases") if isinstance(cfg.get("bases"), dict) else {}
    salt = int(hashlib.sha1(job.name.encode("utf-8")).hexdigest(), 16)
    tracks, used, prev = [], set(), None
    recent = _recent_picks(job)
    for i, ((a, b, mood, title), w) in enumerate(zip(sections, wins)):
        if not cat:
            break
        base = bases.get(_mood_key(cfg, mood)) or bases.get(mood) or bases.get("") or "dramatic"
        e, sc = _local_pick(cat, cfg, base, used, salt + i, prev, recent)
        used.add(e["rec"])
        prev = e["rec"]
        tracks.append({"t0": round(a, 2), "t1": round(b, 2), "s": w["s"], "e": w["e"], "in": w["in"],
                       "out": w["out"], "mood": mood, "base": base, "chapter": title, "file": e["file"],
                       "path": e["path"], "seconds": e.get("seconds") or 0.0, "title": e.get("title"),
                       "artist": e.get("artist"), "bpm": e.get("bpm") or 0, "tags": (e.get("moods") or [])[:4],
                       "score": round(sc, 2), "local": True, "epidemic": e.get("epidemic", True),
                       "rec": e.get("rec")})
    _write_plan(job, {"v": 2, "sig": None, "look": lh, "vibe": vibe, "turn": turn, "fallback": True, "reason": why,
                      "chapters_from": info.get("src"), "phrases": cfg.get("music") or {}, "tracks": tracks})
    _remember_picks(job, [t.get("rec") for t in tracks])
    picked ="; ".join(f"[{t['mood'] or '-'}] {t['title']}" for t in tracks)
    if str(why).startswith("no EPIDEMIC_API_KEY"):      # no key at all (a buyer without Epidemic): one plain line
        log(f"  music: no Epidemic Sound key — library music for the vibe '{vibe}': "
            + (picked or "none in the library, the channel's usual music plays"))
    else:                                               # Epidemic is down / refuses the key: loud, check the video
        _loud(log, f"MUSIC FALLBACK — Epidemic Sound did not answer ({why}).",
              (f"This video's music comes from the local library, chosen for the vibe '{vibe}': " + picked)
              if tracks else "There is no local library either: the channel's usual music plays (or none).",
              "Check the music before this video goes out — job/sound/music_plan.json says \"fallback\": true.")
    if not tracks:
        return None
    try:
        return _bed_v2(job, tracks, total, name="_bed_local.flac", library=True)
    except Exception as e:                              # noqa: BLE001
        log(f"  music: the local bed was not joined — {type(e).__name__}: {str(e)[:140]}")
        return None


# ── CLI ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _load_key() -> None:
    if available() or not (HERE / ".env").exists():
        return
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("EPIDEMIC_API_KEY="):
            os.environ["EPIDEMIC_API_KEY"] = line.split("=", 1)[1].strip().strip("'\"")


def _dry(vibes: list, search: bool) -> None:
    """Every act of each vibe: its mood word, base, Epidemic phrase and slugs; the local pick; with --search the
    Epidemic recording a section would get (free searches; no edit, no download)."""
    import sys as _sys
    _sys.path.insert(0, str(HERE))
    from lookreg import sound as reg
    cat = load_catalog()
    mcp = _MCP() if search and preflight(print)[0] else None
    drafts = os.environ.get("AUTOSTYLE_DRAFTS")
    os.environ["AUTOSTYLE_DRAFTS"] = "1"                # show every vibe as it is, drafts too (adapt() gates them)
    try:
        frags = {v: reg.adapt({"music": {"vibe": v, "acts": reg.VIBES[v]["params"]["acts"]}, "analysis": {}})
                 .get("sound") or {} for v in (vibes or list(reg.VIBES)) if v in reg.VIBES}
    finally:
        if drafts is None:
            os.environ.pop("AUTOSTYLE_DRAFTS", None)
        else:
            os.environ["AUTOSTYLE_DRAFTS"] = drafts
    for v, frag in frags.items():
        cfg = frag.get("epidemic") or {}
        acts = list(cfg.get("arc") or [])
        print(f"\n== {v} [{reg.VIBES[v].get('status')}]: bpm {cfg.get('bpm')}, rel {frag.get('music_rel_db')} dB, "
              f"duck {frag.get('duck_db')} dB, chapter turns {frag.get('chapter_turn')}, sfx {frag.get('sfx_flavor')}")
        print(f"   avoid (whole words): {', '.join(cfg.get('avoid') or [])}")
        print(f"   never genres: {', '.join(cfg.get('genres_not') or []) or '-'}")
        used, prev, eused = set(), None, set()
        for i, m in enumerate(acts):
            base = (cfg.get("bases") or {}).get(m, "dramatic")
            line = f"   {m:<13} {base:<9} \"{cfg['music'][m]}\"  slugs {','.join((cfg.get('slugs') or {}).get(m) or [])}"
            if cat:
                e, sc = _local_pick(cat, cfg, base, used, i, prev)
                used.add(e["rec"])
                prev = e["rec"]
                line += f"\n{'':>27}local: {e.get('title')} — {e.get('artist')} ({sc:+.1f})"
            if mcp is not None:
                try:
                    r = _pick_v2(mcp, cfg["music"][m], 120.0, eused, i, cfg, m)
                    eused.add(r.get("id"))
                    arts = ", ".join(c["artist"]["name"] for c in r.get("credits") or [] if c.get("role") == "MAIN_ARTIST")
                    tags = ", ".join(t.get("displayName") for t in (r.get("tags") or [])[:5])
                    band = "" if _in_band(r.get("bpm"), cfg) else "  !! OUT OF THE BPM BAND"
                    line += f"\n{'':>27}epidemic: {r.get('title')} — {arts} ({r.get('bpm')} bpm; {tags}){band}"
                except Exception as e:                  # noqa: BLE001
                    line += f"\n{'':>27}epidemic: none — {str(e)[:80]}"
            print(line)


if __name__ == "__main__":
    import sys as _sys
    _load_key()
    _args = _sys.argv[1:]
    if _args[:1] == ["preflight"]:
        print(preflight(print, force=True))
    elif _args[:1] == ["catalog"]:
        build_catalog(print, epidemic="--no-epidemic" not in _args)
    elif _args[:1] == ["dry"]:
        _dry([a for a in _args[1:] if not a.startswith("--")], "--search" in _args)
    else:
        print(__doc__)
