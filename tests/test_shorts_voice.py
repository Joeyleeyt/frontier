#!/usr/bin/env python3
"""tests/test_shorts_voice.py — the Short-form voice: cast to the character, read like a person, a little room.

    python3 tests/test_shorts_voice.py          all (a few seconds; renders nothing but a 3-second test mp3)

Offline: every network call is blocked, ElevenLabs is a stand-in that records what Frontier sends it, and the
library cache goes to a temporary folder.

  - persona → voice scoring: a tired home cook in her forties never gets the "professional, bright" announcer or a
    25-year-old; sex and age are respected; the face's accent wins; auditioned face pins win; `taken` spreads voices
  - the Eleven v4 request: stability 0.5 + similarity 0.75 only (no speed / style), [warmly] left out, one
    non-verbal tag at most, a seed only when asked; the words / alignment output unchanged; a cached voice is
    never paid again (the cache key ignores how the text is prepared)
  - shorts_room: off is the identity, light / more keep length, loudness and timing; more is wetter than light
"""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="frontier-shorts-voice-"))
os.environ["FRONTIER_VOICE_CACHE"] = str(TMP / "voice_cache")
os.environ["FRONTIER_OUTPUT"] = str(TMP / "output")

import socket                                               # noqa: E402

import numpy as np                                          # noqa: E402
import requests                                             # noqa: E402

NET = []


def _blocked(*a, **k):
    NET.append(repr(a[:2])[:120])
    raise OSError("network blocked in tests/test_shorts_voice.py")


requests.Session.request = _blocked
socket.socket.connect = _blocked

import make_video as mv                                     # noqa: E402  (loads .env; its keys are never used)

mv.OUTPUT_ROOT = TMP / "output"
os.environ["FRONTIER_SHORTS_DRY"] = "1"                     # no library search unless a test asks for one
import shorts                                               # noqa: E402
import shorts_common as sc                                  # noqa: E402
import shorts_room as SR                                    # noqa: E402
import shorts_voice as SV                                   # noqa: E402

PRIYA = ("A 46-year-old South Asian woman, dark hair loosely tied back with strands loose, a small nose stud, tired "
         "but warm eyes, visible skin texture, wearing a plain mustard t-shirt")


def row(i, name, gender="female", age="middle_aged", accent="american", desc="", use=(), cat="professional",
        lang="en", source="ai33"):
    return SV._norm({"voice_id": f"TESTVOICE{i:011d}", "name": name, "gender": gender, "age": age, "accent": accent,
                     "language": lang, "category": cat, "use_cases": list(use), "description": desc}, source)


POOL = [
    row(1, "Bella - Professional, Bright, Warm", accent="american", cat="premade", source="presets",
        desc="This voice is warm, bright, and professional, with a polished narrative quality for commercials."),
    row(2, "Anna - Broadcast Announcer", accent="american", use=("advertisement",),
        desc="A confident professional announcer voice for radio commercials, trailers and corporate narration."),
    row(3, "Zoe - Bubbly Teen Creator", age="young", accent="american", use=("social_media",),
        desc="A bubbly, energetic, upbeat 19-year-old creator voice for hype reels."),
    row(4, "Meera - Real Mum in Her Kitchen", accent="indian", use=("conversational",),
        desc="A natural, conversational Indian mum in her 40s, a bit tired but warm, talking to a friend in her "
             "kitchen. Relatable everyday UGC, not polished."),
    row(5, "Grace - Calm British Indian", accent="british", use=("narrative_story",),
        desc="A calm, soft-spoken British Indian woman, casual and genuine."),
    row(6, "Raj - Friendly Indian Dad", gender="male", accent="indian", use=("conversational",),
        desc="A natural, conversational Indian dad in his 40s."),
    row(7, "Old Margaret - Grandma Stories", age="old", accent="british", use=("conversational",),
        desc="A natural, warm grandmother in her 70s, casual and real."),
    row(8, "Spanish Lola", accent="spanish", lang="es", desc="A natural Spanish voice."),
]


def with_pool(rows, fn):
    """Run fn with shorts_voice.candidates answering from `rows` and no shelf pins."""
    saved = (SV.candidates, SV.shelf)
    SV.candidates = lambda prof, log=None, dry=None, online=True: (list(rows), "ai33")
    SV.shelf = lambda: {"voices": [], "faces": {}}
    try:
        return fn()
    finally:
        SV.candidates, SV.shelf = saved


# ── casting ────────────────────────────────────────────────────────────────────
def test_profile_from_a_face():
    p = SV.profile({"gender": "female", "avatar_id": "priya"}, "English", face_text=PRIYA)
    assert p["gender"] == "female" and p["age"] == 46 and p["band"] == 1, p
    assert p["accents"][0][0] == "indian" and p["calm"] and p["warm"], p
    assert SV._accents("A 62-year-old Mexican-American woman")[0] == ("american", 1.0)
    assert ("latin american", 0.5) in SV._accents("A 62-year-old Mexican-American woman")
    assert SV._accents("thin black rectangular glasses, olive skin") == [], "black glasses are not a Black person"
    assert SV._accents("a Black woman of Nigerian-British descent")[0] == ("british", 1.0)
    assert not SV.profile({"look": "a rust-coloured knit sweater"})["hype"], "a sweater is no workout"
    assert SV.profile({}, "German")["lang"] == "de" and SV.profile({}, "German")["accents"] == []


def test_tired_home_cook_is_not_an_announcer():
    persona = {"gender": "female", "age": 46, "archetype": "home cook", "avatar_id": "",
               "look": "tired but warm eyes, dark hair loosely tied back",
               "voice_hint": "warm, tired, down-to-earth home cook in her forties, South Asian"}
    got = with_pool(POOL, lambda: SV.cast(persona, "English", dry=True))
    v, c = got["voice"], got["cast"]
    assert v["name"].startswith("Meera") and v["auto"] is True, (v, c)
    assert "Indian" in c["reason"] and c["alternates"], c
    names = [v["name"]] + [a["name"] for a in c["alternates"]]
    assert not any(n.startswith(("Bella", "Anna", "Zoe", "Raj", "Spanish")) for n in names[:2]), names
    prof = SV.profile(persona)
    s = {r["name"].split(" ")[0]: SV.score(r, prof)[0] for r in POOL}
    assert s["Meera"] > s["Grace"] > s["Bella"] and s["Meera"] > s["Anna"] + 6 and s["Meera"] > s["Zoe"] + 6, s
    assert s["Raj"] is None and s["Spanish"] is None, "the other sex and another language are never this voice"


def test_sex_and_age_are_respected():
    man = with_pool(POOL, lambda: SV.cast({"gender": "male", "age": 44}, "English", dry=True))
    assert man["voice"]["name"].startswith("Raj"), man
    old = with_pool(POOL, lambda: SV.cast({"gender": "female", "age": 72, "look": "white hair, deep crow's feet"},
                                          "English", dry=True))
    assert old["voice"]["name"].startswith("Old Margaret"), old
    young = with_pool(POOL, lambda: SV.cast({"gender": "female", "age": 21, "voice_hint": "bubbly, energetic"},
                                            "English", dry=True))
    assert young["voice"]["name"].startswith("Zoe"), young


def test_taken_spreads_the_voices():
    persona = {"gender": "female", "age": 46, "look": PRIYA}
    first = with_pool(POOL, lambda: SV.cast(persona, dry=True))["voice"]["voice_id"]
    second = with_pool(POOL, lambda: SV.cast(persona, dry=True, taken=[first]))["voice"]["voice_id"]
    assert first != second
    every = [r["eleven_id"] for r in POOL]
    again = with_pool(POOL, lambda: SV.cast(persona, dry=True, taken=every))["voice"]["voice_id"]
    assert again == first, "when every voice is taken the best one is shared, never none"


def test_offline_priya_gets_her_auditioned_voice():
    """No network (DRY): the bundled shelf answers, and priya's auditioned voices are pinned first."""
    got = SV.cast({"gender": "female", "avatar_id": "priya"}, "English", dry=True, face_text=PRIYA)
    pins = SV.shelf()["faces"]["priya"]
    assert got["voice"]["voice_id"] == pins[0], got
    assert got["voice"]["voice_id"] != "hpp4J3VqNfWAUOO0d1Us", "never Bella for priya"
    assert got["cast"]["searched"] == "offline" and len(got["cast"]["alternates"]) == 3
    # shorts.match_voice: the same, as the persona record keeps it (auto + reason + alternates + language)
    v, vc = shorts.match_voice({"gender": "female", "avatar_id": "priya"}, "English")
    assert v["auto"] is True and v["voice_id"] == pins[0] and vc["reason"] and vc["lang"] == "en", (v, vc)
    assert not NET, NET


def test_library_search_is_cached_and_limited():
    """ElevenLabs refused (no voices_read) → ai33's mirror; a second cast asks nobody (memory + disk cache)."""
    calls = []

    class R:
        def __init__(self, code, data):
            self.status_code, self._d = code, data

        def json(self):
            return self._d

    def get(url, params=None, headers=None, timeout=None):
        calls.append((url, dict(params or {})))
        if "elevenlabs.io" in url:
            return R(401, {"detail": {"message": "missing voices_read"}})
        return R(200, {"success": True, "data": [
            {"voice_id": "elevenlabs_ABCDEFGHIJKLMNOPQRST", "name": "Nisha - natural mum", "gender": "female",
             "age": "middle_aged", "accent": "indian", "language": "en", "category": "professional",
             "use_cases": ["conversational"], "description": "A natural, conversational Indian mum in her 40s."}],
            "pagination": {"total": 1}})
    saved = (requests.get, SV._env, dict(SV._REFUSED), dict(SV._MEM))
    requests.get = get
    SV._env = lambda: {"ELEVENLABS_API_KEY": "test-not-a-key", "AI33_API_KEY": "test-not-a-key"}
    SV._REFUSED.clear()
    SV._MEM.clear()
    try:
        prof = SV.profile({"gender": "female", "age": 46, "look": PRIYA})
        rows, src = SV.candidates(prof, dry=False)
        assert src == "ai33" and any(r["eleven_id"] == "ABCDEFGHIJKLMNOPQRST" for r in rows), (src, len(rows))
        el = [c for c in calls if "elevenlabs.io" in c[0]]
        assert len(el) == 1, f"ElevenLabs is asked once, then remembered as refused: {el}"
        assert all(c[1].get("accent") == "indian" or c[1].get("search") for c in calls if "ai33" in c[0]), calls
        n = len(calls)
        SV._MEM.clear()                                     # a new process: the disk cache answers
        SV.candidates(prof, dry=False)
        assert len(calls) == n, "a cached search is not asked again"
        assert list((TMP / "voice_cache").glob("ai33-*.json")), "the search is cached on disk"
        assert SV.ELEVEN_SLOTS._initial_value == 3 if hasattr(SV.ELEVEN_SLOTS, "_initial_value") else True
    finally:
        requests.get, SV._env = saved[0], saved[1]
        SV._REFUSED.clear()
        SV._REFUSED.update(saved[2])
        SV._MEM.clear()
        SV._MEM.update(saved[3])


def test_picker_lists_the_library_through_ai33():
    """voices._elevenlabs: a key without voices_read (401) lists ElevenLabs' library through ai33 (bare ElevenLabs
    ids, read on ElevenLabs itself) instead of only the 21 presets; without ai33 the presets as before."""
    import voices

    def refused(env, path, params=None):
        raise voices._ElevenRefused(401, "missing voices_read")
    rows = {"voices": [{"id": "elevenlabs_ABCDEFGHIJKLMNOPQRST", "name": "Nisha", "gender": "female", "accent": "indian",
                        "age": "middle aged", "language": "en", "description": "", "tags": [], "preview": ""},
                       {"id": "minimax_xyz", "name": "Not ElevenLabs"}], "more": True, "total": 99}
    saved = (voices._el_get, voices._ai33)
    voices._el_get = refused
    voices._ai33 = lambda env, source, search, gender, language, page: rows
    try:
        got = voices._elevenlabs({"ELEVENLABS_API_KEY": "x", "AI33_API_KEY": "y"}, "library", "", "female", "en", 1)
        assert [r["id"] for r in got["voices"]] == ["ABCDEFGHIJKLMNOPQRST"] and got["more"] and "ai33" in got["note"], got
        got = voices._elevenlabs({"ELEVENLABS_API_KEY": "x"}, "library", "", "female", "", 1)
        assert got["voices"] and all(v["id"] for v in got["voices"]) and "preset" in got["note"], got
    finally:
        voices._el_get, voices._ai33 = saved


# ── how v4 is asked ────────────────────────────────────────────────────────────
def test_v4_settings_and_tags():
    assert SV.v4_settings({"speed": 1.05, "stability": 1.0, "style": 0.4}) == {"stability": 0.5, "similarity": 0.75}
    assert SV.v4_settings({"stability": 0.0}) == {"stability": 0.0, "similarity": 0.75}
    assert SV.v4_settings({}, "eleven_multilingual_v2") == {}
    assert SV.v4_settings({"speed": 1.1, "stability": 0.4}, "eleven_multilingual_v2") == {"speed": 1.1, "stability": 0.4}
    assert SV.extra_body({"seed": 7}) == {"seed": 7} and SV.extra_body({"seed": True}) == {} and SV.extra_body({}) == {}
    t, d = SV.tidy_tags("[warmly] Want it? [sighs] Fine. [laughs softly] Okay. [softly] Bye.")
    assert t == "Want it? [sighs] Fine. Okay. Bye.", t
    assert d == ["[warmly]", "[laughs softly]", "[softly]"], d
    assert SV.tidy_tags("No tags here.") == ("No tags here.", [])
    tok = lambda x: len(shorts._strip_tags(x).split())       # noqa: E731
    src = "Stop [laughs]. Look [chuckles] at this."
    assert tok(SV.tidy_tags(src)[0]) == tok(src), "a dropped tag never changes the word count the beats use"


def _fake_eleven(store):
    """make_video's requests.post as ElevenLabs /with-timestamps: a 3 s mp3 and an even character alignment."""
    mp3 = TMP / "fake_voice.mp3"
    if not mp3.is_file():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=180:duration=3",
                        "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k", str(mp3)], check=True, timeout=60)
    audio = base64.b64encode(mp3.read_bytes()).decode()

    class R:
        status_code = 200

        def __init__(self, d):
            self._d = d

        def json(self):
            return self._d

    def post(url, json=None, headers=None, timeout=None):
        store.append({"url": url, "body": json, "key": (headers or {}).get("xi-api-key")})
        text = json["text"]
        n = len(text)
        st = [2.8 * i / n for i in range(n)]
        return R({"audio_base64": audio, "alignment": {"characters": list(text), "character_start_times_seconds": st,
                                                       "character_end_times_seconds": [x + 2.8 / n for x in st]}})
    return post


def test_v4_request_payload():
    job = TMP / "output" / "shorts" / "_work" / "v4-payload"
    job.mkdir(parents=True, exist_ok=True)
    script = {"seconds_target": 10, "voice": {"speed": 1.05, "stability": 1.0, "style": 0.3, "seed": 7},
              "beats": [{"line": "[sighs] Rip open a tea bag. It's mostly dust."},
                        {"line": "[laughs softly] Loose leaves look like this."},
                        {"line": "[warmly] Comment TEA and I'll send the steps."}]}
    persona = {"voice": {"provider": "elevenlabs", "voice_id": "unOLncGEZHyisV6yF1a5", "name": "Aakancha"}}
    sent = []
    saved = (mv.requests.post, os.environ.get("ELEVENLABS_API_KEY"), os.environ.pop("ELEVENLABS_MODEL", None))
    mv.requests.post = _fake_eleven(sent)
    os.environ["ELEVENLABS_API_KEY"] = "test-not-a-key"
    lines = []
    try:
        meta = shorts._voice(job, script, persona, sc.Ledger(job, 1.0), lines.append, False)
        assert len(sent) == 1, sent
        b, url = sent[0]["body"], sent[0]["url"]
        assert sent[0]["key"] == "test-not-a-key"
        assert url.endswith("/v1/text-to-speech/unOLncGEZHyisV6yF1a5/with-timestamps?output_format=mp3_44100_128"), url
        assert b["model_id"] == "eleven_v4", b
        assert b["voice_settings"] == {"stability": 0.5, "similarity_boost": 0.75}, b["voice_settings"]
        assert b.get("seed") == 7, b
        assert "[warmly]" not in b["text"] and "[sighs]" in b["text"] and "[laughs softly]" not in b["text"], b["text"]
        assert not any(k in b for k in ("previous_text", "next_text")), "a short is one request"
        words = sc.load_words(job)
        spoken = shorts._strip_tags(shorts.spoken_text(script)).split()
        assert [w["w"] for w in words] == spoken, ([w["w"] for w in words], spoken)
        assert all(w["t1"] > w["t0"] >= 0 for w in words)
        assert meta["sent"]["dropped_tags"] == ["[laughs softly]", "[warmly]"], meta["sent"]
        assert meta["sent"]["settings"] == {"stability": 0.5, "similarity": 0.75} and meta["sent"]["delivery"]
        assert any("left out" in m for m in lines), lines
        # a second run pays for nothing: the key is the script's own text + settings, as before
        again = shorts._voice(job, script, persona, sc.Ledger(job, 1.0), lines.append, False)
        assert len(sent) == 1 and again.get("changed") is False
        # the key formula is unchanged: a voice recorded before this update stays valid
        key = __import__("hashlib").sha1(json.dumps([shorts.spoken_text(script), "elevenlabs:eleven_v4",
                                                     "unOLncGEZHyisV6yF1a5",
                                                     {"speed": 1.05, "stability": 1.0, "style": 0.3}],
                                                    ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        assert meta["key"] == key, "the voice cache key changed — every finished short would pay for its voice again"
    finally:
        mv.requests.post = saved[0]
        if saved[1] is None:
            os.environ.pop("ELEVENLABS_API_KEY", None)
        else:
            os.environ["ELEVENLABS_API_KEY"] = saved[1]
        if saved[2] is not None:
            os.environ["ELEVENLABS_MODEL"] = saved[2]


def test_openrouter_when_elevenlabs_is_out():
    """10-14: ElevenLabs ran out of credits → Eleven v4 through OpenRouter reads it in the same voice (by its ID); the
    voice it made counts as this voice afterwards (no re-voicing once ElevenLabs is back)."""
    job = TMP / "output" / "shorts" / "_work" / "or-fallback"
    job.mkdir(parents=True, exist_ok=True)
    script = {"beats": [{"line": "Stir it slowly and drink it half an hour before bed."}]}
    persona = {"voice": {"provider": "elevenlabs", "voice_id": "GwgxNQwmgtBTVysWUO5t", "name": "Jim"}}
    asked = []

    def refused(*a, **k):
        asked.append("eleven")
        raise RuntimeError('ElevenLabs refused the voice (HTTP 401: {"detail":{"code":"quota_exceeded","message":'
                           '"This request exceeds your quota of 65000. You have 2 credits remaining"}})')

    def via_or(text, voice_id, mp3, srt, log, gender=""):
        asked.append(("openrouter", voice_id))
        shorts._dry_voice(text, Path(mp3), Path(srt))
    saved = (mv._eleven_tts_one, shorts._voice_openrouter, shorts._openrouter_ok, os.environ.get("ELEVENLABS_API_KEY"))
    mv._eleven_tts_one, shorts._voice_openrouter, shorts._openrouter_ok = refused, via_or, (lambda: True)
    os.environ["ELEVENLABS_API_KEY"] = "test-not-a-key"
    lines = []
    try:
        meta = shorts._voice(job, script, persona, sc.Ledger(job, 1.0), lines.append, False)
        assert asked == ["eleven", ("openrouter", "GwgxNQwmgtBTVysWUO5t")], asked
        assert meta["engine"] == shorts.OR_ENGINE and sc.load_words(job), meta
        assert any("OpenRouter" in m for m in lines), lines
        again = shorts._voice(job, script, persona, sc.Ledger(job, 1.0), lines.append, False)
        assert again.get("changed") is False and len(asked) == 2, (again, asked)
        # a refusal that is not about credits is not hidden
        mv._eleven_tts_one = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ElevenLabs did not answer (HTTP 500)"))
        try:
            shorts._voice(TMP / "output" / "shorts" / "_work" / "or-fallback-2", script, persona,
                          sc.Ledger(job, 1.0), lines.append, False)
            raise AssertionError("a 500 must not fall back")
        except RuntimeError as e:
            assert "did not answer" in str(e)
    finally:
        mv._eleven_tts_one, shorts._voice_openrouter, shorts._openrouter_ok = saved[0], saved[1], saved[2]
        if saved[3] is None:
            os.environ.pop("ELEVENLABS_API_KEY", None)
        else:
            os.environ["ELEVENLABS_API_KEY"] = saved[3]


# ── the room ───────────────────────────────────────────────────────────────────
def _speechy(seconds=6.0, sr=48000) -> np.ndarray:
    rng = np.random.default_rng(3)
    x = np.zeros(int(seconds * sr), np.float32)
    t = 0.2
    while t < seconds - 0.6:
        d = 0.18 + 0.25 * rng.random()
        a, b = int(t * sr), int((t + d) * sr)
        tt = np.arange(b - a) / sr
        ph = 2 * np.pi * np.cumsum(140 + 30 * np.sin(2 * np.pi * 3 * tt)) / sr
        x[a:b] = (sum(np.sin(h * ph) / h for h in range(1, 10)) * np.sin(np.pi * np.linspace(0, 1, b - a)) * 0.2)
        t += d + (0.35 if rng.random() < 0.25 else 0.06)
    return x


def test_room_chain():
    x = _speechy()
    assert SR.choice(None) == "light" and SR.choice(True) == "light" and SR.choice(False) == "off"
    assert SR.choice("medium") == "more" and SR.choice("A little") == "light" and SR.choice("weird") == "light"
    off = SR.voice_room(x, 48000, "off")
    assert np.array_equal(off, x), "off is the voice as it is"
    li = SR.voice_room(x, 48000, "light")
    mo = SR.voice_room(x, 48000, "more")
    for y in (li, mo):
        assert len(y) == len(x) and y.dtype == np.float32 and np.isfinite(y).all()
        assert abs(SR.lufs(y) - SR.lufs(x)) <= 0.3, (SR.lufs(y), SR.lufs(x))
        c = np.correlate(y[:48000 * 2].astype(np.float64), x[:48000 * 2].astype(np.float64), "full")
        lag = int(np.argmax(c)) - (48000 * 2 - 1)
        assert abs(lag) <= 8, f"the room moved the voice by {lag} samples"
    assert not np.array_equal(li, x) and not np.array_equal(li, mo)
    assert np.array_equal(li, SR.voice_room(x, 48000, "light")), "deterministic"
    sl, sm = SR.ir_stats(SR.room_ir("light")), SR.ir_stats(SR.room_ir("more"))
    assert -14 < sl["wet_dry_db"] < -11 and -11.5 < sm["wet_dry_db"] < -8.5, (sl, sm)
    assert 0.18 < sl["rt60_t20_s"] < sm["rt60_t20_s"] < 0.45, (sl, sm)
    silent = np.zeros(48000, np.float32)
    assert np.array_equal(SR.voice_room(silent, 48000, "light"), silent), "silence stays silent"
    assert len(SR.voice_room(np.zeros(0, np.float32), 48000, "light")) == 0
    # the pauses are no longer digitally dead: a faint room tone (≈ 47 dB under the voice) fills them
    xs = x.copy()
    xs[int(5.0 * 48000):] = 0.0                             # the last second is a real pause
    ls = SR.voice_room(xs, 48000, "light")
    gap = slice(int(5.5 * 48000), int(5.9 * 48000))         # 0.5 s after the last word: the tail has died away
    rms = lambda a: 20 * np.log10(np.sqrt(np.mean(a.astype(np.float64) ** 2)) + 1e-12)   # noqa: E731
    tone = rms(ls[gap]) - SR.lufs(xs)
    assert rms(xs[gap]) < -200 and -52 < tone < -42, (rms(xs[gap]), rms(ls[gap]), SR.lufs(xs))


TESTS = [test_openrouter_when_elevenlabs_is_out, test_profile_from_a_face, test_tired_home_cook_is_not_an_announcer, test_sex_and_age_are_respected,
         test_taken_spreads_the_voices, test_offline_priya_gets_her_auditioned_voice,
         test_library_search_is_cached_and_limited, test_picker_lists_the_library_through_ai33,
         test_v4_settings_and_tags, test_v4_request_payload,
         test_room_chain]


def main() -> int:
    failed = 0
    for t in TESTS:
        t0 = time.time()
        try:
            t()
            print(f"ok    {t.__name__} ({time.time() - t0:.1f} s)")
        except Exception:                                   # noqa: BLE001
            failed += 1
            print(f"FAIL  {t.__name__}")
            traceback.print_exc()
    if NET:
        failed += 1
        print(f"FAIL  a network call was attempted: {NET[:3]}")
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
