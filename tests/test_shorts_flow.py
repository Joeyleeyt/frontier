#!/usr/bin/env python3
"""Offline tests for the Flow presenter (shorts_flow.py, 2026-10-14) — DRY, no paid or network call.

    python3 tests/test_shorts_flow.py            all tests (one DRY short is cut, ~30 s)
    python3 tests/test_shorts_flow.py fast       everything but the cut

What is checked:
- words: the WER of a take against its line (case, punctuation, ß/ss, digits as words), the script's own words laid
  on the heard times (its spelling, an unheard word between its neighbours, never backwards);
- the cut: from 0.08 s before the first word to 0.15 s after the last, pauses over 0.25 s down to 0.12 s, the words
  moved onto the cut clock;
- the ask: 4 / 6 / 8 s by the line's length, the same voice description in every clip, the line quoted, no music,
  no subtitles, no "phone" (it would put a phone in her hand);
- settings: talk_engine is "standard" unless it is "flow"; the Flow estimate has no HeyGen credits;
- a DRY short: every speaking shot gets its take (flow/talk_NN.mov), the rebuild lays the short on the new clock (the
  takes at their own length, a non-speaking shot at its old length, words in order, shots end to end), and the edit
  cuts a master as long as that clock.
"""

import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ["FRONTIER_SHORTS_DRY"] = "1"
os.environ["FRONTIER_SHORTS_OFFLINE"] = "1"
os.environ["SHORTS_NO_LLM"] = "1"
_TMP = Path(tempfile.mkdtemp(prefix="frontier_flow_test_"))

import test_shorts_edit as te                               # noqa: E402  (blocks the network for the whole run)
import shorts_common as sc                                  # noqa: E402
import shorts_edit as se                                    # noqa: E402
import shorts_flow as fl                                    # noqa: E402

FAILS = []


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_wer_and_align():
    line = "Weißt du, was ich jeden Abend trinke? 3 Scheiben Ingwer."
    heard = [{"w": w, "t0": 0.2 + 0.3 * k, "t1": 0.45 + 0.3 * k} for k, w in enumerate(
        "weisst du was ich jeden abend trinke drei scheiben ingwer".split())]
    check(fl.wer(line, heard) == 0.0, f"same words, other spelling: {fl.wer(line, heard)}")
    al = fl.align(line, heard)
    check([w["w"] for w in al] == line.split(), "the script's spelling, digits and punctuation stay")
    miss = [h for h in heard if h["w"] != "abend"]
    check(abs(fl.wer(line, miss) - 0.1) < 1e-6, f"one of ten words not said: {fl.wer(line, miss)}")
    al2 = fl.align(line, miss)
    k = [w["w"] for w in al2].index("Abend")
    check(al2[k - 1]["t1"] <= al2[k]["t0"] + 1e-6 and al2[k]["t0"] <= al2[k + 1]["t0"], f"unheard word between: {al2}")
    check(all(a["t0"] <= b["t0"] for a, b in zip(al2, al2[1:])), "never backwards")
    extra = [{"w": w, "t0": 0.2 + 0.3 * k, "t1": 0.45 + 0.3 * k}
             for k, w in enumerate("No phone next to you, hope you want it to wait.".split())]
    al3 = fl.align("No phone next to you.", extra)
    check(abs(al3[-1]["t0"] - extra[4]["t0"]) < 1e-6, f"words Veo added after the line are not matched: {al3}")


def test_cut_plan_and_remap():
    words = [{"w": "a", "t0": 0.30, "t1": 0.60}, {"w": "b", "t0": 0.66, "t1": 1.00},
             {"w": "c", "t0": 1.80, "t1": 2.10}, {"w": "d", "t0": 2.15, "t1": 2.50}]
    spans = fl._cut_plan(words, 8.0)
    check(abs(spans[0][0] - 0.22) < 1e-6 and abs(spans[-1][1] - 2.65) < 1e-6, f"head and tail: {spans}")
    check(len(spans) == 2 and abs((spans[1][0] - spans[0][1]) - (1.80 - 1.00 - fl.KEEP)) < 1e-6,
          f"the 0.8 s pause is cut to {fl.KEEP} s: {spans}")
    rm = fl._remap(words, spans)
    check(abs(rm[2]["t0"] - (rm[1]["t1"] + fl.KEEP)) < 0.01, f"the pause after the cut is {fl.KEEP} s: {rm}")
    check(abs(rm[0]["t0"] - fl.HEAD) < 1e-6, "the first word starts 0.08 s in")
    tail = fl._cut_plan([{"w": "x", "t0": 7.8, "t1": 7.95}], 8.0)
    check(tail[-1][1] <= 8.0, "never past the clip's end")


def test_the_ask():
    check(fl.veo_seconds("eins zwei drei") == 4 and fl.veo_seconds(" ".join(["w"] * 11)) == 6
          and fl.veo_seconds(" ".join(["w"] * 17)) == 8, "4 / 6 / 8 s by length")
    p = {"gender": "female", "look": "A 46-year-old woman", "archetype": "home cook"}
    s_talk = {"n": 1, "type": "talk"}
    s_act = {"n": 2, "type": "talk_action", "action": "Pours hot water from a kettle into a mug"}
    a = fl.take_prompt(s_talk, "Hallo zusammen.", p, "German")
    b = fl.take_prompt(s_act, "Jetzt gießt du auf.", p, "German")
    vd = fl.voice_desc(p, "German")
    check(vd in a and vd in b, "the same voice in every clip")
    check('"Hallo zusammen."' in a and "in German" in a, "the line is quoted, the language named")
    check("No background music" in a and "No subtitles" in a, "no music, no subtitles")
    check("Pours hot water" in b and "while talking to the camera" in b, "a speaking action keeps its action")
    check("phone" not in (a + b).lower(), "no phone in the ask")
    check("her 40s" in vd and "German" in vd, f"age and language in the voice: {vd}")
    check("He looks" in fl.take_prompt(s_talk, "x", {"gender": "male"}, "German"), "a man is a man")


def test_settings_and_estimate():
    import shorts
    check(shorts.clean_settings({"talk_engine": "flow"})["talk_engine"] == "flow", "flow stays")
    check(shorts.clean_settings({"talk_engine": "veo"})["talk_engine"] == "standard", "unknown → standard")
    e = shorts.estimate(shorts.clean_settings({"talk_engine": "flow", "seconds": 30, "count": 2}))
    check(e["heygen_credits"] == 0 and e["total_credits"] == 0, "Flow needs no HeyGen credits")
    check(all(r["per_video_usd"] > 0.2 for r in e["tiers"].values()), "every tier has a price")
    check(shorts.preflight("smart", dry=False, talk_engine="flow") == [] or not os.environ.get("KIE_API_KEY"),
          "Flow only needs kie")


def _dry_job(name: str = "flow-dry-01", payoff: dict = None) -> dict:
    job = _TMP / name
    (job / "shots").mkdir(parents=True, exist_ok=True)
    lines = {1: "Weißt du was ich jeden Abend trinke", 2: "Drei dünne Scheiben Ingwer in die Tasse",
             3: "Schreib TEE in die Kommentare und ich schicke dir alles. "
                "Folg mir, dann verpasst du den nächsten Teil nicht."}
    words, t, spans = [], 0.1, {}
    for n in (1, 2, 3):
        a = len(words)
        for w in lines[n].split():
            words.append({"w": w, "t0": round(t, 3), "t1": round(t + 0.28, 3)})
            t += 0.34
        spans[n] = (words[a]["t0"], words[-1]["t1"])
        t += 0.25
    sc.write_json(job / "words.json", words)
    te.VOICE_S = round(t + 0.3, 2)
    te._voice(job / "voice.mp3", words)
    script = {"title": "Flow dry", "language": "German", "beats": [
        {"i": n, "role": r, "line": lines[n]} for n, r in ((1, "hook"), (2, "value"), (3, "cta"))],
        "cta": {"spoken": lines[3]}, "post": {"caption": "x", "hashtags": [], "disclosure": ""}}
    sc.write_json(job / "script.json", script)
    from PIL import Image
    bounds = [(spans[n][0] - 0.05, spans[n][1] + 0.1) for n in (1, 2, 3)]
    shots = []
    for n, typ in ((1, "talk"), (2, "hands"), (3, "talk")):
        t0 = 0.0 if n == 1 else bounds[n - 2][1]
        t1 = bounds[n - 1][1] if n < 3 else te.VOICE_S
        s = sc.new_shot(n, script["beats"][n - 1], t0, t1, lines[n])
        s["type"], s["role"] = typ, script["beats"][n - 1]["role"]
        if payoff and n == 1:
            s["payoff"] = sc.clean_payoff(payoff)
        kf = job / "shots" / f"{n:02d}.jpg"
        Image.new("RGB", (1080, 1920), (120 + 30 * n, 90, 70)).save(kf, quality=85)
        s["keyframe"] = f"shots/{kf.name}"
        if typ == "hands":
            clip = job / "shots" / f"{n:02d}.mp4"
            sc.stand_in_clip(clip, t1 - t0 + 0.3, f"hands {n}")
            s["clip"], s["status"] = f"shots/{clip.name}", "done"
        shots.append(s)
    sc.save_shots(job, shots)
    return {"job": job, "shots": shots, "words": words, "script": script}


def test_dry_presenter_rebuild_edit():
    d = _dry_job()
    job, shots = d["job"], d["shots"]
    ctx = {"persona": {"gender": "female", "voice": {"voice_id": ""}}, "settings": {"language": "German"}}
    led = sc.Ledger(job)
    out = fl.presenter(job, [dict(s) for s in shots], d["script"], ctx, led, log=lambda *a: None, dry=True)
    speak = [s for s in out if s["type"] in sc.SPEAKING]
    check(all(s["clip"].startswith("flow/talk_") and (job / s["clip"]).is_file() for s in speak), "a take per line")
    check(all(s["engine"]["talk"].startswith("flow:") for s in speak), "the shot says it is a Flow take")
    cta = next(s for s in speak if s["n"] == 3)
    check(len(cta["flow"]["angles"]) == 2 and cta["flow"]["angles"][0] != cta["flow"]["angles"][1],
          f"two sentences, two cameras: {cta['flow']}")
    check((job / "flow" / "talk_03_1.mov").is_file() and (job / "flow" / "talk_03_2.mov").is_file(),
          "each sentence is its own take")
    again = fl.presenter(job, [dict(s) for s in shots], d["script"], ctx, led, log=lambda *a: None, dry=True)
    check([s["clip"] for s in again] == [s["clip"] for s in out], "a second run reuses every take")
    ns, nw, nv = fl.rebuild(job, out, d["words"], job / "voice.mp3", log=lambda *a: None)
    check(all(abs(a["t1"] - b["t0"]) < 1e-3 for a, b in zip(ns, ns[1:])), "shots end to end")
    hands_old = next(s for s in shots if s["type"] == "hands")
    hands_new = next(s for s in ns if s["type"] == "hands")
    check((hands_new["t1"] - hands_new["t0"]) <= (hands_old["t1"] - hands_old["t0"]) + 0.01,
          "a non-speaking shot is its piece of the studio voice, never longer")
    hw = [w for w in nw if hands_new["t0"] - 1e-3 <= w["t0"] < hands_new["t1"]]
    check(hw and all(b["t0"] - a["t1"] <= fl.GAP_MAX + 0.05 for a, b in zip(hw, hw[1:])),
          "no dead air inside the studio piece")
    for s in ns:
        if s["type"] in sc.SPEAKING:
            m = sc.read_json(job / "flow" / f"talk_{s['n']:02d}.json", {})
            check(abs((s["t1"] - s["t0"]) - m["seconds"]) < 0.03, f"shot {s['n']} lasts as long as its take")
    check(all(a["t0"] <= b["t0"] for a, b in zip(nw, nw[1:])), "words in order")
    check(abs(sc.duration(nv) - ns[-1]["t1"]) < 0.08, f"the voice is as long as the clock: {sc.duration(nv)} vs "
          f"{ns[-1]['t1']}")
    res = se.assemble(job, shots=ns, voice_mp3=nv, words=nw, script=d["script"],
                      settings={"music": False, "exports": ["master"]}, log=lambda *a: None, dry=True)
    check(abs(res["seconds"]["master"] - sc.duration(nv)) < 0.1, f"the master follows the new clock: {res['seconds']}")
    # a take that still came out too short for its camera: it and its neighbour are said again as one take on the
    # earlier camera — and the next run reuses that take
    old, old_s = fl.MIN_SHOWN_S, fl.spoken_s
    fl.MIN_SHOWN_S = 3.6                                # the 9-word follow line (~2.9 s dry) counts as too short …
    fl.spoken_s = lambda text, language="": 10.0        # … only once it is drawn (the plan still splits it)
    try:
        joined = fl.presenter(job, [dict(s) for s in shots], d["script"], ctx, led, log=lambda *a: None, dry=True)
        cta = next(s for s in joined if s["n"] == 3)
        check(cta["flow"]["angles"] == ["as_is"], f"one take, one camera: {cta['flow']}")
        m = sc.read_json(job / "flow" / "talk_03.json", {})
        check(m.get("k") == 12 and m.get("line", "").endswith("Teil nicht.") and (job / "flow" / "talk_03_12.mov").is_file(),
              f"the joined take speaks both sentences: {m.get('k')} {m.get('line')}")
        check(abs(sc.duration(job / "flow" / "talk_03.mov") - m["seconds"]) < 0.08, "the shot's clip is the joined take")
        n_takes = len(list((job / "flow").glob("take_*.mp4")))
        fl.presenter(job, [dict(s) for s in shots], d["script"], ctx, led, log=lambda *a: None, dry=True)
        check(len(list((job / "flow").glob("take_*.mp4"))) == n_takes, "the joined take is reused, not drawn again")
    finally:
        fl.MIN_SHOWN_S, fl.spoken_s = old, old_s


def test_speech_spans_and_units():
    import numpy as np
    sr = fl.SR
    x = np.zeros(int(4.0 * sr), np.float32)
    for a, b in ((0.50, 1.20), (1.35, 1.90), (2.60, 3.30)):          # a 0.15 s pause, then a 0.7 s one
        t = np.arange(int((b - a) * sr)) / sr
        x[int(a * sr): int(a * sr) + len(t)] = 0.3 * np.sin(2 * np.pi * 180 * t)
    sp = fl.speech_spans(x, sr)
    check(abs(sp[0][0] - (0.50 - fl.PAD_IN)) < 0.03 and abs(sp[-1][1] - (3.30 + fl.PAD_OUT)) < 0.03,
          f"edges at the sound, not at the clip: {sp}")
    check(len(sp) == 2, f"the short pause stays, the long one is cut: {sp}")
    kept_gap = (sp[1][0] - 0) - (sp[0][1] - 0)
    total = sum(b - a for a, b in sp)
    check(total < 3.0 - 0.4, f"dead air removed: {total:.2f} s kept of 4 s")
    check(fl.split_units("Rühr den Löffel ganz langsam um, bis alles gelöst ist. Für mich ist das jeden Abend "
                         "das Signal: Feierabend.", "German") ==
          ["Rühr den Löffel ganz langsam um, bis alles gelöst ist.",
           "Für mich ist das jeden Abend das Signal: Feierabend."], "one sentence, one take")
    check(len(fl.split_units("Ohne Handy. Langsam umrühren und eine halbe Stunde vor dem Schlafen trinken.")) == 1,
          "a short piece joins its neighbour")
    # Robin 10-14: "No phone next to you." became a 1.2 s side camera at 0:14 — "it ruined the whole video"
    check(fl.split_units("Stir it slowly and drink it half an hour before bed. No phone next to you.", "English") ==
          ["Stir it slowly and drink it half an hour before bed. No phone next to you."],
          "a sentence too short to be seen on its own camera stays in the take before it")
    check(len(fl.split_units("Kommentier ABEND und ich schick dir mein ganzes Abendritual. Folg mir für mehr.",
                             "German")) == 1, "the short follow line stays on the CTA's camera")
    check(len(fl.split_units("Warm, mild, a little sweet. For me, that's the signal: the day is done.", "English")) == 1,
          "a 5-word sentence is too short for its own camera")
    for line in ("Stir it slowly and drink it half an hour before bed. No phone next to you. Then sleep.",
                 "Warm, mild, a little sweet, and it tastes like a hug from the inside, honestly, every single night.",
                 "Kommentier ABEND. Ich schick dir alles. Folg mir für mehr. Bis morgen."):
        for piece in fl.split_units(line, "German" if "ABEND" in line else "English"):
            n = len(piece.split())
            check(n / fl.WPS["de" if "ABEND" in line else "en"] >= fl.MIN_UNIT_S or
                  fl.split_units(line) == [piece] or n > 6, f"no unit under {fl.MIN_UNIT_S} s: {piece!r}")
    plan = fl._angle_plan({"framing": "medium", "type": "talk"}, 3, "")
    check(plan[0] == "as_is" and all(a != b for a, b in zip(plan, plan[1:])), f"angles change every take: {plan}")
    check(fl._angle_plan({"framing": "medium", "type": "talk"}, 1, "as_is") != ["as_is"],
          "two single takes in a row get different cameras")


def test_payoff():
    # a remake's visual payoff (10-14 Kenremedie: the sugar crust falls off the mannequin in 2.4 s of silence)
    check(sc.clean_payoff({"seconds": 9, "action": "the crust falls off"}) == {"seconds": 3.0,
                                                                              "action": "the crust falls off"},
          "a payoff is 1–3 s")
    check(sc.clean_payoff({"seconds": 2}) is None and sc.clean_payoff(None) is None, "no action, no payoff")
    beat = {"i": 1, "role": "hook", "line": "x", "shot": {"type": "talk_action", "payoff": {"seconds": 2.4,
                                                                                            "action": "it cracks"}}}
    check(sc.new_shot(1, beat, 0, 2)["payoff"]["seconds"] == 2.4, "the shot carries it")
    check("payoff" not in sc.new_shot(1, {"i": 1, "line": "x", "shot": {"type": "talk"}}, 0, 2), "else nothing")
    p = {"gender": "male"}
    a = fl.take_prompt({"type": "talk_action", "action": "He sprinkles cinnamon on the mannequin",
                        "payoff": {"seconds": 2.4, "action": "the white sugar crust cracks and falls away"}},
                       "Das macht Zimt mit deinem Morgen.", p, "German")
    check("sugar crust cracks" in a and "no words" in a and a.index("Morgen") < a.index("crust"),
          "the ask: the line, then the payoff without words")
    check(fl.veo_seconds("Das macht Zimt mit deinem Morgen.", 2.4) > fl.veo_seconds("Das macht Zimt mit deinem Morgen."),
          "a payoff needs a longer take")
    import shorts_ref as sr
    an = {"words": [{"w": w, "t0": t, "t1": t + 0.3} for w, t in (("This", 0.0), ("is", 0.4), ("it.", 0.8),
                                                                     ("In", 3.4), ("a", 3.8))],
          "scenes": [{"i": 1, "t0": 0.0, "t1": 2.0}, {"i": 2, "t0": 2.0, "t1": 3.3}, {"i": 3, "t0": 3.3, "t1": 6.0}],
          "reading": {"scenes": [{"i": 2, "action": "the crust crumbles"}]}}
    m = sr.silent_moments(an)
    check(len(m) == 1 and abs(m[0]["seconds"] - 2.3) < 0.01 and 2 in m[0]["scenes"] and "crumbles" in m[0]["action"],
          f"the reference's silent payoff is found: {m}")
    check(sr._silent_text({"words": an["words"][:3]}) == "none", "no pause, no payoff")
    # where the payoff really happens is read from the motion: a still clip, a box that moves 3–5 s, still again
    import subprocess
    v = _TMP / "motion.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=270x480:r=30:d=7", "-f", "lavfi",
                    "-i", "color=c=white:s=150x150:r=30:d=7", "-filter_complex",
                    "[0:v][1:v]overlay=x='if(between(t,3,5),mod(n,2)*100,0)':y=200[v]", "-map", "[v]",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v)], check=True, timeout=120)
    win = fl.payoff_window(v, 1.0, 2.0, 7.0)
    check(win and abs(win[0] - 2.75) < 0.2 and 5.0 <= win[1] <= 5.6, f"the payoff window follows the motion: {win}")
    still = _TMP / "still.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=270x480:r=30:d=4", "-c:v",
                    "libx264", "-pix_fmt", "yuv420p", str(still)], check=True, timeout=120)
    check(fl.payoff_window(still, 1.0, 2.0, 4.0) is None, "nothing moves → the fixed window")
    # the still stretch before it plays fast: a ramp, not a jump
    ws = fl._remap([{"w": "x", "t0": 2.5, "t1": 2.8}], [(0.0, 1.0), (1.0, 2.0, 2.0), (2.0, 3.0)])
    check(abs(ws[0]["t0"] - 2.0) < 1e-3, f"a 2x span counts half: {ws}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=7", str(_TMP / "tone.wav")],
                   check=True, timeout=60)
    fl._render_cut(v, _TMP / "tone.wav", [(0.0, 1.0), (1.0, 2.0, 2.0), (2.0, 3.0)], _TMP / "ramp.mov")
    check(abs(sc.duration(_TMP / "ramp.mov") - 2.5) < 0.08, f"1 + 0.5 + 1 s: {sc.duration(_TMP / 'ramp.mov')}")
    # dry: the hook take keeps its payoff after the line
    d = _dry_job("flow-dry-payoff", payoff={"seconds": 2.0, "action": "the crust falls off"})
    ctx = {"persona": {"gender": "female", "voice": {"voice_id": ""}}, "settings": {"language": "German"}}
    led = sc.Ledger(d["job"])
    fl.presenter(d["job"], [dict(s) for s in d["shots"]], d["script"], ctx, led, log=lambda *a: None, dry=True)
    m1 = sc.read_json(d["job"] / "flow" / "talk_01.json", {})
    last = m1["words"][-1]["t1"]
    check(m1.get("payoff_s", 0) >= 0.8 and m1["seconds"] - last >= 0.8, f"the payoff plays after the line: {m1.get('payoff_s')}"
          f" {m1['seconds']} vs last word {last}")


FAST = ["test_wer_and_align", "test_cut_plan_and_remap", "test_the_ask", "test_settings_and_estimate",
        "test_speech_spans_and_units", "test_payoff"]


def main(argv) -> int:
    names = FAST if (argv and argv[0] == "fast") else FAST + ["test_dry_presenter_rebuild_edit"]
    t0 = time.time()
    for name in names:
        try:
            globals()[name]()
            print(f"ok    {name}")
        except Exception as e:                               # noqa: BLE001
            FAILS.append(name)
            print(f"FAIL  {name}: {e}")
            traceback.print_exc()
    if os.environ.get("KEEP"):
        print(f"kept: {_TMP}")
    else:
        shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{len(names) - len(FAILS)}/{len(names)} passed in {time.time() - t0:.1f} s")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
