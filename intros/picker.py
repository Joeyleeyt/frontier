"""intros/picker.py — title (+ script, beats, inventory, history) -> intro preset + a FILLED beat sheet (INTROS §11a).

    pick("JFK Conspiracies That Turned Out True", script=text)            -> {"preset", "scores", "chain", "sheet", ...}
    fill("P6", sentences, beats=None)                                     -> the sheet: one entry per beat with its sentence(s)

The sheet says which sentences of the cold open belong to which slot, checks the slot's word budget (§3a / §11d) and
lists what the slot needs (footage, a photo, a map, a page). It works without a voice; plan.py anchors it to words.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import presets as PR

CONTRAST = re.compile(r"^\W*(but|yet|however|still|ale|avšak|jenže|přesto|lecz|jednak|mimo to|aber|doch|jedoch)\b", re.I)
SIGNPOST = re.compile(r"^\W*(let'?s start|start with|begin with|first,|it begins|it starts|začněme|zacznijmy|beginnen wir)", re.I)
THIS_IS = re.compile(r"^\W*(this is|meet|tohle je|to jest|das ist)\b", re.I)
NUM_WORDS = set("""zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion
trillion dozen half""".split())
PROMISE_VERBS = re.compile(r"\b(will|would|have to|had to|must|going to|is about to)\b", re.I)


def sentences_of(text: str) -> list:
    """Script text -> sentences (keeps '...' and abbreviations like 'J. P.' together; drops [tags] and ## headings)."""
    text = re.sub(r"^\s*##.*$", " ", text or "", flags=re.M)
    text = re.sub(r"\[[^\]]{1,40}\]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?…])\s+(?=[\"“(]?[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽĄĆĘŁŃŚŹŻÄÖÜ0-9])", text)
    out = []
    for p in parts:
        if out and re.search(r"\b[A-Z]\.$", out[-1]):         # "J. P. Morgan" — an initial is not a sentence end
            out[-1] += " " + p
        else:
            out.append(p)
    return [p.strip() for p in out if p.strip()]


def hook_sentences(text: str, pid: str, beats: list = None) -> list:
    """The cold-open sentences of a whole script: up to beats.json HOOK_END, else up to ~90 % of the preset's word budget."""
    sents = sentences_of(text)
    end = next((int(b.get("i", -1)) for b in beats or [] if str(b.get("tag", "")).upper() == "HOOK_END"), None)
    if end is not None and end >= 0:
        return sents[:end + 1]
    out, n = [], 0
    for x in sents:
        if n >= PR.get(pid)["vo_words"][1] * 0.9:
            break
        out.append(x)
        n += nwords(x)
    return out


def nwords(s: str) -> int:
    return len(re.findall(r"[\w’'-]+", s))


def has_number(s: str) -> bool:
    return bool(re.search(r"\d", s)) or any(w.lower().strip(",.") in NUM_WORDS for w in s.split())


def score(title: str, script: str = "", beats: list = None, minutes: float = 0.0) -> list:
    """[(pid, points, reasons)] best first. Title regex 3, script signals 1-2, beat tags 2."""
    t = (title or "").strip()
    sents = sentences_of(script)[:10]
    tags = {b.get("tag") for b in (beats or [])}
    out = []
    for pid in PR.ORDER:
        p, pts, why = PR.PRESETS[pid], 0.0, []
        if re.search(p["title_rx"], t, re.I):
            pts += 3; why.append("title")
        head = " ".join(sents[:6])
        if pid == "P6" and len([s for s in sents[:4] if nwords(s) <= 4]) >= 2:
            pts += 2; why.append("roll-call opening")
        if pid == "P8" and sents and THIS_IS.search(sents[0]):
            pts += 2; why.append("'this is X' opening")
        if pid == "P1" and ("VERDICT" in tags or re.search(r"\b(exploded|crashed|sank|collapsed|burned)\b", head, re.I)):
            pts += 1.5; why.append("event verb / VERDICT beat")
        if pid == "P3" and ({"TURN", "FACT_HOLE"} & tags or re.search(r"\b(believed|thought|never knew|did not know)\b", head, re.I)):
            pts += 1.5; why.append("false belief")
        if pid == "P2" and re.search(r"^\s*\d+\s", t):
            pts += 1; why.append("number title")
        if minutes and pid in ("P6", "P8") and minutes <= 10:
            pts += 0.5; why.append("short video")
        if minutes and pid in ("P5", "P7") and minutes >= 20:
            pts += 0.5; why.append("long video")
        out.append((pid, pts, why))
    return sorted(out, key=lambda x: (-x[1], PR.ORDER.index(x[0])))


def _needs_ok(p: dict, inventory: dict | None) -> tuple:
    if inventory is None:
        return True, []
    miss = [f"{k} {inventory.get(k, 0)}/{n}" for k, n in p["needs"].items() if inventory.get(k, 0) < n]
    return not miss, miss


def _history(channel: str | None) -> list:
    if not channel:
        return []
    p = Path.home() / ".frontier" / "intros_history.json"
    try:
        return list((json.loads(p.read_text(encoding="utf-8")).get(channel) or {}).get("presets") or [])
    except (OSError, ValueError):
        return []


def pick(title: str, script: str = "", beats: list = None, inventory: dict = None, channel: str = None,
         prefer: str = None, minutes: float = 0.0) -> dict:
    """Choose the preset (prefer = a style's look.intro.preset wins unless its needs fail), walk the §11a fallback
    chain when material is missing, never repeat the channel's last preset, then fill the sheet."""
    ranked = score(title, script, beats, minutes)
    last = (_history(channel) or [None])[-1]
    first = (prefer or "").upper() if (prefer or "").upper() in PR.PRESETS else None
    if not first:
        first = next((pid for pid, pts, _ in ranked if pid != last and pts > 0), None)
    if not first:                                   # no signal at all: short video -> P6, else P4 (evidence) (§11b)
        first = "P6" if (minutes and minutes <= 10) else "P4"
    chain, pid, seen = [], first, set()
    while pid and pid not in seen:
        seen.add(pid)
        ok, miss = _needs_ok(PR.PRESETS[pid], inventory)
        chain.append({"preset": pid, "ok": ok, "missing": miss})
        if ok:
            break
        pid = PR.PRESETS[pid]["fallback"]
    chosen = next((c["preset"] for c in chain if c["ok"]), chain[-1]["preset"])
    sents = sentences_of(script)
    return {"title": title, "preset": chosen, "name": PR.PRESETS[chosen]["name"], "scores": ranked, "chain": chain,
            "renderable": chosen in PR.BUILT, "sheet": fill(chosen, sents, beats) if sents else None}


TAG_SLOT = {"TURN": "S2", "VERDICT": "S4", "REVEAL": "S3", "DOOR": "S5", "FACT_HOLE": "S5", "QUOTE": "S1"}


def _take(beat: dict, sents: list, i: int, tags: dict) -> tuple:
    """(sentence indices for this beat, next pointer). Rules: a list beat takes the run of short parallel sentences;
    S2 waits for its contrast sentence; a number beat takes the next sentence with a number; S10 takes a signpost;
    a tagged sentence (beats.json) goes to its tagged slot."""
    n = len(sents)
    if i >= n:
        return [], i
    slot, dev = beat["slot"], beat["device"]
    tagged = [k for k in range(i, n) if TAG_SLOT.get(tags.get(k, "")) == slot]
    if tagged:
        return [tagged[0]], tagged[0] + 1
    if beat.get("list_items") and dev == "rollcall_map":
        run = []
        for k in range(i, n):
            if nwords(sents[k]) <= 5 and not has_number(sents[k]):
                run.append(k)
            else:
                break
        return (run, run[-1] + 1) if run else ([i], i + 1)
    if beat.get("list_items"):                       # rule of three: up to 3 parallel sentences (or one with 3 clauses)
        run = [i]
        for k in range(i + 1, min(n, i + 3)):
            if SIGNPOST.search(sents[k]):
                break
            run.append(k)
        return run, run[-1] + 1
    if slot == "S2" and beat["fn"] == "turn":
        k = next((k for k in range(i, n) if CONTRAST.search(sents[k])), None)
        return ([k], k + 1) if k is not None else ([i], i + 1)
    if beat["anchor"] == "number" and beat["words"][0] > 0:
        k = next((k for k in range(i, min(n, i + 3)) if has_number(sents[k])), i)
        return [k], k + 1
    if slot == "S10":
        k = next((k for k in range(i, n) if SIGNPOST.search(sents[k])), n - 1)
        return [k], k + 1
    return [i], i + 1


def fill(pid: str, sents: list, beats: list = None) -> dict:
    """The preset's beat sheet with the script's sentences in its voiced slots, budgets checked."""
    p = PR.get(pid)
    tags = {}
    for b in beats or []:
        try:
            tags[int(b.get("i", b.get("sentence", -1)))] = str(b.get("tag", "")).upper()
        except (TypeError, ValueError):
            pass
    end = next((k for k, t in sorted(tags.items()) if t == "HOOK_END"), None)
    if end is not None:
        sents = sents[:end + 1]
    rows, i, warn = [], 0, []
    voiced = [b for b in p["beats"] if b["words"][1] > 0]
    for b in p["beats"]:
        row = {k: b[k] for k in ("slot", "fn", "device", "need", "anchor", "off_f", "t", "words")}
        row["sentences"], row["text"] = [], ""
        if b["words"][1] > 0:
            optional = b["words"][0] == 0
            if optional and i < len(sents) and not _fits_optional(b, sents[i]):
                pass                                   # a 0-word beat stays picture-only unless its sentence fits it
            else:
                i_was = i
                ks, i = _take(b, sents, i, tags)
                if ks and ks[0] > i_was:               # sentences skipped to reach this beat stay with the previous one
                    prev = next((r for r in reversed(rows) if r["sentences"]), None)
                    skipped = [k for k in range(i_was, ks[0]) if k not in ks]
                    if prev is not None:
                        prev["sentences"] += skipped
                        prev["text"] = " ".join(sents[k] for k in prev["sentences"])
                        prev["n_words"] = nwords(prev["text"])
                        lo_, hi_ = prev["words"]
                        prev["budget_ok"] = lo_ <= prev["n_words"] <= hi_
                    else:
                        ks = skipped + ks
                row["sentences"], row["text"] = ks, " ".join(sents[k] for k in ks)
        w = nwords(row["text"])
        row["n_words"] = w
        lo, hi = b["words"]
        row["budget_ok"] = lo <= w <= hi or (w == 0 and lo == 0)
        if not row["budget_ok"]:
            warn.append(f"{b['slot']} {b['fn']}: {w} words (budget {lo}-{hi})")
        rows.append(row)
    if i < len(sents):                                  # leftovers belong to the last voiced beat
        last = next(r for r in reversed(rows) if r["sentences"] or r["words"][1] > 0)
        last["sentences"] += list(range(i, len(sents)))
        last["text"] = " ".join(sents[k] for k in last["sentences"])
        last["n_words"] = nwords(last["text"])
        warn.append(f"{len(sents) - i} sentence(s) beyond the sheet went to {last['slot']}")
    total = sum(r["n_words"] for r in rows)
    lo, hi = p["vo_words"]
    if not lo <= total <= hi:
        warn.append(f"cold open has {total} words (preset {lo}-{hi})")
    if not voiced:
        warn.append("preset has no voiced beats")
    return {"preset": pid, "name": p["name"], "beats": rows, "n_words": total, "warnings": warn,
            "sentences": sents}


def _fits_optional(b: dict, s: str) -> bool:
    """A 0-min beat (proof, destination, exit) takes a sentence only when it is short and fits the device."""
    if nwords(s) > b["words"][1]:
        return False
    if b["device"] == "route_plate":
        return bool(re.search(r"\b(to|toward|towards|home|back|across)\b", s, re.I))
    if b["device"] == "fade_up_30fps":
        return False
    return True
