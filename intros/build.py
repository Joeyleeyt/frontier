"""intros/build.py — preset builders: a word-anchored plan + media -> shot list, SFX, cues, silences, stepped span.

    spec = build(plan, words, media, total)       # {"shots", "sfx", "cues", "silences", "stepped", "onscreen"}

Each builder follows its preset's beat sheet (presets.py) and the §4 timing rules; it never invents material: every
picture comes from `media` (real footage / real photos / real page captures picked by the director or the caller)
or is a designed object drawn by the kit. Built: P6 TWO CLOCKS, P1 VERDICT, P8 DOSSIER REVEAL.
"""
from __future__ import annotations

import re

from . import render as R

F = 1 / 30


def _num(w: str) -> bool:
    from .picker import NUM_WORDS
    w = w.lower().strip(",.;:")
    return bool(re.search(r"\d", w)) or w in NUM_WORDS


def _slot(plan: dict, name: str) -> dict:
    return next((s for s in plan["slots"] if s["slot"] == name), None)


def _balanced(ws: list, max_chars: int) -> list:
    """Split a sentence's words into the fewest clauses of <= max_chars, balanced (no one-word orphan at the end)."""
    text_len = lambda grp: len(" ".join(w["w"] for w in grp))
    n = max(1, -(-text_len(ws) // max_chars))
    best = None
    def parts(k, start):                         # all splits of ws[start:] into k groups (sentences are short)
        if k == 1:
            yield [ws[start:]]
            return
        for e in range(start + 1, len(ws) - k + 2):
            for rest in parts(k - 1, e):
                yield [ws[start:e]] + rest
    for cand in parts(min(n, len(ws)), 0):
        score = max(text_len(g) for g in cand)
        if best is None or score < best[0]:
            best = (score, cand)
    return best[1] if best else [ws]


def _stake_run(words, i0: int, i1: int) -> tuple:
    """(first, last) word index of the stake number: the contiguous number run with the largest value
    ('six million' beats 'one' and 'three' in 'One killing, three places, and six million pages')."""
    from .media import number_in
    runs, j = [], i0
    while j <= i1:
        if _num(words[j]["w"]):
            k = j
            while k + 1 <= i1 and (_num(words[k + 1]["w"]) or words[k + 1]["w"].lower() == "and" and k + 2 <= i1
                                   and _num(words[k + 2]["w"])):
                k += 1
            txt = " ".join(w["w"] for w in words[j:k + 1])
            try:
                v = float(number_in(txt)[0].replace(",", "").lstrip("$").rstrip("%") or 0)
            except Exception:                    # noqa: BLE001
                v = 0.0
            from .media import SCALE             # s5_intro_b 10-14: whisper writes '$20 million' -> 20 lost to '1898'
            sc = [SCALE[x] for x in (w["w"].lower().strip(",.") for w in words[j:k + 1]) if x in SCALE]
            if sc and re.search(r"\d", txt):
                v *= max(sc)
            runs.append((v, j, k))
            j = k + 1
        else:
            j += 1
    if not runs:
        return i0, i0
    _, a, b = max(runs)
    return a, b


def _skin_scene(skin: dict, **kw) -> dict:
    sc = {"plate": skin.get("plate_hex", "#14181B"), "ink": skin.get("ink", "#F2EFE8"), "accent": skin.get("accent", "#E0442B"),
          "display": skin.get("display_face", "Inter"), "serif": skin.get("serif_face", "Gelasio Italic"),
          "data": skin.get("data_face", "Courier Prime"), "seed": 11}
    sc.update(kw)
    return sc


def build(plan: dict, words: list, media: dict, total: float) -> dict:
    fn = globals().get({"P6": "build_p6", "P1": "build_p1", "P8": "build_p8"}.get(plan["preset"], "-"))
    if not fn:
        raise NotImplementedError(f"intro preset {plan['preset']} has a plan but no renderer yet (built: P1, P6, P8)")
    if plan["preset"] == "P8":                     # moments/motion 10-14: the always-moving dossier (dossier6.py)
        try:
            from . import dossier6
            return dossier6.build(plan, words, media, total)
        except Exception as e:                     # noqa: BLE001 - the 10-14 dossier stays the fallback
            print(f"intros: dossier6 skipped ({type(e).__name__}: {str(e)[:120]}) — P8 dossier kept")
    return fn(plan, words, media, total)


# ── P6 TWO CLOCKS (y05_intro_30fps 00:00-00:17) ───────────────────────────────────────────────────────────────────
def build_p6(plan, words, media, total):
    sk = plan.get("skin") or {}
    s0, s4, s5, s3, s10 = (_slot(plan, k) for k in ("S0", "S4", "S5", "S3", "S10"))
    shots, sfx, cues, sil, onscreen = [], [], [], [], []
    # S0 roll-call: each place enters 0.25 s before its name, label on the name, whip out before the next
    items = []
    for k, (it, m) in enumerate(zip(s0["items"], media["S0"])):
        from . import geo
        g = geo.shape(m["place"])
        t_in = 0.0 if k == 0 else it["t"] - 0.28
        items.append({"name": m["name"], "sub": m.get("sub", ""), "rings": g["rings"], "cx": g["cx"], "cy": g["cy"],
                      "span": g["span"] * m.get("zoom", 1.0), "t_in": round(t_in, 3), "t_name": round(it["t"], 3)})
        sfx.append({"t": max(0.0, it["t"] - 0.12), "name": "sub_drop", "db": -4.0, "seed": 40 + k})
        onscreen += [m["name"], m.get("sub", "")]
    for a, b in zip(items, items[1:]):
        a["t_out"] = b["t_in"]
    lons = [x for i in items for r in i["rings"] for x in r[0::2]]
    from . import geo
    land = geo.context((min(lons) - 25, 5, max(lons) + 25, 55))
    t_s4 = s4["t"]
    shots.append({"slot": "S0", "kind": "kit", "t0": 0.0, "t1": t_s4, "events": [i["t_in"] for i in items],
                  "scene": _skin_scene(sk, type="rollcall", items=items, land=land, display="Inter",
                                       sea=sk.get("plate_hex"), shutter=1)})
    # S4 stake number on the 3-strip card: types from 3 f before the number word to the unit word
    i0, i1 = s4["words"]
    jn, jl = _stake_run(words, i0, i1)
    ju = jl + 1
    t_num0, t_num1 = words[jn]["s"] - 3 * F, words[min(ju, i1)]["s"]
    t_proof = min(words[min(ju, i1)]["e"] + 0.45, s5["t"] - 1.2)
    m4 = media["S4"]
    pr = media.get("proof") or []
    # s5_intro_b 10-14: a stake number that ENDS a long sentence ('...was promised twenty million dollars.') typed at
    # 9.27-9.87 s and the card cut to the proof at 10.03: the full number stood 0.16 s, and the card had hung 4.07 s
    # with no event before it (QC cadence max 3.0). Then the proof comes FIRST (it shows the sentence's own words),
    # the card enters ~1.5 s before the number and holds the finished number until S5; otherwise the number holds
    # >= 0.7 s before the proof when there is room, and a proof window under 0.6 s is dropped.
    n_ch = max(1, len(m4["number"]))
    t_done = t_num0 + max(1.8 * F, (t_num1 - t_num0) / n_ch) * n_ch
    late = bool(pr) and (t_num0 - t_s4) > 2.6
    if late:
        t_card, t_card1 = max(t_s4 + 0.9, t_num0 - 1.5), s5["t"]
        step = (t_card - t_s4) / len(pr)
        for k, p in enumerate(pr):
            shots.append({"slot": "proof", "kind": "clip", "src": p["src"], "ss": p.get("ss", 0), "t0": t_s4 + k * step,
                          "t1": t_s4 + (k + 1) * step, "fx": {"push": (1.0, 1.06), "contrast": 1.05}})
        pr = []
    else:
        t_card, t_proof = t_s4, max(t_proof, min(t_done + 0.7, s5["t"] - 0.6))
        if s5["t"] - t_proof < 0.6:
            pr, t_proof = [], s5["t"]
        t_card1 = t_proof
    sc = _skin_scene(sk, type="strips", strips=[{"img": f"s{k}", "label": s["label"], "fx": s.get("fx", 0.5), "fy": s.get("fy", 0.5)}
                                                 for k, s in enumerate(m4["strips"])],
                     images={f"s{k}": R.uri(s["img"], 1600) for k, s in enumerate(m4["strips"])},
                     number=m4["number"], unit=m4["unit"], source=m4.get("source", ""), label_face="Inter",
                     t_num0=round(t_num0 - t_card, 3), t_num1=round(t_num1 - t_card, 3), shutter=1)
    shots.append({"slot": "S4", "kind": "kit", "t0": t_card, "t1": t_card1, "scene": sc, "events": [t_card, t_num0, t_num1]})
    sfx += [{"t": t_num0, "name": "hit", "db": -14.0, "seed": 5}, {"t": t_num1, "name": "sub_drop", "db": -10.0, "seed": 9}]
    onscreen += [m4["number"], m4["unit"], m4.get("source", "")] + [s["label"] for s in m4["strips"]]
    # literal proof: the named things, two cuts
    if pr:
        step = (s5["t"] - t_proof) / len(pr)
        for k, p in enumerate(pr):
            shots.append({"slot": "proof", "kind": "clip", "src": p["src"], "ss": p.get("ss", 0), "t0": t_proof + k * step,
                          "t1": t_proof + (k + 1) * step, "fx": {"push": (1.0, 1.04), "contrast": 1.05}})
    # S5 kinetic line over a moving shot; the 2nd clause replaces the line; stepped dip after the voice
    j0, j1 = s5["words"]
    ws = [{"w": words[j]["w"].strip(",."), "t": round(words[j]["s"] - s5["t"], 3)} for j in range(j0, j1 + 1)]
    # clauses that each fit ONE line at the loud size (~22 caps of Archivo Black at ~100 px with room to drift);
    # each next clause REPLACES the line (y05_intro_30fps 00:09)
    lines = _balanced(ws, media.get("S5", {}).get("max_chars", 22))
    t_dip = s3["t"] - 0.4
    m5 = media["S5"]
    shots.append({"slot": "S5", "kind": "clip", "src": m5["src"], "ss": m5.get("ss", 0), "t0": s5["t"], "t1": s3["t"],
                  "fx": {"push": (1.02, 1.08), "dip": (round(t_dip - s5["t"], 3), 0.33, 0.5), "contrast": 1.05},
                  "overlay": _skin_scene(sk, type="kinetic", lines=lines, neutral="#EDEDED", drift=90, size=118,
                                         t_end=round(words[j1]["e"] - s5["t"], 3), shutter=1),
                  "events": [w["t"] + s5["t"] for w in ws]})
    sil.append({"t0": t_dip, "t1": t_dip + 0.48, "floor_db": -40, "release": 0.05})
    onscreen.append(" ".join(w["w"] for w in ws))
    # S3 three answers: one shot per answer, cut -4 f; the third gets colour-kill + typed line + underline
    its = s3["items"]
    edges = [it["t"] - 4 * F for it in its] + [s10["t"]]
    edges[0] = s3["t"]
    for k, (it, m) in enumerate(zip(its, media["S3"])):
        sc = _skin_scene(sk, type="still", img="a", images={"a": R.uri(m["img"], 2000)}, z0=m.get("z0", 1.0), z1=m.get("z1", 1.07),
                         fx=m.get("fx", 0.5), fy=m.get("fy", 0.5), credit=m.get("credit", ""), grey=m.get("grey", False),
                         fit=m.get("fit", "cover"), bg=m.get("bg"), shutter=1)
        sc["credit_t"] = 0.8
        evk = [edges[k], edges[k] + 0.8]
        if m.get("punch"):                      # a hard punch-in ON the noun (law 8: one noun = one picture)
            pw = m["punch"]
            tp = next((words[j]["s"] - 2 * F for j in range(s3["words"][0], s3["words"][1] + 1)
                       if words[j]["s"] >= it["t"] - 0.01 and words[j]["w"].lower().strip(",.").startswith(pw["word"])), None)
            if tp:
                sc["punch"] = {"t": round(tp - edges[k], 3), "z": pw.get("z", 1.35), "fx": pw.get("fx"), "fy": pw.get("fy")}
                evk.append(tp)
        if m.get("highlight"):
            hl = m["highlight"]
            sc["highlight"] = {"box": hl["box"], "t0": round(it["t"] + hl.get("lag", 0.3) - edges[k], 3), "dur": hl.get("dur", 0.6),
                               "color": hl.get("color", "#F2D027")}
            evk.append(it["t"] + hl.get("lag", 0.3))
        if m.get("kill"):
            sc["kill"] = {"t0": round(it["t"] - edges[k] + 0.1, 3)}
            ii = [j for j in range(s3["words"][0], s3["words"][1] + 1) if words[j]["s"] >= it["t"] - 0.01 and words[j]["s"] < it["t_end"] + 0.01] or [s3["words"][0]]
            key = (m.get("typed_key") or "").lower().split()
            tw = [{"w": words[j]["w"].strip(",."), "t": round(words[j]["s"] - edges[k], 3),
                   "key": words[j]["w"].strip(",.").lower() in key} for j in range(ii[0], ii[-1] + 1)]
            kend = max((words[j]["e"] for j in range(ii[0], ii[-1] + 1) if words[j]["w"].strip(",.").lower() in key), default=None)
            sc["typed"] = {"words": tw, "lead": 0.35, "t_key": round(kend - edges[k], 3) if kend else None}
            sc["dim_at"] = round(edges[k + 1] - edges[k] - 2 * F, 3)
            evk += [it["t"] + 0.1, kend + 5 * F if kend else it["t"] + 1.5]
            sfx.append({"t": it["t"] + 0.1, "name": "hit", "db": -16.0, "seed": 12})
            onscreen.append(" ".join(w["w"] for w in tw))
        onscreen.append(m.get("credit", ""))
        shots.append({"slot": "S3", "kind": "kit", "t0": edges[k], "t1": edges[k + 1], "scene": sc, "events": evk})
    # S10 signpost card + the smooth 30-fps exit under the card text
    k0, k1 = s10["words"]
    m10 = media["S10"]
    kw = (m10.get("keyword") or "").lower()
    sw = [{"w": words[j]["w"], "t": round(words[j]["s"] - s10["t"], 3), "key": words[j]["w"].strip(",.").lower() == kw,
           "lead": (2 + (j * 7) % 8) * F} for j in range(k0, k1 + 1)]
    t_exit = words[k1]["e"] + 0.15
    shots.append({"slot": "S10", "kind": "kit", "t0": s10["t"], "t1": total,
                  "scene": _skin_scene(sk, type="signpost", words=sw, light="Montserrat Light", t_exit=round(t_exit - s10["t"], 3),
                                       exit_img="x" if m10.get("exit_img") else None,
                                       images={"x": R.uri(m10["exit_img"], 2000)} if m10.get("exit_img") else {},
                                       fx=m10.get("fx", 0.5), fy=m10.get("fy", 0.5), shutter=1),
                  "events": [w["t"] + s10["t"] for w in sw] + [t_exit]})
    onscreen.append(" ".join(w["w"] for w in sw))
    exit_cue = (media.get("music") or {}).get("exit")
    cues.append({"t0": t_exit, "t1": total, "fade_in": 0.05, "fade_out": 0.4, "db": 3.0,
                 **({"path": exit_cue["path"], "ss": exit_cue.get("ss", 0)} if exit_cue else {"synth": "pad", "root": 49.0})})
    return {"shots": shots, "sfx": sfx, "cues": cues, "silences": sil, "stepped": (0.0, t_exit), "posture": "withheld",
            "onscreen": [o for o in onscreen if o]}


def _word_t(words, rng, needle: str, key="s", default=None):
    for j in range(rng[0], rng[1] + 1):
        if words[j]["w"].lower().strip(",.;:").startswith(needle.lower()):
            return words[j][key]
    return default


# ── P1 VERDICT (y08_best_intros 00:00-00:36) ──────────────────────────────────────────────────────────────────────
def build_p1(plan, words, media, total):
    sk = plan.get("skin") or {}
    s0, s1, s3, s4, s2, s6 = (_slot(plan, k) for k in ("S0", "S1", "S3", "S4", "S2", "S6"))
    shots, sfx, cues, sil, onscreen = [], [], [], [], []
    a, b = media["S0"]["a"], media["S0"]["b"]
    # S0 FLURRY: two angles of ONE event, A/B/A/B/A at 4,10,6,2,8 f — each angle runs on in its own source time
    pos = {"a": float(a["ss"]), "b": float(b["ss"])}
    t = 0.0
    for k, n in enumerate([4, 10, 6, 2, 8]):
        ang = "a" if k % 2 == 0 else "b"
        src = a if ang == "a" else b
        shots.append({"slot": "S0", "kind": "clip", "src": src["src"], "ss": pos[ang], "t0": t, "t1": t + n * F,
                      "fx": {"contrast": 1.06, "saturation": 1.05}})
        pos[ang] += n * F
        t += n * F
    shots.append({"slot": "S0", "kind": "clip", "src": a["src"], "ss": pos["a"], "t0": t, "t1": s1["t"],
                  "fx": {"push": (1.0, 1.05), "contrast": 1.06}})
    sfx.append({"t": 0.03, "name": "hit", "db": 2.0, "seed": 3})
    # S1 STAKES ONER (the far Earth) -> the evidence still under a STROBE, FLICKER-FLASH on the last word +4 f
    r1 = s1["words"]
    t_ox = _word_t(words, r1, "oxygen", default=words[r1[0]]["s"] + 0.6 * (words[r1[1]]["e"] - words[r1[0]]["s"])) - 4 * F
    t_last_s, t_last_e = words[r1[1]]["s"], words[r1[1]]["e"]
    m1 = media["S1"]
    shots.append({"slot": "S1", "kind": "clip", "src": m1["oner"]["src"], "ss": m1["oner"]["ss"], "t0": s1["t"], "t1": t_ox,
                  "fx": {"push": (1.0, 1.14), "contrast": 1.05}, "events": [s1["t"] + 1.4, s1["t"] + 2.9]})
    st0 = max(t_ox + 0.3, t_last_s - 0.4)
    ev = m1["evidence"]
    shots.append({"slot": "S1", "kind": "kit", "t0": t_ox, "t1": s3["t"], "events": [st0, t_last_s + 4 * F],
                  "scene": _skin_scene(sk, type="still", img="e", images={"e": R.uri(ev["img"], 2000)}, z0=1.04, z1=1.16,
                                       fx=ev.get("fx", 0.5), fy=ev.get("fy", 0.5), credit=ev.get("credit", ""), shutter=2)})
    shots[-1]["post_fx"] = {"strobe": (round(st0 - t_ox, 3), round(s3["t"] - t_ox, 3)), "flash": round(t_last_s + 4 * F - t_ox, 3),
                            "shake": (round(st0 - t_ox, 3), round(s3["t"] - t_ox, 3)), "vignette": False}
    sfx += [{"t": st0 + 0.35, "name": "sub_drop", "db": -2.0, "seed": 44},
            {"t": t_last_s + 4 * F, "name": "riser", "db": -12.0, "align": "peak", "seed": 3}]
    onscreen.append(ev.get("credit", ""))
    # S3 CONSEQUENCE ONER, ends in a LIGHT-MATCH EXIT (+1.6 stop in the last 12 f)
    m3 = media["S3"]
    d3 = s4["t"] - s3["t"]
    shots.append({"slot": "S3", "kind": "clip", "src": m3["src"], "ss": m3["ss"], "t0": s3["t"], "t1": s4["t"],
                  "fx": {"push": (1.0, 1.1), "light_exit": round(d3 - 0.4, 3), "contrast": 1.04},
                  "events": [s3["t"] + d3 * k / 4 for k in (1, 2, 3)]})
    sfx.append({"t": s4["t"], "name": "rumble", "db": -10.0, "align": "peak", "seed": 54})
    # S4 VERDICT on the biggest image; the picture keeps drifting (and goes dark) through the DEAD SILENCE
    r4 = s4["words"]
    t_v_end = words[r4[1]]["e"]
    t_dark = _word_t(words, r4, "dark", default=t_v_end - 0.4)
    m4 = media["S4"]
    shots.append({"slot": "S4", "kind": "clip", "src": m4["src"], "ss": m4["ss"], "t0": s4["t"], "t1": s2["t"],
                  "fx": {"push": (1.0, 1.16), "dip": (round(t_dark - s4["t"], 3), 1.4, 0.3), "contrast": 1.08},
                  "events": [s4["t"] + 1.5, t_dark, t_v_end + 0.6]})
    sfx.append({"t": s4["t"] + 0.05, "name": "sub_drop", "db": -6.0, "seed": 47})
    sil.append({"t0": t_v_end, "t1": s2["t"] - 0.1, "floor_db": -48, "release": 0.35, "attack": 0.05})
    # S2 TURN: "But..." on the lifeboat, a verdict ANNOTATION on it flips (swap 0.25 s + 0.2 s pop)
    r2 = s2["words"]
    m2 = media["S2"]
    t_days = words[r2[1]]["e"]
    an = m2["annot"]
    # the annotation confirms (+1..+8 f after its noun ENDS): the name on the subject noun, the spec on the last noun,
    # then the reversal before the promise — each a flip (§10 P1 S2)
    t_on = (_word_t(words, r2, an.get("on_word", ""), "e", default=None) if an.get("on_word") else None) or (t_days - 1.5)
    t_spec = (_word_t(words, r2, an["spec_word"], "e", default=None) if an.get("spec_word") else None)
    t_spec = (t_spec + 3 * F) if t_spec else t_days + 3 * F           # the spec lands before its numbers are said
    flips = [{"t": round(t_spec - s2["t"], 3), "lines": an["lines"]}]
    t_rev = min(s6["t"] - 0.35, t_days + 3 * F) if an.get("spec_word") else min(s6["t"] - 0.5, t_days + 1.0)
    if an.get("flip"):
        flips.append({"t": round(t_rev - s2["t"], 3), "lines": an["flip"]})
    first = an.get("name_lines") or an["lines"]
    shots.append({"slot": "S2", "kind": "kit", "t0": s2["t"], "t1": s6["t"], "events": [t_on + 3 * F, t_spec, t_rev],
                  "scene": _skin_scene(sk, type="still", img="l", images={"l": R.uri(m2["img"], 2000)}, z0=1.0, z1=1.1,
                                       fx=m2.get("fx", 0.5), fy=m2.get("fy", 0.5), credit=m2.get("credit", ""), display="Barlow Condensed",
                                       annot={"x": an["x"], "y": an["y"], "lines": first, "t_on": round(t_on + 3 * F - s2["t"], 3),
                                              "flips": flips if an.get("name_lines") else flips[1:]},
                                       punch=({"t": round(t_on - 0.4 - s2["t"], 3), "z": 1.18} if an.get("on_word") else None), shutter=2)})
    onscreen += first + an["lines"] + an.get("flip", []) + [m2.get("credit", "")]
    # S6 PROMISE MONTAGE: one future-state shot per verb, cut 2 f before each verb; the last verb = the route plate
    r6 = s6["words"]
    verbs = media["S6"]["verbs"]
    vt = [s6["t"]] + [(_word_t(words, r6, v["word"]) or s6["t"]) - 2 * F for v in verbs[1:]]
    t_badge = total - 2.25
    for k, v in enumerate(verbs):
        t0, t1 = vt[k], (vt[k + 1] if k + 1 < len(verbs) else total)
        if v.get("route"):
            moon_e = _word_t(words, r6, v.get("dest", "moon"), "e", default=t1 - 0.5)
            sc = _skin_scene(sk, type="route_badge", plate="#07090C", earth_img="e", moon_img="m", display="Barlow Condensed",
                             images={"e": R.uri(v["earth"], 900), "m": R.uri(v["moon"], 900)},
                             t_route0=0.15, t_route1=round(moon_e + 0.5 - t0, 3), t_pin=round(moon_e + 0.5 + 0.26 - t0, 3),
                             t_pull=round(t_badge - 1.4 - t0, 3), t_badge=round(t_badge - t0, 3), **media["badge"], shutter=2)
            shots.append({"slot": "S6b", "kind": "kit", "t0": t0, "t1": t1, "scene": sc,
                          "events": [t0 + 0.15, moon_e + 0.76, t_badge, t_badge + 0.32]})
            sfx += [{"t": moon_e + 0.76 - 0.07, "name": "stamp_thud", "db": -16.0, "seed": 47},
                    {"t": t_badge, "name": "sub_drop", "db": -8.0, "seed": 48}, {"t": t_badge + 0.12, "name": "paper", "db": -14.0}]
            onscreen += [media["badge"].get("badge_top", ""), media["badge"].get("badge_value", ""), media["badge"].get("badge_label", "")]
        else:
            shots.append({"slot": "S6", "kind": "still" if str(v["src"]).lower().endswith((".jpg", ".png")) else "clip",
                          "src": v["src"], "ss": v.get("ss", 0), "t0": t0, "t1": t1, "fx": {"push": (1.0, 1.08), "contrast": 1.05}})
    mu = media.get("music") or {}
    c1, c2 = mu.get("tense"), mu.get("hope")
    cues.append({"t0": 0.0, "t1": t_v_end + 0.35, "fade_in": 0.01, "fade_out": 0.35, "db": 0.0,
                 **({"path": c1["path"], "ss": c1.get("ss", 0)} if c1 else {"synth": "drone", "root": 41.0})})
    cues.append({"t0": s2["t"] - 0.1, "t1": total, "fade_in": 0.4, "fade_out": 0.8, "db": -1.0,
                 "lowpass": [(t_badge - 0.01, 18000), (t_badge + 0.05, 700), (t_badge + 0.85, 700), (t_badge + 1.3, 18000)],
                 **({"path": c2["path"], "ss": c2.get("ss", 0)} if c2 else {"synth": "pad", "root": 55.0})})
    return {"shots": shots, "sfx": sfx, "cues": cues, "silences": sil, "stepped": None, "posture": "trailer",
            "onscreen": [o for o in onscreen if o]}


# ── P8 DOSSIER REVEAL, long variant (t3_4nes_intro 00:00-00:06 + t4_bradyfilms ruler/ribbon + t5 stat card) ─────────
def build_p8(plan, words, media, total):
    sk = plan.get("skin") or {}
    s1, nm, rl, dc, s4 = (_slot(plan, k) for k in ("S1", "name", "ruler", "doc", "S4"))
    m = media
    r1 = s1["words"]
    fly = words[r1[1]]["e"] + 0.05
    t_name = nm["t"] if nm and nm.get("words") else fly + 0.6
    _aw = (nm or {}).get("at", {}).get("word")
    if nm and nm.get("words") and _aw is not None and words[_aw]["w"].strip(",.;:").lower() not in m["name"].lower().split():
        # s4_intro_a 10-14: the "name" anchor is the slot's first capitalised word; when that is not the subject
        # ("In 1941, German intelligence...") the name types on the slot's first word, right after the fly-out
        t_name = max(fly + 0.6, words[nm["words"][0]]["s"] - 6 * F)
    name_end = t_name + len(m["name"]) / 13
    # t3 flips ~0.8 s after the name + bio land; the voice runs on under the flip (t3_4nes_intro 00:03.6-00:04.6)
    flip = min(name_end + 1.1, (words[nm["words"][1]]["e"] + 0.1) if nm and nm.get("words") else name_end + 1.1)
    rr = rl["words"]
    yr1 = next((j for j in range(rr[0], rr[1] + 1) if re.search(r"\d{4}", words[j]["w"])), rr[0])
    ruler1 = words[yr1]["s"] - 0.25
    ruler0 = min(flip + 0.65, ruler1 - 0.9)
    scroll0 = max(ruler0 + 0.5, ruler1 - 1.3)                # the ruler rests on the first year, then scrubs
    nr_ = nm["words"] if nm and nm.get("words") else rr
    t_tag = _word_t(words, nr_, m.get("ruler_tag", {}).get("word", "dollar")) if m.get("ruler_tag") else None
    t_tag = max(ruler0 + 0.2, t_tag - 0.3) if t_tag else None
    t_steel = _word_t(words, rr, m.get("steel_word", "steel"))
    t_steel = t_steel - 2 * F if t_steel else None
    t_p3 = _word_t(words, rr, (m.get("prop3") or {}).get("word", "-")) if m.get("prop3") else None
    t_p3 = t_p3 - 4 * F if t_p3 else None
    dr = dc["words"]
    t_prop2 = None
    if m.get("prop2") and m["prop2"].get("word"):           # the second real picture ON its noun
        t_prop2 = _word_t(words, dr, m["prop2"]["word"])
        t_prop2 = t_prop2 - 4 * F if t_prop2 else None
    hl0 = (_word_t(words, dr, m["doc"].get("hl_from", "man")) or words[dr[0]]["s"]) - 0.15
    hl1 = _word_t(words, dr, m["doc"].get("hl_to", "disgraced"), "e") or words[dr[1]]["e"]
    if m["doc"].get("highlight") is False:                 # s4_intro_a 10-14: a photo / an article area in the card
        hl0 = hl1 = total + 10.0                           # window is framed, never highlighted (no event either)
    nr = s4["words"]
    jn = next((j for j in range(nr[0], nr[1] + 1) if _num(words[j]["w"])), nr[0])
    t_num = words[jn]["s"] - 0.08
    T = {"rise": 0.13, "fly": round(fly, 3), "name": round(t_name, 3), "flip": round(flip, 3), "ruler0": round(ruler0, 3),
         "ruler1": round(ruler1, 3), "doc": round(dc["t"], 3), "hl0": round(hl0, 3), "hl1": round(hl1, 3), "num": round(t_num, 3),
         "scroll0": round(scroll0, 3), **({"prop2": round(t_prop2, 3)} if t_prop2 else {}),
         **({"steel": round(t_steel, 3)} if t_steel else {}), **({"prop3": round(t_p3, 3)} if t_p3 else {})}
    images = {"p": R.uri(m["print"]["img"], 1400, max_h=1500), "q": R.uri(m["prop"]["img"], 1400), "d": R.uri(m["doc"]["img"], 1400),
              **({"r": R.uri(m["room"]["img"], 1600)} if m["room"].get("img") else {}),   # s4_intro_a: room optional
              **({"l": R.uri(m["prop2"]["img"], 1400)} if m.get("prop2") else {}),
              **({"m": R.uri(m["prop3"]["img"], 1200)} if m.get("prop3") else {})}
    sc = _skin_scene(sk, type="dossier", t=T, images=images, img_print="p", img_prop="q", img_doc="d", img_room="r",
                     plate=m.get("plate", "#E6E2DA"), ink="#16181A", ink_text="#16181A", display="Montserrat", body="Montserrat Book",
                     name=m["name"], bio=m["bio"], year0=m["years"][0], year1=m["years"][1], doc_box=m["doc"]["box"],
                     doc_credit=m["doc"].get("credit", ""), prop_credit=m["prop"].get("credit", ""), number=m["number"],
                     num_label=m["num_label"], num_source=m.get("num_source", ""), highlight="#F2D027", shutter=3,
                     img_prop2="l" if m.get("prop2") else None, prop2_credit=(m.get("prop2") or {}).get("credit", ""),
                     doc_zoom=m["doc"].get("zoom", 1.75), img_prop3="m" if m.get("prop3") else None,
                     # a B&W archive print is never cut out (Robin's no-depth-pop rule): it steps aside, the number
                     # stands beside/behind its right edge and stays readable (a cut-out would sit in front, t3)
                     num_x=m.get("num_x", 0.6), num_print_x=m.get("num_print_x", 0.25), num_print_h=m.get("num_print_h", 0.56),
                     num_label_y=m.get("num_label_y", 0.62), num_size=m.get("num_size", 300),
                     prop3_credit=(m.get("prop3") or {}).get("credit", ""), room_credit=m["room"].get("credit", ""),
                     ruler_tag={"text": m["ruler_tag"]["text"], "t": round(t_tag, 3)} if t_tag else None, label="Barlow Condensed")
    ev = [0.13, 0.75, fly, fly + 0.45, t_name, t_name + len(m["name"]) / 13, flip, flip + 0.5, ruler0, ruler1, dc["t"],
          dc["t"] + 1.6, hl0, hl1, t_num - 0.6, t_num, t_num + 0.3]
    # small steps inside the long phases: bio lines land one by one, the ruler passes its decades, the page settles
    ev += [t_name + len(m["name"]) / 13 - 0.22 - k * 0.23 for k in range(len(m["bio"]))]
    ev += [ruler0 + (ruler1 - ruler0) * k / 3 for k in (1, 2)]
    if t_prop2:
        ev += [t_prop2, t_prop2 + 0.9]
    ev += [x for x in (scroll0, t_tag, t_steel, t_p3, (t_p3 + 0.8) if t_p3 else None) if x]
    ev = [e for e in ev if e < total + 1.0]                # s4_intro_a 10-14: a disabled highlight is no event
    shots = [{"slot": "P8", "kind": "kit", "t0": 0.0, "t1": total, "scene": sc, "events": sorted(ev)}]
    sfx = [{"t": 0.13 + 0.55, "name": "hit", "db": -16.0, "seed": 31},
           {"t": fly + 0.3, "name": "whoosh", "db": -14.0, "align": "peak", "seed": 2},
           {"t": flip + 0.5, "name": "whoosh", "db": -15.0, "align": "peak", "seed": 5},
           {"t": flip + 0.5, "name": "sub_drop", "db": -16.0, "seed": 46},
           {"t": ruler0, "name": "whoosh", "db": -20.0, "align": "peak", "seed": 9},
           {"t": dc["t"] + 0.15, "name": "paper", "db": -16.0},
           {"t": t_num - 0.6 + 0.2, "name": "click", "db": -16.0}]
    if t_prop2:
        sfx.append({"t": t_prop2 + 0.35, "name": "whoosh", "db": -18.0, "align": "peak", "seed": 13})
    sfx += [{"t": t_name + k / 13, "name": "typekey", "db": -22.0, "seed": 21 + k % 5} for k in range(len(m["name"])) if m["name"][k] != " "]
    mu = (m.get("music") or {}).get("pad")
    cues = [{"t0": 0.0, "t1": total, "fade_in": 0.05, "fade_out": 1.2, "db": 0.0,
             **({"path": mu["path"], "ss": mu.get("ss", 0)} if mu else {"synth": "pad", "root": 46.25})}]
    onscreen = [m["name"]] + m["bio"] + [str(m["years"][0]), str(m["years"][1]), m["number"], m["num_label"], m.get("num_source", ""),
                                         m["doc"].get("credit", ""), m["prop"].get("credit", ""), (m.get("prop2") or {}).get("credit", ""),
                                         (m.get("prop3") or {}).get("credit", ""), m["room"].get("credit", ""), (m.get("ruler_tag") or {}).get("text", "")]
    return {"shots": shots, "sfx": sfx, "cues": cues, "silences": [], "stepped": None, "posture": "2.5d",
            "onscreen": [o for o in onscreen if o]}
