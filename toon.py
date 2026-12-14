"""toon.py — MENTOR's 2D shots: the presenter as a cartoon, acting out the sentence.

Robin's reference cuts from the real presenter to a 2D version of him — the same beard, glasses and jacket — on a couch
with a glowing phone, on a stage under spotlights. Here that cartoon is drawn in code by FOLIO's runtime (its people rig,
sets, props, parallax camera and motion blur), so it moves the way FOLIO does, but in today's world and at night
instead of FOLIO's sunlit picture book. The presenter's library entry is turned into a FOLIO person definition once
(assets/avatars/<id>.toon.json), so the cartoon is recognisably him in every shot of every video.

    cast_for(engine, avatar_id)          his FOLIO person definition (written by Claude once, then cached)
    shot(engine, job, k, sc)             one shot on the words it covers -> job/motion/toon/toonNN.mp4

The drawing loop is FOLIO's (folio.py): Claude writes the shot program, it is run, errors are fixed, an art director
looks at three frames, one rework; then folio.render_shot renders it with its shutter (motion blur).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import folio

HERE = Path(__file__).resolve().parent
AVATARS = HERE / "assets" / "avatars"

TOON_LOOK = """MENTOR TOONS — the look (this replaces FOLIO's picture-book look; the runtime and its craft rules stay):
- The same cut-out puppet language as FOLIO: flat vector shapes, each fill a soft two-stop gradient, a shadow side and a
  cream rim light, no black outlines, big expressive anime eyes. But the world is TODAY and mostly NIGHT: a modern flat,
  an office, a stage, a city at dusk. Palette: deep navy and indigo (#0B1230, #1A2350, #2B3A7A) with warm wood and
  leather browns for furniture, and ONE strong practical light per shot — a phone screen's cool cyan glow on his face,
  a desk lamp, a stage spotlight cone, a laptop's light. Glow with S.glow; dust or bokeh with S.motes.
- THE HOST is the hero of every shot: S.person(S.cast.host, ...), 520–800 px tall in a wide shot, or a close shot of
  his head and shoulders (h ≈ 1500–1800). His likeness is the point — the glasses, the short beard, the dark jacket
  over the white tee must read at a glance. Give him an action on the words (slump, scroll the phone, sit up, point,
  shrug, present, look at the camera).
- Modern props you draw yourself in the same flat style: a phone (glowing screen), a laptop, a sofa, a desk, a coffee
  mug, stacks of cash, a glowing chat panel (a rounded glass rectangle with a soft blue glow, three grey lines of
  "text", a round send button — never real words in it, never a brand logo), floating chat bubbles, a ring progress
  meter with a percentage, spotlight cones on a dark stage, bokeh circles far behind.
- CAMERA: always moving — Robin asked for the whole camera to move. A continuous slow push (6–12 % over the shot), a
  sideways drift through the parallax layers, or a push that ends on his face. Smooth easing (FOLIO.ease smoothstep),
  never a jump. 3–5 layers so the move shows depth: a dark far wall or window with city bokeh (p .2–.4, blurred), the
  room (p .6–.85), him (p 1), a blurred foreground edge (p 1.3–1.6: a sofa arm, a lamp, a table corner).
- TEXT: at most ONE short element (a number in a ring, one word on a card), placed on its spoken word, clear of his
  face. Never the narration as text.
- The frame is never empty and never cluttered: one hero, one light, one idea."""

REVIEW = """You are the art director of MENTOR's 2D shots: a modern flat-vector cartoon in FOLIO's cut-out puppet style
(soft gradients, big eyes, no black lines), at night, one strong light, a camera that moves. The hero is always THE
HOST, a cartoon of a real presenter: glasses, short beard, dark jacket over a white tee. You see three frames of one
shot (start, middle, end). Check it hard:
1. Is the host there, whole, readable and recognisable (glasses, beard, jacket over white tee)? Anything important cut off?
2. Broken drawing: floating or sunk shapes, a seated person with nothing under him, detached limbs, a big empty or black
   area, an unfinished background, text over his face or over other text.
3. One consistent illustration in the look above? Does the camera actually move between the three frames?
4. Any words on screen spelled right and legible, not the narration?
Reply with ONLY a JSON object: {"ok": true|false, "problems": ["<concrete problem and where>", ...]} — ok:false only for
problems a viewer would notice; at most 5."""

CAST_PROMPT = """Turn this presenter into ONE character definition for the FOLIO people rig (people.js) so a 2D cartoon of
him is recognisably him. The definition's fields (anything else is ignored):
{ id, sex: "m"|"f", age: "child"|"young"|"adult"|"old", build: "slim"|"average"|"heavy", skin: "#hex",
  hair: { style: "short"|"sidepart"|"balding"|"bald"|"curly"|"wavy"|"long"|"bun"|"bob"|"braid"|"ponytail", color: "#hex" },
  facial: { moustache: "none"|"walrus"|"thin"|"handlebar", beard: "none"|"stubble"|"short"|"full"|"long"|"goatee", color: "#hex" },
  eyes: "#hex",
  outfit: { kind, main, second, accent } where kind decides what the three colours paint:
     suit: jacket+trousers / vest / tie · coat: coat / trousers / – · shirt: trousers / shirt / belt ·
     work: trousers / shirt (rolled sleeves) / apron · casual: trousers / top / – · uniform · labcoat · robe · dress · gown
  hat: "none"|"bowler"|"flatcap"|"tophat"|"fedora"|"cap"|"helmet"|…, glasses: true|false, footwear: "shoes"|"boots" }
Pick colours from the description (skin, hair and beard as he really is; the jacket and the shirt as he wears them).
THE PRESENTER: [INSERT PERSONA HERE]
Reply with ONLY the JSON object, with "id": "host"."""


def _system() -> str:
    return (folio.DRAW_SYSTEM.replace("You are the illustrator-animator of FOLIO.",
                                      "You are the illustrator-animator of MENTOR's 2D shots, drawn with the FOLIO runtime.")
            .replace("[INSERT BIBLE HERE]", TOON_LOOK)
            .replace("[INSERT HEADERS HERE]", folio._headers())
            .replace("[INSERT EXAMPLES HERE]", folio._examples() or "(none yet)"))


def _library(avatar_id: str) -> dict:
    try:
        rows = json.loads((AVATARS / "avatars.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return next((r for r in rows if r.get("id") == avatar_id), {}) if isinstance(rows, list) else {}


def cast_for(engine, avatar_id: str, log=print) -> dict:
    """His FOLIO person definition: assets/avatars/<id>.toon.json, written by Claude from the library persona once."""
    f = AVATARS / f"{avatar_id}.toon.json"
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("sex"):
                return d
        except ValueError:
            pass
    row = _library(avatar_id)
    persona = str(row.get("persona") or "a presenter").strip()
    d = folio._json_from(folio._ask(engine, CAST_PROMPT.replace("[INSERT PERSONA HERE]", persona), 1500)) or {}
    if not isinstance(d, dict) or not d.get("sex"):
        raise RuntimeError(f"no character definition for {avatar_id}")
    d["id"] = "host"
    f.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"  toon: {avatar_id}'s 2D likeness defined ({d.get('hair', {}).get('style')}, beard {d.get('facial', {}).get('beard')}, glasses {d.get('glasses')})")
    return d


def _avatar_id(engine, job: Path, sc: dict) -> str:
    """The presenter of this job: the scene's own, the style's look.toon.avatar, or the last avatar this job rendered."""
    if sc.get("avatar"):
        return str(sc["avatar"])
    try:
        st = (job / "style.txt").read_text(encoding="utf-8").strip()
        a = ((((engine.STYLE_INFO.get(st) or {}).get("look") or {}).get("toon") or {}).get("avatar"))
        if a:
            return str(a)
    except OSError:
        pass
    try:
        return str(json.loads((job / "avatar.json").read_text(encoding="utf-8")).get("avatar") or "theo")
    except (OSError, ValueError):
        return "theo"


def _words(job: Path, a: float, b: float) -> list:
    """[(word, t0, t1)] spoken between a and b, from the voice's own clock (words_heard.json)."""
    try:
        rows = json.loads((job / "words_heard.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for i, w in enumerate(rows):
        if isinstance(w, (list, tuple)):
            text, t0 = str(w[0]), float(w[1])
            t1 = float(w[2]) if len(w) > 2 else t0 + 0.3
        else:
            text, t0 = str(w.get("w") or w.get("word") or ""), float(w.get("s") or w.get("start") or 0)
            t1 = float(w.get("e") or w.get("end") or t0 + 0.3)
        if a - 0.05 <= t0 < b:
            out.append((text, t0, t1))
    return out


def shot(engine, job: Path, k: int, sc: dict, log=print, draw_only: bool = False) -> Path:
    """One toon shot on its words -> job/motion/toon/toonNN.mp4 (cached)."""
    job = Path(job)
    sdir = job / "motion" / "toon"
    sdir.mkdir(parents=True, exist_ok=True)
    sid = f"toon{k:02d}"
    out = sdir / f"{sid}.mp4"
    if out.exists() and out.stat().st_size > 50_000:
        return out
    dur = float(sc.get("duration") or 6.0)
    at = float(sc.get("_at") or 0.0)
    host = cast_for(engine, _avatar_id(engine, job, sc), log=log)
    board = {"cast": {"host": host}}
    picture = (str(sc.get("shot") or sc.get("picture") or "").strip()
               + " The man is THE HOST: draw him only with S.person(S.cast.host, …).")
    row = {"shot": {"id": sid, "picture": picture,
                    "camera": str(sc.get("camera") or "a slow continuous push through the parallax layers, smoothstep"),
                    "text": [str(x) for x in (sc.get("text") or [])][:1], "out": {"kind": "cut"}},
           "in": {"kind": "cut"}, "out": {"kind": "cut"}, "a": 0.0, "b": dur,
           "words": [(w, t0 - at, t1 - at) for w, t0, t1 in _words(job, at, at + dur)]}
    scene = folio._shot_scene(row, board)
    system = _system()
    pf = sdir / f"{sid}.js"
    if pf.exists():
        code = pf.read_text(encoding="utf-8")
    else:
        words = "\n".join(f"{w['t0']:6.2f}  {w['w']}" for w in scene["words"]) or "(no words)"
        user = (folio.DRAW_USER.replace("[INSERT CAST HERE]", json.dumps(board["cast"], indent=1, ensure_ascii=False))
                .replace("[INSERT SHOT HERE]", json.dumps(dict(row["shot"], **{"in": scene["in"], "out": scene["out"]}),
                                                          indent=1, ensure_ascii=False))
                .replace("[INSERT DUR HERE]", f"{scene['dur']:.2f}")
                .replace("[INSERT WORDS HERE]", words)
                .replace("[INSERT PREV HERE]", "(the real presenter, live action)")
                .replace("[INSERT NEXT HERE]", "(the real presenter, live action)"))
        code = folio._code_from(folio._call(engine, system, user, "draw"))
        if "FOLIO.scene" not in code:
            raise RuntimeError(f"{sid}: the illustrator returned no program")
        pf.write_text(code, encoding="utf-8")
    if draw_only:                       # the drawing alone (a Claude call): the Chromium steps wait for the GPU lock
        return pf
    qdir = sdir / "qa"
    for attempt in range(3):
        err, ps = folio._check_render(code, scene, qdir, sid)
        if not err:
            break
        log(f"  toon {sid}: error, fixing ({err.splitlines()[0][:100]})")
        code = folio._code_from(folio._call(engine, system, folio.FIX_PROMPT.replace("[INSERT ERROR HERE]", err)
                                            .replace("[INSERT CODE HERE]", code), "fix"))
        pf.write_text(code, encoding="utf-8")
    else:
        raise RuntimeError(f"{sid}: the program still fails after two fixes")
    if ps and not (sdir / f"{sid}.reviewed").exists():
        sheet = folio._sheet(ps, qdir / f"{sid}_sheet.jpg")
        try:
            verdict = folio._json_from(folio._call(engine, REVIEW, "The shot was meant to show: " + picture, "review",
                                                   images=[str(sheet)], effort="low")) or {}
        except Exception as e:                                       # noqa: BLE001 - a review is a bonus
            verdict = {}
            log(f"  toon {sid}: no review ({str(e)[:80]})")
        probs = [str(p) for p in (verdict.get("problems") or [])][:5]
        if verdict.get("ok") is False and probs:
            log(f"  toon {sid}: reworking — {probs[0][:100]}")
            try:
                new = folio._code_from(folio._call(engine, system, folio.REWORK_PROMPT
                                                   .replace("[INSERT PROBLEMS HERE]", "\n".join("- " + p for p in probs))
                                                   .replace("[INSERT SHOT HERE]", picture)
                                                   .replace("[INSERT CODE HERE]", code), "rework", images=[str(sheet)]))
                if "FOLIO.scene" in new and not folio._check_render(new, scene, qdir, f"{sid}_r1")[0]:
                    code = new
                    pf.write_text(code, encoding="utf-8")
            except Exception as e:                                   # noqa: BLE001 - keep the drawing we have
                log(f"  toon {sid}: no rework ({str(e)[:80]})")
        (sdir / f"{sid}.reviewed").write_text(json.dumps(verdict, ensure_ascii=False), encoding="utf-8")
    folio.render_shot(code, scene, out, log=log)
    log(f"  toon {sid}: {dur:.1f}s drawn and rendered")
    return out
