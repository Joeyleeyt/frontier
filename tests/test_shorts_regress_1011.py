"""Regression tests for three money bugs found on the 2026-10-11 sample runs (python3 tests/test_shorts_regress_1011.py).

1. kie's file host keeps an upload at uploadPath/fileName and a second upload with the same name REPLACES the first
   behind the same link: two batches' different persona pictures (both "master.drawn.source.jpg") shared one link,
   and a cached link drew the wrong person. Uploads are now named by their content.
2. A keyframe's cache key held the full prompt TEXT, so rewording the prompt template re-bought every keyframe (and
   then every clip drawn from them) of a finished video. The key now holds what the script asked for.
3. The budget guard counted every earlier run of a video, so a re-run that needed two clips was refused them.
4. Two talking shots' pictures came back as hands and a torso; HeyGen refused them ("No face detected") and the
   fallback engine invented a stranger's face. A speaking picture must show the face, or the base picture stands in.
5. (2026-10-12) HeyGen was always told "the hand holding the product keeps it steady", so in shots with NO product
   it put an invented box with garbled print into her empty hand. Only a shot with the product in hand says so.
   Every "phone" in the prompt ("phone camera", "handheld-phone framing") made a phone appear in her hand.
No network: every check here is offline.
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import removebg                     # noqa: E402
import shorts_common as sc          # noqa: E402
import shorts_shots as ss           # noqa: E402

_FAILS = []


def check(ok, msg):
    if not ok:
        _FAILS.append(msg)
        print(f"FAIL  {msg}")
    else:
        print(f"ok    {msg}")


def test_kie_names_are_content_addressed():
    d = Path(tempfile.mkdtemp(prefix="kiename_"))
    a, b = d / "one" / "master.jpg", d / "two" / "master.jpg"
    a.parent.mkdir()
    b.parent.mkdir()
    a.write_bytes(b"first persona")
    b.write_bytes(b"second persona")
    check(removebg.kie_name(a) != removebg.kie_name(b), "two different files with one name get two names on kie")
    c = d / "copy.jpg"
    c.write_bytes(b"first persona")
    check(removebg.kie_name(a) == removebg.kie_name(c), "the same content keeps one name (one upload)")
    check(removebg.kie_name(a).endswith(".jpg") and "master" not in removebg.kie_name(a), removebg.kie_name(a))


def test_keyframe_key_ignores_template_wording():
    shot = {"type": "talk", "keyframe_prompt": "He holds the bottle", "setting": "kitchen", "action": "holds it",
            "framing": "medium", "product": "in_hand", "props": ["glass"]}
    product = {"name": "HALVORA", "pack_text": ["HALVORA", "Magnesium-Glycinat"]}
    sig = ss._kf_sig(shot, product, True)
    old = ss._keyframe_prompt
    try:
        ss._keyframe_prompt = lambda *_a, **_k: "a completely reworded template"
        check(ss._kf_sig(shot, product, True) == sig, "a reworded template keeps the keyframe's key")
    finally:
        ss._keyframe_prompt = old
    changed = dict(shot, action="pours water")
    check(ss._kf_sig(changed, product, True) != sig, "a changed action in the script changes the key")
    check(ss._kf_sig(shot, dict(product, pack_text=["OTHER"]), True) != sig, "another label changes the key")


def test_budget_guards_one_run():
    d = Path(tempfile.mkdtemp(prefix="ledger_"))
    first = sc.Ledger(d, 1.00)
    first.add("talk", "heygen_iv", 30, "s", 0.95, True, credits=20)
    check(not first.allows(0.40), "inside one run the guard still stops at budget × 1.25")
    second = sc.Ledger(d, 1.00)                         # a later run of the same video
    check(second.spent == 0.95 and second.run_spent == 0.0, f"total kept, this run starts at 0 ({second.run_spent})")
    check(second.allows(0.40), "a re-run gets its own budget for what is still missing")
    second.add("talk", "heygen_iv", 6, "s", 0.14, True, credits=3)
    check(second.run_spent == 0.14 and abs(second.spent - 1.09) < 1e-9, "the run and the total are both counted")


def test_speaking_picture_needs_a_face():
    d = Path(tempfile.mkdtemp(prefix="noface_"))
    master = sc.stand_in_image(d / "master.jpg", "MASTER")
    prompts = []

    def fake_image(eid, prompt, refs, dest, job, log, label):
        prompts.append(prompt)
        sc.stand_in_image(dest, "HANDS ONLY")
        return {"usd": 0.03, "measured": True, "units": 1, "unit": "image"}
    saved = (ss._image_call, ss._face, ss._faceid)
    try:
        ss._image_call, ss._face, ss._faceid = fake_image, (lambda m, i, dry=None: -1.0), (lambda dry=None: object())
        try:
            ss._draw_still(["kie_nb21_edit"], "He pours water.", [master], d / "01.jpg", d, None, 1, lambda m: None,
                           "x", master=master, need_face=True, dry=False)
            raised = False
        except ss._NoFace:
            raised = True
        check(raised, "a speaking picture with no face, twice, is refused (the base picture stands in)")
        check(len(prompts) == 2 and ss.FACE_IN_FRAME in prompts[1] and ss.FACE_IN_FRAME not in prompts[0],
              "the second drawing asks for the face in frame")
        prompts.clear()
        r = ss._draw_still(["kie_nb21_edit"], "Hands pour water.", [master], d / "02.jpg", d, None, 2, lambda m: None,
                           "x", master=master, need_face=False, dry=False)
        check(r["tries"] == 1 and len(prompts) == 1, "a hands shot needs no face (drawn once)")
    finally:
        ss._image_call, ss._face, ss._faceid = saved


def test_empty_hands_get_no_product():
    import heygen
    d = Path(tempfile.mkdtemp(prefix="emptyhand_"))
    img = sc.stand_in_image(d / "kf.jpg", "TALK")
    aud = d / "a.mp3"
    sc.stand_in_clip(d / "a.mp4", 3.0, "A")
    os.system(f'ffmpeg -loglevel error -y -f lavfi -i anullsrc=r=44100:cl=mono -t 3 "{aud}"')
    seen, said = [], []

    def fake_call(fn, label, **kw):
        seen.append(kw.get("base_motion"))
        said.append(kw.get("motion") + " " + kw.get("base_motion"))
        sc.stand_in_clip(kw["dest"], 4.0, "HEYGEN")
        return {"video_id": "v", "credits": 2}
    saved = (ss._heygen_inputs, ss._heygen_call)
    try:
        ss._heygen_inputs = lambda paths, job, log: [("i", "u"), ("a", "u")]
        ss._heygen_call = fake_call
        ss._talk_call("heygen_iv", img, aud, d / "01.mp4", d, lambda m: None, "Speaks to the phone camera, handheld-phone framing.", "shot 1")
        ss._talk_call("heygen_iv", img, aud, d / "02.mp4", d, lambda m: None, "Speaks.", "shot 2", True)
    finally:
        ss._heygen_inputs, ss._heygen_call = saved
    check(seen[0] == heygen.UGC_MOTION_EMPTY and "product" not in seen[0], "no product in hand: no product is asked for")
    check(seen[1] == heygen.UGC_MOTION, "the product in hand keeps the steady-label motion")
    check(not any("phone" in s.lower() for s in said), f"no 'phone' reaches the talking model: {said[0]}")


if __name__ == "__main__":
    test_kie_names_are_content_addressed()
    test_keyframe_key_ignores_template_wording()
    test_budget_guards_one_run()
    test_speaking_picture_needs_a_face()
    test_empty_hands_get_no_product()
    print(f"{'ALL OK' if not _FAILS else str(len(_FAILS)) + ' FAILED'}")
    sys.exit(1 if _FAILS else 0)
