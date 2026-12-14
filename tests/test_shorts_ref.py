#!/usr/bin/env python3
"""Offline tests for "Copy a video" (shorts_ref.py) and the product-only-in-the-DM call to action (2026-10-14) — no
network, no Claude.

    python3 tests/test_shorts_ref.py

What is checked:
- settings: a reference survives clean_settings (a link or an uploaded refs/ file, the changes), a bad one is dropped;
  cta.product is "show" unless it is "dm";
- the DM mode: every video of the batch is a reach video, the call to action is the comment keyword + "the secret
  ingredient" + follow in the video's language, never the link or the product;
- a remake's last beat IS the call to action, spoken exactly as chosen (a remake that forgot it gets one; a cta beat
  with other words gets the chosen ones);
- the scenes: hard cuts are kept, a long stretch is split so no scene is longer than SCENE_MAX_S; a local file is
  fetched (copied) and reused.
"""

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
os.environ["FRONTIER_SHORTS_DRY"] = "1"
os.environ["SHORTS_NO_LLM"] = "1"
_TMP = Path(tempfile.mkdtemp(prefix="frontier_ref_test_"))

import shorts                                               # noqa: E402
import shorts_brief as sb                                   # noqa: E402
import shorts_ref as sr                                     # noqa: E402

FAILS = []


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_settings():
    st = shorts.clean_settings({"reference": {"url": "https://www.facebook.com/reel/123", "changes": "calmer hook"}})
    check(st["reference"] == {"url": "https://www.facebook.com/reel/123", "file": "", "changes": "calmer hook"}, st)
    st = shorts.clean_settings({"reference": {"file": "refs/1700000000_my.mp4"}})
    check(st["reference"]["file"] == "refs/1700000000_my.mp4", st["reference"])
    check(shorts.clean_settings({"reference": {"url": "javascript:alert(1)"}})["reference"] == {}, "only http links")
    check(shorts.clean_settings({"reference": {"file": "../../etc/passwd"}})["reference"] == {}, "only refs/ files")
    check(shorts.clean_settings({"cta": {"kind": "comment", "text": "ZIMT", "product": "dm"}})["cta"]["product"] == "dm",
          "dm stays")
    check(shorts.clean_settings({"cta": {"kind": "comment", "text": "X", "product": "maybe"}})["cta"]["product"] == "show",
          "anything else shows the product")


def test_dm_mode():
    st = shorts.clean_settings({"count": 4, "mix": "auto", "cta": {"kind": "comment", "text": "zimt", "product": "dm"}})
    check(sb.batch_tracks(st) == ["reach"] * 4, f"every video is pure value: {sb.batch_tracks(st)}")
    for lang, word in (("German", "geheime Zutat"), ("English", "secret ingredient"), ("Czech", "tajnou přísadu")):
        c = sb._cta_text(st, {"name": "Halvora"}, lang, "reach")
        check(c["kind"] == "dm" and "ZIMT" in c["spoken"] and word in c["spoken"], f"{lang}: {c}")
        check("Halvora" not in c["spoken"] and "Link" not in c["spoken"], f"{lang}: no product, no link: {c}")
    show = shorts.clean_settings({"count": 3, "cta": {"kind": "comment", "text": "TEA"}})
    check("sell" in sb.batch_tracks(show), "without dm a batch keeps its sell videos")
    # 10-14: the planner's own settings pass (normalise_settings) dropped cta.product, and a chosen sell format
    # overrode the track — a "DM only" batch came back as a sell video showing the product
    norm = sb.normalise_settings(dict(st, formats=["mix_reveal"], count=2), {"name": "Halvora"})
    check(sb.dm_only(norm) and norm["cta"]["text"].upper() == "ZIMT", f"the planner keeps the DM choice: {norm['cta']}")
    slots = sb._plan_slots(sb.normalise_product({"name": "Halvora", "what": "tea"}), norm)
    check([x["track"] for x in slots] == ["reach", "reach"], f"a chosen format stays a value video: {slots}")


def test_ensure_cta():
    cta = {"spoken": "Kommentier ZIMT und ich schick dir die geheime Zutat.", "on_screen": "Kommentier ZIMT",
           "keyword": "ZIMT"}
    s = {"beats": [{"i": 1, "role": "hook", "line": "Das macht Zimt mit deinem Morgen.", "shot": {"type": "talk",
                                                                                                 "setting": "Küche"}},
                   {"i": 2, "role": "proof", "line": "Ein kleines Ritual.", "shot": {"type": "talk"}}]}
    sr._ensure_cta(s, cta, dm=True)
    check(s["beats"][-1]["role"] == "cta" and s["beats"][-1]["line"] == cta["spoken"], f"a CTA beat is added: {s['beats'][-1]}")
    check(s["cta"]["spoken"] == cta["spoken"], "cta mirrors it")
    s2 = {"beats": [{"i": 1, "role": "hook", "line": "x"}, {"i": 2, "role": "cta", "line": "Schreib mir was."}]}
    sr._ensure_cta(s2, cta, dm=True)
    check(len(s2["beats"]) == 2 and s2["beats"][-1]["line"] == cta["spoken"], "a cta beat gets the chosen words")


def _clip(dest: Path, seconds: float, cuts: list):
    """A test video with hard colour cuts at the given seconds."""
    parts, t = [], 0.0
    cols = ["red", "blue", "green", "yellow", "white", "purple"]
    edges = [0.0] + cuts + [seconds]
    inputs = []
    for k, (a, b) in enumerate(zip(edges, edges[1:])):
        inputs += ["-f", "lavfi", "-i", f"color=c={cols[k % len(cols)]}:s=270x480:r=30:d={b - a:.2f}"]
    n = len(edges) - 1
    graph = "".join(f"[{k}:v]" for k in range(n)) + f"concat=n={n}:v=1:a=0[v]"
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + inputs + ["-filter_complex", graph, "-map", "[v]", "-c:v",
                                                              "libx264", "-pix_fmt", "yuv420p", str(dest)],
                   check=True, timeout=120)


def test_scenes_and_fetch():
    v = _TMP / "src.mp4"
    _clip(v, 12.0, [2.0, 3.5])
    sc_ = sr.scene_cuts(v, 12.0)
    starts = [round(a, 1) for a, _ in sc_]
    check(2.0 in starts and 3.5 in starts, f"the hard cuts are scene starts: {sc_}")
    check(all(b - a <= sr.SCENE_MAX_S + 1e-6 for a, b in sc_), f"no scene over {sr.SCENE_MAX_S} s: {sc_}")
    check(abs(sc_[-1][1] - 12.0) < 0.05, "the scenes reach the end")
    folder = _TMP / "ref"
    p = sr.fetch(str(v), folder, log=lambda *a: None)
    check(p.is_file() and (folder / "source.json").is_file(), "a local file is fetched")
    m = p.stat().st_mtime
    time.sleep(0.05)
    p2 = sr.fetch(str(v), folder, log=lambda *a: None)
    check(p2.stat().st_mtime == m, "and reused, not copied again")


TESTS = ["test_settings", "test_dm_mode", "test_ensure_cta", "test_scenes_and_fetch"]


def main(argv) -> int:
    t0 = time.time()
    for name in TESTS:
        try:
            globals()[name]()
            print(f"ok    {name}")
        except Exception as e:                               # noqa: BLE001
            FAILS.append(name)
            print(f"FAIL  {name}: {e}")
            traceback.print_exc()
    shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{len(TESTS) - len(FAILS)}/{len(TESTS)} passed in {time.time() - t0:.1f} s")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
