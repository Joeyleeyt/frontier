"""intros/whois/timeline.py — the cut points of a WHO IS intro from its voices (the picture follows the voices, as in the
reference): the punch-in 0.08 s before name 1's first phoneme, the desktop 0.28 s later, the dive 0.48 s after that,
the boxed name on names 3 and 4 (+0.16 / +0.10 s), the boxed key word landing on the stressed vowel of the line's key
word, its red twin 0.55 s later, the post 0.2 s after that, and the end 0.32 s after the line. Also the sound cues:
voices on their times, keys and whooshes on the picture events.
"""
from __future__ import annotations

from pathlib import Path

FRONTIER = Path(__file__).resolve().parents[2]
SFX = FRONTIER / "assets" / "sfx" / "es" / "whois"
NAME_GAP, LINE_GAP = -0.03, 0.08          # names overlap their nasal tails a little; the line breathes once
FIRST = 0.80                              # name 1's first phoneme (reference ≈ 0.85)


def plan(voices: dict, first: float = FIRST) -> dict:
    names = voices.get("names") or []
    line = voices.get("line")
    if len(names) < 2:
        raise ValueError("a WHO IS montage needs at least two names")
    cues, starts, t = [], [], first
    for n in names:
        a, b = n["speech"]
        cues.append({"file": n["file"], "at": round(t - a, 3), "db": 0})
        starts.append(t)
        t += (b - a) + NAME_GAP
    names_end = t - NAME_GAP
    while len(starts) < 4:                                       # three names: the red name box follows the third
        starts.append(starts[-1] + 0.62)
    if line:
        a, b = line["speech"]
        ls = names_end + LINE_GAP
        cues.append({"file": line["file"], "at": round(ls - a, 3), "db": 0.5})
        key_t = ls - a + float(line.get("key_t") or (a + 0.5))
        end = ls + (b - a) + 0.32
    else:                                                        # no line found: the key-word beats follow the names
        key_t = names_end + 0.25
        end = key_t + 1.35
    T = {"S1": 0.0, "S2": round(starts[0] - 0.08, 3)}
    T["S3"] = round(T["S2"] + 0.28, 3)
    T["S4"] = round(T["S3"] + 0.48, 3)
    T["S5"] = round(max(T["S4"] + 0.45, starts[2] + 0.16), 3)
    T["S6"] = round(max(T["S5"] + 0.40, starts[3] + 0.10), 3)
    T["S7"] = round(max(T["S6"] + 0.45, key_t - 0.03), 3)
    T["S8"] = round(T["S7"] + 0.55, 3)
    T["S9"] = round(T["S8"] + 0.20, 3)
    T["END"] = round(max(end, T["S9"] + 0.6), 3)
    return {"T": T, "voice": cues}


def sfx(T: dict) -> list:
    def c(name, at, db):
        return {"file": str(SFX / name), "at": round(at, 3), "db": db}
    e = T["S2"]
    return [c("keys_1.wav", e - 0.56, -21), c("keys_3.wav", e - 0.48, -19), c("keys_1.wav", e - 0.40, -21),
            c("keys_3.wav", e - 0.08, -19), c("click_2.wav", e + 0.02, -21),
            c("whip_3.wav", e - 0.05, -19),                                          # punch-in
            c("slide_1.wav", T["S3"] - 0.12, -19),                                   # the desktop opens
            c("whip_3.wav", T["S3"] + 0.165, -15), c("click_1.wav", T["S3"] + 0.245, -22),   # left window slam
            c("whip_3.wav", T["S3"] + 0.27, -15), c("click_1.wav", T["S3"] + 0.35, -22),     # right window slam
            c("whip_1.wav", T["S4"] - 0.51, -16), c("whoosh_deep_1.wav", T["S4"] - 1.04, -21),  # the dive
            c("whip_1.wav", T["S5"] - 0.51, -14),                                    # H1 whip-in
            c("whip_2.wav", T["S6"] - 0.38, -15),                                    # H2 arrives from below
            c("whip_1.wav", T["S7"] - 0.51, -14), c("impact_2.wav", T["S7"] - 0.24, -17),     # the key word lands
            c("whip_3.wav", T["S8"] - 0.05, -16),                                    # H4 pull-back
            c("whip_2.wav", T["S9"] - 0.38, -17)]                                    # the post
