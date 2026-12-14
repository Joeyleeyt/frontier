#!/usr/bin/env python3
"""Offline tests for shorts_edit.py — DRY mode, no paid or network call, small renders (a 6-second short).

    python3 tests/test_shorts_edit.py            all tests
    python3 tests/test_shorts_edit.py fast       only the tests that render nothing (a few seconds)
    KEEP=1 python3 tests/test_shorts_edit.py     keep the test job folder (its path is printed)

The render test builds a 3-shot, 6-second job from stand-ins (a synthetic voice, one 9:16 clip, one 16:9 25 fps clip
that is too short for its slot, one talking clip that ends early), runs assemble() and checks the master (1080x1920,
30 fps, the voice's length, captions burnt in the caption band, −14 LUFS ±1), the ad cut and the teaser (their planned
lengths, ≤30 s / ≤15 s), the poster and post.txt — then runs it again and checks that nothing was rendered twice.
"""

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("FRONTIER_SHORTS_DRY", "1")
os.environ.setdefault("FRONTIER_FFMPEG_THREADS", "4")      # keep the machine usable while the test renders

import socket                                               # noqa: E402

import numpy as np                                          # noqa: E402

# every network call fails the test run instead of reaching a paid (or any) service
_NET_CALLS = []


def _no_network(*a, **k):
    _NET_CALLS.append(a[1:2] or a[:1])
    raise OSError("network blocked in tests/test_shorts_edit.py")


socket.socket.connect = _no_network
socket.create_connection = _no_network

import shorts_common as sc                                  # noqa: E402
import shorts_edit as se                                    # noqa: E402

FPS = se.FPS

# the test short: three sentences, three shots (hook / value with the product in hand / CTA)
SENTENCES = [
    (1, "hook", "Stop scrolling, this changes your mornings.", 0.10),
    (2, "value", "Two drops make everything taste better.", 2.00),
    (3, "cta", "Tap the cart below.", 4.20),
]
SHOTS = [  # n, beat, role, type, t0, t1, product
    (1, 1, "hook", "talk", 0.0, 1.85, "none"),
    (2, 2, "value", "hands", 1.85, 4.05, "in_hand"),
    (3, 3, "cta", "talk", 4.05, 6.0, "none"),
]
VOICE_S = 6.0


def _words() -> list:
    out = []
    for _i, _role, text, t in SENTENCES:
        for tok in text.split():
            d = 0.10 + 0.02 * len(tok)
            out.append({"w": tok, "t0": round(t, 3), "t1": round(t + d, 3)})
            t += d + 0.04
    return out


def _voice(dest: Path, words: list) -> Path:
    """A speech-like stand-in: a buzzy tone with a moving pitch for every word, silence between them."""
    n = int(VOICE_S * se.SR)
    x = np.zeros(n, np.float32)
    for k, w in enumerate(words):
        a, b = int(w["t0"] * se.SR), int(w["t1"] * se.SR)
        t = np.arange(b - a) / se.SR
        f0 = 130 + 25 * np.sin(2 * np.pi * (1.5 + 0.3 * k) * t)
        ph = 2 * np.pi * np.cumsum(f0) / se.SR
        s = sum(np.sin(h * ph) / h for h in range(1, 12))
        env = np.sin(np.pi * np.linspace(0, 1, b - a)) ** 0.6
        x[a:b] += (s * env * 0.25).astype(np.float32)
    wav = dest.with_suffix(".wav")
    se._write_wav(wav, x)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "libmp3lame", "-b:a", "160k", str(dest)],
                   check=True, timeout=60)
    wav.unlink()
    return dest


def _script() -> dict:
    beats = []
    for i, role, text, _t in SENTENCES:
        shot = {1: {"type": "talk", "framing": "close"}, 2: {"type": "hands", "product": "in_hand"},
                3: {"type": "talk"}}[i]
        beats.append({"i": i, "role": role, "line": text, "on_screen": "",
                      "emphasis": {1: ["changes"], 2: ["taste"], 3: ["cart"]}[i], "shot": shot,
                      "sfx": "none" if i == 1 else ""})
    return {"format_id": "free_tip_upgrade", "title": "Drops test", "language": "German", "seconds_target": 6,
            "hook": {"visual": "", "verbal": SENTENCES[0][2], "on_screen": "Deine Morgen, repariert"},
            "voice": {"style_note": "warm, energetic UGC"}, "beats": beats,
            "cta": {"spoken": SENTENCES[2][2], "on_screen": "Link im Warenkorb"},
            "post": {"caption": "Two drops. That's it.", "hashtags": ["morningroutine", "#tips", "tips"],
                     "disclosure": ""}}


def make_job(root: Path) -> dict:
    """A DRY job folder with everything the edit reads."""
    job = root / "drops-01-test"
    (job / "shots").mkdir(parents=True, exist_ok=True)
    words = _words()
    sc.write_json(job / "words.json", words)
    voice = _voice(job / "voice.mp3", words)
    script = _script()
    sc.write_json(job / "script.json", script)
    shots = []
    for n, beat, role, typ, t0, t1, product in SHOTS:
        b = script["beats"][beat - 1]
        s = sc.new_shot(n, b, t0, t1)
        s["role"], s["type"], s["product"] = role, typ, product
        clip = job / "shots" / f"{n:02d}.mp4"
        if n == 1:                    # a 9:16 talking clip driven by its piece of the voice (+0.3 s breath)
            cut = sc.cut_audio(voice, t0, t1, job / "shots" / "01.mp3", pad=0.3)
            sc.stand_in_clip(clip, t1 - t0 + 0.3, "talk 1", audio=cut)
        elif n == 2:                  # a 16:9 25 fps action clip, 0.4 s too short for its 2.2 s slot
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=25:d=1.8",
                            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(clip)],
                           check=True, timeout=60)
        else:                         # a talking clip that ends 0.45 s before its slot does
            sc.stand_in_clip(clip, 1.5, "talk 3")
        s["clip"] = f"shots/{clip.name}"
        s["status"] = "done"
        shots.append(s)
    sc.save_shots(job, shots)
    return {"job": job, "words": words, "voice": voice, "script": script, "shots": shots}


# ── helpers ────────────────────────────────────────────────────────────────────
def frame_rgb(video: Path, t: float) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=60)
    return np.frombuffer(r.stdout, np.uint8).reshape(se.H, se.W, 3)


def bright(img: np.ndarray, y0: int, y1: int, x0: int = 0, x1: int = se.W) -> int:
    band = img[y0:y1, x0:x1].astype(int)
    return int(((band[..., 0] > 225) & (band[..., 1] > 225) & (band[..., 2] > 225)).sum())


def stream_info(video: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate,pix_fmt,profile:format=duration", "-of", "json", str(video)],
                       capture_output=True, text=True, timeout=60)
    d = json.loads(r.stdout)
    s = d["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return {"w": s["width"], "h": s["height"], "fps": float(a) / float(b), "pix_fmt": s["pix_fmt"],
            "profile": s.get("profile"), "dur": float(d["format"]["duration"])}


def in_safe(box) -> bool:
    _k, x0, y0, x1, y1 = box
    return x0 >= se.SAFE[0] - 1 and x1 <= se.SAFE[2] + 1 and y0 >= se.SAFE[1] - 1 and y1 <= se.SAFE[3] + 1


# ── tests that render nothing ──────────────────────────────────────────────────
def test_fonts():
    rep = se.fonts_report()
    assert all(v == "" for v in rep.values()), f"caption faces miss letters: {rep}"
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        return "fontTools not installed — the built-in cmap reader was not cross-checked"
    for key, face in se.FACES.items():
        ft = set(TTFont(str(face.path)).getBestCmap().keys())
        assert face.cmap() == ft, f"{face.file}: cmap reader disagrees with fontTools"
        m = TTFont(str(face.path))
        assert face.metrics()["win"] == m["OS/2"].usWinAscent + m["OS/2"].usWinDescent
        for ch in se.REQUIRED_GLYPHS.replace(" ", ""):
            assert ord(ch) in ft, f"{face.file} lacks {ch!r} (fontTools)"


def test_settings():
    c = se._cfg({"music": "false", "sfx": "0", "ai_label": None, "crf": "abc", "ad_cut_s": "25", "lufs": float("nan"),
                 "caption_style": "PUNCH", "preset": "x", "exports": "master, teaser"})
    # 10-11: the burned-in AI label is OFF unless asked (Robin: it spoils the frame; the platform toggle discloses)
    assert c["music"] is False and c["sfx"] is False and c["ai_label"] is False
    assert se._cfg({})["hook_card"] is False, "10-12: one layer of text by default — no card over the first words"
    assert c["crf"] == 19 and c["ad_cut_s"] == 25.0 and c["lufs"] == -14.0 and c["preset"] == "medium"
    assert c["caption_style"] == "punch" and c["exports"] == ["master", "teaser"]
    assert se._cfg({"caption_style": "fancy"})["caption_style"] == "editorial"
    assert se._cfg(None)["exports"] == ["master", "ad_cut", "teaser"]
    assert se._emph_tokens("Zimt löst") == {"zimt", "löst"} and se._emph_tokens(list("abc")) == set()
    assert "#morning #tips" in se.post_text({"post": {"hashtags": "#morning, tips"}})
    # 10-12 room sound: "a little" by default; off / light / more, any other spelling made safe
    assert se._cfg({})["voice_room"] == "light" and se._cfg({"voice_room": None})["voice_room"] == "light"
    assert se._cfg({"voice_room": "off"})["voice_room"] == "off" and se._cfg({"voice_room": False})["voice_room"] == "off"
    assert se._cfg({"voice_room": "medium"})["voice_room"] == "more" and se._cfg({"voice_room": "x"})["voice_room"] == "light"


def test_clean_words():
    raw = [{"w": "[excited]", "t0": 0, "t1": 0.1}, {"w": "Hallo", "t0": 0.1, "t1": 0.4},
           {"w": "[softly", "t0": 0.4, "t1": 0.5}, {"w": "laughs]", "t0": 0.5, "t1": 0.6},
           {"w": "Welt", "t0": 0.6, "t1": 0.9}, {"w": "!", "t0": 0.9, "t1": 0.95},
           {"w": "<break time=\"1s\"/>", "t0": 1.0, "t1": 1.0}, {"w": "<#0.6#>", "t0": 1.0, "t1": 1.0},
           {"w": "Zwei", "t0": 1.2, "t1": float("nan")}, {"w": "Tropfen.", "t0": 1.5, "t1": 1.4}]
    got = se.clean_words(raw)
    assert [w["w"] for w in got] == ["Hallo", "Welt!", "Tropfen."], got
    assert got[-1]["t1"] > got[-1]["t0"]
    # a "[" that never closes is no tag: it must not swallow the rest of the captions (the studio's word clock keeps
    # those words too)
    toks = "Hello [this is a stray bracket and more words here, really many of them end.".split()
    got = se.clean_words([{"w": t, "t0": k * 0.3, "t1": k * 0.3 + 0.25} for k, t in enumerate(toks)])
    assert [w["w"] for w in got] == [t.lstrip("[") for t in toks], got
    got = se.clean_words([{"w": t, "t0": k * 0.3, "t1": k * 0.3 + 0.25} for k, t in enumerate("Wait [open".split())])
    assert [w["w"] for w in got] == ["Wait", "open"], got


def test_labels_and_post():
    assert se.ai_label("German") == "KI-generiert"
    assert se.ai_label("de-DE") == "KI-generiert"
    assert se.ai_label("cs") == "Generováno AI"
    assert se.ai_label("Czech") == "Generováno AI"
    assert se.ai_label("Polish") == "Wygenerowane przez AI"
    assert se.ai_label("Spanish") == "Generado con IA"
    assert se.ai_label("French") == "Généré par IA"
    assert se.ai_label("Klingon") == "AI-generated"
    s = _script()
    txt = se.post_text(s, {"cta": {"kind": "shop", "text": "cart"}})
    lines = txt.strip().split("\n\n")
    assert lines[0] == "Two drops. That's it."
    assert lines[1] == "#morningroutine #tips", lines[1]
    assert "#ad" in lines[2] and "#Werbung" in lines[2] and "KI-generiert" in lines[2], lines[2]
    txt2 = se.post_text(s, {"cta": {"kind": "comment", "text": "REZEPT"}})
    assert "#ad" not in txt2 and "KI-generiert" in txt2
    s["post"]["disclosure"] = "#ad · AI-generated"
    txt3 = se.post_text(s, {"cta": {"kind": "url"}})
    assert txt3.count("#ad") == 1 and "KI-generiert" not in txt3 and "#Werbung" in txt3, txt3
    # the brief's own line ("Werbung · KI-generiert", shorts_brief.disclosure_line) is not doubled into
    # "#Werbung · Werbung"
    s["post"]["disclosure"] = "Werbung · KI-generiert"
    last = se.post_text(s, {"cta": {"kind": "shop"}}).strip().split("\n\n")[-1]
    assert last == "#ad · #Werbung · KI-generiert", last
    s["post"]["disclosure"], s["language"] = "Reklama · Generováno AI", "Czech"
    last = se.post_text(s, {"cta": {"kind": "url"}}).strip().split("\n\n")[-1]
    assert last == "#ad · #reklama · Generováno AI", last
    # every language the Short-form page offers gets a label in its own words
    for lang, want in (("Japanese", "AI生成"), ("Chinese", "AI生成"), ("Korean", "AI 생성"), ("Indonesian", "Dibuat dengan AI")):
        assert se.ai_label(lang) == want, (lang, se.ai_label(lang))


def test_other_scripts():
    """Japanese / Chinese arrive from the word clock as whole clauses (no spaces): the captions cut them into glued
    pieces that fit the safe zone, measured with an estimate for letters no bundled face has, and name a system CJK
    face; Arabic / Hindi get no letter spacing (it switches libass' shaping off)."""
    clause = "毎朝のコーヒーが苦すぎると感じたことはありませんか？"
    pieces = se._wide_pieces(clause)
    assert "".join(p for p, _g in pieces) == clause and all(len(p) <= se.WIDE_PIECE + 1 for p, _g in pieces)
    assert [g for _p, g in pieces] == [False] + [True] * (len(pieces) - 1)
    assert not any(p[0] in "。、？！" for p, _g in pieces[1:]), "a piece starts with closing punctuation"
    assert se._wide_pieces("Hello") == [("Hello", False)]
    cw = se._caption_words([{"w": clause, "t0": 1.0, "t1": 4.0}])
    assert abs(cw[0]["t0"] - 1.0) < 1e-6 and abs(cw[-1]["t1"] - 4.0) < 1e-3 and cw[1]["glue"]
    # a full-width letter Inter lacks is measured as roughly full-width, not as a narrow "no glyph" box
    size = se.FACES["sans"].ass_size(46)
    assert se.FACES["sans"].width("毎朝のコーヒー", size) > 7 * 0.7 * size
    segs = [{"i": 1, "n": 1, "type": "talk", "role": "hook", "beat": 1, "speaking": True, "f0": 0, "f1": 180, "t0": 0.0,
             "t1": 6.0, "on_screen": "", "kind": "video", "product": "none", "sfx": ""}]
    words = [{"w": clause, "t0": 0.1, "t1": 3.2}, {"w": "この小さなボトルが全部変えます。", "t0": 3.4, "t1": 5.4}]
    for style in ("editorial", "punch", "clean"):
        ass, boxes, st = se.build_captions(words, segs, 180, {"language": "Japanese",
                                                              "hook": {"on_screen": "コーヒーが変わる、毎朝の一杯"}},
                                           {"caption_style": style}, {})
        for b in boxes:
            assert in_safe(b), f"{style}: {b} outside the safe zone"
        assert st["cards"] >= 3, st
        if st.get("system_face"):                      # a known CJK face is installed: every \fn names it
            assert all(m == st["system_face"] for m in re.findall(r"\\fn([^\\}]*)", ass)), "a bundled face is left"
    assert se._system_face("Chinese", "你好") in ("", "Hiragino Sans GB", "Heiti SC", "Microsoft YaHei", "Noto Sans CJK SC")
    assert se._system_face("German", "Grüße") == ""
    arabic = [{"w": w, "t0": 0.1 + k * 0.5, "t1": 0.5 + k * 0.5} for k, w in enumerate("هل تشعر أن قهوة الصباح مرة".split())]
    for style in ("editorial", "punch", "clean"):
        ass, _b, _s = se.build_captions(arabic, segs, 180, {"language": "Arabic", "hook": {"on_screen": "قهوتك ستتغير"}},
                                        {"caption_style": style}, {})
        assert not re.search(r"\\fsp-?[1-9]", ass), f"{style}: letter spacing on Arabic breaks its shaping"
    # a card shot in such a script: the camera department's card picture is drawn with Inter (boxes), so the editor
    # draws the words itself, on the shot before it — even with beat cards switched off
    root = Path(tempfile.mkdtemp(prefix="shorts_edit_card_"))
    try:
        job = root / "j"
        (job / "edit").mkdir(parents=True)
        key = sc.stand_in_image(job / "shots" / "01.jpg", "talk 1")
        shots = [sc.new_shot(1, {"i": 1, "role": "hook", "shot": {"type": "talk"}}, 0.0, 3.0),
                 sc.new_shot(2, {"i": 2, "role": "cta", "on_screen": "下のカートをタップ", "shot": {"type": "card"}}, 3.0, 6.0)]
        shots[0]["keyframe"], shots[1]["clip"] = "shots/01.jpg", "shots/02.mp4"
        media = se._resolve_media(job, job / "edit", shots, print)
        assert media[2]["kind"] == "cardtext" and media[2]["bg"] == str(key), media[2]
        tl = se.plan_timeline(shots, [], 6.0, media, se._cfg({}), {})
        assert tl["segments"][1]["kind"] == "cardtext" and tl["segments"][1]["bg"] == str(key)
        ass, boxes, _st = se.build_captions([], tl["segments"], tl["total_f"], {"language": "Japanese"},
                                            {"beat_cards": False}, {})
        assert "下のカートをタップ" in re.sub(r"\{[^}]*\}", "", ass) and any(b[0] == "card" for b in boxes), \
            "the card's words are not drawn"
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _fake_media(shots):
    return {s["n"]: {"path": f"/x/{s['n']}.mp4", "kind": "video", "dur": 10.0, "matrix": "auto"} for s in shots}


def test_timeline_rules():
    words = _words()
    shots = [sc.new_shot(n, {"i": b, "role": r, "shot": {"type": t}, "emphasis": ["changes", "taste"]}, t0, t1)
             for n, b, r, t, t0, t1, _p in SHOTS]
    shots[1]["t0"] = 1.95                       # inside no word … and a cut placed inside a word:
    shots[2]["t0"] = words[-3]["t0"] + 0.06     # "the" of "Tap the cart" — must move to an edge of that word
    tl = se.plan_timeline(shots, words, VOICE_S, _fake_media(shots), {"punch_in": True})
    segs = tl["segments"]
    assert segs[0]["f0"] == 0 and segs[-1]["f1"] == tl["total_f"] == round(VOICE_S * FPS)
    for a, b in zip(segs, segs[1:]):
        assert a["f1"] == b["f0"]
        assert se._inside_word(b["f0"] / FPS, words) is None, f"cut at {b['f0'] / FPS:.3f} s is inside a word"
    for s in segs:
        for a, b in s["punch"]:
            for t in (a, b):
                if 0 < t < s["t1"] - s["t0"]:
                    assert se._inside_word(s["t0"] + t, words) is None, f"punch switch at {s['t0'] + t:.3f} inside a word"
        if not s["speaking"]:
            assert not s["punch"], "punch-ins are for talking shots only"
    # a long talk shot with several sentences gets switches; they alternate and stay apart
    long_words, t = [], 0.1
    for k in range(18):
        tok = f"word{k}" + ("." if k % 5 == 4 else "")
        long_words.append({"w": tok, "t0": round(t, 3), "t1": round(t + 0.3, 3)})
        t += 0.42 if k % 5 != 4 else 0.7
    one = [sc.new_shot(1, {"i": 1, "role": "hook", "shot": {"type": "talk"}}, 0.0, t)]
    tl2 = se.plan_timeline(one, long_words, t, _fake_media(one), {"punch_in": True})
    p = tl2["segments"][0]["punch"]
    assert p, "no punch-in on a long talking shot"
    for a, b in p:
        assert b - a >= 0.8 and se._inside_word(a, long_words) is None
    # whips only on a talk <-> action change
    segs3 = se.plan_timeline(shots, words, VOICE_S, _fake_media(shots), {"whip": True})["segments"]
    assert segs3[0]["whip_out"] and segs3[1]["whip_in"]
    assert not se.plan_timeline(shots, words, VOICE_S, _fake_media(shots), {"whip": False})["segments"][1]["whip_in"]


def test_exports_plan():
    # a 45 s master: hook 0-3, problem, proof, value, mechanism, product, offer, cta
    roles = [("hook", 3), ("problem", 6), ("proof", 7), ("value", 8), ("mechanism", 6), ("product", 7), ("offer", 4),
             ("cta", 4)]
    segs, words, t = [], [], 0.0
    for i, (role, d) in enumerate(roles):
        f0, f1 = round(t * FPS), round((t + d) * FPS)
        segs.append({"i": i + 1, "n": i + 1, "beat": i + 1, "role": role, "type": "talk", "speaking": True,
                     "product": "none", "f0": f0, "f1": f1, "t0": f0 / FPS, "t1": f1 / FPS})
        for k in range(int(d * 2) - 1):
            words.append({"w": "w", "t0": t + 0.15 + k * 0.5, "t1": t + 0.15 + k * 0.5 + 0.35})
        t += d
    total_f = round(t * FPS)
    plan = se.plan_exports(segs, words, total_f, 0, {})
    assert plan["master"] == [(0, total_f)]
    for name, limit in (("ad_cut", 30), ("teaser", 15)):
        runs = plan[name]
        n = sum(b - a for a, b in runs)
        assert 0 < n <= limit * FPS, f"{name}: {n / FPS:.1f} s"
        assert runs[0][0] == 0, f"{name} must open on the hook"
        assert runs[-1][1] == total_f, f"{name} must end on the CTA"
        assert all(b > a for a, b in runs) and all(r2[0] > r1[1] for r1, r2 in zip(runs, runs[1:]))
    ad = plan["ad_cut"]
    covered = lambda s: any(a <= s["f0"] + 10 and s["f1"] - 10 <= b for a, b in ad)
    assert covered(segs[2]), "the ad cut keeps the proof beat"
    assert covered(segs[5]), "the ad cut keeps the product beat"
    te = plan["teaser"]
    assert any(a <= segs[5]["f0"] + 10 and segs[5]["f1"] - 10 <= b for a, b in te), "the teaser keeps the product"
    # no roles at all: the opening that fits
    for s in segs:
        s["role"] = ""
    plan2 = se.plan_exports(segs, words, total_f, 0, {})
    assert sum(b - a for a, b in plan2["ad_cut"]) <= 30 * FPS and plan2["ad_cut"][0][0] == 0
    assert sum(b - a for a, b in plan2["teaser"]) <= 15 * FPS


def test_captions_layout():
    words = se.clean_words(_words())
    script = _script()
    script["beats"][2]["on_screen"] = "Link im Warenkorb unten"                 # a beat card on the CTA beat
    shots = [sc.new_shot(n, script["beats"][b - 1], t0, t1) for n, b, r, t, t0, t1, _p in SHOTS]
    for s, (n, b, r, t, t0, t1, p) in zip(shots, SHOTS):
        s["role"], s["type"] = r, t
    segs = se.plan_timeline(shots, words, VOICE_S, _fake_media(shots), {})["segments"]
    emph = se._emphasis_by_beat(_script(), shots)
    for style in ("editorial", "punch", "clean", "none"):
        ass, boxes, stats = se.build_captions(words, segs, round(VOICE_S * FPS), script, {"caption_style": style, "ai_label": True, "hook_card": True},
                                              emph, end_f=45)
        assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
        for b in boxes:
            assert in_safe(b), f"{style}: {b[0]} box {tuple(int(x) for x in b[1:])} is outside the safe zone"
        assert stats["label"] == "KI-generiert" and stats["hook"] and stats["end_card"]
        assert stats["beat_cards"] == 1, stats
        if style == "none":
            assert stats["cards"] == 0
        else:
            assert stats["cards"] >= 4
            limit = se.STYLES[style]["words"]
            assert all(1 <= n <= limit for n in stats["card_words"]), (style, stats["card_words"])
        if style == "editorial":
            assert "\\fnLora" in ass or "\\fnInstrument Serif" in ass, "editorial emphasis is not in the serif italic"
            assert stats["emphasis"] >= 2
        # no card starts before the cut it belongs to or runs over the next cut
        for line in ass.splitlines():
            if line.startswith("Dialogue: 1,") and "\\pos(540," in line:
                st, en = line.split(",")[1:3]
                to_s = lambda x: int(x.split(":")[0]) * 3600 + int(x.split(":")[1]) * 60 + float(x.split(":")[2])
                a, b = to_s(st), to_s(en)
                for c in [s["t0"] for s in segs[1:]]:
                    assert not (a < c - 0.011 and b > c + 0.011), f"{style}: a card spans the cut at {c:.2f} s"


def test_card_hook_has_one_text():
    """A hook that is a text card (shorts_shots draws its words into the clip): no hook card and no word captions on
    top of it — the integration run showed three overlapping blocks of text in the first 2.5 s."""
    words = se.clean_words(_words())
    script = _script()
    script["hook"] = {"on_screen": "Worth twenty-four ninety?"}
    script["beats"][0]["on_screen"] = "Worth twenty-four ninety?"
    shots = [sc.new_shot(n, script["beats"][b - 1], t0, t1) for n, b, r, t, t0, t1, _p in SHOTS]
    for s, (n, b, r, t, t0, t1, p) in zip(shots, SHOTS):
        s["role"], s["type"] = r, t
    shots[0]["type"] = "card"
    segs = se.plan_timeline(shots, words, VOICE_S, _fake_media(shots), {})["segments"]
    assert segs[0]["type"] == "card", segs[0]
    card_end = segs[0]["t1"]
    emph = se._emphasis_by_beat(script, shots)
    to_s = lambda x: int(x.split(":")[0]) * 3600 + int(x.split(":")[1]) * 60 + float(x.split(":")[2])
    for style in ("editorial", "punch", "clean"):
        ass, boxes, stats = se.build_captions(words, segs, round(VOICE_S * FPS), script, {"caption_style": style, "ai_label": True, "hook_card": True}, emph)
        assert not stats["hook"], f"{style}: a hook card was drawn over the text card"
        assert stats.get("over_card", 0) >= 1, stats
        assert stats["cards"] >= 1, stats                    # the talking shots after the card keep their captions
        centred = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:") and "\\pos(540," in ln]
        assert centred, f"{style}: no centred text events at all — the check below would prove nothing"
        for line in centred:
            a = to_s(line.split(",")[1])
            assert a >= card_end - 0.05, f"{style}: centred text at {a:.2f} s, over the card (ends {card_end:.2f} s)"
    # a talking hook keeps its hook card
    shots[0]["type"] = "talk"
    segs = se.plan_timeline(shots, words, VOICE_S, _fake_media(shots), {})["segments"]
    _a, _b, stats = se.build_captions(words, segs, round(VOICE_S * FPS), script,
                                      {"caption_style": "editorial", "hook_card": True}, emph)
    assert stats["hook"] and not stats.get("over_card"), stats


def test_render_fonts():
    """libass really uses the bundled faces (Inter Bold, the serif italic, Anton) and draws in the caption band."""
    words = se.clean_words(_words())
    shots = [sc.new_shot(n, _script()["beats"][b - 1], t0, t1) for n, b, r, t, t0, t1, _p in SHOTS]
    segs = se.plan_timeline(shots, words, VOICE_S, _fake_media(shots), {})["segments"]
    emph = se._emphasis_by_beat(_script(), shots)
    tmp = Path(tempfile.mkdtemp(prefix="shorts_edit_fonts_"))
    want = {"editorial": ("Inter-Bold", se.FACES["serif_i"].path.stem), "punch": ("Anton-Regular",),
            "clean": ("Inter-SemiBold",)}
    try:
        for style, files in want.items():
            ass, _b, _s = se.build_captions(words, segs, round(VOICE_S * FPS), _script(),
                                            {"caption_style": style, "ai_label": True, "hook_card": True}, emph)
            (tmp / "c.ass").write_text(ass, encoding="utf-8")
            t = 3.3                                     # "taste better." — the emphasis word is on screen
            # one frame stamped at second t (a single-input graph: setpts before subtitles is safe here)
            r = subprocess.run(["ffmpeg", "-hide_banner", "-v", "verbose", "-y", "-f", "lavfi", "-i",
                                f"color=c=0x30405a:s={se.W}x{se.H}:r={FPS}:d=0.04",
                                "-vf", f"setpts=PTS+{t}/TB,subtitles=c.ass{se._fontsdir_opt()}", "-frames:v", "1",
                                "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, cwd=str(tmp), timeout=180)
            err = r.stderr.decode("utf-8", "replace")
            assert r.returncode == 0, err[-400:]
            used = set(Path(m).stem for m in re.findall(r"fontselect: \([^)]*\) -> (\S+?),", err))
            for f in files:
                assert f in used, f"{style}: libass did not use {f} (used {sorted(used)})"
            img = np.frombuffer(r.stdout, np.uint8).reshape(se.H, se.W, 3)
            y = int(se.H * se.STYLES[style]["y"])
            assert bright(img, y - 140, y + 140) > 400, f"{style}: no caption pixels at y≈{y}"
            assert bright(img, se.SAFE[1], se.SAFE[1] + 40, se.SAFE[0], se.SAFE[0] + 260) > 40, f"{style}: no AI label"
            assert bright(img, 0, se.SAFE[1] - 2) == 0 and bright(img, se.SAFE[3] + 2, se.H) == 0, \
                f"{style}: text outside the safe zone"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── the render test ────────────────────────────────────────────────────────────
def test_assemble_dry():
    root = Path(os.environ.get("SHORTS_EDIT_TEST_DIR") or tempfile.mkdtemp(prefix="shorts_edit_test_"))
    lines = []
    log = lambda m: (lines.append(m), print("   ", m))
    try:
        fx = make_job(root)
        job = fx["job"]
        music = root / "bed.wav"
        se._write_wav(music, se._pad(20.0))
        settings = {"caption_style": "editorial", "music": True, "music_track": str(music), "ai_label": True,
                    "hook_card": True,
                    "cta": {"kind": "shop", "text": "Tap the cart"}, "exports": ["master", "ad_cut", "teaser"]}
        t0 = time.time()
        res = se.assemble(job, None, None, None, None, settings, log, True)
        took = time.time() - t0
        master = res["master"]
        assert master == job / "video.mp4" and master.is_file()
        info = stream_info(master)
        assert (info["w"], info["h"]) == (1080, 1920), info
        assert abs(info["fps"] - 30) < 1e-6, info
        assert info["pix_fmt"] == "yuv420p" and str(info["profile"]).lower() == "high", info
        assert abs(info["dur"] - VOICE_S) <= 0.1, f"master is {info['dur']:.3f} s, the voice {VOICE_S} s"
        assert se._count_frames(master) == round(VOICE_S * FPS)
        # captions burnt in: cards are on screen at 2.8 s ("Two drops make everything") and 3.3 s ("taste better."),
        # in the band around 62 % height — and never a blank frame between two cards of one sentence
        y = int(se.H * 0.62)
        for t in (2.8, 3.3):
            assert bright(frame_rgb(master, t), y - 140, y + 140) > 400, f"no caption pixels in the caption band at {t} s"
        spans = []
        for line in (job / "edit" / "captions.ass").read_text(encoding="utf-8").splitlines():
            if line.startswith("Dialogue: 1,") and f"\\pos(540,{y})" in line:
                a, b = line.split(",")[1:3]
                to_s = lambda x: int(x.split(":")[0]) * 3600 + int(x.split(":")[1]) * 60 + float(x.split(":")[2])
                spans.append((to_s(a), to_s(b)))
        spans.sort()
        for (a1, b1), (a2, b2) in zip(spans, spans[1:]):
            if a2 < 3.45 and b1 > 2.0:                      # inside the second sentence: one card follows the next
                assert abs(a2 - b1) < 0.005, f"captions blink off between {b1:.2f} and {a2:.2f} s"
        # the hook card at the start, the AI label all along
        img0 = frame_rgb(master, 0.5)
        assert bright(img0, 600, 880) > 400, "no hook card in the first second"
        assert bright(img0, se.SAFE[1], se.SAFE[1] + 40, se.SAFE[0], se.SAFE[0] + 260) > 40, "no AI label"
        # loudness of the master
        loud = se._loudness(master)
        assert abs(loud["I"] - (-14.0)) <= 1.0, f"master loudness {loud['I']:.2f} LUFS"
        assert loud["TP"] <= -0.9, f"master true peak {loud['TP']:.2f} dBTP"
        # the cut-downs: their planned lengths, inside the platform limits, both open on the hook
        for name, limit in (("ad_cut", 30.0), ("teaser", 15.0)):
            p = res[name]
            assert p is not None and p.is_file(), f"{name} missing: {res['warnings']}"
            want = sum(b - a for a, b in res["runs"][name]) / FPS
            got = stream_info(p)["dur"]
            assert abs(got - want) <= 0.1 and got <= limit, f"{name}: {got:.2f} s (planned {want:.2f} s)"
            assert res["runs"][name][0][0] == 0
            assert abs(se._loudness(p)["I"] + 14.0) <= 1.0, f"{name} loudness"
        # the teaser is hook + CTA here (this script has no product beat): shorter than the master, two pieces
        assert len(res["runs"]["teaser"]) == 2 and res["seconds"]["teaser"] < res["seconds"]["master"] - 1.0
        # poster + post.txt
        assert res["poster"].is_file()
        from PIL import Image
        assert Image.open(res["poster"]).size == (1080, 1920)
        post = res["post"].read_text(encoding="utf-8")
        assert "#ad" in post and "KI-generiert" in post and "#Werbung" in post, post
        # a complete edit leaves no full-length intermediates behind (disk), but keeps the per-shot segments
        assert not (job / "edit" / "captioned.mp4").exists() and not list((job / "edit").glob("*.wav"))
        assert len(list((job / "edit").glob("seg_*.mp4"))) == 3
        rep = sc.read_json(job / "edit" / "report.json", {})
        segs = rep["segments"]
        assert segs[1]["retime"] > 1.1, "the short silent clip should play slower, not freeze"
        assert any("short" in w for w in rep["warnings"]), "the short talking clip should be reported"
        assert segs[0]["whip_out"] and segs[1]["whip_in"]
        kinds = [n for _t, n, _g in rep["sfx"]]
        assert "whip" in kinds and "pop" in kinds and "riser" in kinds, rep["sfx"]
        # resumability: a second run renders nothing and returns the same files
        mt = {p.name: p.stat().st_mtime for p in [master, res["ad_cut"], res["teaser"]] + list((job / "edit").glob("seg_*.mp4"))}
        lines.clear()
        t1 = time.time()
        res2 = se.assemble(job, None, None, None, None, settings, log, True)
        again = time.time() - t1
        assert res2["master"] == master
        assert {p.name: p.stat().st_mtime for p in [master, res2["ad_cut"], res2["teaser"]] + list((job / "edit").glob("seg_*.mp4"))} == mt
        assert any("every export is up to date" in m for m in lines), lines
        print(f"    first run {took:.1f} s, second run {again:.1f} s")
        # the intermediates can go once the exports exist: a re-run still renders nothing
        freed = se.clean_intermediates(job)
        assert freed > 0 and not list((job / "edit").glob("seg_*.mp4"))
        lines.clear()
        res2b = se.assemble(job, None, None, None, None, settings, log, True)
        assert res2b["master"].stat().st_mtime == mt["video.mp4"]
        assert any("every export is up to date" in m for m in lines), lines
        # a changed caption style re-burns the captions but keeps every segment
        se.assemble(job, None, None, None, None, dict(settings, crf=20, exports=["master"]), log, True)
        seg_mt = {p.name: p.stat().st_mtime for p in (job / "edit").glob("seg_*.mp4")}
        assert len(seg_mt) == 3
        lines.clear()
        res3 = se.assemble(job, None, None, None, None, dict(settings, caption_style="punch", exports=["master"]), log, True)
        assert {p.name: p.stat().st_mtime for p in (job / "edit").glob("seg_*.mp4")} == seg_mt
        assert res3["ad_cut"] is None and res3["master"].stat().st_mtime > mt["video.mp4"]
        # cuts no longer asked for are an earlier master's: not left in the folder to be published beside this one
        assert not (job / "ad_cut.mp4").exists() and not (job / "teaser.mp4").exists()
        img = frame_rgb(res3["master"], 2.8)
        assert bright(img, int(se.H * 0.57) - 140, int(se.H * 0.57) + 140) > 300, "punch captions missing"
        # the CTA end card: 1.5 s after the voice, the CTA text on it, the music and a pop under it
        lines.clear()
        res4 = se.assemble(job, None, None, None, None, dict(settings, end_card=True, exports=["master", "teaser"]),
                           log, True)
        dur4 = stream_info(res4["master"])["dur"]
        assert abs(dur4 - (VOICE_S + 1.5)) <= 0.1, f"master with end card is {dur4:.2f} s"
        assert bright(frame_rgb(res4["master"], VOICE_S + 0.8), 1230, 1430) > 300, "no CTA text on the end card"
        assert res4["runs"]["teaser"][-1][1] == round((VOICE_S + 1.5) * FPS), "the teaser ends on the end card"
        assert abs(se._loudness(res4["master"])["I"] + 14.0) <= 1.0
    finally:
        if os.environ.get("KEEP"):
            print(f"    kept: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


def test_voice_room_dry():
    """10-12 "Room sound" on the voice bus of a DRY edit: off is bit-identical to the voice at −14 LUFS as before;
    light / more change only the voice bus (same length, same loudness), re-mix the sound of every export and never
    re-render a segment; the same setting again renders nothing."""
    import shorts_room
    root = Path(tempfile.mkdtemp(prefix="shorts_edit_room_"))
    lines = []
    log = lambda m: (lines.append(m), print("   ", m))       # noqa: E731
    try:
        fx = make_job(root)
        job, voice = fx["job"], fx["voice"]
        edit = job / "edit"
        edit.mkdir(parents=True, exist_ok=True)
        raw = se._decode(voice, 1)[:, 0]
        before = raw * np.float32(10 ** ((-14.0 - se._loudness(voice)["I"]) / 20))   # the voice bus as it was
        off, _ = se._voice_track(edit, voice, se._cfg({"voice_room": "off"}), log)
        assert np.array_equal(off, before), "voice_room off must be bit-identical to the old voice bus"
        light, _ = se._voice_track(edit, voice, se._cfg({}), log)
        more, _ = se._voice_track(edit, voice, se._cfg({"voice_room": "more"}), log)
        for y in (light, more):
            assert len(y) == len(off) and not np.array_equal(y, off)
            assert abs(shorts_room.lufs(y) - shorts_room.lufs(off)) <= 0.3
        assert not np.array_equal(light, more)
        # the whole edit: off, then light — the sound is mixed again, no segment is rendered again
        settings = {"music": False, "exports": ["master", "teaser"], "voice_room": "off", "hook_card": False}
        r1 = se.assemble(job, None, None, None, None, settings, log, True)
        a_off = root / "off.mp4"
        shutil.copyfile(r1["master"], a_off)
        seg_mt = {p.name: p.stat().st_mtime for p in edit.glob("seg_*.mp4")}
        lines.clear()
        r2 = se.assemble(job, None, None, None, None, dict(settings, voice_room="light"), log, True)
        assert {p.name: p.stat().st_mtime for p in edit.glob("seg_*.mp4")} == seg_mt, "a segment was re-rendered"
        assert any("room sound 'light'" in m for m in lines), lines
        assert r2["teaser"] is not None, "the teaser gets the room too"
        x_off, x_light = se._decode(a_off, 1)[:, 0], se._decode(r2["master"], 1)[:, 0]
        assert abs(len(x_off) - len(x_light)) <= 2048 and not np.array_equal(x_off, x_light)
        loud = se._loudness(r2["master"])
        assert abs(loud["I"] + 14.0) <= 1.0 and loud["TP"] <= -0.9, loud
        r3 = se.assemble(job, None, None, None, None, dict(settings, voice_room="more"), log, True)
        assert abs(se._loudness(r3["master"])["I"] + 14.0) <= 1.0
        lines.clear()
        se.assemble(job, None, None, None, None, dict(settings, voice_room="more"), log, True)
        assert any("every export is up to date" in m for m in lines), lines
    finally:
        if os.environ.get("KEEP"):
            print(f"    kept: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


def test_missing_clip_fallback():
    """A shot whose clip is missing shows its keyframe (or a plain card) — the edit never fails for one shot."""
    words = se.clean_words(_words())
    root = Path(tempfile.mkdtemp(prefix="shorts_edit_fb_"))
    try:
        job = root / "j"
        (job / "edit").mkdir(parents=True)
        key = sc.stand_in_image(job / "shots" / "02.jpg", "keyframe 2")
        shots = [sc.new_shot(n, {"i": b, "role": r, "shot": {"type": t}}, t0, t1) for n, b, r, t, t0, t1, _p in SHOTS]
        shots[1]["clip"], shots[1]["keyframe"] = "shots/02.mp4", "shots/02.jpg"     # clip missing, keyframe there
        shots[2]["clip"] = "shots/03.mp4"                                           # both missing
        from PIL import Image, ImageDraw
        pack = Image.new("RGBA", (500, 700), (0, 0, 0, 0))
        ImageDraw.Draw(pack).rectangle((100, 100, 400, 600), fill=(40, 160, 90, 255))
        pack.save(root / "packshot.png")
        shots.append(sc.new_shot(4, {"i": 4, "role": "product", "shot": {"type": "product", "product": "hero"}}, 5.0, 6.0))
        shots[3]["clip"] = "shots/04.mp4"                                           # a product shot that never came
        shots[2]["t1"] = 5.0
        media = se._resolve_media(job, job / "edit", shots, print, packshot=root / "packshot.png")
        assert media[2]["kind"] == "image" and media[2]["path"] == str(key)
        assert media[3]["kind"] == "standin" and Path(media[3]["path"]).is_file()
        assert media[4]["kind"] == "packshot"
        tl = se.plan_timeline(shots, words, VOICE_S, media, {})
        notes = " ".join(tl["warnings"])
        assert "keyframe" in notes and "plain card" in notes, notes
        for seg in tl["segments"][1:]:                            # keyframe push, plain card, packshot
            out = se._render_segment(seg, job / "edit", print)
            assert se._count_frames(out) == seg["f1"] - seg["f0"], seg["kind"]
        img = frame_rgb(job / "edit" / "seg_04.mp4", 0.5)
        r, g, b = (int(v) for v in img[se.H // 2 - 60, se.W // 2])
        assert g > 120 and r < 100, f"the packshot is not on the product shot ({r},{g},{b})"
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_segment_variants():
    """The segment paths the 6-second job does not reach: a talking clip with punch-ins, whips and a lead-in hold
    from a 16:9 25 fps source, and the CTA end card from a transparent packshot."""
    root = Path(tempfile.mkdtemp(prefix="shorts_edit_seg_"))
    try:
        edit = root / "edit"
        edit.mkdir()
        src = root / "talk.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=25:d=4",
                        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(src)], check=True, timeout=60)
        base = {"i": 1, "n": 1, "type": "talk", "speaking": True, "f0": 0, "f1": 105, "t0": 0.0, "t1": 3.5,
                "src": str(src), "kind": "video", "offset": -0.2, "retime": 1.0, "punch": [], "whip_in": False,
                "whip_out": False, "matrix": "bt709", "dur": 4.0}
        plain = se._render_segment(dict(base, i=1), edit, print)
        punched = se._render_segment(dict(base, i=2, punch=[(1.0, 2.0)], whip_in=True, whip_out=True), edit, print)
        for p in (plain, punched):
            assert se._count_frames(p) == 105, p.name
        diff = lambda t: float(np.abs(frame_rgb(plain, t).astype(int) - frame_rgb(punched, t).astype(int)).mean())
        assert diff(0.5) < 2.0, f"outside the punch-in the framing changed ({diff(0.5):.1f})"
        assert diff(1.5) > 3.0, f"no punch-in between 1.0 and 2.0 s ({diff(1.5):.1f})"
        # the punch-in is a 1.10 zoom of the SAME framing (centred, 42 % down the spare height) — not a crop of the
        # wide clip's left edge: the punched frame matches the plain frame's centre blown up, far better than the plain one
        from PIL import Image as _Im
        p_img, z_img = frame_rgb(plain, 1.5), frame_rgb(punched, 1.5)
        cw, ch = se.W / 1.10, se.H / 1.10
        x0, y0 = (se.W - cw) / 2, (se.H - ch) * 0.42
        zoom = np.asarray(_Im.fromarray(p_img).crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch)))
                          .resize((se.W, se.H), _Im.BICUBIC)).astype(int)
        d_zoom = float(np.abs(z_img.astype(int) - zoom).mean())
        d_plain = float(np.abs(z_img.astype(int) - p_img.astype(int)).mean())
        assert d_zoom < 0.5 * d_plain, f"the punch-in is not a centred zoom ({d_zoom:.1f} vs {d_plain:.1f})"
        assert diff(2.5) < 2.0, "the punch-in did not end at 2.0 s"
        assert diff(0.0) > 3.0 and diff(3.45) > 3.0, "no whip blur on the first / last frames"
        # the 0.2 s lead-in holds the clip's first frame
        assert float(np.abs(frame_rgb(plain, 0.0).astype(int) - frame_rgb(plain, 0.17).astype(int)).mean()) < 0.5
        from PIL import Image, ImageDraw
        pack = Image.new("RGBA", (600, 900), (0, 0, 0, 0))
        ImageDraw.Draw(pack).ellipse((50, 100, 550, 800), fill=(230, 60, 40, 255))
        pack.save(root / "packshot.png")
        bg = sc.stand_in_image(root / "bg.jpg", "background")
        card = {"i": 3, "n": None, "type": "card", "speaking": False, "f0": 0, "f1": 45, "t0": 0.0, "t1": 1.5,
                "src": str(root / "packshot.png"), "bg": str(bg), "kind": "endcard", "offset": 0.0, "retime": 1.0,
                "punch": [], "whip_in": False, "whip_out": False, "matrix": "auto"}
        out = se._render_segment(card, edit, print)
        assert se._count_frames(out) == 45
        img = frame_rgb(out, 0.5)
        r, g, b = (int(v) for v in img[se.H // 2 - 190, se.W // 2])
        assert r > 150 and g < 120 and b < 120, f"the packshot is not in the middle of the card ({r},{g},{b})"
        r2, g2, b2 = (int(v) for v in img[60, 60])
        assert not (r2 > 150 and g2 < 120), "the packshot's transparent corners came out solid"
        no_pack = se._render_segment(dict(card, i=4, src="", bg=""), edit, print)
        assert se._count_frames(no_pack) == 45
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_mastering():
    """Quiet speech with hard peaks: the master lands on −14 LUFS with its true peak at or under −1 dBTP."""
    root = Path(tempfile.mkdtemp(prefix="shorts_edit_lufs_"))
    try:
        words = _words()
        x = np.zeros((int(VOICE_S * se.SR), 2), np.float32)
        voice = root / "v.mp3"
        _voice(voice, words)
        v = se._decode(voice, 1)[:, 0] * 0.08                       # about −30 LUFS
        x[: len(v)] += v[: len(x), None]
        for t in (0.5, 2.2, 4.4):                                   # clicks far above everything else
            k = int(t * se.SR)
            x[k:k + 40] = 0.9
        src = se._write_wav(root / "mix.wav", x)
        out = root / "master.wav"
        got = se._master_audio(src, out, {}, print, "test")
        m = se._loudness(out)
        assert abs(m["I"] + 14.0) <= 0.5, m
        assert m["TP"] <= -0.9, m
        assert abs(got["I"] - m["I"]) < 0.2
        assert se._probe(out)["dur"] == se._probe(src)["dur"], "the limiter shifted or cut the sound"
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_music_sources():
    """Epidemic (a stand-in module — no network): an instrumental search, an edit to the exact length, the $0 ledger row;
    a failing editor falls back to the whole track cut here, once per track; then the local shelf; then none."""
    import types
    root = Path(tempfile.mkdtemp(prefix="shorts_edit_music_"))
    saved = {k: sys.modules.get(k) for k in ("epidemic", "epidemic_sound")}
    saved_fns = (se._recent_ids, se._remember_id, se.MUSIC_DIR)
    calls = {"search": [], "edit": 0, "full": 0}
    try:
        job = root / "_work" / "drops-01"
        edit = job / "edit"
        edit.mkdir(parents=True)

        def tone(dest, seconds):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=220:d={seconds}", "-ac", "2",
                            "-c:a", "libmp3lame", "-b:a", "128k", str(dest)], check=True, timeout=60)
            return Path(dest)

        ep = types.ModuleType("epidemic")
        ep._key = lambda: "test-key"
        ep._nodes = lambda d: (d.get("recordings") or {}).get("nodes") or []

        def call(tool, args):
            calls["search"].append(args)
            return {"recordings": {"nodes": [{"recording": {"id": "rec-1", "title": "Sunny Side", "bpm": 112,
                                                            "credits": [{"role": "MAIN_ARTIST", "artist": {"name": "A. B."}}]}}]}}
        ep.call = call
        state = {"fail": False}

        def edit_music(rid, ms, dest, timeout_s=600):
            calls["edit"] += 1
            if state["fail"]:
                raise RuntimeError("edit failed")
            return tone(dest, ms / 1000)
        ep.edit_music = edit_music

        def download_music(rid, dest, fmt="MP3"):
            calls["full"] += 1
            return tone(dest, 40)
        ep.download_music = download_music
        es = types.ModuleType("epidemic_sound")
        es._MCP = lambda: None

        def es_edit(mcp, rid, ms, dest):
            calls["edit"] += 1
            raise RuntimeError("edit failed too")
        es._edit = es_edit
        sys.modules["epidemic"], sys.modules["epidemic_sound"] = ep, es
        se._recent_ids, se._remember_id = (lambda: []), (lambda rid: None)
        os.environ.pop("EPIDEMIC", None)
        script = {"voice": {"style_note": "warm, calm, honest"}}
        cfg = se._cfg({})
        ch = se._music_choice(job, edit, script, cfg, 20.0, False, print)
        assert ch["source"] == "epidemic" and ch["id"] == "rec-1" and ch["artists"] == "A. B.", ch
        flt = calls["search"][0]["filter"]
        assert flt["vocals"] is False and calls["search"][0]["query"]["term"] == "warm acoustic", calls["search"][0]
        bed = se._music_bed(edit, ch, 20.0, "master", False, print, job=job)
        assert bed and abs(se._probe(bed)["dur"] - 20.0) < 0.2
        costs = sc.read_json(job / "costs.json", {})
        assert costs["items"][0]["step"] == "music" and costs["items"][0]["usd"] == 0.0
        # the choice is kept: a second look does not search again
        assert se._music_choice(job, edit, script, cfg, 20.0, False, print)["id"] == "rec-1" and len(calls["search"]) == 1
        # the editor fails: the whole track, cut here with a fade — and the editor is not asked again for this track
        state["fail"] = True
        n_edit = calls["edit"]
        bed2 = se._music_bed(edit, ch, 12.0, "ad cut", False, print, job=job)
        assert bed2 and abs(se._probe(bed2)["dur"] - 12.0) < 0.1 and calls["full"] == 1
        assert calls["edit"] == n_edit + 2                       # epidemic.edit_music, then epidemic_sound's client
        bed3 = se._music_bed(edit, ch, 9.0, "teaser", False, print, job=job)
        assert bed3 and calls["edit"] == n_edit + 2 and calls["full"] == 1
        # no Epidemic: the local shelf (assets/music/shorts/<base>/), then nothing
        sys.modules.pop("epidemic")
        sys.modules["epidemic"] = types.ModuleType("epidemic")  # no _key → not available
        shelf = root / "music" / "shorts" / "quiet"
        shelf.mkdir(parents=True)
        tone(shelf / "calm one.mp3", 30)
        # a macOS "._" twin and a damaged file on the shelf are passed over, never mixed in
        (shelf / "._calm one.mp3").write_bytes(b"\x00\x05\x16\x07" + b"\x00" * 4000)
        (shelf / "a broken one.mp3").write_bytes(b"ID3" + b"\x00" * 4000)
        se.MUSIC_DIR = root / "music"
        import sfx
        vary = sfx._vary
        sfx._vary = lambda names, key, job, log=None: names[0]
        try:
            (edit / "music.json").unlink()
            assert not any(p.name.startswith(".") for p in se._shelf_tracks("quiet"))
            ch2 = se._music_choice(job, edit, script, cfg, 20.0, False, print)
            assert ch2["source"] == "shelf" and ch2["path"].endswith("calm one.mp3"), ch2
            # a bed that cannot be read: the export goes out without music instead of failing
            garbage = edit / "music" / "garbage.wav"
            garbage.write_bytes(b"RIFF" + b"\x00" * 100)
            v = np.zeros(SR_ := se.SR, np.float32)
            mix = se._build_audio(edit, "master", [(0, FPS)], v, [], garbage, [], cfg, print)
            assert mix.is_file() and len(se._decode(mix, 2)) == SR_
            # an own track that is not audio: a shelf track is chosen instead
            (edit / "music.json").unlink()
            ch_own = se._music_choice(job, edit, script, se._cfg({"music_track": str(garbage)}), 20.0, False, print)
            assert ch_own["source"] == "shelf", ch_own
            (edit / "music.json").unlink()
            ch2 = se._music_choice(job, edit, script, cfg, 20.0, False, print)
            (edit / "music.json").unlink()
            shutil.rmtree(root / "music")
            ch3 = se._music_choice(job, edit, script, cfg, 20.0, False, print)
            assert ch3["source"] == "none"
            assert se._music_choice(job, edit, script, se._cfg({"music": False}), 20.0, False, print)["source"] == "none"
        finally:
            sfx._vary = vary
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        se._recent_ids, se._remember_id, se.MUSIC_DIR = saved_fns
        shutil.rmtree(root, ignore_errors=True)


FAST = [test_fonts, test_settings, test_clean_words, test_labels_and_post, test_other_scripts,
        test_timeline_rules, test_exports_plan,
        test_captions_layout, test_card_hook_has_one_text]
SLOW = [test_render_fonts, test_mastering, test_music_sources, test_missing_clip_fallback, test_segment_variants, test_assemble_dry,
        test_voice_room_dry]


def main() -> int:
    tests = FAST + ([] if "fast" in sys.argv[1:] else SLOW)
    failed = 0
    for t in tests:
        t0 = time.time()
        try:
            note = t()
            print(f"ok    {t.__name__} ({time.time() - t0:.1f} s)" + (f" — {note}" if note else ""))
        except Exception:                                   # noqa: BLE001
            failed += 1
            print(f"FAIL  {t.__name__}")
            traceback.print_exc()
    if _NET_CALLS:
        failed += 1
        print(f"FAIL  a network call was attempted: {_NET_CALLS[:3]}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
