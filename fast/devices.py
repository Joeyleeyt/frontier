# -*- coding: utf-8 -*-
"""fast/devices.py — the SURGE (FAST) GLOW devices the first sample missed (fix-graphics, 2026-10-14; bible
frontier_refs/bibles/FAST_STYLE.md §6, §7b, §9).

  post_plan(pl, words, family)   after fast/timeline.plan, before the director's pictures (surge.plan):
      count phrase ("tens of thousands of its chips", "400 launches") -> M1 card montage (law 9, 10-14 cards)
      record reveal with a comparison ("worth more than the entire X") -> SLABS kit (2D clay slabs, A beside the
          tiled block of B, tiny data labels) + TRIPTYCH kit (3 strips of B, from white, leak) + B full frame
      the shots before the hero word -> G-HUD (CV tracking overlay: border, dots, x/y tags, boxes, dashed arcs)
      a name every 8-20 s -> G4 giant-letter flash (1 f, Didone caps 75-100 % H, cropped, over the dimmed plate)
      money flipbook / hook macro of a currency the owned pool has -> src owned:banknotes (identically framed)
  media(items, media)            surge.media_for: the owned frames (warm tunnel open, banknote pool)
  overlay(it, a, j, n)           timeline.render_cuts: G-HUD + G4 drawn over a rendered frame (numpy + PIL)
  banknotes(cur) / build_banknotes(cur)   the owned pool: public-domain note scans, one framing for all
  tunnel_clip()                  the owned GLOW open: a warm textured light tunnel, 8 frames, drawn once
"""
from __future__ import annotations

import json
import math
import random
import re
import time
from pathlib import Path

FPS = 30
FX_V = 1                                   # bump when overlay()/the owned frames change (render part signatures)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OWNED = Path.home() / ".frontier" / "fast_owned"
FONTS = ROOT / "assets" / "fonts"
QUANT = r"(tens|hundreds|thousands|millions|billions|dozens|scores)"
DET = {"its", "their", "his", "her", "the", "these", "those", "our", "your", "of", "new", "different"}
NOT_COUNT = re.compile(r"^(years?|days?|hours?|minutes?|seconds?|weeks?|months?|decades?|times|percent|%|dollars?|"
                       r"euros?|pounds?|yen|bucks|miles?|km|kilometers?|meters?|feet|ft|tons?|tonnes|acres?|degrees?|"
                       r"million|billion|trillion|thousand|hundred)$", re.I)
SENT_ADV = {"today", "now", "then", "and", "but", "so", "in", "yet", "still", "back", "once", "this", "that", "it",
            "the", "a", "an", "by", "for", "at", "on", "after", "before", "when", "since", "even", "only"}


def _tok(w: str) -> str:
    return re.sub(r"['’]s$", "", re.sub(r"^[^\w$€£]+|[^\w%]+$", "", str(w))).lower()


def _ends(w: str) -> bool:
    return bool(re.search(r"[.!?…,;:]['\"”)]*$", str(w)))


def _f(t: float) -> int:
    return int(round(float(t) * FPS))


def _wd(words) -> list:
    out = []
    for k, x in enumerate(words or []):
        if isinstance(x, dict):
            out.append({"w": str(x.get("w") or x.get("word") or ""), "s": float(x["s"]), "e": float(x["e"]), "i": k})
        else:
            out.append({"w": str(x[0]), "s": float(x[1]), "e": float(x[2]), "i": k})
    return out


def _item(f0: int, f1: int, kind: str, **kw) -> dict:
    d = {"f0": int(f0), "f1": int(f1), "kind": kind, "device": "", "noun": "", "query": "", "src": "footage",
         "treatment": {"move": "static"}, "transition": "cut", "sfx": [], "caption_mute": False, "reveal": False}
    d.update(kw)
    return d


def _plain(it: dict) -> bool:
    """a rhythm shot another device may take over (never a reveal, hook, breath, hold, burst or kit)"""
    return it["kind"] == "body" and it.get("device") in ("", "insert") and not str(it.get("src")).startswith(
        ("kit:", "owned:")) and it.get("src") not in ("canvas", "fx", "composite")


def _carve(items: list, a: int, b: int, min_left: int = 4):
    """[a, b) freed of plain rhythm shots -> (index to insert at, a, b) or None. A shot cut to < min_left frames
    is swallowed (the span grows to its edge); any other kind of item inside the span refuses."""
    over = [k for k, it in enumerate(items) if it["f0"] < b and it["f1"] > a]
    if not over or not all(_plain(items[k]) for k in over):
        return None
    first, last = items[over[0]], items[over[-1]]
    if 0 < a - first["f0"] < min_left:
        a = first["f0"]
    if 0 < last["f1"] - b < min_left:
        b = last["f1"]
    keep = []
    for k in over:
        it = items[k]
        if it["f0"] < a:
            keep.append(dict(it, f1=a))
        if it["f1"] > b:
            keep.append(dict(it, f0=b))
    at = over[0]
    del items[over[0]:over[-1] + 1]
    for it in reversed(keep):
        items.insert(at, it)
    at = next((k for k, it in enumerate(items) if it["f0"] >= b), len(items))
    return at, a, b


def _near_device(items: list, f: int, gap: int, dev: str = "") -> bool:
    """a burst / kit device already within `gap` frames (bible: max 1 device per ~4 s; the same one never within 20 s)"""
    for it in items:
        is_dev = it["kind"] == "burst" or str(it.get("src")).startswith("kit:") or it.get("device") == "scale"
        if it["kind"] == "hook" or not is_dev:
            continue
        g = 20 * FPS if dev and it.get("device") == dev else gap
        if abs(it["f0"] - f) < g:
            return True
    return False


# ── M1: a count phrase becomes a card montage of 10-14 instances (law 9, §6 "a count or every X") ──────────────────
def count_phrases(words) -> list:
    """[(i0, i1, noun)] word spans of counts: "tens of thousands of its chips", "hundreds of engineers",
    "12,000 employees" (a number >= 10 + a plural noun; never money, time, size or a bare unit)"""
    W_ = _wd(words)
    toks = [_tok(x["w"]) for x in W_]
    out, k = [], 0
    while k < len(toks):
        i, j = k, None
        if re.fullmatch(QUANT, toks[k]) and k + 1 < len(toks) and toks[k + 1] == "of" and \
                not (k and toks[k - 1] in ("of", "the")):
            j = k + 1
            while j + 2 < len(toks) and re.fullmatch(QUANT, toks[j + 1]) and toks[j + 2] == "of" and \
                    not _ends(W_[j]["w"]):
                j += 2
            j += 1
        elif re.fullmatch(r"\d{2,3}(,\d{3})*|\d{4,}", toks[k]) and not W_[k]["w"].lstrip().startswith(("$", "€", "£")) \
                and not re.fullmatch(r"1[5-9]\d\d|20\d\d", toks[k]) and not _ends(W_[k]["w"]):
            j = k + 1
            if j < len(toks) and toks[j] in ("more", "new", "different", "other"):
                j += 1
        if j is None:
            k += 1
            continue
        noun_at = None
        m = j
        while m < len(toks) and m < j + 4:
            t = toks[m]
            if t in DET and noun_at is None:
                m += 1
                continue
            if NOT_COUNT.match(t) or not re.fullmatch(r"[a-zà-ž'-]{3,}", t):
                break
            noun_at = m                            # modifiers, then the plural head ("video games", "chips")
            if _ends(W_[m]["w"]) or t.endswith("s") or not (
                    m + 1 < len(toks) and toks[m + 1] not in DET and re.fullmatch(r"[a-z'-]{3,}", toks[m + 1] or "")):
                break
            m += 1
        if noun_at is not None and toks[noun_at].endswith("s") and not NOT_COUNT.match(toks[noun_at]):
            out.append((i, noun_at, re.sub(r"[^\w'-]+$", "", W_[noun_at]["w"])))
            k = noun_at + 1
        else:
            k += 1
    return out


def _count_montages(items: list, words: list, family: str, rng, log=print) -> int:
    n = 0
    W_ = _wd(words)
    for i0, i1, noun in count_phrases(W_):
        a = _f(W_[i0]["s"]) - 3
        end_word = i1
        while end_word + 1 < len(W_) and not _ends(W_[end_word]["w"]) and end_word < i1 + 2:
            end_word += 1
        b = _f(W_[end_word]["e"])
        L = max(24, min(44, b - a))
        if _near_device(items, a, 4 * FPS, "card_montage"):
            log(f"SURGE devices: count '{noun}' at {W_[i0]['s']:.1f} s — a device is within 4 s, no montage")
            continue
        got = _carve(items, a, a + L)
        if got is None:
            log(f"SURGE devices: count '{noun}' at {W_[i0]['s']:.1f} s — the span holds a reveal/hold, no montage")
            continue
        at, a, b = got
        L = b - a                                  # 10-14 cards (law 9), 2-4 f each (t1 [3,2,3,4,2]; PAPER 3-4 f)
        k = max(8, min(14, round(L / (3.1 if family == "glow" else 3.6))))
        fr = [L // k] * k
        for x in rng.sample(range(k), L - sum(fr)):
            fr[x] += 1
        for _ in range(k):                         # an uneven hand-made cadence, same total
            p, q = rng.randrange(k), rng.randrange(k)
            if fr[p] > 2 and fr[q] < 4 and p != q:
                fr[p] -= 1
                fr[q] += 1
        items.insert(at, _item(a, b, "burst", device="card_montage", frames=fr, n=len(fr), noun=noun, src="still",
                               query=f"{noun}, a different one in each picture", word_i=i0, count=True,
                               treatment={"move": "static", "step_fps": 10 if family == "glow" else 12}))
        n += 1
        log(f"SURGE devices: count '{' '.join(x['w'] for x in W_[i0:i1 + 1])}' -> card montage {b - a} f, "
            f"{len(fr)} cards")
    return n


# ── G3: a pointing line -> strobe to black over macros (t1 5.10-5.60 "into this" chip strobe) ─────────────────────
G3_PATTERN = [1, 3, 1, 1, 3, 5, 1]          # image / black runs (bible §7b G3), the caption glows alone on the blacks


def _colon_strobes(items: list, words: list, family: str, log=print) -> int:
    """the noun a mid-sentence colon points at ("one bet: chips for video games") gets G3; it is punctuation (§7b),
    not a §9 device, so it keeps 1.5 s from any other burst/device instead of 4 s; reveals keep their own cut"""
    if family != "glow":
        return 0
    W_ = _wd(words)
    hook_end = max([it["f1"] for it in items if it["kind"] == "hook"] or [0])
    revealed = {it.get("word_i") for it in items if it.get("reveal")}
    n = 0
    for k in range(len(W_) - 1):
        if not W_[k]["w"].rstrip().endswith(":") or k + 1 in revealed:
            continue
        a = _f(W_[k + 1]["s"]) - 3
        if a < hook_end + FPS or _near_device(items, a, int(1.5 * FPS)):
            continue
        b = a + sum(G3_PATTERN)
        got = _carve(items, a, b, min_left=3)
        if got is None:
            continue
        at, a, b = got
        fr, left = [], b - a
        for m in G3_PATTERN:
            if left <= 0:
                break
            fr.append(min(m, left))
            left -= fr[-1]
        if left:
            fr[-1] += left
        e = k + 1
        while e < len(W_) - 1 and e < k + 4 and not _ends(W_[e]["w"]):
            e += 1
        noun = " ".join(re.sub(r"[^\w'$%-]+$", "", x["w"]) for x in W_[k + 1:e + 1])
        black = [j % 2 == 1 for j in range(len(fr))]
        sfx = []
        f = a
        for m, blk in zip(fr, black):
            if not blk:
                sfx.append({"t": round(f / FPS, 3), "kind": "tick"})
            f += m
        items.insert(at, _item(a, b, "burst", device="g3_strobe", frames=fr, n=(len(fr) + 1) // 2, black=black,
                               noun=noun, src="still", query=f"{noun}, macro close-up", word_i=k + 1, sfx=sfx,
                               treatment={"move": "static"}))
        n += 1
        log(f"SURGE devices: pointing line '{W_[k]['w']} {noun}' -> G3 strobe {b - a} f")
    return n


# ── G-SLABS + G-TRIPTYCH: a record line becomes "size made physical" (t1 53.2-56.3 s; §6 hard number / record) ────
def compare_of(words, i: int) -> dict:
    """the comparison a record reveal makes: {"a": subject, "b": what it beats, "b_i": word index} from the
    sentence around word i ("Today Nvidia is worth more than the entire German stock market." -> Nvidia /
    German stock market); {"mode": "tower"} when the line compares nothing"""
    W_ = _wd(words)
    s0 = i
    while s0 > 0 and not re.search(r"[.!?…]['\"”)]*$", W_[s0 - 1]["w"]):
        s0 -= 1
    s1 = i
    while s1 < len(W_) - 1 and not re.search(r"[.!?…]['\"”)]*$", W_[s1]["w"]):
        s1 += 1
    th = next((k for k in range(i, s1 + 1) if _tok(W_[k]["w"]) in ("than", "as")), None)
    a_run, k = [], s0
    while k < i:
        w = W_[k]["w"].strip("\"“”'(")
        cap = w[:1].isupper() and not (k == s0 and _tok(w) in SENT_ADV)
        if cap:
            a_run.append(re.sub(r"[^\w'&.-]+$", "", w).rstrip(".,;:!?…"))
        elif a_run:
            break
        k += 1
    if th is None:
        return {"mode": "tower", "a": " ".join(a_run)}
    b, b_i = [], None
    for k in range(th + 1, s1 + 1):
        t = _tok(W_[k]["w"])
        if not b and t in ("the", "a", "an", "entire", "whole", "all", "of", "combined", "every", "total"):
            continue
        b_i = k if b_i is None else b_i
        b.append(re.sub(r"[^\w'&.-]+$", "", W_[k]["w"]).rstrip(".,;:!?…"))
        if _ends(W_[k]["w"]) or len(b) >= 5:
            break
    if not b:
        return {"mode": "tower", "a": " ".join(a_run)}
    return {"mode": "compare", "a": " ".join(a_run), "b": " ".join(b), "b_i": b_i}


def _scale_split(items: list, words: list, family: str, log=print) -> int:
    """the record reveal ("device": "scale", one 1.3-2 s footage push until now) -> slabs kit + triptych + B"""
    if family != "glow":
        return 0
    W_ = _wd(words)
    n = 0
    for k in [k for k, it in enumerate(items) if it.get("device") == "scale"][::-1]:
        it = items[k]
        L = it["f1"] - it["f0"]
        cmp_ = compare_of(W_, int(it.get("word_i", 0)))
        if L < 30:
            continue
        b_f = _f(W_[cmp_["b_i"]]["s"]) - 3 if cmp_.get("b_i") is not None else it["f0"] + int(L * 0.5)
        tri = 8 if L >= 18 + 8 + 10 else 0
        la = max(18, min(b_f - it["f0"], L - tri - 10, 36))
        a = dict(it, f1=it["f0"] + la, device="scale_slabs", src="kit:scale_slabs", slabs=cmp_,
                 treatment={"move": "static", "step_fps": 10}, caption_mute=False)
        out = [a]
        f = a["f1"]
        noun = cmp_.get("b") or it.get("noun") or ""
        if tri:
            out.append(_item(f, f + tri, "burst", device="triptych", frames=[2, 2, 4], n=3, noun=noun, src="still",
                             query=f"{noun}, a different view in each picture", word_i=cmp_.get("b_i"),
                             treatment={"move": "static", "step_fps": 10}, **({"class": it["class"]}
                                                                             if it.get("class") else {})))
            f += tri
        out.append(_item(f, it["f1"], "body", noun=it.get("noun") or noun, query=it.get("query") or "",
                         word_i=it.get("word_i"), treatment={"move": "push", "rate": 2.5},
                         **({"entity": it["entity"]} if it.get("entity") else {})))
        items[k:k + 1] = out
        n += 1
        log(f"SURGE devices: record at {it['f0'] / FPS:.1f} s -> slabs {la} f ({cmp_.get('mode')}: "
            f"{cmp_.get('a') or '-'} vs {cmp_.get('b') or '-'}) + triptych {tri} f + full frame "
            f"{it['f1'] - f} f")
    return n


# ── G-HUD lead-in, G4 giant letters, owned banknotes: marks on the cut list ─────────────────────────────────────────
def _hud_leadin(items: list, max_f: int = 54, max_n: int = 2) -> int:
    """t1 6.67-8.07 s: two drone/launch shots under a CV-tracking HUD lead into the comet + hero word, so its red
    box and x/y tag continue a language already on screen (alone they read as a debug overlay)"""
    h = next((k for k, it in enumerate(items) if it.get("device") == "hero_word"), None)
    if h is None:
        return 0
    got, k = 0, h - 1
    while k >= 0 and items[k]["kind"] == "breath" and h - k <= 2:   # final 10-14: the reveal pause's black breath
        h, k = h - 1, k - 1                                         # frame sits before the hero -> look past it
    while k >= 0 and h - k <= max_n and _plain(items[k]) and got + items[k]["f1"] - items[k]["f0"] <= max_f:
        items[k]["overlay"] = dict(items[k].get("overlay") or {}, hud=1000 + k, fx_v=FX_V)
        got += items[k]["f1"] - items[k]["f0"]
        k -= 1
    return got


def _giant_marks(items: list, words: list, gap_s: float = 8.0) -> list:
    """G4: 1 frame of a name's first letters (Didone caps 75-100 % H, cropped by the frame, glow) over its dimmed
    picture, 0-0.4 s before the name is said; one per ~8-20 s (t1 9.2 / 26.9 / 29.0 / 32.9 s), never in the hook"""
    W_ = _wd(words)
    taken = [it["f0"] for it in items if it.get("device") == "hero_word"]
    shown = {_tok(w) for it in items if it.get("device") == "hero_word" for w in str(it.get("noun") or "").split()}
    hook_end = max([it["f1"] for it in items if it["kind"] == "hook"] or [0])
    cands = []
    for it in items:
        if it["kind"] not in ("body", "reveal", "hold") or it["f0"] < hook_end + 2 * FPS or \
                str(it.get("src")).startswith(("kit:", "owned:")) or it.get("src") in ("canvas", "fx", "composite"):
            continue
        name = str(it.get("entity") or (it.get("noun") if it.get("rkind") == "name" else "") or "").strip()
        first = next((_tok(x) for x in name.split() if _tok(x) not in SENT_ADV), "")    # "Today Nvidia" -> nvidia
        if len(first) < 2 or it.get("rkind") in ("money", "count", "era") or first in shown:
            continue                               # the hero word already showed this name as giant type
        t0 = it["f0"] / FPS
        w = next((x for x in W_ if t0 - 0.05 <= x["s"] <= t0 + 0.45 and _tok(x["w"]).startswith(first[:4])), None)
        if w is None or not w["w"].strip("\"“'(")[:1].isupper():
            continue
        cands.append((0 if it.get("rkind") == "name" else 1, it["f0"], it, w["w"]))
    out, names = [], set()
    for _, f0, it, word in sorted(cands, key=lambda c: (c[0], c[1])):
        if items[-1]["f1"] - f0 < 1.0 * FPS or any(abs(f0 - f) < gap_s * FPS for f in taken) or _tok(word) in names:
            continue                               # one flash per name (t2's "BlackRock" x3 would read as a logo)
        names.add(_tok(word))
        core = re.sub(r"[^A-Za-zÀ-ž]", "", word)
        letters = (core[:2] if len(core) >= 4 else core[:1]).upper()
        it["overlay"] = dict(it.get("overlay") or {}, giant=letters, fx_v=FX_V)
        taken.append(f0)
        out.append((round(f0 / FPS, 2), letters))
    return out


def _currency_of(text: str) -> str:
    for pat, cur in ((r"\$|\bdollars?\b|\bUSD\b", "usd"), (r"€|\beuros?\b", "eur"), (r"£|\bpounds?\b", "gbp"),
                     (r"\bKč\b|\bkorun", "czk"), (r"\bzł\b|\bzłot|\bzlot", "pln")):
        if re.search(pat, str(text), re.I):
            return cur
    return ""


def _owned_money(items: list, words: list, log=print) -> int:
    """M4: a money flipbook (and the hook's banknote macro) = identically framed notes of the figure's currency
    from the owned pool, not mixed stock (hands, piles, a businessman) — t2 2.10 s: 12 notes, one framing"""
    W_ = _wd(words)
    hook_end = max([it["f1"] for it in items if it["kind"] == "hook"] or [0])
    hook_text = " ".join(x["w"] for x in W_ if x["s"] < hook_end / FPS)
    n, taken = 0, {}
    for it in sorted([it for it in items if it.get("device") in ("flipbook", "money_macro")],
                     key=lambda it: (it.get("device") != "money_macro", it["f0"])):
        said = " ".join(x["w"] for x in W_ if it["f0"] / FPS - 0.2 <= x["s"] < it["f1"] / FPS + 0.3)
        cur = _currency_of(f"{it.get('noun', '')} {it.get('query', '')} {said}") or \
            (_currency_of(hook_text) if it["kind"] == "hook" else "")
        pool = banknotes(cur, build=True, log=log) if cur else []
        free = len(pool) - taken.get(cur, 0)
        fr = list(it.get("frames") or [it["f1"] - it["f0"]])
        if it.get("device") == "money_macro" and len(fr) <= 1:
            if free < 4:                           # keep enough notes for the flipbook after it
                continue
            taken[cur] = taken.get(cur, 0) + 1
        else:
            if free < 3:                           # law 10: 3-12 notes; fewer = the supply's stock stays
                continue
            if free < len(fr):                     # fewer notes than images: 3 f a note, the rest to a neighbour
                k = items.index(it)
                keep = 3 * free
                spare = it["f1"] - it["f0"] - keep
                nxt = items[k + 1] if k + 1 < len(items) else None
                prv = items[k - 1] if k else None
                if spare >= 8:                     # a rhythm shot of its own (the director's noun fills it)
                    it["f1"] -= spare
                    items.insert(k + 1, _item(it["f1"], it["f1"] + spare, "body", noun=it.get("noun") or "",
                                              treatment={"move": "push", "rate": 2.5}))
                elif nxt is not None and _plain(nxt):
                    it["f1"] -= spare
                    nxt["f0"] = it["f1"]
                elif prv is not None and _plain(prv):
                    it["f0"] += spare
                    prv["f1"] = it["f0"]
                else:
                    keep = it["f1"] - it["f0"]
                fr = [3] * free
                fr[-1] += keep - 3 * free
                it["frames"], it["n"] = fr, len(fr)
            taken[cur] = taken.get(cur, 0) + len(fr)
        it.update(src="owned:banknotes", currency=cur, needs_media=False)
        n += 1
    return n


def post_plan(pl: dict, words, family: str = "glow", log=print) -> dict:
    """the devices above on fast/timeline.plan's cut list (in place); ids, times, sfx and the caption plan redone"""
    items = pl["items"]
    rng = random.Random(int(pl.get("knobs", {}).get("seed") or 7) + 31)
    # fix-v4 10-14 (review-v3): under CLARITY no G3 colon strobe (1-f pictures between blacks: "the one confusing
    # flicker in the body"), no G4 giant initials (1-f 'TS' / 'JE' over a face read as glitches / white flashes) and
    # no G-HUD lead-in ('x: 999 y: 43' boxes over a tea cup before the name: "I don't know what is on screen")
    clear = (pl.get("knobs") or {}).get("clarity", True) is not False
    rep = {"montages": _count_montages(items, words, family, rng, log), "scale": _scale_split(items, words, family, log),
           "g3": 0 if clear else _colon_strobes(items, words, family, log)}
    if family == "glow":
        rep["hud_f"] = 0 if clear else _hud_leadin(items)   # fix-v4: the CV-tracking HUD on an unrelated picture
        rep["giant"] = [] if clear else _giant_marks(items, words)
    rep["banknotes"] = _owned_money(items, words, log)
    for a, b in zip(items, items[1:]):
        if a["f1"] != b["f0"]:
            raise RuntimeError(f"fast.devices: gap/overlap at frame {a['f1']} vs {b['f0']}")
    for k, it in enumerate(items):
        it["id"] = f"c{k:04d}"
        it["t0"], it["t1"] = round(it["f0"] / FPS, 3), round(it["f1"] / FPS, 3)
        it["desc"] = it.get("query") or it.get("desc") or ""
    pl["sfx"] = sorted((dict(s, item=it["id"]) for it in items for s in it.get("sfx") or []), key=lambda s: s["t"])
    try:
        from fast import timeline as T
        pl["caption"] = T.caption_plan(pl)
    except Exception:                                          # noqa: BLE001 - surge.plan writes it again anyway
        pass
    pl["devices"] = rep
    log(f"SURGE devices: {rep}")
    return pl


# ── drawing over rendered frames (timeline.render_cuts calls overlay() on items that carry "overlay") ─────────────
_FONT = {}


def _font(name: str, size: int, var: str = ""):
    from PIL import ImageFont
    key = (name, size, var)
    if key not in _FONT:
        f = ImageFont.truetype(str(FONTS / name), max(6, int(size)))
        if var:
            try:
                f.set_variation_by_name(var)
            except Exception:                                  # noqa: BLE001 - a static face: as it is
                pass
        _FONT[key] = f
    return _FONT[key]


def _points(a, n: int, seed: int) -> list:
    """tracking points on the picture's own corners (cv2 Shi-Tomasi; seeded scatter when cv2 is missing)"""
    import numpy as np
    h, w = a.shape[:2]
    try:
        import cv2
        k = 480.0 / w
        g = cv2.cvtColor(cv2.resize(a, (480, int(round(h * k)))), cv2.COLOR_RGB2GRAY)
        pts = cv2.goodFeaturesToTrack(g, maxCorners=n, qualityLevel=0.04, minDistance=34)
        if pts is not None and len(pts) >= 4:
            return [(float(x) / k, float(y) / k) for x, y in pts.reshape(-1, 2)]
    except Exception:                                          # noqa: BLE001
        pass
    r = random.Random(seed)
    return [(r.uniform(0.05, 0.95) * w, r.uniform(0.05, 0.95) * h) for _ in range(n)]


def _hud(a, seed: int, j: int):
    """G-HUD (t1 6.67-8.07 s): 2 px rose-red frame border, dashed white orbit arcs with arrowheads, green dots
    on the picture's corners with white mono 'x: 1146  y: 1178' tags (720p coordinates), small red boxes that
    jump every 2 f, one long box to the frame edge; exposure flicker +-8 % every 2 f"""
    import numpy as np
    from PIL import Image, ImageDraw
    h, w = a.shape[:2]
    s = w / 1920.0
    step = j // 2
    r = random.Random(seed * 7919 + step)
    base = (a.astype(np.float32) * (1.0 + (0.07 if step % 2 else -0.04))).clip(0, 255).astype(np.uint8)
    im = Image.fromarray(base).convert("RGBA")
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    red, white, green = (214, 86, 100, 255), (246, 246, 246, 225), (43, 214, 74, 255)
    lw = max(1, round(2 * s))
    d.rectangle([round(3 * s), round(3 * s), w - 1 - round(3 * s), h - 1 - round(3 * s)], outline=red, width=lw)
    rr = random.Random(seed)                                   # the orbit arcs stay put, turning 1.5 deg a step
    for k in range(3):
        cx, cy = w * rr.uniform(0.42, 0.58), h * rr.uniform(0.42, 0.6)
        rx, ry = w * rr.uniform(0.2, 0.46), h * rr.uniform(0.18, 0.44)
        rot = math.radians(rr.uniform(-25, 25) + 1.5 * step)
        on, off = rr.uniform(20, 26) * s, rr.uniform(11, 15) * s      # t1: ~22 px dashes, ~13 px gaps @1080
        pts = []
        for t in range(0, 361):
            u = math.radians(t)
            x, y = rx * math.cos(u), ry * math.sin(u)
            pts.append((cx + x * math.cos(rot) - y * math.sin(rot), cy + x * math.sin(rot) + y * math.cos(rot)))
        acc, gap0 = 0.0, rr.uniform(0, 30) * s
        for q in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[q], pts[q + 1]
            seg = math.hypot(x1 - x0, y1 - y0)
            if (acc + gap0) % (on + off) < on:
                d.line([pts[q], pts[q + 1]], fill=white, width=lw)
            acc += seg
        pts = pts[::2]
        for q in (rr.randrange(0, 170), rr.randrange(0, 170)):     # arrowheads riding the arc
            (x0, y0), (x1, y1) = pts[q], pts[q + 1]
            ang = math.atan2(y1 - y0, x1 - x0)
            for sgn in (-1, 1):
                d.line([(x1, y1), (x1 - 22 * s * math.cos(ang + sgn * 0.5), y1 - 22 * s * math.sin(ang + sgn * 0.5))],
                       fill=white, width=lw)
    font = _font("ShareTechMono.ttf", 32 * s)
    pts = _points(a, 16, seed + step)
    r.shuffle(pts)
    for k, (x, y) in enumerate(pts[:14]):
        x += r.uniform(-3, 3) * s
        y += r.uniform(-3, 3) * s
        rad = 6 * s
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=green)
        d.text((x - 8 * s, y - 44 * s), f"x: {int(x / s / 1.5)}  y: {int(y / s / 1.5)}", font=font, fill=white)
        if k % 5 in (1, 3):
            b = r.uniform(30, 56) * s
            d.rectangle([x - b / 2, y - b / 2, x + b / 2, y + b / 2], outline=red, width=lw)
        if k == 0:                                             # one long box from a point to the frame edge
            d.rectangle([x, y, w - round(6 * s), min(h - round(6 * s), y + h * r.uniform(0.25, 0.6))],
                        outline=red, width=lw)
    return np.asarray(Image.alpha_composite(im, lay).convert("RGB"))


def _giant(a, letters: str, seed: int = 0):
    """G4 (t1 f277 "M", f807 "MA", f869 "AS"): white Didone caps (Playfair Display Black) at ~80 % H, cropped by a
    frame edge, glowing, over the plate dimmed ~55 % and softened — one frame"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    h, w = a.shape[:2]
    r = random.Random(seed)
    plate = Image.fromarray((a.astype(np.float32) * 0.45).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3 * w / 1920))
    font = _font("PlayfairDisplay.ttf", int(h * 0.80 / 0.708), "Black")
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    x0, y0, x1, y1 = d.textbbox((0, 0), letters, font=font)
    tw, th = x1 - x0, y1 - y0
    top = h * r.uniform(0.1, 0.24)
    if tw < w * 0.75:                                          # 1-2 letters: one of them runs off an edge
        left = r.choice((-0.22 * tw, w - 0.78 * tw)) if len(letters) > 1 else r.choice((-0.18 * tw, w * 0.5 - tw / 2))
    else:
        left = (w - tw) / 2 + r.uniform(-0.12, 0.12) * w
    d.text((left - x0, top - y0), letters, font=font, fill=255)
    out = np.asarray(plate).astype(np.float32)
    mk = np.asarray(m).astype(np.float32) / 255.0
    for rad, k in ((18, 0.55), (70, 0.32)):
        g = np.asarray(m.filter(ImageFilter.GaussianBlur(rad * w / 1920))).astype(np.float32) / 255.0
        out += 255.0 * k * g[..., None]
    out = out * (1 - 0.9 * mk[..., None]) + 252.0 * 0.9 * mk[..., None]
    return out.clip(0, 255).astype(np.uint8)


def overlay(it: dict, a, j: int, n: int):
    """the per-frame drawing an item asks for (render_cuts, after its transition): HUD on every frame, G4 on its
    first one"""
    ov = it.get("overlay") or {}
    try:
        if ov.get("hud") is not None:
            a = _hud(a, int(ov["hud"]), j)
        if ov.get("giant") and j == 0:
            a = _giant(a, str(ov["giant"]), int(it.get("f0", 0)))
    except Exception as e:                                     # noqa: BLE001 - a missing font never stops a film
        print(f"SURGE devices: overlay skipped on {it.get('id')} — {type(e).__name__}: {str(e)[:120]}")
    return a


# ── owned frames: the warm tunnel open (GLOW f0-1) ───────────────────────────────────────────────────────────────
def _vnoise(shape, cells: tuple, rng, wrap_x: bool = True):
    """value noise: a random grid of cells (cy, cx) bilinearly upsampled to shape, wrapping in x"""
    import numpy as np
    h, w = shape
    cy, cx = cells
    g = rng.random((cy + 1, cx + 1)).astype(np.float32)
    if wrap_x:                                                 # periodic both ways: the tunnel maps angle and
        g[:, -1] = g[:, 0]                                     # depth with a modulo, no seam ring at the core
        g[-1, :] = g[0, :]
    ys, xs = np.linspace(0, cy, h, dtype=np.float32), np.linspace(0, cx, w, dtype=np.float32)
    y0, x0 = np.minimum(ys.astype(int), cy - 1), np.minimum(xs.astype(int), cx - 1)
    fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    a, b = g[y0][:, x0], g[y0][:, x0 + 1]
    c, d = g[y0 + 1][:, x0], g[y0 + 1][:, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


FIRE = ((0.0, (22, 6, 8)), (0.28, (96, 24, 12)), (0.5, (186, 74, 22)), (0.7, (238, 148, 52)),
        (0.86, (255, 206, 128)), (1.0, (255, 244, 222)))


def tunnel_frames(w: int = 1920, h: int = 1080, n: int = 8, seed: int = 5) -> list:
    """t1 f0-1: a warm textured light tunnel — 6 curved sheets spiralling into a white-hot core, fire streaks
    flying outward, dark maroon seams with a metal rim, grain; one forward step per frame"""
    import numpy as np
    rng = np.random.default_rng(seed)
    U, V = 2048, 1024
    tex = sum(wt * _vnoise((V, U), c, rng) for wt, c in ((0.5, (6, 48)), (0.3, (12, 96)), (0.2, (24, 192))))
    broad = _vnoise((V, U), (3, 8), rng)
    tex = (0.65 * tex + 0.35 * broad)
    tex = (tex - tex.min()) / (tex.max() - tex.min() + 1e-6)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.54
    dx, dy = (xx - cx) / (0.5 * math.hypot(w, h)), (yy - cy) / (0.5 * math.hypot(w, h))
    r = np.sqrt(dx * dx + dy * dy) + 1e-4
    th = np.arctan2(dy, dx)
    xs, cs = np.array([p for p, _ in FIRE], np.float32), np.array([c for _, c in FIRE], np.float32)
    out = []
    for t in range(n):
        thp = th + 0.55 * np.log(r) + 0.05 * t
        frac = np.mod(5 * thp / (2 * np.pi), 1.0)
        shade = 0.5 + 0.5 * np.sin(frac * np.pi) ** 0.7
        rim = np.exp(-((frac - 0.07) / 0.025) ** 2)
        seam = np.clip(np.minimum(frac, 1 - frac) / 0.05, 0, 1) ** 1.5
        u = (np.mod(thp / (2 * np.pi), 1.0) * (U - 1)).astype(np.int32)
        v = (np.mod(-np.log(r) * 0.42 + 0.06 * t, 1.0) * (V - 1)).astype(np.int32)
        tx = tex[v, u]
        radial = np.clip(1.25 - 1.3 * r, 0.08, 1.0) ** 1.3
        core = 1.15 * np.exp(-(r / 0.11) ** 2)
        I = ((0.38 + 0.62 * tx) * shade * radial * (0.25 + 0.75 * seam) + 0.32 * rim * radial + core)
        I = np.clip(I, 0, 1)
        rgb = np.stack([np.interp(I, xs, cs[:, k]) for k in range(3)], axis=-1)
        rgb += rng.normal(0, 5.0, rgb.shape[:2])[..., None]
        out.append(np.clip(rgb, 0, 255).astype(np.uint8))
    return out


def tunnel_clip(w: int = 1920, h: int = 1080) -> Path:
    """the owned GLOW open as an 8-frame 30 fps clip (BT.709), drawn once"""
    import subprocess
    OWNED.mkdir(parents=True, exist_ok=True)
    p = OWNED / f"tunnel_v{FX_V}_{w}.mp4"
    if p.exists() and p.stat().st_size > 20_000:
        return p
    fr = tunnel_frames(w, h)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-crf", "14", "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-color_range", "tv", str(p) + ".part.mp4"]
    proc = subprocess.run(cmd, input=b"".join(a.tobytes() for a in fr), capture_output=True, timeout=300)
    if proc.returncode:
        raise RuntimeError(f"tunnel clip: ffmpeg {proc.stderr[-300:]!r}")
    Path(str(p) + ".part.mp4").replace(p)
    return p


# ── owned banknote pool: public-domain note scans, every note in ONE framing (t2 2.10 s flipbook) ──────────────────
NOTES = {   # currency -> Wikipedia articles whose lead/gallery images are the note scans (free licences only)
    "usd": ["United States one-dollar bill", "United States five-dollar bill", "United States ten-dollar bill",
            "United States twenty-dollar bill", "United States fifty-dollar bill", "United States one hundred-dollar bill"],
}
_SIDE = (("obverse", r"obverse|front|face"), ("reverse", r"reverse|back"))


def _note_box(im):
    """the note's own rectangle inside a scan (white / grey / transparent margins cut away)"""
    import numpy as np
    a = np.asarray(im.convert("RGBA")).astype(np.int16)
    al = a[..., 3]
    rgb = a[..., :3]
    if (al < 250).mean() > 0.02:
        mask = al > 200
    else:
        edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        ref = np.median(edge, axis=0)
        mask = np.abs(rgb - ref).max(axis=2) > 28
    rows, cols = np.where(mask.mean(axis=1) > 0.05)[0], np.where(mask.mean(axis=0) > 0.05)[0]
    if len(rows) < 10 or len(cols) < 10:
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def _frame_note(src: Path, dest: Path, macro: bool = False) -> bool:
    """the note filling a 1920x1080 frame at 1.06 x its height, centred (macro: the portrait 1.7 x tighter)"""
    from PIL import Image
    im = Image.open(src)
    box = _note_box(im)
    if not box:
        return False
    x0, y0, x1, y1 = box
    asp = (x1 - x0) / max(1, (y1 - y0))
    if not 2.0 <= asp <= 2.8:
        return False
    bg = Image.new("RGB", im.size, (235, 233, 222))
    bg.paste(im.convert("RGBA"), (0, 0), im.convert("RGBA"))
    note = bg.crop(box)
    k = (1080 * (1.06 if not macro else 1.8)) / note.height
    note = note.resize((max(1920, round(note.width * k)), round(note.height * k)), Image.LANCZOS)
    cx = note.width / 2 + (0 if not macro else -0.04 * note.width)
    left = int(max(0, min(note.width - 1920, cx - 960)))
    top = int((note.height - 1080) / 2)
    note.crop((left, top, left + 1920, top + 1080)).save(dest, quality=93)
    return True


def banknotes(cur: str, build: bool = False, log=print) -> list:
    """the pool's framed notes for a currency ([] when it has none; build=True fetches it once)"""
    d = OWNED / "banknotes" / cur
    got = sorted(p for p in d.glob("note_*.jpg")) if d.exists() else []
    failed = (json.loads((d / "failed.json").read_text()) if (d / "failed.json").exists() else {}) or {}
    if len(got) >= 6 or not build or cur not in NOTES or time.time() - float(failed.get("t", 0)) < 6 * 3600:
        return got                                 # a failed build (429, offline) is retried after 6 h, not per plan
    try:
        build_banknotes(cur, log)
    except Exception as e:                                     # noqa: BLE001 - the supply's stock stays the fallback
        log(f"SURGE devices: banknote pool '{cur}' not built — {type(e).__name__}: {str(e)[:160]}")
    got = sorted(p for p in d.glob("note_*.jpg")) if d.exists() else []
    if len(got) < 6:
        d.mkdir(parents=True, exist_ok=True)
        (d / "failed.json").write_text(json.dumps({"n": len(got), "t": time.time()}), encoding="utf-8")
    return got


def build_banknotes(cur: str, log=print) -> list:
    """fetch the note scans once through fast/sources' Wikipedia/Commons reader (free licences only, credits kept
    in credits.json) and frame them identically: note_<k>_<article>_<side>.jpg + macro_<k>.jpg"""
    from fast import sources as SRC
    d = OWNED / "banknotes" / cur
    raw = d / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    spend = SRC.Spend({"wiki_calls": 40}, 60.0)
    credits = json.loads((d / "credits.json").read_text()) if (d / "credits.json").exists() else []
    sides, misses = {"obverse": [], "reverse": []}, 0
    for a, art in enumerate(NOTES.get(cur, [])):
        have = {s_: d / f"note_{a:02d}_{s_}.jpg" for s_, _ in _SIDE if (d / f"note_{a:02d}_{s_}.jpg").exists()}
        for s_, p_ in have.items():                    # an earlier (partly refused) build keeps what it got
            sides[s_].append(p_)
        if len(have) == len(_SIDE):
            continue
        cands = SRC.wiki_images(art, 12, d, spend)
        cands.sort(key=lambda c: not re.match(r"(obverse|reverse) of the series 20", str(c.get("title")), re.I))
        picked = dict(have)
        for c in cands:
            title = str(c.get("title") or "")
            side = next((s for s, pat in _SIDE if re.search(pat, title, re.I)), "")
            if not side or side in picked or re.search(r"series\s*19[0-5]\d|specimen|proof|vignette|detail", title, re.I):
                continue
            src = raw / f"{a}_{side}_{SRC._h(c['img'])}{Path(str(c['img']).split('?')[0]).suffix or '.jpg'}"
            time.sleep(3.0)                                    # Wikimedia answers bursts with 429 (10-14):
            urls = [c["img"]]                                  # upload.wikimedia.org refuses, Special:FilePath's
            if re.search(r"\.(jpe?g|png|tiff?|webp)$", title, re.I):   # thumb.wikimedia.org redirect does not
                from urllib.parse import quote
                fp = "https://commons.wikimedia.org/wiki/Special:FilePath/" + quote(title.replace(" ", "_"))
                urls[:0] = [fp + "?width=2400", fp + "?width=1920"]   # a width >= the original redirects to it
            if not any(SRC.download(u, src, cap_mb=25) for u in urls):
                misses += 1
                if misses >= 3:                                # rate-limited / offline: stop, retry in 6 h
                    raise RuntimeError("downloads refused (Wikimedia 429?)")
                continue
            misses = 0
            out = d / f"note_{a:02d}_{side}.jpg"
            if _frame_note(src, out):
                picked[side] = out
                credits.append({"file": out.name, "title": title, "url": c.get("url"), "licence": c.get("licence"),
                                "credit": c.get("credit")})
                if side == "obverse":
                    _frame_note(src, d / f"macro_{a:02d}.jpg", macro=True)
        for s_, p_ in picked.items():
            if s_ not in have:
                sides[s_].append(p_)
        log(f"SURGE devices: banknotes {cur} — {art}: {sorted(picked)}")
        (d / "credits.json").write_text(json.dumps(credits, indent=1), encoding="utf-8")
    return sorted(sides["obverse"]) + sorted(sides["reverse"])                 # t2: fronts by value, then backs by value


def _pool_order(cur: str) -> tuple:
    """(full-frame notes in flipbook order: fronts then backs, by value; macro crops)"""
    d = OWNED / "banknotes" / cur
    notes = sorted(d.glob("note_*_obverse.jpg")) + sorted(d.glob("note_*_reverse.jpg"))
    return notes, sorted(d.glob("macro_*.jpg"))


def media(items: list, med: dict, family: str = "glow", log=print) -> dict:
    """surge.media_for: the owned frames for the devices above — the warm tunnel open (GLOW), the banknote pool
    (the hook macro takes a portrait crop of a note the flipbooks then skip; no note shows twice)"""
    for it in items:
        if family == "glow" and it.get("device") == "open" and str(it.get("src")).startswith("owned:"):
            try:
                med[it["id"]] = {"path": str(tunnel_clip()), "type": "video", "ss": 0.0}
            except Exception as e:                             # noqa: BLE001 - the old leak slice stays
                log(f"SURGE devices: tunnel open skipped — {type(e).__name__}: {str(e)[:120]}")
    used = {}
    money = [it for it in items if it.get("src") == "owned:banknotes"]
    for it in sorted(money, key=lambda it: (it.get("device") != "money_macro", it["f0"])):
        cur = str(it.get("currency") or "usd")
        notes, macros = _pool_order(cur)
        u = used.setdefault(cur, set())
        fr = it.get("frames") or [it["f1"] - it["f0"]]
        if it.get("device") == "money_macro" and len(fr) <= 1:
            m = next((p for p in macros[::-1] if p.name.split("_")[1][:2] not in {x.split("_")[1][:2] for x in u}),
                     None)
            if m is not None:
                med[it["id"]] = {"path": str(m), "type": "image"}
                u.add(m.name)
            continue
        free = [p for p in notes if p.name.split("_")[1][:2] + p.name.split("_")[2] not in
                {x.split("_")[1][:2] + x.split("_")[2] for x in u if x.startswith("note_")}
                and not (p.name.endswith("_obverse.jpg") and any(x == f"macro_{p.name.split('_')[1]}.jpg" for x in u))]
        if not free:
            continue
        med.pop(it["id"], None)
        for j in range(len(fr)):
            p = free[j % len(free)]
            med[f"{it['id']}.{j}"] = {"path": str(p), "type": "image"}
            u.add(p.name)
    return med
