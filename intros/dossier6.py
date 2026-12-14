"""intros/dossier6.py — P8 DOSSIER REVEAL, always-moving version (moments/motion 2026-10-14).

Robin on v6_s4_intro_a: "boring, it must be EPIC, constant movement" — the ID print sat on screen for 30 s and the
ruler printed "19411942". This builder keeps build_p8's word-anchored timing (every beat lands where it did) and
re-stages the module as scene type `dossier6` (intros/kit/intros.js):
  * the subject print LEAVES with the lights-off pan (on screen ~0-6 s, was 0-30 s); prop3 flies out after <= 3 s;
  * the camera TRAVELS between documents (room/ruler -> page -> second picture): world-locked layers, asymmetric
    ease peaking ~40 % (EDIT_GRAMMAR §7.3 one-camera scene change), the kit's 3-sub-frame shutter blurs the peak;
  * BURSTS of 3-6 images on key words: a flick of 3 pictures through the travel onto the page, 4-6 full-frame
    images (4 f each, strobe grade) under the scrambling number, hard cut to the lock + flash + hit;
  * every card floats (drift + turn) while it is on screen, the camera pushes + sways the whole time and
    accelerates into the number's hold, so no element is static > 1.5 s (motion6.static_runs is the QC);
  * every label goes through the kit's collision manager (LBL); the ruler's year spacing grows until the key years'
    labels clear each other.
    spec = build(plan, words, media, total)      # same contract as build.build_p8
"""
from __future__ import annotations

from . import build as B
from . import render as R

F = 1 / 30


def _key_word(words, rng, t_min=None):
    """Onset of the slot's first content word (>= 4 letters) — where the camera's travel peaks."""
    for j in range(rng[0], rng[1] + 1):
        w = words[j]["w"].strip(",.;:!?\"'").lower()
        if len(w) >= 4 and (t_min is None or words[j]["s"] >= t_min):
            return words[j]["s"]
    return words[rng[0]]["s"]


PEOPLE = {"agents", "people", "spies", "men", "women", "children", "soldiers", "prisoners", "passengers", "workers",
          "sailors", "officers", "victims", "dead", "survivors", "members", "students", "miners", "crew", "pilots", "lives"}
GONE = {"none", "nobody", "no", "never", "existed", "vanished", "died", "killed", "gone", "disappeared", "lost"}


def _tally(plan, words, m, t_num):
    """A people count (<= 120) gets its FIGURES under the number (Robin 10-14: 'red 2D figures appearing in a stepped
    rhythm'): they land 2-3 per 12-fps step from t_num + 0.55 s; a following 'None of them existed' / 'all died' word
    drains them to hollow outlines, stepped, in reverse."""
    import re
    unit = (m.get("num_label") or "").lower().split()
    n = int(re.sub(r"[^0-9]", "", str(m.get("number") or "")) or 0)
    if not unit or unit[0] not in PEOPLE or not 3 <= n <= 120:
        return None
    t_out = None
    for name in ("end", "S4"):
        sl = B._slot(plan, name)
        if sl and sl.get("words"):
            for j in range(sl["words"][0], sl["words"][1] + 1):
                if words[j]["s"] > t_num + 1.5 and words[j]["w"].strip(",.;:!?\"'").lower() in GONE:
                    t_out = round(words[j]["s"] - 0.05, 3)
                    break
        if t_out:
            break
    per = max(1, round(n / 16))                    # ~16 steps = 1.33 s at 12 fps, whatever the count
    dead = unit[0] in {"dead", "victims", "lives"} or any(w["w"].strip(",.;:!?").lower() in {"die", "died", "dead", "killed"}
                                                         for w in words if t_num - 0.5 <= w["s"] <= t_num + 2.5)
    return {"n": n, "t_in": round(t_num + 0.55, 3), "t_out": t_out, "per_step": per, "fps": 12,
            **({"color": "#D7261E"} if dead else {})}      # deaths are red (Robin: '36 people die' -> red figures)


def build(plan, words, media, total):
    spec = B.build_p8(plan, words, media, total)
    sh = spec["shots"][0]
    sc, T = sh["scene"], dict(sh["scene"]["t"])
    m = media
    sc["type"] = "dossier6"
    flip, doc, num = T["flip"], T["doc"], T["num"]
    T["print_out"] = round(flip + 0.12, 3)
    dc = B._slot(plan, "doc")
    t_doc_key = _key_word(words, dc["words"]) if dc and dc.get("words") else doc
    trav = [{"t0": round(max(T.get("ruler1", flip) + 0.6, t_doc_key - 0.45), 3), "dur": 1.1, "dx": 1920}]
    T["doc"] = round(trav[0]["t0"] + 0.35, 3)           # the page starts unrolling as the camera passes its peak
    if T.get("prop2"):
        trav.append({"t0": round(max(T["prop2"] - 0.35, trav[0]["t0"] + trav[0]["dur"] + 0.4), 3), "dur": 1.0, "dx": 1920})
    if T.get("prop3"):
        T["prop3_out"] = round(min(T["prop3"] + 3.0, trav[0]["t0"] + 0.1), 3)
    imgs = dict(sc["images"])
    bk = []
    for k, p in enumerate((m.get("burst") or [])[:8]):
        imgs[f"b{k}"] = R.uri(p, 1280)
        bk.append(f"b{k}")
    own = [k for k in ("l", "d", "m", "q", "r") if k in imgs]
    flick = bk[:3] if len(bk) >= 5 else []               # the travel's flick only when the number keeps >= 2 new ones
    nb = bk[len(flick):len(flick) + 6]
    nb = (nb + [k for k in own if k not in nb])[:max(5, len(nb))]   # topped up with the intro's own pictures (recap)
    step, b_t1 = 4 * F, num - 0.03
    room = b_t1 - (trav[-1]["t0"] + trav[-1]["dur"] + 0.2)          # never over a travel
    n_num = max(0, min(6, len(nb), int(room / step)))
    bursts = [{"t0": round(b_t1 - n_num * step, 3), "t1": round(b_t1, 3), "imgs": nb[:n_num], "mode": "full"}] if n_num >= 3 else []
    if flick:
        bursts.append({"t0": round(trav[0]["t0"] + 0.18, 3), "t1": round(trav[0]["t0"] + 0.18 + 3 * 3 * F, 3),
                       "imgs": flick, "mode": "flick"})
    sc.update(t=T, trav=trav, bursts=bursts, images=imgs, shutter=3)
    tally = _tally(plan, words, m, num)
    if tally:
        sc["tally"] = tally
    ev = list(sh["events"]) + [T["print_out"], *(tr["t0"] for tr in trav), *(tr["t0"] + tr["dur"] * 0.4 for tr in trav)]
    for b in bursts:
        k = len(b["imgs"])
        ev += [b["t0"] + i * (b["t1"] - b["t0"]) / k for i in range(k)]
    if T.get("prop3_out"):
        ev.append(T["prop3_out"])
    if tally:                                      # the figures land in 12-fps steps; the drain is a second build
        ev += [tally["t_in"] + k * 0.25 for k in range(int(tally["n"] / tally["per_step"] / 3) + 1)]
        ev += [tally["t_out"]] if tally.get("t_out") else []
    sh["events"] = sorted(e for e in ev if e < total + 1.0)
    # boom budget (P8 max 2, law 11): the number's lock takes the flip's sub drop (the print's exit has its whoosh)
    sfx = [e for e in spec["sfx"] if not (e["name"] == "sub_drop" and abs(e["t"] - (flip + 0.5)) < 0.05)]
    spec["sfx"] = sfx
    for tr in trav:
        sfx.append({"t": round(tr["t0"] + tr["dur"] * 0.4, 3), "name": "whoosh", "db": -15.0, "align": "peak", "seed": 17})
    for b in bursts:
        k = len(b["imgs"])
        sfx += [{"t": round(b["t0"] + i * (b["t1"] - b["t0"]) / k, 3), "name": "click", "db": -21.0} for i in range(k)]
    sfx.append({"t": round(num, 3), "name": "hit", "db": -13.0, "seed": 37})
    sfx.append({"t": T["print_out"] + 0.2, "name": "whoosh", "db": -18.0, "align": "peak", "seed": 23})
    if tally:
        steps = (tally["n"] + tally["per_step"] - 1) // tally["per_step"]          # a soft tick per landing step
        sfx += [{"t": round(tally["t_in"] + k / tally["fps"], 3), "name": "typekey", "db": -24.0, "seed": 40 + k % 5} for k in range(steps)]
        if tally.get("t_out"):
            sfx.append({"t": tally["t_out"] + 0.2, "name": "whoosh", "db": -16.0, "align": "peak", "seed": 61})
    spec["dossier6"] = {"tally": tally, "trav": trav, "bursts": [{**b, "n": len(b["imgs"])} for b in bursts],
                        "new_burst_pictures": len(bk), "print_out": T["print_out"]}
    return spec
