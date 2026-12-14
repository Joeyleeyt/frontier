"""intros/whois/voices.py — the WHO IS intro's voice montage, automatic for any person: REAL people saying the name
(different broadcasts / videos, short and clean), then ONE real sentence that holds a key word ("...the most powerful
woman in North Korea"). Built from the hand-made Kim Yo Jong montage of 2026-10-15 (~/frontier_refs/whois/kyj/voice).

    montage(mv, "Kim Yo Jong", ["powerful", "dangerous"], work) -> {"names": [...], "line": {...}|None, "spares", "notes"}
    python3 -m intros.whois.voices "Sam Altman" --keys powerful,genius,dangerous --work /tmp/x

Routes (one function): 1. YouTube — only when a 20 s probe (`yt-dlp --simulate` of a known video through Frontier's
youtube.ytdlp()) passes, and for at most half the time box: soundbites.search -> soundbites.words_of (caption word
times) -> <=10 s audio sections around the hits. 2. Internet Archive TV News (voices_tv.py), whenever YouTube is refused
or left gaps: GDELT caption search -> the Archive's ~40 s clip windows (CNN, FOX, MSNBC, BBC, CNBC, Bloomberg, C-SPAN).
Then per window: whisper word times (small.en, while the next windows still download) -> acoustic edges from the
envelope (voices_audio.span_candidates: whisper is often 0.1-0.3 s off) -> cut 40-80 ms before / 60-120 ms after where
the pause allows -> two-pass loudnorm -16 LUFS, 10/30 ms fades -> GATES: small.en on the cut (plain and padded with
silence) and then medium on the cut must hear ONLY the name / ONLY the sentence; a cut into a word (edge level) and a
measured music bed are rejected; a line must be about a person ("the most powerful woman in...", not "powerful
technology"). Names: one per broadcast, shortest speech first, alternating male/female when the pitch tells.
Everything is cached under `work` (work/_voices/...); the call is time-boxed (FRONTIER_WHOIS_VOICES_S, default 600 s)
and returns what it has, with notes. Whisper runs nice'd in one separate process at a time (voices_asr.py), at most 2
downloads at once. No Claude call is needed; `mv` is accepted for the preset's signature and not used."""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from . import voices_asr as asr
from . import voices_audio as au
from . import voices_tv as tv

FRONTIER = Path(__file__).resolve().parents[2]
VERSION = 20
ASR_WINDOW = os.environ.get("FRONTIER_WHOIS_ASR_WINDOW", "small.en")     # word times in the windows
ASR_PRE = os.environ.get("FRONTIER_WHOIS_ASR_PRE", "small.en")           # quick gate on every cut (plain + padded)
ASR_VERIFY = os.environ.get("FRONTIER_WHOIS_ASR_VERIFY", "medium")       # the final gate on the survivors
PROBE_VID = "jNQXAC9IVRw"                                                # "Me at the zoo"
STOP = {"the", "a", "an", "of", "to", "and", "in", "is", "was", "his", "her", "their", "that", "who", "for", "on",
        "with", "as", "at", "by", "from", "but", "or", "so", "be", "are", "has", "have", "had", "this", "it", "its",
        "my", "your", "our", "very", "more", "most", "really"}
PERSON_N = {"man", "woman", "person", "people", "guy", "ceo", "leader", "figure", "executive", "founder", "boss",
            "player", "billionaire", "entrepreneur", "investor", "men", "women", "individual", "sister", "brother",
            "daughter", "son", "wife", "husband", "politician", "official", "dictator", "voice", "mind", "minds",
            "names", "name", "player", "persons", "human", "humans", "celebrity", "star", "king", "queen", "ruler"}
PRON = {"he", "hes", "she", "shes", "him", "her", "his", "himself", "herself"}
THING = {"technology", "technologies", "ai", "tool", "tools", "model", "models", "system", "systems", "thing",
         "things", "it", "chip", "chips", "software", "computer", "computers", "weapon", "weapons", "force",
         "forces", "engine", "engines", "idea", "ideas", "argument", "story", "data", "algorithm", "algorithms",
         "product", "products", "app", "apps", "platform", "network", "networks", "machine", "machines",
         "intelligence", "agi", "superintelligence", "version", "versions", "feature", "features", "company",
         "companies", "country", "countries", "missile", "missiles", "bomb", "bombs", "storm", "drug", "drugs",
         "stuff", "way", "ways", "tech", "code", "image", "images", "video", "videos", "bot", "bots", "chatbot"}
END_BAD = {"behind", "about", "into", "over", "under", "between", "through", "after", "before", "during", "without",
           "within", "like", "than", "because", "while", "if", "when", "where", "whose", "whom", "which", "not", "just",
           "also", "even", "only", "will", "would", "can", "could", "should", "may", "might", "must", "did", "does",
           "do", "being", "says", "said", "say", "told", "called", "named"}
CONT = {"at", "in", "on", "right", "and", "but", "who", "that", "which", "because", "with", "for", "as", "after",
        "since", "when", "while", "today", "now", "so", "according", "says", "said"}
STARTERS = {"he", "she", "it", "this", "that", "there", "they", "we", "i", "you", "the", "a", "an", "and", "but", "so",
            "what", "who", "which", "now", "here", "today", "well", "yes", "no", "his", "her", "its", "our", "their"}
PRED = {"is", "was", "are", "were", "be", "been", "being", "become", "became", "becomes", "seems", "looks", "remains",
        "s", "its", "hes", "shes", "theyre", "im", "youre"}


# ── names and words ───────────────────────────────────────────────────────────────────────────────────────────
def _norm(w) -> str:
    s = unicodedata.normalize("NFKD", str(w).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if not unicodedata.combining(c)))


def _forms(who: str, aliases) -> list:
    out = []
    for f in [who] + list(aliases or []):
        toks = [t for t in re.split(r"[\s\-‐-―]+", str(f)) if _norm(t)]
        n = "".join(_norm(t) for t in toks)
        if n and n not in [x["n"] for x in out]:
            out.append({"text": str(f).strip(), "n": n, "first": _norm(toks[0]), "ntok": len(toks)})
    return out


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def _name_hits(words: list, forms: list) -> list:
    """Word-index spans whose joined text is a form of the name (fuzzy: whisper and captions spell transliterated
    names their own way). Possessives ("Altman's") are marked: the cut would carry the 's'."""
    toks = [_norm(w["word"]) for w in words]
    hits, i = [], 0
    while i < len(words):
        best = None
        if toks[i]:
            for f in forms:
                if _ratio(toks[i], f["first"]) < 0.6:
                    continue
                for n in range(1, f["ntok"] + 3):
                    j = i + n - 1
                    if j >= len(words):
                        break
                    joined = "".join(toks[i:j + 1])
                    if len(joined) > len(f["n"]) + 3:
                        break
                    r = _ratio(joined, f["n"])
                    if r >= 0.84 and (best is None or r > best[2]):
                        best = (i, j, r)
        if best:
            last = words[best[1]]["word"].lower().strip()
            poss = bool(re.search(r"(['’]s|s['’])\W*$", last))
            hits.append({"i": best[0], "j": best[1], "ratio": round(best[2], 3), "possessive": poss})
            i = best[1] + 1
        else:
            i += 1
    return hits


def _key_hits(words: list, keys: list) -> list:
    toks = [_norm(w["word"]) for w in words]
    out = []
    for rank, k in enumerate(keys):
        kt = [_norm(t) for t in str(k).split() if _norm(t)]
        if not kt:
            continue
        for i in range(len(toks) - len(kt) + 1):
            if all(toks[i + m] == kt[m] or (len(kt[m]) >= 5 and toks[i + m].startswith(kt[m]) and
                                             len(toks[i + m]) <= len(kt[m]) + 2) for m in range(len(kt))):
                out.append({"key": k, "rank": rank, "i": i, "j": i + len(kt) - 1})
    return out


def _is_name(text: str, forms: list) -> bool:
    toks = [t for t in str(text).split() if _norm(t)]
    if not toks or re.search(r"['’]s\b", str(text).lower()):
        return False
    joined = "".join(_norm(t) for t in toks)
    ok = [f for f in forms if _ratio(joined, f["n"]) >= 0.84]
    return bool(ok) and any(len(joined) <= len(f["n"]) + 1 and len(toks) <= f["ntok"] + 1 for f in ok)


def _is_line(text: str, expect: str, key: str) -> bool:
    """The cut says the expected phrase and nothing more: same words (fuzzy), the key word in it, no extra word at
    either edge (a weak first 'the' may be lost)."""
    tt = [_norm(t) for t in str(text).split() if _norm(t)]
    et = [_norm(t) for t in str(expect).split() if _norm(t)]
    kt = [_norm(t) for t in str(key).split() if _norm(t)]
    if not tt or not et:
        return False
    j, e = "".join(tt), "".join(et)
    if not all(k[:5] in j for k in kt) or _ratio(j, e) < 0.8 or len(tt) > len(et) + 1:
        return False
    if re.search(r"[-\u2014\u2013]\W*$", str(text).strip()) and _ratio(tt[-1], et[-1]) < 0.9:
        return False          # whisper marks a word cut off at the end ("comp-"); "tech-" = whole word, voice goes on
    first_ok = _ratio(tt[0], et[0]) >= 0.7 or (len(et) > 1 and _ratio(tt[0], et[1]) >= 0.7)
    last_ok = _ratio(tt[-1], et[-1]) >= 0.85
    return first_ok and last_ok


def _about_person(words: list, i: int, j: int, k0: int, k1: int, forms: list) -> float:
    """How surely the phrase words[i..j] says the key word OF A PERSON: 'the most powerful woman in North Korea',
    'he is the most dangerous man', 'Sam Altman is a genius' (+); 'powerful technology', 'a dangerous tool' (-)."""
    toks = [_norm(w["word"]) for w in words]
    ph = toks[i:j + 1]
    sc = 0.0
    nxt = toks[k1 + 1] if k1 + 1 <= j else ""
    nxt2 = toks[k1 + 2] if k1 + 2 <= j else ""
    if nxt in THING or (nxt in ("new", "kind", "type", "piece", "form", "set") and nxt2):
        sc -= 4.0
    if nxt in PERSON_N or nxt2 in PERSON_N and nxt in ("young", "old", "new", "most", "single", "second", "third"):
        sc += 3.0
    before = toks[max(i, k0 - 3):k0]
    if "most" in before or "least" in before:
        sc += 1.0
    ctx = toks[max(0, i - 4):j + 1]                          # a little context before the phrase counts too
    sur = {_norm(f["text"].split()[-1]) for f in forms if len(_norm(f["text"].split()[-1])) >= 4}
    named = bool(_name_hits(words[i:j + 1], forms)) or bool(set(ctx) & sur)
    if named:
        sc += 2.5
    elif set(ctx) & PRON:
        sc += 1.5
    if k1 == j:                                               # ends on the key word: only as a predicate
        pre = toks[max(i, k0 - 4):k0]
        if not (set(pre) & PRED) or not re.search(r"[.!?]\W*$", words[j]["word"]):
            sc -= 4.0
    if set(ph) & THING and not named and not set(ph) & PERSON_N:
        sc -= 1.5
    if set(ph) & {"i", "im", "me", "my", "myself", "ive", "id", "ill"}:
        sc -= 4.0                                             # the speaker about himself, not about the subject
    if nxt in ("men", "women", "people", "persons", "names", "minds", "humans") and \
            "oneof" not in "".join(toks[max(0, k0 - 5):k0]):
        sc -= 3.0                                             # "the two most powerful men" is about others
    names_n = {t for f in forms for t in (_norm(x) for x in f["text"].split())}
    for m in range(i, k0):                                    # "Wong is the most important person": someone else
        w_ = str(words[m]["word"]).strip()
        if w_[:1].isupper() and _norm(w_) not in names_n and _norm(w_) not in STARTERS and m + 1 <= k0 and \
                toks[m + 1] in ("is", "was", "s", "has", "will", "would"):
            sc -= 3.0
            break
    return sc


def _quiet(e, a: float, b: float, ref_a: float, ref_b: float) -> float:
    """How far (dB) the quietest frame in a..b sits under the loud part of ref_a..ref_b (a real pause: >= 20 dB)."""
    if e is None:
        return 0.0
    i, j = au.t2i(max(0.0, a)), au.t2i(b)
    ri, rj = au.t2i(max(0.0, ref_a)), au.t2i(ref_b)
    if j <= i or rj <= ri or rj >= len(e):
        return 0.0
    return float(np.percentile(e[ri:rj + 1], 90) - e[i:j + 1].min())


def _line_spans(words: list, hit: dict, forms: list, k: int = 3, e=None) -> list:
    """Phrases around a key word that could stand alone: start at a sentence/clause start or a pause, end at a
    sentence end or a pause, 1.3-2.3 s best (1.0-3.0 s allowed), about a person, no dangling 'the'/'of' at the end."""
    k0, k1 = hit["i"], hit["j"]
    out = []
    for i in range(max(0, k0 - 10), k0 + 1):
        for j in range(k1, min(len(words), k1 + 10)):
            ws, we = words[i]["start"], words[j]["end"]
            d = we - ws
            if d < 1.0 or d > 3.0:
                continue
            prev = words[i - 1] if i > 0 else None
            nxt = words[j + 1] if j + 1 < len(words) else None
            gb = ws - prev["end"] if prev else 1.0
            ga = nxt["start"] - we if nxt else 1.0
            if e is not None:                                 # whisper glues words: the envelope knows the pauses
                if gb < 0.2 and _quiet(e, ws - 0.3, ws + 0.05, ws, ws + 0.3) >= 25:
                    gb = 0.2
                if ga < 0.08 and _quiet(e, we - 0.05, we + 0.25, we - 0.3, we) >= 20:
                    ga = 0.08
            sc = 0.0
            if prev is None or re.search(r"[.?!]\W*$", prev["word"]):
                sc += 2
            elif re.search(r"[,;:]\W*$", prev["word"]):
                sc += 1
            sc += 1.5 if gb >= 0.2 else 0.7 if gb >= 0.08 else 0
            if re.search(r"[.?!]\W*$", words[j]["word"]):
                sc += 2
            elif re.search(r"[,;:]\W*$", words[j]["word"]):
                sc += 1
            elif nxt is not None and _norm(nxt["word"]) in CONT and _norm(words[j]["word"]) not in STOP | END_BAD:
                sc += 1.2                                     # "...people in tech | at the moment": a clause ends
            sc += 1.5 if ga >= 0.2 else 0.7 if ga >= 0.08 else 0
            sc += 2.5 if 1.3 <= d <= 2.3 else 1.0 if 1.15 <= d <= 2.6 else -1.0
            first, last = _norm(words[i]["word"]), _norm(words[j]["word"])
            if first in ("and", "but", "so", "or", "because", "that", "which", "of", "to", "a", "an", "it", "yes",
                         "okay", "ok", "well", "um", "uh"):
                sc -= 1.5
            if last in STOP or last in END_BAD:
                sc -= 3
            rel = _about_person(words, i, j, k0, k1, forms)
            sc += rel
            if _norm(words[i]["word"]) in {_norm(f["text"].split()[-1]) for f in forms} | {f["first"] for f in forms}:
                sc += 1.0                                     # the line names him: "Altman is one of the most ..."
            sc += 1.0 if hit["rank"] == 0 else 0.5 if hit["rank"] == 1 else 0.0
            out.append({"i": i, "j": j, "ws": ws, "we": we, "dur": round(d, 3), "score": round(sc, 2),
                        "rel": rel, "text": " ".join(w["word"] for w in words[i:j + 1]), "key": hit["key"],
                        "ki": k0, "kj": k1})
    out = [c for c in out if c["rel"] >= 0.5]                # a line about a thing is no line about a person
    out.sort(key=lambda c: -c["score"])
    return out[:k]


# ── fetching windows while whisper reads the ones already there ────────────────────────────────────────────────
def _asr_item(w: dict, A: Path) -> dict:
    return {"in": w["wav16"], "out": str(A / f"{w['id']}.{ASR_WINDOW}.json"), "model": ASR_WINDOW}


def _fetch_all(plans: list, fetch, A: Path, deadline: float, log, on_chunk=None, chunk: int = 6) -> list:
    """Download (2 at a time) and whisper (one process) at the same time: every `chunk` finished windows go to
    whisper while the rest keep downloading, and `on_chunk(windows)` cuts and verifies them right away — on a busy
    machine the time box then still ends with clips instead of with transcripts."""
    import concurrent.futures as cf
    wins, ready = [], []
    ex = ThreadPoolExecutor(2)
    futs = [ex.submit(fetch, p) for p in plans]
    try:
        for fu in as_completed(futs, timeout=max(1.0, deadline - 60 - time.time())):
            try:
                w = fu.result()
            except Exception:                                  # noqa: BLE001 - one bad window is skipped
                w = None
            if w:
                wins.append(w)
                ready.append(w)
            if len(ready) >= chunk and time.time() < deadline - 60:
                asr.transcribe([_asr_item(x, A) for x in ready], deadline - 60, log)
                if on_chunk:
                    on_chunk(ready)
                ready = []
    except cf.TimeoutError:
        log("  whois voices: downloads stopped by the time box")
    finally:
        ex.shutdown(wait=False, cancel_futures=True)          # a stuck download never holds the call
    if ready and on_chunk and time.time() < deadline - 40:
        on_chunk(ready)
    return wins


# ── the probe and the YouTube route ───────────────────────────────────────────────────────────────────────────
def _frontier_imports():
    if str(FRONTIER) not in sys.path:
        sys.path.insert(0, str(FRONTIER))


def youtube_ok(C: Path, log=print) -> tuple:
    """(ok, why): one `yt-dlp --simulate` of a known video through Frontier's own yt-dlp settings, time-boxed 20 s.
    Remembered for 15 minutes. (A pass is no promise: some videos may still be refused — the route then stops early.)"""
    f = C / "yt_probe.json"
    try:
        if f.exists() and time.time() - f.stat().st_mtime < 900:
            d = json.loads(f.read_text())
            return bool(d.get("ok")), d.get("why", "")
    except ValueError:
        pass
    ok, why = False, ""
    try:
        _frontier_imports()
        import youtube
        cmd = youtube.ytdlp(PROBE_VID)
        if not cmd:
            why = "no yt-dlp"
        else:
            p = subprocess.run(cmd + ["--simulate", "-q", "--no-warnings",
                                      f"https://www.youtube.com/watch?v={PROBE_VID}"],
                               capture_output=True, text=True, timeout=20)
            ok = p.returncode == 0
            why = "ok" if ok else next((ln.strip() for ln in (p.stderr or "").splitlines() if "ERROR" in ln),
                                       f"exit {p.returncode}")[:200]
    except subprocess.TimeoutExpired:
        why = "no answer in 20 s"
    except Exception as e:                                    # noqa: BLE001
        why = f"{type(e).__name__}: {str(e)[:150]}"
    C.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"ok": ok, "why": why, "t": time.time()}))
    return ok, why


def _yt_windows(who: str, keys: list, forms: list, C: Path, deadline: float, log, A: Path, on_chunk=None) -> list:
    """YouTube: search -> caption words -> <=10 s audio sections around name / key hits -> windows (whispered)."""
    _frontier_imports()
    import soundbites
    import youtube
    ytw = C / "yt"
    ytw.mkdir(parents=True, exist_ok=True)
    qs = [f'"{who}"', f"{who} interview", f"who is {who}", f"{who} news"] + [f"{who} {k}" for k in keys[:2]]
    vids, seen = [], set()
    sur = _norm(forms[0]["text"].split()[-1])
    for q in qs:
        if time.time() > deadline - 150:
            break
        try:
            rows = soundbites.search(q, 12)
        except Exception as e:                                # noqa: BLE001
            log(f"  whois voices: YouTube search {q!r}: {type(e).__name__}")
            continue
        for r in rows:
            t = _norm(r.get("title", ""))
            if r["id"] in seen or not (any(f["n"] in t for f in forms) or (len(sur) >= 5 and sur in t)):
                continue
            if float(r.get("duration") or 0) > 3 * 3600:
                continue
            seen.add(r["id"])
            vids.append(r)
    vids = vids[:18]
    log(f"  whois voices: YouTube — {len(vids)} candidate videos")
    refused = [0]

    def words(r):
        if time.time() > deadline - 120 or refused[0] >= 4:
            return r, []
        try:
            ws = soundbites.words_of(r["id"], ytw)
        except Exception:                                     # noqa: BLE001
            ws = []
        if not ws and not (ytw / "info" / f"{youtube._safe(r['id'])}.info.json").exists():
            refused[0] += 1                                   # no info file: YouTube said no (not just no captions)
        return r, ws
    import concurrent.futures as cf
    name_plans, line_plans = [], []
    got_words = []
    ex = ThreadPoolExecutor(2)
    futs = [ex.submit(words, r) for r in vids]
    try:
        for fu in as_completed(futs, timeout=max(1.0, deadline - 120 - time.time())):
            try:
                got_words.append(fu.result())
            except Exception:                                 # noqa: BLE001
                pass
    except cf.TimeoutError:
        log("  whois voices: YouTube captions stopped by the time box")
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    if True:
        for r, ws in got_words:
            if not ws:
                continue
            cw = [{"start": a, "end": b, "word": w} for a, b, w in ws]
            got = []
            for h in _name_hits(cw, forms):
                if h["possessive"]:
                    continue
                i, j = h["i"], h["j"]
                gb = cw[i]["start"] - cw[i - 1]["end"] if i > 0 else 1.0
                ga = cw[j + 1]["start"] - cw[j]["end"] if j + 1 < len(cw) else 1.0
                got.append((min(gb, 0.6) + min(ga, 0.6), cw[i]["start"] - 2.0, cw[j]["end"] + 2.5))
            got.sort(key=lambda g: -g[0])
            for sc, a, b in got[:2]:
                name_plans.append((sc, r, "name", max(0.0, a), min(b, max(0.0, a) + 10.0)))
            for h in _key_hits(cw, keys):
                i0, j0 = max(0, h["i"] - 8), min(len(cw) - 1, h["j"] + 6)
                rel = _about_person(cw, i0, j0, h["i"], h["j"], forms)
                if rel < 0.5:
                    continue
                line_plans.append((rel - 0.3 * h["rank"], r, "line", max(0.0, cw[h["i"]]["start"] - 4.5),
                                   cw[h["j"]]["end"] + 3.5))
    if refused[0] >= 4:
        log("  whois voices: YouTube refuses most videos now — 90 s more for it, then the TV route")
        deadline = min(deadline, time.time() + 150)
    name_plans.sort(key=lambda p: -p[0])
    line_plans.sort(key=lambda p: -p[0])
    per = {}
    lp = []
    for p in line_plans:                                      # the 8 best line spots, 2 per video at most
        if per.get(p[1]["id"], 0) < 2:
            per[p[1]["id"]] = per.get(p[1]["id"], 0) + 1
            lp.append(p)
        if len(lp) >= 5:
            break
    plans = [(r, k, a, min(b, a + 10.0)) for _, r, k, a, b in name_plans[:14] + lp]
    log(f"  whois voices: YouTube — {len(plans)} sections to fetch")

    def fetch(p):
        r, kind, a, b = p
        if time.time() > deadline - 90:
            return None
        base = ytw / f"{youtube._safe(r['id'])}_{a:.1f}_{b:.1f}"
        wav, wav16 = base.with_suffix(".wav"), Path(str(base) + "_16k.wav")
        if not (wav.exists() and wav16.exists()):
            got = [g for g in sorted(ytw.glob(base.name + ".*")) if g.suffix not in (".wav", ".part", ".ytdl", ".json")]
            if not got:
                try:
                    subprocess.run(youtube.ytdlp(r["id"]) + ["-q", "--no-warnings", "-f", "ba/b",
                                                             "--download-sections", f"*{a:.2f}-{b:.2f}",
                                                             "--force-keyframes-at-cuts", "-o", str(base) + ".%(ext)s"]
                                   + youtube._source(r["id"], ytw), capture_output=True, text=True, timeout=60)
                except subprocess.TimeoutExpired:
                    return None
                got = [g for g in sorted(ytw.glob(base.name + ".*"))
                       if g.suffix not in (".wav", ".part", ".ytdl", ".json")]
            if not got:
                return None
            try:
                au.to_wavs(got[0], wav, wav16)
            except Exception:                                 # noqa: BLE001
                return None
        return {"id": f"yt_{youtube._safe(r['id'])}_{a:.1f}", "wav": str(wav), "wav16": str(wav16), "offset": a,
                "hint": kind, "src": {"kind": "youtube", "id": r["id"], "title": r.get("title", ""),
                                      "channel": r.get("channel", ""),
                                      "page": f"https://www.youtube.com/watch?v={r['id']}"}}
    return _fetch_all(plans, fetch, A, deadline, log, on_chunk)


# ── the TV News route ─────────────────────────────────────────────────────────────────────────────────────────
def _tv_windows(who: str, keys: list, forms: list, about: str, C: Path, deadline: float, log, have: set, A: Path,
                n_name_win: int = 14, n_line_win: int = 8, skip: set = None, on_chunk=None) -> list:
    G = C / "gdelt"
    hits_n, hits_l = [], []
    for f in forms[:2]:
        if time.time() > deadline - 90:
            break
        hits_n += tv.search(f'"{f["text"]}"', G, log, deadline=deadline)
    sur = forms[0]["text"].split()[-1]
    for k in keys[:2]:                                        # "altman" "most powerful": he is called that
        if time.time() > deadline - 90 or " " in k.strip() or k.lower().startswith("most"):
            continue
        hits_l += tv.search(f'{sur.lower()} "most {k.strip()}"', G, log, deadline=deadline)
    for k in keys[:5]:
        if time.time() > deadline - 90:
            break
        kq = f'"{k}"' if " " in k.strip() else k.strip()
        hits_l += tv.search(f'"{forms[0]["text"]}" {kq}', G, log, deadline=deadline)
    log(f"  whois voices: TV News — {len(hits_n)} name hits, {len(hits_l)} line hits in the captions")
    about_w = {w for w in (_norm(x) for x in re.split(r"\W+", about or "")) if len(w) >= 4 and w not in STOP}
    skip = skip or set()

    def name_score(h):
        s = h["snippet"].lower()
        sc = 0.0
        for f in forms:
            pat = r"\W*".join(re.escape(t) for t in re.split(r"[\s\-]+", f["text"].lower()) if t)
            for m in re.finditer(pat, s):
                after = s[m.end():m.end() + 2]
                before = s[max(0, m.start() - 3):m.start()]
                if re.match(r"['’]s", s[m.end():m.end() + 2]):
                    continue                                  # "altman's"
                sc = max(sc, 1.0 + (2.0 if re.match(r"\s*[.?!,]", after) else 0.0)
                         + (1.0 if re.search(r"[.?!,>:]\s*$", before) else 0.0)
                         + (0.7 if m.start() / max(1, len(s)) > 0.25 else 0.0)
                         + (0.5 if m.end() >= len(s) - 2 else 0.0))
        if about_w and about_w & {_norm(x) for x in re.split(r"\W+", s)}:
            sc += 0.5
        return sc

    def line_score(h):
        toks = [{"word": x} for x in re.split(r"\s+", h["snippet"]) if x]
        best = 0.0
        nh = _name_hits(toks, forms) + [{"i": t, "j": t} for t, x in enumerate(toks)
                                        if _norm(x["word"]) == _norm(forms[0]["text"].split()[-1])]
        for kh in _key_hits(toks, keys[:5]):
            rel = _about_person(toks, max(0, kh["i"] - 8), min(len(toks) - 1, kh["j"] + 6), kh["i"], kh["j"], forms)
            if rel >= 0.5:
                near = any(0 < kh["i"] - x["j"] <= 7 for x in nh)    # "Sam Altman, the genius behind ..."
                best = max(best, 2.0 + rel - 0.3 * kh["rank"] + (1.5 if near else 0.0))
        return best

    def pick(hits, score, n):
        rows = sorted(({**h, "score": score(h)} for h in hits), key=lambda h: -h["score"])
        out, ias, snips, per_station = [], set(), [], {}
        shows = set()
        for h in rows:
            if h["score"] <= 0 or h["ia"] in ias or h["ia"] in have or h["ia"] in skip:
                continue
            sn = _norm(h["snippet"])
            if any(_ratio(sn[:160], o[:160]) >= 0.75 for o in snips):
                continue                                      # the same programme aired again
            if "SPAN" in h["ia"][:6].upper():                 # C-SPAN 1-3 rerun book talks under the same title
                show = _norm(h.get("show", ""))
                if show in shows:
                    continue
                shows.add(show)
            st = h["station"]
            if per_station.get(st, 0) >= max(3, n // 3):     # spread over the stations
                continue
            out.append(h)
            ias.add(h["ia"])
            snips.append(sn)
            per_station[st] = per_station.get(st, 0) + 1
            if len(out) >= n:
                break
        return out
    want = pick(hits_n, name_score, n_name_win)
    taken = {h["ia"] for h in want}
    lines = pick([h for h in hits_l if h["ia"] not in taken], line_score, n_line_win)
    # interleave so that a short time box still sees both kinds
    order, a_, b_ = [], list(want), list(lines)
    while a_ or b_:                                           # lines are rarer than names: one of each in turn
        order += a_[:1] + b_[:1]
        a_, b_ = a_[1:], b_[1:]
    log(f"  whois voices: TV News — fetching {len(order)} windows ({len(want)} for names, {len(lines)} for lines)")
    W = C / "tv"

    def get(h):
        if time.time() > deadline - 100:
            return None
        w = tv.window(h, W)
        if w:
            w["hint"] = h["snippet"]
        return w
    return _fetch_all(order, get, A, deadline, log, on_chunk)


# ── windows -> verified clips ─────────────────────────────────────────────────────────────────────────────────
def _hid(*parts) -> str:
    return hashlib.md5("|".join(str(p) for p in parts).encode()).hexdigest()[:14]


def _process(windows: list, forms: list, keys: list, C: Path, deadline: float, log, state: dict, n_names: int):
    """whisper the windows, find name and line candidates, cut and verify them; accepted clips land in state."""
    A, K = C / "asr", C / "cut"
    done = state.setdefault("done_w", [])
    windows = [w for w in windows if w["id"] not in done]
    if not windows:
        return
    asr.transcribe([_asr_item(w, A) for w in windows], deadline - 70, log)
    cand_n, cand_l = [], []
    xs = {}
    for w in windows:
        d = asr.load(A / f"{w['id']}.{ASR_WINDOW}.json")
        if not d or not d.get("words"):
            continue
        words = d["words"]
        try:
            x, sr = au.load_mono(w["wav"])
        except Exception:                                     # noqa: BLE001
            continue
        e = au.env_db(x, sr)
        xs[w["id"]] = (x, sr, e)
        for h in _name_hits(words, forms):
            if h["possessive"]:
                continue
            ws, we = words[h["i"]]["start"], words[h["j"]]["end"]
            spans = au.span_candidates(e, ws, we, k=3)
            if not spans:
                continue
            b = au.bed(x, sr, e, ws, we)
            p = sum(words[t]["p"] for t in range(h["i"], h["j"] + 1)) / (h["j"] - h["i"] + 1)
            s0 = spans[0]
            d0 = s0["off"] - s0["on"]
            pre = (2.0 if s0["pre"] >= 0.06 else 1.0 if s0["pre"] >= 0.03 else 0.0) + \
                  (2.0 if s0["post"] >= 0.08 else 1.0 if s0["post"] >= 0.04 else 0.0) + \
                  (2.0 if d0 <= 0.75 else 1.0 if d0 <= 0.9 else 0.0 if d0 <= 1.1 else -1.5) + p - (4.0 if b["music"] else 0)
            ctx = " ".join(x_["word"] for x_ in words[max(0, h["i"] - 5):h["j"] + 6])
            cand_n.append({"w": w, "ws": ws, "we": we, "spans": spans, "bed": b, "pre": round(pre, 2), "ctx": ctx,
                           "text": " ".join(words[t]["word"] for t in range(h["i"], h["j"] + 1))})
        for h in _key_hits(words, keys):
            for ls in _line_spans(words, h, forms, k=3 if h["rank"] == 0 else 2, e=e):
                spans = au.span_candidates(e, ls["ws"], ls["we"], k=2)
                if not spans:
                    continue
                b = au.bed(x, sr, e, ls["ws"], ls["we"])
                kw = words[ls["ki"]], words[ls["kj"]]
                cand_l.append({"w": w, "ws": ls["ws"], "we": ls["we"], "spans": spans, "bed": b, "text": ls["text"],
                               "key": ls["key"], "kws": kw[0]["start"], "kwe": kw[1]["end"], "rel": ls["rel"],
                               "pre": ls["score"] - (4.0 if b["music"] else 0.0)})
    done += [w["id"] for w in windows if w["id"] in xs]
    log(f"  whois voices: {len(cand_n)} name and {len(cand_l)} line candidates in {len(xs)} windows")
    have_src = {c["src_id"] for c in state["names"]}
    cand_n.sort(key=lambda c: -c["pre"])
    # a line with real pauses at both ends (a whole sentence) is tried before one that needs a valley cut
    cand_l.sort(key=lambda c: -(c["pre"] + (1.5 if c["spans"][0]["kinds"] == "pause/pause" else 0.0)))
    best_n, seen = [], {}
    for c in cand_n:                                          # at most 2 tries per broadcast, the best first
        sid = c["w"]["src"]["id"]
        if sid in have_src or seen.get(sid, 0) >= 2:
            continue
        seen[sid] = seen.get(sid, 0) + 1
        best_n.append(c)
    best_l, seen_l = [], {}
    for c in cand_l:
        sid = c["w"]["src"]["id"]
        if seen_l.get(sid, 0) >= 3:
            continue
        seen_l[sid] = seen_l.get(sid, 0) + 1
        best_l.append(c)
    want_names = n_names + 3
    for rnd in range(3):
        if time.time() > deadline - 45:
            break
        got_src = {c["src_id"] for c in state["names"]}
        todo_n = [c for c in best_n if c["w"]["src"]["id"] not in got_src and rnd < len(c["spans"])
                  and not c.get("ok")][:max(0, want_names - len(got_src)) + 4]
        todo_l = [c for c in best_l if rnd < len(c["spans"]) and not c.get("ok")][:6]
        jobs = []
        for kind, lst in (("name", todo_n), ("line", todo_l)):
            for c in lst:
                x, sr, e = xs[c["w"]["id"]]
                sp = c["spans"][rnd]
                s, t = au.cut_points(sp, pre=0.05, post=0.08) if kind == "name" else au.cut_points(sp, pre=0.04, post=0.06)
                ein, eout = au.edge_db(x, sr, s, t)
                if ein > -16 or eout > -16:
                    continue
                h = _hid(kind, c["w"]["id"], f"{s:.3f}", f"{t:.3f}")
                f = K / f"{h}.wav"
                fp = K / f"{h}_pad.wav"
                if not (f.exists() and fp.exists()):
                    try:
                        au.render(c["w"]["wav"], s, t, f)
                        au.pad(f, fp)
                    except Exception as ex_:                  # noqa: BLE001
                        log(f"  whois voices: render failed {type(ex_).__name__}")
                        continue
                jobs.append({"kind": kind, "c": c, "sp": sp, "s": s, "t": t, "f": f, "fp": fp, "edge": [ein, eout]})
        if not jobs:
            break

        def ok_text(j, txt):
            if j["kind"] == "name":
                return _is_name(txt, forms)
            return _is_line(txt, j["c"]["text"], j["c"]["key"])
        # gate 1: small.en on the cut and on the cut padded with silence
        items = []
        for j in jobs:
            items += [{"in": str(j["f"]), "out": str(A / f"{j['f'].stem}.{ASR_PRE}.json"), "model": ASR_PRE},
                      {"in": str(j["fp"]), "out": str(A / f"{j['fp'].stem}.{ASR_PRE}.json"), "model": ASR_PRE}]
        asr.transcribe(items, deadline - 30, log)
        pass1 = []
        for j in jobs:
            v = asr.load(A / f"{j['f'].stem}.{ASR_PRE}.json")
            vp = asr.load(A / f"{j['fp'].stem}.{ASR_PRE}.json")
            if not v:
                continue
            t1, t2 = v.get("text", ""), (vp or {}).get("text", "")
            j["c"].setdefault("tried", []).append({"cut": [round(j["s"], 3), round(j["t"], 3)], "small": t1, "pad": t2})
            if ok_text(j, t1) and (not t2 or ok_text(j, t2)):
                j["pad_text"] = t2
                pass1.append(j)
        # gate 2: medium on the cut
        asr.transcribe([{"in": str(j["f"]), "out": str(A / f"{j['f'].stem}.{ASR_VERIFY}.json"), "model": ASR_VERIFY}
                        for j in pass1], deadline - 15, log)
        for j in pass1:
            v = asr.load(A / f"{j['f'].stem}.{ASR_VERIFY}.json")
            if not v or not ok_text(j, v.get("text", "")):
                continue
            c, sp, s, t, f = j["c"], j["sp"], j["s"], j["t"], j["f"]
            c["ok"] = True
            x, sr, e = xs[c["w"]["id"]]
            f0 = au.f0_median(x, sr, sp["on"], sp["off"])
            if f0 is None:
                f0 = au.f0_median(x, sr, sp["on"] - 0.8, sp["off"] + 0.8)
            src = dict(c["w"]["src"])
            src["start"], src["end"] = round(c["w"]["offset"] + s, 3), round(c["w"]["offset"] + t, 3)
            rec = {"kind": j["kind"], "cut_file": str(f), "speech": [round(sp["on"] - s, 3), round(sp["off"] - s, 3)],
                   "dur": round(t - s, 3), "text": v.get("text", ""), "pad_text": j.get("pad_text", ""),
                   "f0": None if f0 is None else round(f0), "gender": au.gender_of(f0), "bed": c["bed"],
                   "edges": {"pre_pause": sp["pre"], "post_pause": sp["post"], "kinds": sp["kinds"],
                             "edge_db": j["edge"]},
                   "src": src, "src_id": src["id"], "words": v.get("words", []), "context": c.get("ctx", "")}
            sdur = sp["off"] - sp["on"]
            if j["kind"] == "name":
                exact = any(_norm(v.get("text", "")) == f["n"] for f in forms)
                rec["score"] = round(3 + (2 if sdur <= 0.75 else 1 if sdur <= 0.9 else 0 if sdur <= 1.05 else -1.5)
                                     + (1 if sp["pre"] >= 0.06 else 0) + (1 if sp["post"] >= 0.08 else 0)
                                     + (1 if (c["bed"]["db"] is None or c["bed"]["db"] < -32) else 0)
                                     - (3 if c["bed"]["music"] else 0)
                                     + (0.5 if exact else 0.0)          # whisper spells it like the name
                                     + max(-0.5, min(0.5, 0.75 - sdur)), 2)   # ties: the shorter name wins
                state["names"].append(rec)
            else:
                last = c["key"].split()[-1].lower()[:5]
                kw = next((w_ for w_ in v.get("words", []) if last in w_["word"].lower()), None)
                if kw:
                    xo, sro = au.load_mono(f)
                    rec["key_t"] = au.key_onset(xo, sro, kw["start"], kw["end"])
                    rec["key_span"] = [kw["start"], kw["end"]]
                else:
                    rec["key_t"] = round(c["kws"] - s, 3)
                    rec["key_span"] = [round(c["kws"] - s, 3), round(c["kwe"] - s, 3)]
                rec["key"] = c["key"]
                # what it says about the person counts twice: a clean first-person or 'powerful technology' line loses
                rec["score"] = round(c["pre"] + c.get("rel", 0.0) + (2 if 1.3 <= sdur <= 2.3 else 0)
                                     - (3 if c["bed"]["music"] else 0), 2)
                rec["rel"] = c.get("rel", 0.0)
                state["lines"].append(rec)
        log(f"  whois voices: verify round {rnd + 1}: {len(jobs)} cuts, {len(pass1)} past small.en; now "
            f"{len({r['src_id'] for r in state['names']})} name sources, {len(state['lines'])} lines")


def _speaker(r: dict) -> str:
    src = r["src"]
    g = r["gender"] if r["gender"] != "unknown" else "voice"
    where = f"{src.get('station', '')} '{src.get('show', '')}'" if src.get("kind") == "tvnews" \
        else f"YouTube {src.get('channel', '')}"
    return f"{g}{' (F0 ' + str(r['f0']) + ' Hz)' if r.get('f0') else ''} - {where.strip()}"


def _source(r: dict) -> str:
    s = r["src"]
    if s.get("kind") == "tvnews":
        return f"{s.get('station', '')} · {s.get('show', '')} ({s.get('date', '')})"
    return f"YouTube · {s.get('channel', '')} · {s.get('title', '')[:80]}"


def _assemble(state: dict, work: Path, n_names: int, notes: list) -> dict:
    pool = {}
    for r in sorted(state["names"], key=lambda r: -r["score"]):
        if r["bed"]["music"]:
            continue
        pool.setdefault(r["src_id"], r)                       # the best clip of each broadcast / video
    pool = sorted(pool.values(), key=lambda r: -r["score"])
    chosen = []
    while pool and len(chosen) < n_names:
        want = None
        if chosen and chosen[-1]["gender"] in ("male", "female"):
            want = "female" if chosen[-1]["gender"] == "male" else "male"
        pick = next((r for r in pool if want and r["gender"] == want and r["score"] >= pool[0]["score"] - 2.5), None) \
            or pool[0]
        chosen.append(pick)
        pool.remove(pick)
    used = {r["src_id"] for r in chosen}
    keys = state.get("keys") or []

    def krank(r):
        return keys.index(r["key"]) if r.get("key") in keys else len(keys)
    good = [r for r in state["lines"] if not r["bed"]["music"]]
    # a line that really calls the person by the FIRST key beats a better-cut line with a later key
    lines = sorted(good, key=lambda r: (krank(r) if r.get("rel", 0) >= 2.0 else len(keys) + 1, -r["score"]))
    line = next((r for r in lines if r["src_id"] not in used), None) or (lines[0] if lines else None)
    if line and line["src_id"] in used:
        notes.append("the line comes from the same broadcast/video as one of the names (no other line passed)")
    for old in list(work.glob("name_*.wav")) + list(work.glob("spare_*.wav")) + list(work.glob("line.wav")):
        old.unlink()

    def out(r, name):
        dest = work / name
        shutil.copyfile(r["cut_file"], dest)
        o = {"file": str(dest), "speech": r["speech"], "speaker": _speaker(r), "source": _source(r),
             "text": r["text"], "dur": r["dur"], "gender": r["gender"], "f0": r["f0"], "bed": r["bed"],
             "edges": r["edges"], "src": r["src"]}
        if r["kind"] == "line":
            o.update({"key": r["key"], "key_t": r["key_t"], "key_span": r["key_span"]})
        return o
    res = {"names": [out(r, f"name_{k + 1}.wav") for k, r in enumerate(chosen)],
           "line": out(line, "line.wav") if line else None, "spares": [], "notes": notes}
    k = 0
    for r in pool[:4] + [r for r in sorted(state["names"], key=lambda r: -r["score"]) if r["bed"]["music"]][:1]:
        k += 1
        o = out(r, f"spare_name_{k}.wav")
        o["kind"] = "name"
        res["spares"].append(o)
    k = 0
    seen_cut = {line["cut_file"]} if line else set()
    for r in sorted(state["lines"], key=lambda r: (krank(r), -r["score"])):   # EVERY line that passed the gates
        if r["cut_file"] in seen_cut:
            continue
        seen_cut.add(r["cut_file"])
        k += 1
        o = out(r, f"spare_line_{k}.wav")
        o["kind"] = "line"
        res["spares"].append(o)
    if len(chosen) < n_names:
        notes.append(f"only {len(chosen)} of {n_names} names passed the gates")
    if not line:
        notes.append("no line with a key word passed the gates")
    return res


# ── the API ───────────────────────────────────────────────────────────────────────────────────────────────────
def montage(mv, who: str, keys: list, work: Path, n_names: int = 4, log=print, aliases: list = None,
            about: str = "") -> dict:
    """who = the person's name as commonly written ("Kim Yo Jong"); aliases = other spellings/forms ("Kim Yo-jong");
    about = one line saying who they are (to reject namesakes); keys = candidate key words, best first (e.g.
    ["powerful", "dangerous", "mysterious"]) — the line must contain ONE of them.
    Returns {"names": [{"file", "speech": [a, b], "speaker", "source", "text"}...],   # n_names, different sources,
                                                                                     # alternate male/female when possible
             "line": {"file", "speech": [a, b], "key": "powerful", "key_t": 0.595, "text", "source"} or None,
             "spares": [...], "notes": [...]}"""
    t0 = time.time()
    budget = float(os.environ.get("FRONTIER_WHOIS_VOICES_S", "600"))
    deadline = t0 + budget
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    C = work / "_voices"
    C.mkdir(parents=True, exist_ok=True)
    A = C / "asr"
    keys = [str(k).strip() for k in (keys or []) if str(k).strip()]
    forms = _forms(who, aliases)
    if not forms:
        return {"names": [], "line": None, "spares": [], "notes": ["no name given"]}
    sig = _hid(VERSION, who, json.dumps(aliases or []), json.dumps(keys), n_names, about)
    resf = work / "voices_result.json"
    try:
        old = json.loads(resf.read_text()) if resf.exists() else None
    except ValueError:
        old = None
    if old and old.get("sig") == sig:
        r = old["result"]
        files = [x["file"] for x in r["names"] + r["spares"]] + ([r["line"]["file"]] if r["line"] else [])
        if all(Path(f).exists() for f in files) and len(r["names"]) >= n_names and r["line"]:
            log(f"  whois voices: cached ({len(r['names'])} names, line {r['line']['text']!r})")
            return r
    notes = []
    state = {"names": [], "lines": [], "keys": keys}
    st_f = C / f"state_{sig}.json"                           # verified clips survive an interrupted run
    try:
        if st_f.exists():
            st = json.loads(st_f.read_text())
            state["names"] = [r for r in st.get("names", []) if Path(r["cut_file"]).exists()]
            state["lines"] = [r for r in st.get("lines", []) if Path(r["cut_file"]).exists()]
    except ValueError:
        pass

    def enough():                                             # names enough AND a line with the FIRST key
        return len({r["src_id"] for r in state["names"] if not r["bed"]["music"]}) >= n_names + 2 and \
            any(not r["bed"]["music"] and (not keys or r.get("key") == keys[0]) for r in state["lines"])
    routes = ["tvnews", "youtube"]                           # TV first (YouTube refuses this Mac often); the
    log(f"  whois voices: {who!r} keys={keys}")              # YouTube probe runs only if gaps are left
    done_ia = set()
    with asr.session():                                       # one whisper worker for the whole call
        _routes(routes, who, keys, forms, about, C, A, t0, budget, deadline, log, state, n_names, notes, st_f,
                enough, done_ia)
    if time.time() > deadline - 100:
        notes.append(f"time box ({budget:.0f} s) reached")
    res = _assemble(state, work, n_names, notes)
    res["notes"].append(f"took {time.time() - t0:.0f} s; {len(state['names'])} name cuts and {len(state['lines'])} "
                        f"line cuts passed the gates")
    resf.write_text(json.dumps({"sig": sig, "who": who, "keys": keys, "result": res}, indent=1, default=str))
    return res


def _routes(routes, who, keys, forms, about, C, A, t0, budget, deadline, log, state, n_names, notes, st_f, enough,
            done_ia):
    for route in routes:
        if route == "youtube":
            if enough() or time.time() > deadline - 180:
                break
            ok, why = youtube_ok(C, log)
            if not ok:
                notes.append(f"YouTube probe failed ({why}); TV News only")
                break
        for rnd in range(2 if route == "tvnews" else 1):
            if enough() or time.time() > deadline - 100:
                break
            # TV leaves the last 35 % of the box to YouTube only if it still lacks clips
            dl = deadline if route == "youtube" else (deadline if rnd == 1 else t0 + 0.65 * budget)

            def on_chunk(ws_, dl_=dl):
                if not enough():
                    _process(ws_, forms, keys, C, dl_, log, state, n_names)
                    st_f.write_text(json.dumps(state, default=str))
            try:
                if route == "youtube":
                    wins = _yt_windows(who, keys, forms, C, dl, log, A, on_chunk)
                else:
                    have = {r["src_id"] for r in state["names"]}
                    wins = _tv_windows(who, keys, forms, about, C, dl, log, have, A,
                                       n_name_win=14 if rnd == 0 else 10, n_line_win=8 if rnd == 0 else 6,
                                       skip=done_ia, on_chunk=on_chunk)
                    done_ia |= {w["src"]["id"] for w in wins}
                if not wins:
                    notes.append(f"{route}: no windows (round {rnd + 1})")
                    break
                on_chunk(wins)                                # whatever the chunks did not reach
                st_f.write_text(json.dumps(state, default=str))
            except Exception as e:                            # noqa: BLE001 - the other route / what we have
                notes.append(f"{route} route failed: {type(e).__name__}: {str(e)[:200]}")
                log(f"  whois voices: {route} failed: {type(e).__name__}: {e}")
                break


def _main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m intros.whois.voices", description=__doc__.split("\n")[0])
    ap.add_argument("who")
    ap.add_argument("--keys", default="powerful,dangerous,genius")
    ap.add_argument("--work", required=True)
    ap.add_argument("--n", type=int, default=4)
    ap.add_argument("--aliases", default="", help="comma-separated other forms of the name")
    ap.add_argument("--about", default="")
    a = ap.parse_args(argv)
    try:                                                      # the CLI reads Frontier's .env like the app does
        from dotenv import load_dotenv
        load_dotenv(FRONTIER / ".env")
    except Exception:                                         # noqa: BLE001
        pass
    res = montage(None, a.who, [k for k in a.keys.split(",") if k.strip()], Path(a.work).expanduser(), n_names=a.n,
                  log=lambda m: print(m, file=sys.stderr, flush=True),
                  aliases=[x.strip() for x in a.aliases.split(",") if x.strip()], about=a.about)
    print(json.dumps(res, indent=1, default=str))
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)                                               # do not wait for a download the time box gave up on


if __name__ == "__main__":
    sys.exit(_main())
