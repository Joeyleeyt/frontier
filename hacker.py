#!/usr/bin/env python3
"""hacker.py — the HACKER kit's Python side (assets/kits/hacker.js draws the scenes).

- libs(type)          the d3-geo / topojson code and the world's countries the globe and map scenes draw with
- prep(sc)            a scene made ready for the page (defaults the director may leave out)
- sound_marks(sc)     [(second, sound, dB)] under each scene, in sfx.py's synthesised bank (licence-clean)
- install_frame()     registers the footage frame "tilt" with frames.treat: the clip inside a dark monitor turned
                      in 3D on pure black, desaturated and cooled, glitching in and pushing in slowly — the only way
                      footage is ever shown in this style (measured on the reference channel)

    python hacker.py tilt clip.mp4 [out.mp4]      -> a quick look at the footage frame
"""

import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
W, H, FPS = 1920, 1080, 30
CACHE = HERE / "assets" / "kits" / "hacker"

_LIBS = {}


def libs(scene_type: str = "") -> str:
    """JavaScript prepended to the kit for the scenes that draw the world (globe, map)."""
    if scene_type not in ("globe", "map"):
        return ""
    if "js" not in _LIBS:
        lib = HERE / "assets" / "maps" / "lib"
        parts = [(lib / n).read_text(encoding="utf-8") for n in ("d3-array.min.js", "d3-geo.min.js", "topojson-client.min.js")]
        world = (HERE / "assets" / "maps" / "geo_lo.json").read_text(encoding="utf-8")
        _LIBS["js"] = "\n;\n".join(parts) + f"\n;const HK_WORLD = {world};\n"
    return _LIBS["js"]


def prep(sc: dict) -> dict:
    t = sc.get("type")
    if t == "decode" and sc.get("text") is None and sc.get("value") is None and not sc.get("pair"):
        sc["error"] = "decode needs a text (a date or a time) or a value"
    if t == "globe" and not (sc.get("stops") or sc.get("hotspots") or sc.get("arcs") or sc.get("dots") or sc.get("light")):
        sc["dots"] = 14
    return sc


def sound_marks(sc: dict) -> list:
    """What the reference plays under each scene (SOUND.md): a whoosh or a glitch burst as it enters, a UI blip per
    element that pops, typing under typed text, a paper slap for notes, a hit for reveals and stamps, a boom for the
    chapter title. Names are sfx.py BANK sounds."""
    t, d = sc.get("type"), float(sc.get("duration", 5.0))
    enter = sc.get("enter") or "fade"
    beats = [float(x) for x in (sc.get("beat_at") or []) if isinstance(x, (int, float))]
    m = [(0.0, "static", -13.0)] if enter == "glitch" else [(0.0, "whoosh", -12.0)]

    def at(i, dflt):
        return beats[i] if i < len(beats) else dflt

    if t == "neon":
        m += [(0.05, "hit", -11.0)]
        for i, _ in enumerate((sc.get("bubbles") or [])[:5]):
            m.append((at(i, 0.5 + i * 0.8), "pop", -12.0))
        if sc.get("terminal"):
            lines = sc["terminal"] if isinstance(sc["terminal"], list) else [sc["terminal"]]
            for i, ln in enumerate(lines[:4]):
                n = min(10, max(3, len(str(ln)) // 3))
                m += [(0.45 + i * 0.9 + k * 0.05, "typekey", -15.0) for k in range(n)]
        if sc.get("flip_at") is not None:
            m.append((float(sc["flip_at"]), "hit", -9.0))
    elif t == "duel":
        tb = float(sc.get("beams_at", 1.3))
        m += [(0.02, "whoosh", -10.0), (tb - 0.25, "riser", -14.0), (tb, "hit", -8.0), (tb + 0.33, "ping", -13.0)]
    elif t == "link":
        m += [(0.57, "pop", -11.0), (0.7, "whoosh", -16.0), (1.17, "click", -12.0)] + [(1.2 + k * 0.08, "typekey", -16.0) for k in range(4)]
        if sc.get("cut"):
            m.append((float(sc.get("cut_at", 1.6)), "hit", -9.0))
    elif t == "network":
        m += [(0.47, "pop", -12.0), (0.9, "whoosh", -15.0)] + [(1.0 + k * 0.22, "tap", -18.0) for k in range(5)]
        m.append((float(sc.get("spread_at", 2.0)), "whoosh", -13.0))
    elif t == "globe":
        for i, _ in enumerate(sc.get("stops") or []):
            s = at(i, float((sc["stops"][i] or {}).get("at", 0.35 + i * 1.6)) if isinstance(sc["stops"][i], dict) else 0.35 + i * 1.6)
            m += [(max(0.0, s - 0.22), "whoosh", -12.0), (s, "pop", -13.0)]
    elif t == "map":
        for i, f in enumerate(sc.get("fills") or []):
            m.append((at(i, float((f or {}).get("at", 0.5 + i * 1.2))), "pop", -12.0))
        if sc.get("label"):
            m += [(float(sc["label"].get("at", 0.6)) + k * 0.05, "typekey", -17.0) for k in range(4)]
    elif t == "monitor":
        pass
    elif t == "decode":
        m += [(0.08, "crackle", -14.0)] + [(0.1 + k * 0.1, "tap", -19.0) for k in range(int(min(12, float(sc.get("land_s", 1.2)) * 9)))]
        m.append((float(sc.get("land_s", 1.2)) + 0.02, "click", -10.0))
    elif t == "chapter":
        m = [(0.0, "whoosh", -12.0), (0.5, "hit", -10.0), (1.0, "hit", -3.0), (1.02, "riser", -12.0)]
    elif t == "post":
        m += [(0.12, "whoosh", -11.0)]
        for i, _ in enumerate((sc.get("messages") or [])[:6]):
            m.append((at(i, 0.6 + i * 0.55), "pop", -11.0))
        for i, _ in enumerate((sc.get("marks") or [])[:3]):
            m.append((at(i, float(sc.get("mark_at", 0.9)) + i * 0.5), "paper", -16.0))
        if sc.get("stamp"):
            m.append((float(sc.get("stamp_at", min(d - 1.2, 1.4))), "hit", -8.0))
    elif t == "mask":
        for i, ln in enumerate((sc.get("lines") or [sc.get("text") or ""])[:6]):
            s = at(i, 0.45 + i * 1.35)
            m += [(s + k * 0.07, "typekey", -16.0) for k in range(min(8, max(2, len(str(ln)) // 3)))]
    elif t == "terminal":
        s = 0.35
        if sc.get("head"):
            m += [(s + k * 0.05, "typekey", -15.0) for k in range(min(10, len(str(sc["head"]))))]
            s += len(str(sc["head"])) / 22 + 0.15
        for i, ln in enumerate((sc.get("lines") or [])[:5]):
            s0 = at(i, s)
            m += [(s0 + k * 0.045, "typekey", -16.0) for k in range(min(12, len(str(ln)) // 2))]
            s = s0 + len(str(ln)) / 24 + 0.2
    elif t == "note":
        m = [(0.1, "whoosh", -13.0), (0.33, "paper", -6.0)]
        for i, _ in enumerate((sc.get("marks") or [])[:3]):
            m.append((at(i, float(sc.get("mark_at", 1.2)) + i * 0.5), "paper", -13.0))
        if sc.get("stamp"):
            m.append((float(sc.get("stamp_at", min(d - 1.0, 1.5))), "hit", -6.0))
    elif t == "words":
        for i, _ in enumerate((sc.get("items") or [])[:12]):
            m.append((at(i, 0.35 + i * 0.8), "pop", -11.0))
    elif t == "timeline":
        for i, _ in enumerate((sc.get("points") or [])[:6]):
            m.append((at(i, 0.4 + i * 0.9), "pop", -12.0))
    elif t == "title" and (sc.get("font") == "drip" or sc.get("lines")):
        # the video's title: a distorted bass impact as each line slams in (SOUND.md, 00:31.7)
        m = [(0.08, "hit", -6.0)] + ([(at(1, 0.8), "hit", -8.0)] if len(sc.get("lines") or []) > 1 else [])
    elif t == "title":
        m += [(0.3, "crackle", -13.0), (1.2, "hit", -7.0)]
    return [(round(max(0.0, min(d - 0.05, a)), 3), s, db) for a, s, db in m]


# ── the edit on top of the director's plan ───────────────────────────────────────────────────────────────────────
# the reference cuts from graphic to graphic: 87 % of its time is graphics and its footage shots run 2-6 s (REPORT §3),
# so a gap of up to FILL_S between two graphics is held by the first instead of flashing a second of footage
FILL_S = 2.2
CARD_TAIL = 2.1          # a chapter card outlasts its voiceless pause by this much (the length cinema gives its cards)
HOOK_S = 34.0            # the hook when there is no chapter card to end it (the reference's CHAPTER I at 00:33.90)
HOOK_MAX = 4.1           # no hook shot runs longer: 13 shots in 34 s, 2.4 s a shot, none over 4.1 s (REPORT §1)


def _cue_starts(job: Path) -> list:
    import re
    try:
        text = (job / "subs.srt").read_text(encoding="utf-8")
    except OSError:
        return []
    return [int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0
            for h, m, s, ms in re.findall(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->", text)]


def _key(sc: dict) -> str:
    """A scene's content without its timing: to tell which of the director's scenes made it onto the timeline."""
    return json.dumps({k: v for k, v in sc.items()
                       if k not in ("duration", "kit", "beat_at", "seed", "ground", "frame") and not k.startswith("_")},
                      sort_keys=True, ensure_ascii=False, default=str)


def _plan(engine, job: Path, limit: float) -> list:
    """[(second its words are said, scene)] — every graphic of the director's plan (director_raw.json) spoken before
    `limit`, found on the voice (the engine's finder reads numbers both ways: "a hundred and fifty" / "150")."""
    import kits
    try:
        raw = json.loads((job / "director_raw.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    cues = _cue_starts(job)
    try:
        stream = engine._spoken_stream(engine._parse_srt_full((job / "subs.srt").read_text(encoding="utf-8")))
    except Exception:                     # noqa: BLE001 - without it only the plain words are matched
        stream = None
    got = []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict) or r.get("tool") != "graphic" or str(r.get("type") or "") == "chapter":
            continue
        sc, words = kits._normalise("hacker", r), str(r.get("words") or "").strip()
        if sc is None or not words:
            continue
        sc = {k: v for k, v in sc.items() if not k.startswith("_")}      # the director's own notes ("_rows")
        try:
            near = cues[max(0, int(r.get("cue") or 1) - 1)]
        except (IndexError, ValueError, TypeError):
            continue
        heard = kits._words_at(job, words, near)
        if heard is None and stream is not None:
            heard = engine._find_line(stream, words, near + 1.0, near - 1.0, near + 8.0)
        want = round(max(0.0, (heard if heard is not None else near) - 0.15), 2)
        if want <= limit - 1.5:
            got.append((want, sc))
    return got


def _backfill(plan: list, out: list, limit: float, min_s, cap: float = 0.0) -> int:
    """The director keeps every scene whole and kits.generate drops a scene whose words come while the one before still
    needs its time, which thins the hook to one picture every 4-5 s (the reference's hook cuts every 2.4 s) and puts
    two scenes of one type side by side where the one between them was dropped. A scene of the plan that is not on
    the timeline comes back on its words (up to 1.2 s after them, as kits.generate allows), cutting the scene on
    screen short down to that scene's min_s; never inside a chapter card, never beside a scene of its own kind.
    `cap` = the longest it may run (0: its type's length). `out` is changed in place; returns how many came back."""
    import kits
    lens, added = kits.durations("hacker"), 0
    present = {_key(sc) for _, sc in out}
    for want, sc in plan:
        if _key(sc) in present:
            continue
        j = max((i for i, (a, _) in enumerate(out) if a <= want), default=-1)
        at = want
        if j >= 0:
            p_at, p_sc = out[j]
            if p_sc["type"] == "chapter":
                continue
            if p_at + p_sc["duration"] > want:        # on screen then: it keeps its min_s, the new one waits for it
                at = round(max(want, p_at + min_s(p_sc["type"])), 2)
            if at - want > 1.2:
                continue
        if max((i for i, (a, _) in enumerate(out) if a <= at), default=-1) != j:
            continue                                  # waiting ran into the next scene: no room
        nxt = out[j + 1][0] if j + 1 < len(out) else limit
        room = min(nxt, limit) - at
        same = lambda o: o["type"] == sc["type"] and o.get("who") == sc.get("who")    # never one picture twice in a row
        if room < min_s(sc["type"]) or (j >= 0 and same(out[j][1])) or (j + 1 < len(out) and same(out[j + 1][1])):
            continue
        if j >= 0:
            out[j][1]["duration"] = round(min(out[j][1]["duration"], at - out[j][0]), 2)
        sc = dict(sc, duration=round(min(float(lens.get(sc["type"], 3.0)), room, cap or 99.0), 2))
        out.insert(j + 1, (at, sc))
        present.add(_key(sc))
        added += 1
    return added


def _hook_close(plan: list, out: list, hook_end: float, min_s) -> list:
    """The reference's hook ends on its title, said and shown (00:31.67-33.90), after the hero and the clash
    (00:15.77 hacker, 00:18.97 duel). A planned title that found no room takes the hook's last seconds (from its
    words, or later so it holds no more than 3.4 s); a planned duel that found no room takes the hook's green hacker's
    place — the duel opens on that hacker (a carry-over), so the hero is still introduced. What changed, in words."""
    done = []
    present = {_key(sc) for _, sc in out}
    title = next(((w, sc) for w, sc in plan if sc["type"] == "title" and _key(sc) not in present
                  and w >= hook_end - 9.0), None)
    if title and hook_end - title[0] >= min_s("title"):
        at = round(max(title[0], hook_end - 3.4), 2)
        before = [(a, sc) for a, sc in out if a < at]
        if before and before[-1][1]["type"] != "chapter" and at - before[-1][0] < min_s(before[-1][1]["type"]):
            at = round(min(hook_end - min_s("title"), before[-1][0] + min_s(before[-1][1]["type"])), 2)
        if not before or before[-1][1]["type"] == "chapter" or at - before[-1][0] >= min_s(before[-1][1]["type"]):
            gone = [sc["type"] for a, sc in out if at <= a < hook_end and sc["type"] != "chapter"]
            out[:] = [(a, sc) for a, sc in out if not (at <= a < hook_end and sc["type"] != "chapter")]
            for a, sc in out:
                if a < at and a + sc["duration"] > at:
                    sc["duration"] = round(at - a, 2)
            out.append((at, dict(title[1], duration=round(hook_end - at, 2))))
            out.sort(key=lambda p: p[0])
            done.append("the title closes it" + (f" (instead of {', '.join(gone)})" if gone else ""))
    present = {_key(sc) for _, sc in out}
    duel = next((sc for _, sc in plan if sc["type"] == "duel" and _key(sc) not in present), None)
    if duel:
        left = str(duel.get("left") or "hacker")
        for i, (a, sc) in enumerate(out):
            if a < hook_end and sc["type"] == "neon" and str(sc.get("who") or "hacker") == left \
                    and sc["duration"] >= min_s("duel") and not sc.get("terminal"):
                out[i] = (a, dict(duel, duration=sc["duration"]))
                done.append("the duel takes the hacker's place")
                break
    return done


def arrange(engine, job: Path, placed: list, total: float, max_s: float = 9.0, min_s=None, log=print) -> list:
    """[(start, scene)] — the director's graphics cut the way this style cuts them (kits.generate calls it).
    - Every chapter of the script gets its card here, the style has cinema's cards off: cinema leaves a kit's first
      chapter without one (for STRATA the cold open is that chapter's opening), but here the cold open is no chapter
      and CHAPTER I comes after it, as in the reference (00:33.90). A card sits on its chapter's voiceless pause
      (chapters.pause_s) and holds 2.1 s more; its sound is the kit's own, the boom on the title (SOUND.md).
      A graphic in its way ends where the card begins, waits for it, or is left out.
    - A gap of up to FILL_S between two graphics is held by the first; the first graphic opens the video at 0:00.
    - The director's text labels stay off the footage: this style prints words only inside its graphics."""
    min_s = min_s or (lambda _t: 2.0)
    cards = []
    try:
        chapters = json.loads((job / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        chapters = []
    for k, ch in enumerate(chapters):
        if ch.get("t") is None:
            continue
        t0 = max(0.0, float(ch["t"]))
        dur = min(float(ch.get("pause") or 0) + CARD_TAIL, total - 0.3 - t0)
        if dur < 3.0:
            continue
        cards.append((round(t0, 3), {"type": "chapter", "kit": "hacker", "n": int(ch.get("n") or k + 1),
                                     "title": str(ch.get("title") or "").strip(), "duration": round(dur, 2)}))
    keep = []
    for at, sc in sorted(placed, key=lambda p: p[0]):
        for c0, card in cards:
            c1, end = c0 + card["duration"], at + float(sc["duration"])
            if not (at < c1 + 0.05 and c0 < end):
                continue
            if at < c0 and c0 - at >= min_s(sc["type"]):
                sc["duration"] = round(c0 - at, 2)                # runs into the card: ends where it begins
            elif at >= c0 and c1 - at <= 1.6 and c1 + float(sc["duration"]) <= total - 0.3:
                at = round(c1, 2)                                 # on the chapter's first words: waits for the card
            else:
                at = None
                break
        if at is not None:
            keep.append((at, sc))
    keep.sort(key=lambda p: p[0])
    clean = []
    for at, sc in keep:
        if clean and at < clean[-1][0] + clean[-1][1]["duration"]:
            p_at, p_sc = clean[-1]
            if at - p_at < min_s(p_sc["type"]):
                continue                                           # no room for both: the earlier one keeps it
            p_sc["duration"] = round(at - p_at, 2)
        clean.append((at, sc))
    out = sorted(clean + cards, key=lambda p: p[0])
    # the hook: up to the first chapter card (the cold open), else the reference's 34 s
    hook_end = cards[0][0] if cards and cards[0][0] > 5.0 else min(HOOK_S, total)
    for at, sc in out:
        if at < hook_end and sc["type"] != "chapter":
            sc["duration"] = round(min(sc["duration"], max(HOOK_MAX, min_s(sc["type"]))), 2)
    plan = _plan(engine, job, total)
    hook_plan = [(w, sc) for w, sc in plan if w <= hook_end - 1.5]
    back = _backfill(hook_plan, out, hook_end, min_s, HOOK_MAX)
    closed = _hook_close(hook_plan, out, hook_end, min_s)
    back_body = _backfill([(w, sc) for w, sc in plan if w > hook_end], out, total - 0.5, min_s)
    # a scene whose items land on spoken words (a globe's stops, typed lines) plays until its last item has landed
    import kits
    for i, (at, sc) in enumerate(out):
        if not sc.get("beats") or sc["type"] == "chapter":
            continue
        bt = kits._spoken_at(job, at, [str(w) for w in sc["beats"]])
        nxt = out[i + 1][0] if i + 1 < len(out) else total - 0.5
        need = min((max(bt) + 1.1) if bt else 0.0, nxt - at, max_s)
        if need > sc["duration"]:
            sc["duration"] = round(need, 2)
    held = 0
    for i, (at, sc) in enumerate(out):
        # the last graphic holds to the very end rather than leave a sliver of footage after it
        nxt = out[i + 1][0] if i + 1 < len(out) else total
        gap = nxt - (at + sc["duration"])
        cap = HOOK_MAX if at < hook_end else max_s
        # under 2 s footage would play without its monitor (cinema frames shots of 2 s and more): always held
        if sc["type"] != "chapter" and 0.0 < gap and (gap < 2.0 and nxt - at <= max_s + 2.0 or gap <= FILL_S and nxt - at <= cap):
            sc["duration"] = round(nxt - at, 2)
            held += 1
    if out and out[0][1]["type"] != "chapter" and 0.0 < out[0][0] <= 2.5 \
            and out[0][0] + out[0][1]["duration"] <= (HOOK_MAX + 1.0 if hook_end > 0 else max_s):
        at, sc = out[0]
        sc["duration"] = round(sc["duration"] + at, 2)
        out[0] = (0.0, sc)
    share = sum(sc["duration"] for _, sc in out) / max(1.0, total)
    n_hook = sum(1 for a, sc in out if a < hook_end and sc["type"] != "chapter")
    log(f"  kits: HACKER edit — {len(cards)} chapter card(s), {back} hook + {back_body} later scene(s) brought back "
        f"({n_hook} graphics in the first {hook_end:.0f} s{'; ' + '; '.join(closed) if closed else ''}), "
        f"{held} gap(s) held by the graphic before, "
        f"{len(placed) - len(clean)} graphic(s) gave way to a card; graphics {share * 100:.0f} % of the video")
    ovl = job / "overlays.json"
    try:
        n_lab = len(json.loads(ovl.read_text(encoding="utf-8")) or [])
    except (OSError, ValueError, TypeError):
        n_lab = 0
    if n_lab:
        ovl.write_text("[]", encoding="utf-8")
        log(f"  kits: {n_lab} text label(s) left off the footage — HACKER prints words only inside its graphics")
    if cards:
        try:                                                      # the chapter list for the YouTube description
            import cinema
            listing = cinema.chapter_list(job)
            if listing:
                (job / "chapters_youtube.txt").write_text(listing + "\n", encoding="utf-8")
        except Exception:                                         # noqa: BLE001 - the description only
            pass
    return out


# ── the footage frame: the clip inside a dark monitor turned in 3D ───────────────────────────────────────────────
# the monitor measured at +3.3 s into a shot (GRAPHICS.md §7): TL (245,102) TR (1700,86) BR (1648,901) BL (224,1035)
QUAD = {"full": [(245, 102), (1700, 86), (1648, 901), (224, 1035)],
        "right": [(908, 202), (1585, 213), (1623, 824), (885, 867)]}
FLAT = (160, 90, 1760, 990)          # the monitor drawn flat on the canvas before it is turned
INSET = 28


def _homography(src, dst):
    import numpy as np
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    _, _, vt = np.linalg.svd(np.array(A, dtype=float))
    h = vt[-1].reshape(3, 3)
    return h / h[2, 2]


def _apply(h, x, y):
    u = h[0, 0] * x + h[0, 1] * y + h[0, 2]
    v = h[1, 0] * x + h[1, 1] * y + h[1, 2]
    w = h[2, 0] * x + h[2, 1] * y + h[2, 2]
    return u / w, v / w


def _bezel() -> Path:
    """The monitor body, flat: a dark rounded bezel with a lighter top edge and a hole for the picture."""
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / "tilt_bezel.png"
    if p.exists():
        return p
    from PIL import Image, ImageDraw, ImageFilter
    x0, y0, x1, y1 = FLAT
    w, h = x1 - x0, y1 - y0
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=34, fill=(28, 29, 32, 255))
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for yy in range(0, 60):
        gd.line([(0, yy), (w, yy)], fill=(255, 255, 255, int(26 * (1 - yy / 60))))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=34, fill=255)
    img = Image.composite(Image.alpha_composite(img, grad), img, mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=34, outline=(52, 54, 58, 255), width=2)
    hole = Image.new("L", (w, h), 255)
    ImageDraw.Draw(hole).rounded_rectangle([INSET, INSET, w - INSET - 1, h - INSET - 1], radius=16, fill=0)
    a = img.split()[3]
    from PIL import ImageChops
    img.putalpha(ImageChops.multiply(a, hole))
    img.save(p)
    return p


def _screen_mask() -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / "tilt_screen_mask.png"
    if p.exists():
        return p
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = FLAT
    w, h = x1 - x0 - 2 * INSET, y1 - y0 - 2 * INSET
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=16, fill=255)
    m.save(p)
    return p


def tilt(seg: Path, dst: Path, dur: float, n: int, cfg: dict) -> bool:
    """The shot in the tilted monitor. cfg["tilt_place"] = full | right (a smaller monitor on the right half);
    every 4th shot sits smaller on the right unless the style says otherwise."""
    import frames
    place = str(cfg.get("tilt_place") or ("right" if n % 4 == 3 else "full"))
    quad = QUAD.get(place, QUAD["full"])
    cx = sum(p[0] for p in quad) / 4
    cy = sum(p[1] for p in quad) / 4
    base = [(cx + (x - cx) * 0.965, cy + (y - cy) * 0.965) for x, y in quad]     # the push grows it back
    x0, y0, x1, y1 = FLAT
    hm = _homography([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], base)
    corners = [_apply(hm, 0, 0), _apply(hm, W, 0), _apply(hm, 0, H), _apply(hm, W, H)]   # TL, TR, BL, BR (ffmpeg order)
    rate = float(cfg.get("tilt_push") or 0.0125)
    # the power-on: the picture opens out of the middle in 4 frames, a little too wide at first (GRAPHICS.md §7)
    sx = "if(lt(in,1),0.55,if(lt(in,2),0.82,if(lt(in,3),1.08,if(lt(in,4),1.02,1))))"
    sy = "if(lt(in,1),0.50,if(lt(in,2),0.76,if(lt(in,3),0.97,1)))"
    ex = lambda v, c, k: f"{c:.2f}+({v:.2f}-{c:.2f})*(1+{rate}*in/{FPS})*{k}"
    persp = ":".join(f"x{i}='{ex(px, cx, sx)}':y{i}='{ex(py, cy, sy)}'" for i, (px, py) in enumerate(corners))
    sw, sh = x1 - x0 - 2 * INSET, y1 - y0 - 2 * INSET
    bezel, smask = _bezel(), _screen_mask()
    cw, ch, ox, oy = frames._autocrop(seg)
    crop = f"crop={cw}:{ch}:{ox}:{oy}," if cw else ""
    gl = 0.13                                                     # the glitch-in: 4 frames
    rnd = [(37 * (n + 1) * (k + 3)) % 997 / 997.0 for k in range(12)]
    bars = ",".join(f"drawbox=x=0:y={int(rnd[k] * (H - 6))}:w=iw:h={3 + k % 2}:color={'0x8C8C8C' if k % 3 else '0x2D7A3A'}@0.55:t=fill:"
                    f"enable='between(t,{(k % 4) / FPS:.3f},{(k % 4 + 1) / FPS:.3f})'" for k in range(12))
    fc = (f"[0:v]{crop}scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,crop={sw}:{sh},setsar=1,"
          f"eq=saturation=0.42:contrast=1.08:brightness=-0.02:gamma=0.97,colorbalance=rs=-.03:bs=.05:bm=.03,"
          f"eq=brightness=0.16:contrast=0.75:saturation=0.5:enable='lt(t,{gl})',"
          f"vignette=angle=0.55,format=rgba[s];[2:v]format=gray,scale={sw}:{sh}[m];[s][m]alphamerge[sm];"
          f"color=c=black:s={W}x{H}:r={FPS}:d={dur:.3f},format=rgba[bg];"
          f"[bg][sm]overlay={x0 + INSET}:{y0 + INSET}[a];[a][1:v]overlay={x0}:{y0},format=yuv444p[b];"
          f"[b]perspective={persp}:sense=destination:eval=frame:interpolation=linear,"
          f"rgbashift=rh=12:bh=-12:enable='lt(t,{gl})',gblur=sigma=9:sigmaV=0.01:enable='lt(t,{gl})',"
          f"{bars},"
          f"fade=t=out:st={max(0.0, dur - 0.16):.3f}:d=0.16,format=yuv420p[v]")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(seg), "-loop", "1", "-i", str(bezel), "-loop", "1", "-i", str(smask),
           "-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}", *frames.ENC, "-an", str(dst)]
    subprocess.run(cmd, check=True, capture_output=True)
    return dst.exists() and dst.stat().st_size > 2000


_INSTALLED = {"done": False}


def install_frame() -> None:
    """Teach frames.treat the "tilt" kind (frames.py itself stays as it is)."""
    if _INSTALLED["done"]:
        return
    import frames
    orig = frames.treat

    def treat(mv, kind, seg, dst, dur, cfg, job, start, n):
        if str(kind) == "tilt":
            try:
                return tilt(Path(seg), Path(dst), float(dur), int(n), cfg or {})
            except subprocess.CalledProcessError as e:
                frames._log(mv, f"  frames: tilt on slot {n} skipped — {str(e.stderr or e)[-160:]}")
                return False
            except Exception as e:                                  # noqa: BLE001
                frames._log(mv, f"  frames: tilt on slot {n} skipped — {type(e).__name__}: {str(e)[:120]}")
                return False
        return orig(mv, kind, seg, dst, dur, cfg, job, start, n)

    frames.treat = treat
    if "tilt" not in frames.KINDS:
        frames.KINDS = tuple(frames.KINDS) + ("tilt",)
    _INSTALLED["done"] = True


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "tilt":
        src = Path(sys.argv[2])
        out = Path(sys.argv[3]) if len(sys.argv) > 3 else HERE / "preview" / "frame_tilt.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                                 capture_output=True, text=True).stdout.strip() or 4)
        ok = tilt(src, out, min(d, 6.0), 0, {})
        print("ok" if ok else "failed", out)
    else:
        print(__doc__)
