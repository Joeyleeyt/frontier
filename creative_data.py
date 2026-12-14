#!/usr/bin/env python3
"""creative_data.py — the DATA scenes of the CREATIVE kit (autostyle v2, wave 3, kitdata workstream).

Types: number, counter, bar_chart, line_chart, compare_table, versus, timeline, split_flap_board, terminal_screen,
social. The JavaScript that draws them is assets/kits/creative_data.js (one composition per world, the table in
lookreg.creative.DATA_LAYOUT); creative.py imports this module at load, so the types join the creative kit's
KIT_ENTRY types / min_s / prompt automatically, and calls the hooks below from kits.generate:

    TYPES                 {type: {"s", "min_s", "desc", "prompt"}} — the director's block reads desc + prompt
    media(engine, job, k, at, sc, pick, tmp, look, log) -> bool
                          the scene's fields checked and written the way the film's language writes figures (the
                          page only counts), real photos of named people (versus, social), the narration's own times
                          for timeline events when the words are heard; False = leave the scene out (nothing true
                          to draw)
    normalise(sc, lang)   the same checks without media (tests, sheets)
    marks(sc) -> [(second, cue, dB)]   quiet sound cues that follow what the composition really does

    python3 creative_data.py layouts                                   JS layout tables == lookreg DATA_LAYOUT (no browser)
    python3 creative_data.py sheet  [--worlds a,b,c] [--types x,y] [--tag t] [--lang cs]   contact sheet type x world
    python3 creative_data.py strip  [--worlds w] [--types x,y]         4-frame motion strips (8 / 25 / 50 / 97 %)
    python3 creative_data.py minstrip [--worlds w]                     every type cut to its min_s (legibility)
    python3 creative_data.py platforms                                 social x platform skins x actions
    python3 creative_data.py check  [--worlds ...]                     3 frames of every type x world (JS errors only)
Chromium renders: one page per scene, 960x540 (device scale .5), run through gpurun on the Mac.
"""
import base64
import datetime
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_JS = HERE / "assets" / "kits" / "creative_data.js"

try:
    from lookreg import creative as REG
except Exception:                                       # noqa: BLE001 - registry-less copy: the fallback table below
    REG = None

# the composition each world draws a data type in (mirrors creative_data.js; lookreg.creative.DATA_LAYOUT wins)
_FALLBACK_LAYOUT = {
    "number": {"void_black": "outline", "navy_falloff": "magnitude", "charcoal_light": "exhibit", "glass_dark": "keynote",
               "paper_desk": "ledger", "newsprint": "banner", "blueprint": "dimension", "concrete": "stencil",
               "light_table": "ringed", "footage_sharp": "band", "footage_moving": "band"},
}


def layout() -> dict:
    lay = getattr(REG, "DATA_LAYOUT", None) if REG is not None else None
    return dict(lay) if isinstance(lay, dict) and lay else dict(_FALLBACK_LAYOUT)


# ── the director's menu: when to use each type and one JSON example (kits.samples reads the example lines) ─────────
TYPES = {
    "number": {"s": 4.4, "min_s": 2.0,
               "desc": ("ONE real figure that matters, big, with its unit and its source (value = plain digits, a "
                        "decimal point allowed; a range stays the range as said: \"80000-120000\"; a part of a whole "
                        "is value + context \"of 200 laps\"; context = what the figure means, never the sentence "
                        "retyped)"),
               "prompt": '{"type": "number", "value": "400171", "unit": "kilometres from Earth", "context": "the farthest '
                         'any crew had travelled, 15 April 1970", "source": "Guinness World Records"}'},
    "counter": {"s": 4.8, "min_s": 2.0,
                "desc": ("a real figure that CHANGES and is counted on screen from where the story starts to where it "
                         "lands: from = the real starting figure (0 only when it really starts at nothing), value = "
                         "where it lands; from_label / to_label = the two dates or moments; of = the whole when it is "
                         "a part of one; never a year or a date as a count"),
                "prompt": '{"type": "counter", "from": "0", "value": "110.6", "unit": "metres tall", "context": "the '
                          'Saturn V that launched Apollo 13", "source": "NASA"}'},
    "bar_chart": {"s": 6.0, "min_s": 3.0,
                  "desc": ("3-6 real values of the SAME measure side by side (countries, years, companies) with the "
                           "unit and a real source; highlight = the index of the bar the story is about; color only "
                           "for a real brand / team / flag colour"),
                  "prompt": '{"type": "bar_chart", "title": "Apollo Moon missions, days in flight", "unit": "days", '
                            '"bars": [{"label": "Apollo 11", "value": 8.1}, {"label": "Apollo 12", "value": 10.2}, '
                            '{"label": "Apollo 13", "value": 6.0}, {"label": "Apollo 14", "value": 9.0}, '
                            '{"label": "Apollo 15", "value": 12.3}], "highlight": 2, "source": "NASA"}'},
    "line_chart": {"s": 6.5, "min_s": 3.0,
                   "desc": ("a real series over time (4-40 points, x = the years or dates, y = the values in one "
                            "unit) with its source; mark = the index of the point the story is at, note = what "
                            "happened there in a few words"),
                   "prompt": '{"type": "line_chart", "title": "NASA\'s share of the US federal budget", "unit": "% of '
                             'federal spending", "points": [[1960, 0.5], [1962, 1.2], [1964, 3.5], [1966, 4.4], '
                             '[1968, 2.7], [1970, 1.9], [1972, 1.5], [1974, 1.0]], "mark": 5, "note": "Apollo 13", '
                             '"source": "Office of Management and Budget"}'},
    "compare_table": {"s": 6.0, "min_s": 3.0,
                      "desc": ("a small table of real facts: 2-4 things compared (columns) on 2-5 measures (rows), "
                               "each cell a short real value; highlight_col = the column the story is about"),
                      "prompt": '{"type": "compare_table", "title": "Three flights to the Moon", "columns": ["Apollo '
                                '11", "Apollo 12", "Apollo 13"], "rows": [{"label": "Launch", "cells": ["16 Jul 1969", '
                                '"14 Nov 1969", "11 Apr 1970"]}, {"label": "Landing", "cells": ["Sea of '
                                'Tranquility", "Ocean of Storms", "none"]}, {"label": "In flight", "cells": ["8 d 3 h", '
                                '"10 d 4 h", "5 d 23 h"]}], "highlight_col": 2, "source": "NASA"}'},
    "versus": {"s": 5.5, "min_s": 2.6,
               "desc": ("two real sides face to face (two people, companies, armies, machines) on 1-4 real measures; "
                        "win = \"left\" / \"right\" only when the story says which one is ahead; subject + query on "
                        "a side that is a real person fetch their real photo"),
               "prompt": '{"type": "versus", "left": {"name": "Odyssey", "sub": "command module"}, "right": {"name": '
                         '"Aquarius", "sub": "lunar module"}, "stats": [{"label": "Built to carry", "left": "3 crew", '
                         '"right": "2 crew"}, {"label": "Crew aboard after the explosion", "left": "0", "right": "3", '
                         '"win": "right"}], "source": "NASA"}'},
    "timeline": {"s": 6.5, "min_s": 3.0,
                 "desc": ("3-6 real dated events in order (date as said, what happened in a few words); mark = the "
                          "index of the event the story is at"),
                 "prompt": '{"type": "timeline", "title": "Six days", "events": [{"date": "11 April 1970", "label": '
                           '"Launch from Kennedy"}, {"date": "13 April 1970", "label": "Oxygen tank two explodes"}, '
                           '{"date": "15 April 1970", "label": "Around the far side of the Moon"}, {"date": "17 April '
                           '1970", "label": "Splashdown in the Pacific"}], "mark": 1}'},
    "split_flap_board": {"s": 6.0, "min_s": 3.0,
                         "desc": ("a departure-board of 2-7 real rows (flights, trains, launches, departures, results): "
                                  "each row 2-3 short columns (a time or date, a place or name, a status); mark = the "
                                  "row the story is about; only where the story really has such a schedule"),
                         "prompt": '{"type": "split_flap_board", "title": "Launches to the Moon", "columns": ["Date", '
                                   '"Mission", "Status"], "rows": [["16 JUL 1969", "APOLLO 11", "LANDED"], ["14 NOV '
                                   '1969", "APOLLO 12", "LANDED"], ["11 APR 1970", "APOLLO 13", "ABORTED"], ["31 JAN '
                                   '1971", "APOLLO 14", "LANDED"]], "mark": 2}'},
    "terminal_screen": {"s": 5.0, "min_s": 2.6,
                        "desc": ("a real archived command, log, message or piece of code on a screen, its lines "
                                 "exactly as they were recorded (a line starting with \"$ \" is typed as a command); "
                                 "mark = the index of the line that matters; never a session you made up, never "
                                 "invented output"),
                        "prompt": '{"type": "terminal_screen", "title": "The ILOVEYOU e-mail, 4 May 2000", "lines": '
                                  '["Subject: ILOVEYOU", "kindly check the attached LOVELETTER coming from me.", '
                                  '"Attachment: LOVE-LETTER-FOR-YOU.TXT.vbs"], "mark": 2}'},
    "social": {"s": 5.5, "min_s": 2.6,
               "desc": ("a real social-media action: someone follows or unfollows someone (action follow / unfollow, "
                        "from = who acts, to = whose profile; mutual = both did; heart = true only when the two were a couple; note = when), or a real post (action "
                        "post, text = the post word for word); platform = instagram | x | tiktok | youtube | facebook "
                        "| threads; subject + query of a real person fetch their real photo for the avatar"),
               "prompt": '{"type": "social", "platform": "instagram", "action": "unfollow", "from": {"name": "Lamine '
                         'Yamal", "subject": "Lamine Yamal", "query": "Lamine Yamal footballer portrait"}, "to": {"name": '
                         '"Alex Padilla", "subject": "Alex Padilla", "query": "Alex Padilla singer portrait"}, '
                         '"mutual": false, "note": "late 2024"}'},
}

LANG_NAME = {"en": "english", "cs": "czech", "pl": "polish", "de": "german"}
# bumped whenever creative_data.js draws differently: it is part of each data scene's cache stamp (creative._stamp
# hashes the scene), so an old kit_NN_<type>.mp4 is drawn again in the new design
DATA_VERSION = "1.2"                                    # 1.2: fix round 10-04 (world-own comps, social at docgfx scale)


def _dg():
    import docgfx
    return docgfx


def _clean(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def _cut_words(c: str, w: int) -> str:
    """A text cut to w characters at a word boundary (a board cell loses whole words, never half of one)."""
    if len(c) <= w:
        return c
    k = c[:w + 1].rfind(" ")
    return c[:k].rstrip() if k > 0 else c[:w]


def _num(v):
    """A plain number from a value as written ("21.8", "1,234", "62,5" in a language that writes the comma) or None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else None
    s = re.sub(r"[ \u00a0\u2009]", "", str(v or "")).strip()
    s = s.replace("\u2212", "-")
    if re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+,\d+", s):
        s = s.replace(",", ".")
    try:
        f = float(s)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def _dec(v) -> int:
    s = re.sub(r"[ \u00a0\u2009]", "", str(v or ""))
    m = re.search(r"[.,](\d+)$", s)
    if m and not re.fullmatch(r"-?\d{1,3}(?:[.,]\d{3})+", s):
        return min(3, len(m.group(1)))
    return 0


def _lang_of(look: dict) -> str:
    look = look or {}
    cre = look.get("creative") if isinstance(look.get("creative"), dict) else {}
    lg = str(cre.get("lang") or look.get("language") or "en").strip().lower()[:2]
    return lg if lg in LANG_NAME else "en"


def _fmt(v: float, dec: int, lang: str) -> str:
    return _dg().fig(v, dec, LANG_NAME.get(lang, "english"))


def _grp_digits(lang: str) -> int:
    """Digits from which a figure gets thousands separators: 4 in English and German, 5 in Czech and Polish."""
    return 5 if lang in ("cs", "pl") else 4


def _fig(value, prefix, suffix, lang: str, context: str = ""):
    """S.fig for the JS: {value, dec, group, prefix, suffix} (one plain figure, it may count) or {text} (as written)."""
    f = _dg().figure(value, prefix or "", suffix or "", LANG_NAME.get(lang, "english"), context=context or "")
    if not f:
        return None
    if f.get("text"):
        return {"text": str(f["text"])}
    return {"value": float(f["value"]), "dec": int(f.get("decimals") or 0), "group": bool(f.get("group")),
            "prefix": str(f.get("prefix") or ""), "suffix": str(f.get("suffix") or "")}


def _idx(v, n: int, names: list = None) -> int:
    """An index the director wrote (a number, or the label it points at) or -1."""
    if isinstance(v, bool) or v is None:
        return -1
    if isinstance(v, (int, float)) and 0 <= int(v) < n:
        return int(v)
    s = str(v).strip()
    if re.fullmatch(r"\d+", s) and int(s) < n:
        return int(s)
    if names:
        low = [str(x).strip().lower() for x in names]
        if s.lower() in low:
            return low.index(s.lower())
    return -1


# ── dates (timeline: events placed to scale when every date can be read) ───────────────────────────────────────────
_MONTHS = {}
for _i, _names in enumerate([
        "january jan january leden ledna styczeń stycznia styczen januar jänner janner",
        "february feb únor února unor unora luty lutego februar",
        "march mar březen března brezen brezna marzec marca märz marz",
        "april apr duben dubna kwiecień kwietnia kwiecien",
        "may květen května kveten kvetna maj maja mai",
        "june jun červen června cerven cervna czerwiec czerwca juni",
        "july jul červenec července cervenec cervence lipiec lipca juli",
        "august aug srpen srpna sierpień sierpnia sierpien",
        "september sep sept září zari wrzesień września wrzesien wrzesnia",
        "october oct říjen října rijen rijna październik października pazdziernik pazdziernika oktober okt",
        "november nov listopad listopadu listopada",
        "december dec prosinec prosince grudzień grudnia grudzien dezember dez"], start=1):
    for _n in _names.split():
        _MONTHS.setdefault(_n, _i)


def _date_parts(s: str):
    """(year or None, month or None, day or None) of a date as said in en / cs / pl / de."""
    s = str(s or "").strip().lower().replace(",", " ")
    y = re.search(r"\b(1\d{3}|20\d{2})\b", s)
    year = int(y.group(1)) if y else None
    rest = s[:y.start()] + " " + s[y.end():] if y else s
    month = None
    for tok in re.findall(r"[^\W\d_]+", rest):
        if tok.rstrip(".") in _MONTHS:
            month = _MONTHS[tok.rstrip(".")]
            break
    day = None
    d = re.search(r"\b(\d{1,2})\.?\b", rest)
    if d and 1 <= int(d.group(1)) <= 31:
        day = int(d.group(1))
    if month is None:
        day = None
    return year, month, day


def _date_values(dates: list):
    """Days (ordinal) of every date, or None when one of them cannot be read; a date without its year takes the year
    of the event before it (a run of dates inside one year)."""
    out, last_year = [], None
    parts = [_date_parts(d) for d in dates]
    if not any(p[0] for p in parts):
        if all(p[1] for p in parts):                    # day + month only: one year
            parts = [(2000, m, dd) for _, m, dd in parts]
        else:
            return None
    for y, m, dd in parts:
        y = y or last_year
        if y is None:
            return None
        last_year = y
        try:
            out.append(float(datetime.date(y, m or 1, dd or 1).toordinal()))
        except ValueError:
            return None
    return out


# ── normalisation: what each type draws, checked; False = nothing true to draw ─────────────────────────────────────
def _person(v, n_name: int = 30) -> dict:
    if isinstance(v, str):
        v = {"name": v}
    if not isinstance(v, dict):
        return {}
    out = {"name": _clean(v.get("name") or v.get("label"), n_name)}
    for k, n in (("sub", 40), ("handle", 30), ("subject", 60), ("query", 90)):
        if v.get(k):
            out[k] = _clean(v.get(k), n)
    if out.get("handle"):
        out["handle"] = out["handle"].lstrip("@").strip()
    if v.get("photo"):
        out["photo"] = v["photo"]
    if v.get("followers") is not None:
        out["followers_raw"] = v.get("followers")
    return out if out["name"] else {}


def normalise(sc: dict, lang: str = "en") -> bool:
    """Check and rewrite one data scene in place for the JS (figures written the film's way). False: leave it out."""
    t = str(sc.get("type") or "")
    lang = lang if lang in LANG_NAME else "en"
    sc["sep"] = list(_dg().seps(LANG_NAME[lang]))
    sc["grp"] = _grp_digits(lang)
    for k, n in (("title", 64), ("unit", 48), ("context", 96), ("source", 72), ("kicker", 44), ("note", 60)):
        if k in sc:
            sc[k] = _clean(sc.get(k), n)
    if t in ("number", "counter"):
        ctx = f"{sc.get('context') or ''} {sc.get('unit') or ''}"
        f = _fig(sc.get("value") if sc.get("value") not in (None, "") else sc.get("to"), sc.get("prefix"),
                 sc.get("suffix"), lang, ctx)
        if not f:
            return False
        sc["fig"] = f
        if f.get("text"):
            sc["context"] = _clean(_dg().without(sc.get("context"), f["text"], LANG_NAME[lang]), 96)
        raw = re.sub(r"\s+", "", str(sc.get("value") if sc.get("value") not in (None, "") else sc.get("to") or ""))
        v = f.get("value")
        # a year (four plain digits, no unit or a unit that names years): never grouped ("1,989"), never counted
        yearish = v is not None and bool(re.fullmatch(r"\d{4}", raw)) and 1000 <= v <= 2100 and not f.get("prefix") \
            and not (f.get("suffix") or "").strip() and (not sc.get("unit") or re.search(
                r"\b(year|years|rok|roku|rok[uůy]|lat|roku|jahr|jahre)\b", str(sc.get("unit")), re.I))
        if yearish:
            f["group"] = False
        if t == "counter":
            fr = _num(sc.get("from"))
            if v is None or yearish:
                sc.pop("from", None)                    # a year or a range is never counted (no made-up 0)
            else:
                sc["from"] = fr if fr is not None else 0.0
            of = _num(sc.get("of"))
            if of is not None and v is not None and of > 0 and of >= v:
                sc["of"] = of
            else:
                sc.pop("of", None)
            for k in ("from_label", "to_label"):
                if sc.get(k):
                    sc[k] = _clean(sc[k], 18)
        return True
    if t == "bar_chart":
        bars = []
        for b in (sc.get("bars") or [])[:7]:
            if not isinstance(b, dict):
                continue
            v = _num(b.get("value"))
            if v is None or v < 0:
                continue
            col = str(b.get("color") or "").strip()
            bars.append({"label": _clean(b.get("label"), 30), "value": v, "dec": _dec(b.get("value")),
                         "color": col.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", col) else ""})
        if len(bars) < 2 or max(b["value"] for b in bars) <= 0:
            return False
        dec = max(b["dec"] for b in bars)
        for b in bars:                                  # one measure: one number of decimals across the chart
            b["dec"] = dec
            b["text"] = _fmt(b["value"], dec, lang)
        sc["bars"] = bars
        sc["highlight"] = _idx(sc.get("highlight"), len(bars), [b["label"] for b in bars])
        return True
    if t == "line_chart":
        raw = sc.get("points") or sc.get("series") or []
        if isinstance(raw, dict) and isinstance(raw.get("x"), list) and isinstance(raw.get("y"), list):
            raw = list(zip(raw["x"], raw["y"]))
        pts = []
        for p in raw if isinstance(raw, list) else []:
            if isinstance(p, dict):
                x, y = p.get("x", p.get("year", p.get("date"))), p.get("y", p.get("value"))
            elif isinstance(p, (list, tuple)) and len(p) >= 2:
                x, y = p[0], p[1]
            else:
                continue
            yv = _num(y)
            if yv is None:
                continue
            pts.append({"x": _clean(x, 14), "y": yv, "_dec": _dec(y)})
        if len(pts) < 3:
            return False
        pts = pts[:60]
        dec = max(p.pop("_dec") for p in pts)
        xv = [_num(p["x"]) for p in pts]
        if all(v is not None for v in xv) and all(b > a for a, b in zip(xv, xv[1:])):
            for p, v in zip(pts, xv):
                p["xv"] = v
        for p in pts:
            p["yt"] = _fmt(p["y"], dec, lang)
        sc["pts"] = pts
        sc["mark"] = _idx(sc.get("mark"), len(pts), [p["x"] for p in pts])
        if sc.get("from_zero") is True or (isinstance(sc.get("y0"), (int, float)) and sc.get("y0") == 0):
            sc["y0"] = 0.0
        else:
            sc.pop("y0", None)
        return True
    if t == "compare_table":
        cols = [_clean(c, 24) for c in (sc.get("columns") or []) if isinstance(c, (str, int, float))][:5]
        rows_in = [r for r in (sc.get("rows") or []) if isinstance(r, dict)][:6]
        if rows_in and all("value" in r and "cells" not in r and "values" not in r for r in rows_in):
            # docgfx's table: [label head, value head] + rows {label, value}
            if len(cols) >= 2:
                sc["label_head"], cols = cols[0], cols[1:2]
            elif not cols:
                cols = [""]
            rows_in = [dict(r, cells=[r.get("value")]) for r in rows_in]
        nc = len(cols)
        if not 1 <= nc <= 4:
            return False
        rows = []
        for r in rows_in:
            cells = r.get("cells") if isinstance(r.get("cells"), list) else r.get("values") if isinstance(r.get("values"), list) else []
            cells = [_dg().fig_text(_clean(c, 26), LANG_NAME[lang]) for c in cells][:nc]
            cells += [""] * (nc - len(cells))
            if not any(cells):
                continue
            rows.append({"label": _clean(r.get("label"), 32), "cells": [{"t": c} for c in cells]})
        if len(rows) < 2:
            return False
        sc["columns"], sc["rows"] = cols, rows
        if sc.get("label_head"):
            sc["label_head"] = _clean(sc["label_head"], 24)
        hcol = sc.get("highlight_col", sc.get("highlight") if not isinstance(sc.get("highlight"), dict) else
                      (sc.get("highlight") or {}).get("column"))
        sc["hcol"] = _idx(hcol, nc, cols)
        hrow = sc.get("highlight_row", (sc.get("highlight") or {}).get("row") if isinstance(sc.get("highlight"), dict) else None)
        sc["hrow"] = _idx(hrow, len(rows), [r["label"] for r in rows])
        return True
    if t == "versus":
        a, b = _person(sc.get("left")), _person(sc.get("right"))
        if not (a and b):
            return False
        sc["left"], sc["right"] = a, b
        stats = []
        cmp_ = str(sc.get("compare") or "").strip().lower()
        for st in (sc.get("stats") or [])[:4]:
            if not isinstance(st, dict):
                continue
            lt, rt = _clean(st.get("left"), 20), _clean(st.get("right"), 20)
            if not (lt or rt):
                continue
            lt, rt = _dg().fig_text(lt, LANG_NAME[lang]), _dg().fig_text(rt, LANG_NAME[lang])
            o = {"label": _clean(st.get("label"), 34), "l": lt, "r": rt}
            pl, pr = _dg().plain(lt, LANG_NAME[lang]), _dg().plain(rt, LANG_NAME[lang])
            if pl and pr:
                o["lv"], o["rv"] = float(pl["value"]), float(pr["value"])
            w = str(st.get("win") or "").strip().lower()
            if w in ("left", "l"):
                o["win"] = "l"
            elif w in ("right", "r"):
                o["win"] = "r"
            elif cmp_ in ("higher", "lower") and "lv" in o and o["lv"] != o["rv"]:
                hi = "l" if o["lv"] > o["rv"] else "r"
                o["win"] = hi if cmp_ == "higher" else ("r" if hi == "l" else "l")
            stats.append(o)
        sc["stats"] = stats
        return True
    if t == "timeline":
        ev = []
        for e in (sc.get("events") or [])[:6]:
            if isinstance(e, dict) and (e.get("date") or e.get("label")):
                ev.append({"date": _clean(e.get("date"), 24), "label": _clean(e.get("label") or e.get("text"), 64)})
        if len(ev) < 2:
            return False
        tv = _date_values([e["date"] for e in ev])
        if tv and all(b >= a for a, b in zip(tv, tv[1:])) and tv[-1] > tv[0]:
            for e, v in zip(ev, tv):
                e["tv"] = v
        sc["events"] = ev
        sc["mark"] = _idx(sc.get("mark"), len(ev), [e["date"] for e in ev])
        return True
    if t == "split_flap_board":
        rows = []
        for r in (sc.get("rows") or [])[:8]:
            if isinstance(r, dict):
                r = [r.get(k) for k in ("time", "date", "text", "destination", "name", "status") if r.get(k)]
            if not isinstance(r, list):
                continue
            cells = [_cut_words(_clean(c, 80).upper(), 24) for c in r][:3]
            if any(cells):
                rows.append(cells)
        if len(rows) < 2:
            return False
        nc = max(len(r) for r in rows)
        rows = [r + [""] * (nc - len(r)) for r in rows]
        widths = [min(24, max(len(r[j]) for r in rows)) or 1 for j in range(nc)]
        while sum(widths) > 38 and max(widths) > 6:   # the board stays legible: at most ~38 cells a row
            j = widths.index(max(widths))
            widths[j] -= 1

        sc["rows"] = [[_cut_words(c, widths[j]) for j, c in enumerate(r)] for r in rows]
        sc["widths"] = widths
        cols = sc.get("columns") or sc.get("cols") or []
        sc["cols"] = [_clean(c, 16) for c in cols][:nc] if isinstance(cols, list) else []
        sc["title"] = _clean(sc.get("title"), 28)
        sc["mark"] = _idx(sc.get("mark"), len(rows))
        return True
    if t == "terminal_screen":
        lines = []
        for ln in (sc.get("lines") or [])[:16]:
            s = str(ln.get("t") if isinstance(ln, dict) else ln if ln is not None else "").replace("\t", "    ").rstrip()
            s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", s)[:96]
            lines.append({"t": s, "cmd": bool(re.match(r"^\s*[$>#]\s", s))})
        if not any(x["t"].strip() for x in lines):
            return False
        sc["lines"] = lines
        m = sc.get("mark")
        if isinstance(m, str) and not re.fullmatch(r"\d+", m.strip()):
            m = next((i for i, x in enumerate(lines) if m.strip() and m.strip() in x["t"]), -1)
        sc["mark"] = _idx(m, len(lines))
        sc["prompt"] = _clean(sc.get("prompt") or "$", 3) or "$"
        sc["title"] = _clean(sc.get("title"), 70)
        return True
    if t == "social":
        p = str(sc.get("platform") or "instagram").strip().lower()
        p = {"twitter": "x", "x.com": "x", "ig": "instagram", "fb": "facebook", "yt": "youtube"}.get(p, p)
        sc["platform"] = p if p in ("instagram", "x", "tiktok", "youtube", "facebook", "threads") else "instagram"
        act = str(sc.get("action") or "unfollow").strip().lower()
        act = {"subscribe": "follow", "unsubscribe": "unfollow"}.get(act, act)
        if act not in ("follow", "unfollow", "post"):
            return False
        sc["action"] = act
        a = _person(sc.get("from") if sc.get("from") is not None else sc.get("frm"), 30)
        b = _person(sc.get("to"), 30)
        for who in (a, b):
            raw = who.pop("followers_raw", None)
            if raw is None:
                continue
            v = _num(raw)
            if v is not None and v >= 0 and float(v).is_integer():
                who["followers"] = v
                who["followers_t"] = _fmt(v, 0, lang)
            elif str(raw).strip():
                who["followers_t"] = _clean(raw, 14)
        if act == "post":
            sc["text"] = _clean(sc.get("text"), 240)
            if not (a and sc["text"]):
                return False
            lk = _num(sc.get("likes"))
            if lk is not None and lk >= 0:
                sc["likes"], sc["likes_t"] = lk, _fmt(lk, 0, lang)
            else:
                sc.pop("likes", None)
        elif not (a and b):
            return False
        sc["from"], sc["to"] = a, b or {}
        sc.pop("frm", None)
        sc["mutual"] = bool(sc.get("mutual")) and act == "unfollow"
        sc["heart"] = bool(sc.get("heart")) and act != "post"      # a couple: the heart between them splits / joins
        return True
    return False


# ── media (kits.generate -> creative.media -> here) ────────────────────────────────────────────────────────────────
_UI_FONT = {}


def ui_font_uri() -> str:
    """The platforms' UI sans (Inter, variable) as a data URI — embedded only in social pages."""
    if "u" not in _UI_FONT:
        f = HERE / "assets" / "kits" / "fonts" / "InterVar.ttf"
        try:
            _UI_FONT["u"] = "data:font/ttf;base64," + base64.b64encode(f.read_bytes()).decode()
        except OSError:
            _UI_FONT["u"] = ""
    return _UI_FONT["u"]


def _heard(job: Path) -> list:
    try:
        return json.loads((Path(job) / "words_heard.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []


def event_beats(job: Path, at: float, dur: float, events: list) -> list:
    """The second (inside the scene) each event's year is heard — only when every event has its own year, they are
    all heard in order inside the scene, and they leave room for the labels; else [] (even spacing)."""
    years = []
    for e in events:
        m = re.search(r"\b(1\d{3}|20\d{2})\b", str(e.get("date") or ""))
        if not m:
            return []
        years.append(m.group(1))
    if len(set(years)) != len(years):
        return []
    heard = _heard(job)
    out, last = [], -1.0
    for y in years:
        hit = None
        for h in heard:
            try:
                w, s = re.sub(r"\D", "", str(h[0])), float(h[1])
            except (TypeError, ValueError, IndexError):
                continue
            if w == y and at - 0.3 <= s <= at + dur - 0.8 and s - at > last + 0.25:
                hit = s - at
                break
        if hit is None:
            return []
        out.append(round(max(0.0, hit), 2))
        last = out[-1]
    return out


def media(engine, job: Path, k: int, at: float, sc: dict, pick, tmp: Path, look: dict = None, log=print) -> bool:
    """creative.media's data hook: check the scene, write its figures, fetch the real photos it names."""
    lang = _lang_of(look)
    if not normalise(sc, lang):
        log(f"  creative_data: {sc.get('type')} left out — nothing true to draw from its fields")
        return False
    t = sc["type"]
    sc["data_v"] = DATA_VERSION
    try:
        import creative
    except Exception:                                   # noqa: BLE001
        creative = None
    if creative is not None and t in ("versus", "social"):
        for i, key in enumerate(("left", "right") if t == "versus" else ("from", "to")):
            who = sc.get(key) or {}
            if not who or who.get("photo") or not (who.get("subject") or who.get("query")):
                continue
            p = creative._person_photo(engine, job, f"kit_{k:02d}_{key}", str(who.get("subject") or who.get("name")),
                                       str(who.get("query") or ""), log)
            if p:
                who["photo"] = creative.photo_uri(p, 900)
    if t == "social":
        sc["ui_font"] = ui_font_uri()
    if t == "timeline" and job is not None:
        b = event_beats(Path(job), float(at or 0.0), float(sc.get("duration") or TYPES[t]["s"]), sc.get("events") or [])
        if b:
            sc["beats"] = b
    return True


# ── sound: quiet cues that follow what the composition really does (lookreg.common.SOUNDS, existing) ───────────────
def _ground_of(sc: dict) -> str:
    tok = sc.get("tok") or {}
    return str(sc.get("_ground") or tok.get("ground") or "")


def marks(sc: dict) -> list:
    t, d = str(sc.get("type") or ""), float(sc.get("duration") or 5.0)
    d0 = float((TYPES.get(t) or {}).get("s") or d)
    ts = max(0.62, min(1.0, d / max(0.1, d0)))
    at = lambda s: s * ts                                # noqa: E731 - CR.at
    tb = lambda s, share=0.62: min(at(s), d * share)     # noqa: E731
    g = _ground_of(sc)
    comp = str(sc.get("comp") or (layout().get(t) or {}).get(g) or "")
    sheet = comp in ("ledger", "drums", "graph", "typed", "files", "strip", "manifest", "printout", "print", "teletype")
    out = []
    if sheet and g in ("paper_desk", "concrete"):
        out.append((0.02, "paper", -16.0))
    if t in ("number", "counter"):
        fig = sc.get("fig") or {}
        counting = t == "counter" and "from" in sc and fig.get("value") is not None and sc.get("from") != fig.get("value")
        t0 = at(0.6 if comp == "ledger" else 0.35 if comp == "drums" else 0.25)
        if comp == "drums" and counting:
            a1 = t0 + min(d * 0.5, 2.1 * ts)
            n = 14
            out += [(round(t0 + (a1 - t0) * (i / n) ** 0.7, 3), "click", -27.0) for i in range(n)]
            out.append((round(a1, 3), "click", -17.0))
        elif comp == "ledger" and not counting:
            n = len(str(fig.get("text") or fig.get("value") or ""))
            out += [(round(t0 + i / 14, 3), "typekey", -22.0) for i in range(min(n, 14))]
            out.append((round(t0 + n / 14 + 0.2, 3), "scribble", -22.0))
        elif counting:
            cd = min(d * 0.5, 1.9 * ts)
            out += [(round(t0 + 0.35, 3), "riser", -27.0), (round(t0 + 0.35 + cd, 3), "hit", -20.0)]
        elif comp == "dimension":
            out.append((round(at(0.45), 3), "scribble", -26.0))          # the dimension line drawn by the pen
        elif g not in ("paper_desk", "newsprint", "light_table", "concrete") and comp != "exhibit":
            out.append((round(t0, 3), "whoosh", -24.0))     # the museum print stays silent
        if comp == "stencil" and sc.get("context") and t == "number":
            out.append((round(tb(0.9, 0.4), 3), "paper", -18.0))          # the notice taped under the figure
        if comp == "ringed":                                 # the grease ring after the figure (after the count)
            ring = at(0.3) + 0.35 * ts + min(d * 0.45, 1.9 * ts) + 0.1 if counting else at(1.5)
            out.append((round(ring, 3), "scribble", -21.0))
    elif t == "bar_chart":
        n = len(sc.get("bars") or [])
        if comp == "ledger":
            out += [(round(tb(0.8 + i * 0.32, 0.55) + 0.35, 3), "scribble", -24.0) for i in range(n)]
        else:
            s0 = 0.45 if comp == "exhibit" else 0.4 if comp == "stencil" else 0.35
            step = 0.13 if comp in ("hbars", "press", "exhibit") else 0.16 if comp == "stencil" else 0.14
            out += [(round(at(s0 + i * step), 3), "tap", -24.0) for i in range(n)]
    elif t == "line_chart":
        a0 = tb(0.9, 0.4) if comp == "graph" else tb(0.8, 0.4) if comp == "acetate" else at(
            0.55 if comp == "drafted" else 0.5 if comp == "plot" else 0.45)
        out.append((round(a0, 3), "scribble" if comp in ("graph", "exhibit", "drafted", "acetate") else "whoosh", -24.0))
    elif t == "compare_table":
        n = len(sc.get("rows") or [])
        if comp == "typed":
            s = at(0.6)
            for i in range(n * 3):
                out.append((round(s + i * 0.12, 3), "typekey", -24.0))
        elif comp == "slides":                              # each slide mount laid on the light
            out += [(round(at(0.2 + j * 0.16) + 0.4, 3), "tap", -24.0) for j in range(len(sc.get("columns") or []))]
        else:
            out += [(round(at(0.4 + i * 0.15), 3), "tap", -26.0) for i in range(n)]
    elif t == "versus":
        if comp == "slides":
            out += [(round(at(0.15) + 0.4, 3), "tap", -24.0), (round(at(0.3) + 0.4, 3), "tap", -24.0)]
        elif comp == "stencil":
            if sc.get("stats"):
                out.append((round(tb(0.9, 0.5) + 0.3, 3), "paper", -18.0))   # the notice of measures taped up
        else:
            out.append((round(at(0.25), 3), "whoosh", -24.0))
    elif t == "timeline":
        n = len(sc.get("events") or [])
        b = sc.get("beats") if isinstance(sc.get("beats"), list) and len(sc.get("beats")) == n else None
        a0 = tb(0.7, 0.35) if comp == "strip" else at(0.4 if comp == "cards" else 0.45 if comp in ("chronology", "exhibit") else 0.5)
        a1 = min(d * (0.62 if comp in ("cards", "strip", "chronology", "contact", "stencil") else 0.66),
                 a0 + (2.6 if comp in ("track", "axis", "exhibit", "schedule") else 2.5 if comp == "stencil" else 2.4) * ts)
        times = b or [a0 + (a1 - a0) * i / max(1, n - 1) for i in range(n)]
        cue = "typekey" if comp == "strip" else "paper" if comp == "stencil" else "tap"
        out += [(round(x + (0.3 if comp == "stencil" else 0.0), 3), cue, -23.0) for x in times]
    elif t == "split_flap_board":
        if comp in ("board", "closeup", "perspective"):
            nr = 1 if comp == "closeup" else len(sc.get("rows") or [])
            t0 = at(0.35 if comp == "closeup" else 0.3 if comp == "perspective" else 0.25)
            span = 0.8 + nr * 0.18
            out += [(round(t0 + span * i / 36, 3), "click", -28.0) for i in range(36)]
        elif comp == "manifest":
            mi = sc.get("mark")
            if isinstance(mi, int) and mi >= 0:
                a0 = tb(0.7, 0.35)
                per = max(0.18, min(0.5, (d * 0.6 - a0) / max(1, len(sc.get("rows") or []))))
                out.append((round(min(d - 0.8, a0 + mi * per + 0.45), 3), "hit", -16.0))
    elif t == "terminal_screen":
        t0 = at(0.4 if comp == "console" else 0.35)
        cps = 60 if comp == "printout" else 40 if comp == "excerpt" else 24
        tt, keys = t0, []
        for ln in sc.get("lines") or []:
            s = str(ln.get("t") or "") if isinstance(ln, dict) else str(ln)
            cmd = bool(ln.get("cmd")) if isinstance(ln, dict) else False
            dd = max(0.25, len(s) / cps) if cmd else 0.1
            if cmd and comp not in ("printout", "excerpt"):
                keys += [round(tt + i * dd / max(1, int(dd * 9)), 3) for i in range(max(1, int(dd * 9)))]
            elif comp == "printout":
                keys.append(round(tt, 3))
            tt += dd + (0.22 if cmd else 0.09)
        if len(keys) > 32:
            keys = keys[::math.ceil(len(keys) / 32)]
        if comp == "teletype":                               # the machine prints the lines: one teletype run
            out.append((round(t0, 3), "teletype", -22.0))
        else:
            out += [(k, "typekey", -24.0) for k in keys if k < d * 0.72]
    elif t == "social":
        if sc.get("action") != "post":
            t0 = at(0.6 if comp == "phone" else 0.5)
            dt = max(0.5, min(1.0, (d * 0.62 - t0) / 3.2))
            c1 = t0 + 0.9 * dt
            c2 = c1 + 1.1 * dt if sc.get("action") == "unfollow" else c1
            if comp == "link":
                c1 = c2 = tb(1.5, 0.55)
            if comp in ("card", "phone", "link"):
                out.append((round(c1, 3), "click", -17.0))
                if c2 > c1:
                    out.append((round(c2, 3), "click", -17.0))
            if comp == "print":
                out.append((round(tb(1.2, 0.45), 3), "paper", -17.0))
    return sorted((round(a, 3), c, db) for a, c, db in out if 0 <= a < d - 0.05)


# ── demo / CLI ─────────────────────────────────────────────────────────────────────────────────────────────────────
DEMO_OUT = Path.home() / ".frontier-learn" / "autostyle2" / "build" / "kitdata"
WORLDS_ALL = ["void_black", "navy_falloff", "charcoal_light", "glass_dark", "paper_desk", "newsprint", "blueprint",
              "concrete", "light_table", "footage_sharp"]


def demo_scenes(lang: str = "en") -> list:
    """Real figures (Apollo 13 and its era) for the sheets — every type once, from the prompt examples."""
    out = []
    for t, e in TYPES.items():
        sc = json.loads(e["prompt"])
        if t == "number":
            sc["kicker"] = "A record set on 15 April 1970"
            sc["context"] = "the farthest any crew had travelled"
        if t == "counter":
            sc["kicker"] = "Saturn V"
            sc["context"] = "the rocket that launched Apollo 13, 11 April 1970"
        out.append(sc)
    if lang == "cs":
        cz = {"number": {"unit": "kilometrů od Země", "kicker": "Rekord z 15. dubna 1970",
                         "context": "nejdál, kam se kdy posádka dostala", "source": "Guinnessova kniha rekordů"},
              "counter": {"unit": "metrů na výšku", "kicker": "Saturn V", "context": "raketa, která vynesla Apollo 13"},
              "bar_chart": {"title": "Lety Apolla k Měsíci, dny letu", "unit": "dny"},
              "timeline": {"title": "Šest dní", "events": [{"date": "11. dubna 1970", "label": "Start z Kennedyho střediska"},
                                                         {"date": "13. dubna 1970", "label": "Exploduje kyslíková nádrž č. 2"},
                                                         {"date": "15. dubna 1970", "label": "Oblet odvrácené strany Měsíce"},
                                                         {"date": "17. dubna 1970", "label": "Přistání v Tichém oceánu"}]},
              "social": {"note": "konec roku 2024"}}
        out = [dict(sc, **cz.get(sc["type"], {})) for sc in out]
    return out


def edge_scenes() -> list:
    """Hard cases for the layouts (long labels, many rows, big figures, ranges, prefixes) — real figures."""
    return [
        {"type": "number", "value": "26.2", "prefix": "$", "suffix": "billion", "unit": "paid for LinkedIn",
         "context": "Microsoft's biggest deal at the time, June 2016", "source": "Microsoft"},
        {"type": "number", "value": "80000-120000", "unit": "estimated dead", "context": "a UN estimate",
         "source": "United Nations"},
        {"type": "counter", "from": "3700000000", "value": "7800000000", "from_label": "1970", "to_label": "2020",
         "unit": "people on Earth", "source": "UN World Population Prospects"},
        {"type": "bar_chart", "title": "Atmospheric CO2 at Mauna Loa, annual mean", "unit": "parts per million",
         "bars": [{"label": "1960", "value": 316.9}, {"label": "1970", "value": 325.7}, {"label": "1980", "value": 338.8},
                  {"label": "1990", "value": 354.4}, {"label": "2000", "value": 369.7}, {"label": "2010", "value": 389.9},
                  {"label": "2020", "value": 414.2}], "highlight": 6, "source": "NOAA Global Monitoring Laboratory"},
        {"type": "line_chart", "title": "Atmospheric CO2 at Mauna Loa", "unit": "parts per million, annual mean",
         "points": [[1960, 316.9], [1965, 320.0], [1970, 325.7], [1975, 331.1], [1980, 338.8], [1985, 346.1],
                    [1990, 354.4], [1995, 360.8], [2000, 369.7], [2005, 379.8], [2010, 389.9], [2015, 401.0],
                    [2020, 414.2]], "mark": 11, "note": "above 400 for a whole year", "source": "NOAA"},
        {"type": "compare_table", "title": "The Apollo lunar landings", "columns": ["Apollo 11", "Apollo 12", "Apollo 14", "Apollo 15"],
         "rows": [{"label": "Launch", "cells": ["16 Jul 1969", "14 Nov 1969", "31 Jan 1971", "26 Jul 1971"]},
                  {"label": "Commander", "cells": ["Armstrong", "Conrad", "Shepard", "Scott"]},
                  {"label": "Landing site", "cells": ["Tranquility", "Storms", "Fra Mauro", "Hadley Rille"]},
                  {"label": "Rover", "cells": ["no", "no", "no", "yes"]}], "highlight_col": 3, "source": "NASA"},
        {"type": "timeline", "title": "The Apollo programme", "events": [
            {"date": "25 May 1961", "label": "Kennedy asks Congress for the Moon"},
            {"date": "27 January 1967", "label": "The Apollo 1 fire kills three astronauts"},
            {"date": "21 December 1968", "label": "Apollo 8 leaves for the Moon"},
            {"date": "20 July 1969", "label": "Apollo 11 lands"},
            {"date": "13 April 1970", "label": "Apollo 13: an oxygen tank explodes"},
            {"date": "14 December 1972", "label": "Apollo 17 leaves the Moon, the last crew"}], "mark": 4},
        {"type": "split_flap_board", "title": "Apollo crews", "columns": ["Mission", "Commander", "Result"],
         "rows": [["APOLLO 7", "SCHIRRA", "EARTH ORBIT"], ["APOLLO 8", "BORMAN", "LUNAR ORBIT"],
                  ["APOLLO 9", "MCDIVITT", "EARTH ORBIT"], ["APOLLO 10", "STAFFORD", "LUNAR ORBIT"],
                  ["APOLLO 11", "ARMSTRONG", "LANDED"], ["APOLLO 12", "CONRAD", "LANDED"],
                  ["APOLLO 13", "LOVELL", "ABORTED"]], "mark": 6},
        {"type": "terminal_screen", "title": "layout test: a shell session", "lines": [
            "$ echo \"Houston, we've had a problem.\"", "Houston, we've had a problem.", "$ date -u -d @0",
            "Thu Jan  1 00:00:00 UTC 1970", "$ python3 -c \"print(2**10)\"", "1024", "$ printf '%s\\n' Odyssey Aquarius",
            "Odyssey", "Aquarius", "$ seq -s ' ' 10 -1 1", "10 9 8 7 6 5 4 3 2 1"], "mark": 10},
        {"type": "social", "platform": "x", "action": "follow", "from": {"name": "Side A (layout test)", "handle": "side_a"},
         "to": {"name": "Side B (layout test)", "handle": "side_b", "followers": 48200}, "note": "layout test"},
    ]


def _render(jobs: list, log=print) -> list:
    import creative
    return creative._render_frames(jobs, log=log)


def _jobs(scenes: list, worlds: list, times_of, lang: str = "en", extra=None) -> tuple:
    import creative
    imgs, clip = creative._demo_media()
    still = ""
    if clip is not None:
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="crdata_"))
        try:
            im, _ = creative.sharp_still(clip, tmp)
            still = creative.jpeg_uri(im, 86) if im is not None else ""
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
    jobs, keys = [], []
    for sc0 in scenes:
        for w in worlds:
            sc = json.loads(json.dumps(sc0))
            if not normalise(sc, lang):
                print(f"  demo: {sc0.get('type')} did not normalise")
                continue
            if sc["type"] == "social":
                sc["ui_font"] = ui_font_uri()
            sc["duration"] = float(sc.get("duration") or TYPES[sc["type"]]["s"])
            sc["seed"] = 11 + 7 * len(jobs)
            if still:
                sc["still"] = still
            look = creative.demo_look(w)
            look["creative"]["lang"] = lang
            if extra:
                extra(sc, look, w)
            jobs.append((sc, look, times_of(sc)))
            keys.append((sc["type"], w))
    return jobs, keys


CLOSE_PAIRS = [("navy_falloff", "glass_dark"), ("paper_desk", "newsprint"), ("charcoal_light", "concrete"),
               ("void_black", "navy_falloff"), ("void_black", "glass_dark")]
# worlds of one family (instrument / sheet / light page / type on dark): at most 3 of the 10 data types in one comp
LOOKALIKE_PAIRS = [("navy_falloff", "blueprint"), ("paper_desk", "concrete"), ("newsprint", "light_table"),
                   ("void_black", "footage_sharp")]
LOOKALIKE_MAX = 3


def _layout_check() -> int:
    """The JS layout tables == lookreg.creative.DATA_LAYOUT; every named composition is drawn; >= 3 comps per type;
    the close world pairs never share a data composition; the look-alike pairs share at most LOOKALIKE_MAX; every
    other pair of offered worlds is reported (the most shared)."""
    js = KIT_JS.read_text(encoding="utf-8")
    lay = layout()
    bad = 0
    close = CLOSE_PAIRS
    for t in TYPES:
        m = re.search(r"CR\.scene\('" + t + r"',\s*\{\s*s:\s*[\d.]+,\s*layout:\s*\{([^}]*)\}", js)
        if not m:
            print(f"  MISSING CR.scene('{t}') with a layout table")
            bad += 1
            continue
        jrow = dict(re.findall(r"(\w+):\s*'(\w+)'", m.group(1)))
        row = lay.get(t) or {}
        if jrow != row:
            bad += 1
            print(f"  {t}: JS {jrow} != registry {row}")
        nxt = js.find("CR.scene('", m.end())
        prev = js.rfind("CR.scene('", 0, m.start())
        body = js[(prev + 10 if prev >= 0 else 0): nxt if nxt > 0 else len(js)]   # comps may be built before the call
        comps = set(re.findall(r"^\s{4,6}(\w+): (?:\{ build\(\)|cnt\.\w+,)", body, flags=re.M))
        for w, c in row.items():
            if c not in comps:
                bad += 1
                print(f"  {t}: world {w} names composition {c!r}, not drawn")
        if len(set(row.values())) < 3:
            bad += 1
            print(f"  {t}: only {len(set(row.values()))} compositions")
        for a, b in close:
            if row.get(a) and row.get(a) == row.get(b):
                bad += 1
                print(f"  {t}: close pair {a} / {b} share {row[a]!r}")
        print(f"  {t}: {len(set(row.values()))} compositions — " + ", ".join(sorted(set(row.values()))))
    share = lambda a, b: [t for t in TYPES if (lay.get(t) or {}).get(a) and (lay.get(t) or {}).get(a) == (lay.get(t) or {}).get(b)]  # noqa: E731
    for a, b in LOOKALIKE_PAIRS:
        sh = share(a, b)
        if len(sh) > LOOKALIKE_MAX:
            bad += 1
            print(f"  look-alike pair {a} / {b} shares {len(sh)} > {LOOKALIKE_MAX}: {', '.join(sh)}")
        else:
            print(f"  look-alike pair {a} / {b}: {len(sh)} shared ({', '.join(sh) or '-'})")
    offered = WORLDS_ALL
    worst = sorted(((len(share(a, b)), a, b) for i, a in enumerate(offered) for b in offered[i + 1:]), reverse=True)[:4]
    print("  most shared of all pairs: " + "; ".join(f"{a}/{b} {n}" for n, a, b in worst))
    print("data layouts OK" if not bad else f"{bad} data layout problem(s)")
    return 1 if bad else 0


def demo(argv: list) -> int:
    import creative
    cmd = argv[0] if argv else "sheet"
    opt = {}
    for i, a in enumerate(argv[1:]):
        if a.startswith("--"):
            opt[a[2:]] = argv[i + 2] if i + 2 < len(argv) else ""
    out_dir = Path(opt.get("out") or DEMO_OUT)
    if cmd == "layouts":
        return _layout_check()
    lang = opt.get("lang") or "en"
    scenes = edge_scenes() if opt.get("set") == "edge" else demo_scenes(lang)
    only = [s for s in (opt.get("types") or "").split(",") if s]
    if only:
        scenes = [s for s in scenes if s["type"] in only]
    worlds = [w for w in (opt.get("worlds") or ",".join(WORLDS_ALL)).split(",") if w]
    tag = opt.get("tag") or "_".join(worlds)[:60]
    if cmd == "sheet":
        jobs, keys = _jobs(scenes, worlds, lambda sc: [round(min(sc["duration"] - 0.1, max(2.4, sc["duration"] * 0.8)), 3)], lang)
        fr = _render(jobs)
        rows = [sc["type"] for sc in scenes]
        cells = [[fr[i * len(worlds) + j][0] if fr[i * len(worlds) + j] else None for j in range(len(worlds))] for i in range(len(rows))]
        p = creative._sheet(rows, worlds, cells, out_dir / f"sheet_data_{tag}.jpg", title=f"creative kit — data scenes x worlds ({tag}, {lang})")
        bad = sum(1 for f in fr if not f or f[0] is None)
        print(f"sheet -> {p} ({bad} failed)")
        return 1 if bad else 0
    if cmd in ("strip", "minstrip"):
        def times(sc):
            d = sc["duration"] if cmd == "strip" else float(TYPES[sc["type"]]["min_s"])
            sc["duration"] = d
            return [round(d * f, 3) for f in (0.08, 0.25, 0.5, 0.97)]
        bad = 0
        for w in worlds:
            jobs, keys = _jobs(scenes, [w], times, lang, extra=(lambda sc, look, w_: sc.update(d0=TYPES[sc["type"]]["s"])) if cmd == "minstrip" else None)
            fr = _render(jobs)
            bad += sum(1 for f in fr if not f or f[0] is None)
            p = creative._sheet([f"{k[0]}" + (f" ({TYPES[k[0]]['min_s']:.1f} s)" if cmd == "minstrip" else "") for k in keys],
                                ["8 %", "25 %", "50 %", "97 %"], fr, out_dir / f"{cmd}_{w}.jpg", cw=480,
                                title=f"creative kit — data {'motion strips' if cmd == 'strip' else 'cut to min_s'}, {w}")
            print(f"{cmd} -> {p}")
        return 1 if bad else 0
    if cmd == "platforms":
        base = json.loads(TYPES["social"]["prompt"])
        post = {"type": "social", "platform": "x", "action": "post", "from": {"name": "NASA History Office"},
                "text": "Apollo 13 splashed down in the Pacific on 17 April 1970, at 12:07 p.m. CST.", "note": "example post layout"}
        rows, sc_list = [], []
        for plat in ("instagram", "x", "tiktok", "youtube", "facebook", "threads"):
            for act in ("unfollow", "follow"):
                sc_list.append(dict(base, platform=plat, action=act))
                rows.append(f"{plat} {act}")
        sc_list.append(dict(base, platform="instagram", action="unfollow", mutual=True, heart=True))
        rows.append("ig mutual + heart")
        jobs = []
        for sc0 in sc_list:
            sc = json.loads(json.dumps(sc0))
            normalise(sc, lang)
            sc.update(ui_font=ui_font_uri(), duration=TYPES["social"]["s"], seed=17)
            look = creative.demo_look("void_black")
            jobs.append((sc, look, [0.2 * sc["duration"], 0.33 * sc["duration"], 0.48 * sc["duration"], sc["duration"] - 0.1]))
        sc = json.loads(json.dumps(post))
        normalise(sc, lang)
        sc.update(ui_font=ui_font_uri(), duration=TYPES["social"]["s"], seed=17)
        jobs.append((sc, creative.demo_look("void_black"), [0.2 * sc["duration"], 0.33 * sc["duration"], 0.48 * sc["duration"], sc["duration"] - 0.1]))
        rows.append("x post")
        fr = _render(jobs)
        p = creative._sheet(rows, ["20 %", "33 %", "48 %", "end"], fr, out_dir / "sheet_social_platforms.jpg", cw=480,
                            title="creative kit — social: platform skins x follow / unfollow / post (void_black card)")
        print(f"platforms -> {p}")
        return 0
    if cmd == "photos":
        # the photo layouts of versus / social with the fixture pictures under PLACEHOLDER names (no real person named)
        imgs, _clip = creative._demo_media()
        ph1, ph2 = creative.photo_uri(imgs[0], 900), creative.photo_uri(imgs[-1], 900)
        vs = {"type": "versus", "title": "photo layout test (placeholder names)", "left": {"name": "Side A", "sub": "placeholder", "photo": ph1},
              "right": {"name": "Side B", "sub": "placeholder", "photo": ph2},
              "stats": [{"label": "Measure one", "left": "12", "right": "9", "win": "left"}, {"label": "Measure two", "left": "3", "right": "5"}]}
        so = {"type": "social", "platform": "instagram", "action": "unfollow", "from": {"name": "Account A", "photo": ph1},
              "to": {"name": "Account B", "handle": "account_b", "followers": 1204, "photo": ph2}, "note": "photo layout test"}
        ws = [w for w in (opt.get("worlds") or "void_black,navy_falloff,glass_dark,paper_desk,newsprint").split(",") if w]
        jobs, keys = _jobs([vs, so], ws, lambda sc: [round(sc["duration"] - 0.15, 3)], lang)
        fr = _render(jobs)
        cells = [[fr[i * len(ws) + j][0] if fr[i * len(ws) + j] else None for j in range(len(ws))] for i in range(2)]
        p = creative._sheet(["versus", "social"], ws, cells, out_dir / "sheet_data_photos.jpg", title="creative kit — data scenes with photos (placeholder names, layout test)")
        print(f"photos -> {p}")
        return 0
    if cmd in ("glows", "anims", "placements"):
        by = {sc["type"]: sc for sc in demo_scenes(lang)}
        if cmd == "glows":
            from lookreg import common as _lc
            rows = list(_lc.GLOW_FAMILIES)
            cols = [("number", "void_black"), ("bar_chart", "void_black"), ("line_chart", "navy_falloff"), ("timeline", "glass_dark")]
            make = lambda r, c: (by[c[0]], {"glow": {"family": r, "strength": 0.8}}, c[1], None)     # noqa: E731
            title, name = "creative kit — data scenes x glow families (strength .8)", "sheet_data_glows.jpg"
        elif cmd == "anims":
            rows = list(REG.TEXT_ANIMS) if REG is not None else ["mask_wipe"]
            cols = [("number", "8 %"), ("number", "20 %"), ("number", "100 %"), ("versus", "40 %")]
            make = lambda r, c: (by[c[0]], {"text_anim": {"hero": r, "label": "mask_wipe"}},           # noqa: E731
                                 "concrete" if r == "stamp" else "charcoal_light", c[1])
            title, name = "creative kit — data scenes x hero text animations (number: charcoal; stamp: concrete)", "sheet_data_anims.jpg"
        else:
            rows = list(REG.PLACEMENTS) if REG is not None else ["lower_left"]
            cols = [("number", "footage_sharp"), ("counter", "void_black"), ("number", "void_black")]
            make = lambda r, c: (by[c[0]], {"placement": r}, c[1], None)                              # noqa: E731
            title, name = "creative kit — data scenes x placements", "sheet_data_placements.jpg"
        jobs = []
        imgs, clip = creative._demo_media()
        still = ""
        if clip is not None:
            import tempfile
            import shutil
            tmp = Path(tempfile.mkdtemp(prefix="crdata_"))
            try:
                im, _ = creative.sharp_still(clip, tmp)
                still = creative.jpeg_uri(im, 86) if im is not None else ""
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        for r in rows:
            for c in cols:
                sc0, cre, world, when = make(r, c)
                sc = json.loads(json.dumps(sc0))
                normalise(sc, lang)
                sc.update(duration=TYPES[sc["type"]]["s"], seed=19, still=still)
                look = creative.demo_look(world)
                look["creative"].update(cre)
                look["creative"]["lang"] = lang
                d = sc["duration"]
                t = {"8 %": .08 * d, "20 %": .2 * d, "40 %": .4 * d, "100 %": d - .15}.get(when, round(d * .8, 3))
                jobs.append((sc, look, [t]))
        fr = _render(jobs)
        cells = [[fr[i * len(cols) + j][0] if fr[i * len(cols) + j] else None for j in range(len(cols))] for i in range(len(rows))]
        p = creative._sheet([str(r) for r in rows], [f"{a} · {b}" for a, b in cols], cells, out_dir / name, cw=560, title=title)
        print(f"{cmd} -> {p}")
        return 0
    if cmd == "check":
        jobs, keys = _jobs(scenes, worlds, lambda sc: [0.0, sc["duration"] * 0.5, sc["duration"] - 0.05], lang)
        fr = _render(jobs)
        bad = 0
        for (t, w), f in zip(keys, fr):
            okk = bool(f and f[0] is not None)
            bad += 0 if okk else 1
            if not okk:
                print(f"FAIL {t} / {w}")
        print(f"{len(fr) - bad}/{len(fr)} ok")
        return 1 if bad else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(demo(sys.argv[1:]))
