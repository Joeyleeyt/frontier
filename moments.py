#!/usr/bin/env python3
"""moments.py — MOMENTS: the story moments a documentary must not play over plain footage (engine v6).

A death toll becomes N human figures that appear while the count rolls and SLAMS on the spoken number; a big figure
rolls and lands; money stacks up; two quantities stand side by side; a list flies in item by item; a date stamps,
blurs in or flickers on; a quoted line is highlighted on its page; a place is pinged on a dark map; the thesis lands
in kinetic type. The scenes are the kit `moments` (assets/kits/moments.js, KITS["moments"] in kits.py); this module
FINDS the sentences that deserve one, fills each scene with ONLY what the narration says (never a computed or
invented figure), times it on the word clock (the picture lands 0-4 f before the number word), renders it through
kits.render and hands the timeline [(start, path, dur)] like kits.generate does.

    python moments.py plan JOB [--max N]      -> JOB/moments.json (the plan: device, fields, start, hit, why)
    python moments.py render JOB [--force]    -> JOB/motion/moment_NN_<device>.mp4 + .sfx.json, JOB/sound_marks.json
    python moments.py demo OUT_DIR            -> one scene of every device (the kit's own samples)

Engine hook (HOOKS/moments.md): SCENE_DLCS gets "moments" (add_to_timeline below) behind look.v6.moments.
"""

import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FPS = 30
VERSION = 1

# ── the kit (registered by kits.py: KITS["moments"] = moments.KIT_SPEC) ─────────────────────────────────────────────
KIT_SPEC = {
    "label": "MOMENTS",
    "fonts": [("Mo Num", "Anton-Regular.ttf", "400", "normal"), ("Mo Cond", "Oswald.ttf", "200 700", "normal"),
              ("Mo Black", "Montserrat-Black.ttf", "900", "normal"), ("Mo Mono", "SpaceMono-Bold.ttf", "700", "normal"),
              ("Mo Type", "CourierPrime.ttf", "400", "normal"), ("Mo Type", "CourierPrime-Bold.ttf", "700", "normal"),
              ("Mo Stamp", "SpecialElite.ttf", "400", "normal"), ("Mo Serif", "EB-Garamond.ttf", "400 800", "normal"),
              ("Mo Serif", "EB-Garamond-Italic.ttf", "400 800", "italic")],
    "palette": {"void": "#070708", "ink": "#F2F0EB", "red": "#E3262B", "dim": "#8A8A8E", "amber": "#FFB000",
                "paper": "#EDE7D8", "highlight": "#F5E14B"},
    "types": {"toll": 5.5, "counter": 4.2, "money": 4.6, "compare": 5.2, "list": 5.5, "date": 3.6, "quote": 6.0,
              "mapping": 4.6, "kinetic": 3.8},
    "min_s": {"toll": 3.4, "counter": 2.6, "money": 3.0, "compare": 3.6, "list": 3.4, "date": 2.4, "quote": 4.0,
              "mapping": 3.0, "kinetic": 2.4},
    "prompt": """- graphic — a MOMENTS device (3-7 s; moments.py places them itself on the word clock), one of:
  {"tool": "graphic", "type": "toll", "value": 36, "total": 97, "mode": "deaths", "unit": "people die", "sub": "of 97 aboard", "hit": 1.1, "fall_at": 1.9}
  {"tool": "graphic", "type": "counter", "value": 2300, "unit": "tons of ammonium nitrate", "kicker": "nearly", "hit": 1.2}
  {"tool": "graphic", "type": "money", "value": 5800, "prefix": "$", "unit": "in twenty-dollar bills", "hit": 1.4}
  {"tool": "graphic", "type": "compare", "a": {"label": "typical salary", "value": 22000, "prefix": "$"}, "b": {"label": "samsung salary", "value": 70000, "prefix": "$"}, "a_at": 0.9, "hit": 2.2}
  {"tool": "graphic", "type": "list", "items": ["the leak", "the spark", "the paint"], "item_at": [0.5, 1.3, 2.1], "hit": 2.1}
  {"tool": "graphic", "type": "date", "variant": "ink", "text": "May 6, 1937", "place": "Lakehurst, New Jersey", "hit": 1.0}
  {"tool": "graphic", "type": "quote", "text": "Neither the leak nor the spark was ever proven.", "key": "was ever proven", "key_at": 2.0, "key_dur": 0.9, "hit": 0.7}
  {"tool": "graphic", "type": "mapping", "label": "New Jersey", "sub": "Lakehurst · May 6, 1937", "hit": 1.3}
  {"tool": "graphic", "type": "kinetic", "line": ["It", "flies", "on", "hydrogen."], "word_at": [0.3, 0.55, 0.85, 1.05], "key": [3], "hit": 1.05}
  toll = a death toll / a count of people as figures (deaths fall, a known total stays grey); counter = one big figure;
  money = a sum; compare = two figures said in one breath; list = 2-5 items said one after another; date = a year, a
  date or a clock time (film | ink | led); quote = a line the narration quotes; mapping = the place the story stands
  in; kinetic = the thesis. Every value and word must be the narration's own.""",
}


# ── sound: each device's marks on the seconds its page gives each beat (sfx.py BANK names) ─────────────────────────
# SOUND L8: a hole before every big hit — with sc["silence"] (s) nothing sounds in [hit - silence, hit): the build-up
# (a reverse swell) culminates INTO the hole, the hit lands on the picture (+1 f). L10: low, literal, in the gaps.
def sound_marks(sc: dict) -> list:
    t, d = str(sc.get("type") or ""), float(sc.get("duration", 4.0))
    hit = float(sc.get("hit", 1.0))
    sil = max(0.0, float(sc.get("silence") or 0))
    out = []

    def m(at, name, db):
        if -0.05 <= at < d:
            out.append((round(max(0.0, at), 3), name, float(db)))

    def build(t0, t1, name="clock_tick", every=0.1, db=-19.0, cap=14):
        k, at = 0, t0
        while at < t1 - 1e-3 and k < cap:
            m(at, name, db - 2.0 * (k % 2))
            at += every
            k += 1

    pre = hit - sil
    if t == "toll":
        m(pre, "reverse_swell", -9.0)
        build(0.06, pre - 0.05, "clock_tick", max(0.08, (pre - 0.1) / 12), -18.0)
        m(hit + 1 / FPS, "hit", -1.5)
        m(hit + 1 / FPS, "sub_drop", -5.0)
        if str(sc.get("mode") or "deaths") == "deaths":
            fall = float(sc.get("fall_at") or hit + 0.9)
            m(fall + 0.3, "rumble", -11.0)
            m(fall + 0.35, "stamp_thud", -13.0)
    elif t == "counter":
        build(0.04, pre - 0.05, "clock_tick", 0.09, -20.0, 16)
        m(pre, "riser", -12.0)
        m(hit + 1 / FPS, "hit", -2.0)
        m(hit + 1 / FPS, "stamp_thud", -7.0)
    elif t == "money":
        build(0.1, pre - 0.05, "paper", 0.22, -17.0, 8)
        m(pre, "reverse_swell", -12.0)
        m(hit + 1 / FPS, "stamp_thud", -4.0)
        m(hit + 1 / FPS, "hit", -6.0)
    elif t == "compare":
        a_at = float(sc.get("a_at") or max(0.6, hit - 1.4))
        m(max(0.0, a_at - 0.75), "whoosh", -14.0)
        m(a_at + 1 / FPS, "tap", -10.0)
        m(max(0.0, hit - 0.75), "whoosh", -12.0)
        m(hit + 1 / FPS, "hit", -4.0)
    elif t == "list":
        ats = [float(x) for x in (sc.get("item_at") or [])] or [hit]
        for i, a in enumerate(ats):
            m(a - 0.22, "whip", -12.0)
            m(a + 1 / FPS, "hit" if i == len(ats) - 1 else "tap", -5.0 if i == len(ats) - 1 else -11.0)
    elif t == "date":
        v = str(sc.get("variant") or "film")
        if v == "ink":
            build(0.05, min(pre, 0.05 + len(str(sc.get("place") or "")) / 30.0), "typekey", 0.07, -17.0, 18)
            m(hit, "stamp_thud", -2.0)
            m(hit + 0.02, "paper", -12.0)
        elif v == "led":
            n = len(re.sub(r"[^0-9]", "", str(sc.get("text") or ""))) or 4
            build(max(0.0, hit - 0.75), pre, "blip8", 0.6 / n, -15.0, n)
            m(hit + 1 / FPS, "hit", -6.0)
            m(hit, "flash", -14.0)
        else:
            m(pre, "riser", -11.0)
            m(hit + 1 / FPS, "hit", -5.0)
    elif t == "quote":
        m(max(0.0, hit - 0.35), "whoosh", -13.0)
        m(hit, "paper", -5.0)
        if sc.get("key"):
            m(float(sc.get("key_at") or hit + 0.5), "scribble", -15.0)
    elif t == "mapping":
        m(0.0, "whoosh", -12.0)
        m(pre, "reverse_swell", -14.0)
        m(hit + 1 / FPS, "hit", -7.0)
        m(hit + 1 / FPS, "ping", -13.0)
    elif t == "kinetic":
        ats = [float(x) for x in (sc.get("word_at") or [])]
        keys = [int(k) for k in (sc.get("key") or [])]
        last = max(keys) if keys else len(ats) - 1
        for i, a in enumerate(ats):
            if i == last:
                m(a - 0.067 - sil, "reverse_swell", -10.0)
                m(a - 0.067 + 1 / FPS, "hit", -2.0)
                m(a - 0.067 + 1 / FPS, "sub_drop", -7.0)
            elif i < last:
                m(a - 0.067 + 1 / FPS, "tap", -15.0)
    if sil > 0:                                          # the hole: nothing but the swell's tail before the hit
        out = [x for x in out if not (hit - sil + 0.02 <= x[0] < hit - 0.01)]
    return sorted(out)


# ── MAPPING's ground: a dark snippet of the world around the place, cut from Frontier's own map data ────────────────
# (assets/maps/geo_mid.json = Natural Earth 50m countries + admin1, gazetteer.json); projected here (Mercator) into a
# 3200 x 1800 map canvas with the place at its centre, so the page only draws polygons once.
_TOPO: dict = {}


def _topo():
    if "d" not in _TOPO:
        d = json.loads((HERE / "assets" / "maps" / "geo_mid.json").read_text(encoding="utf-8"))
        (sx, sy), (tx, ty) = d["transform"]["scale"], d["transform"]["translate"]
        arcs = []
        for a in d["arcs"]:
            x = y = 0
            pts = []
            for dx, dy in a:
                x += dx
                y += dy
                pts.append((x * sx + tx, y * sy + ty))
            arcs.append(pts)
        _TOPO["d"], _TOPO["arcs"] = d, arcs
    return _TOPO["d"], _TOPO["arcs"]


def _rings(geom: dict, arcs: list) -> list:
    def ring(idx):
        out = []
        for k, i in enumerate(idx):
            pts = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(pts if k == 0 else pts[1:])
        return out
    a = geom.get("arcs") or []
    if geom.get("type") == "Polygon":
        return [ring(r) for r in a]
    if geom.get("type") == "MultiPolygon":
        return [ring(r) for poly in a for r in poly]
    return []


def _merc(lat: float) -> float:
    lat = max(-85.0, min(85.0, lat))
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def _gaz():
    if "g" not in _TOPO:
        _TOPO["g"] = json.loads((HERE / "assets" / "maps" / "gazetteer.json").read_text(encoding="utf-8"))
    return _TOPO["g"]


def _fold(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c)).lower().strip()


def find_place(name: str):
    """{kind city|admin1|country, name, lon, lat, bbox, id, a3} for a place name, or None (Frontier's gazetteer only)."""
    g, key = _gaz(), _fold(name)
    if not key or len(key) < 3:
        return None
    best = None
    for kind in ("countries", "admin1", "cities"):
        for r in g[kind]:
            names = [r.get("name"), r.get("en"), r.get("formal"), r.get("gns"), r.get("alt")] + list(r.get("names") or [])
            if any(_fold(n) == key for n in names if n):
                if kind == "cities":
                    cand = {"kind": "city", "name": r["name"], "lon": r["lon"], "lat": r["lat"], "a3": r.get("a3"),
                            "pop": r.get("pop") or 0}
                    if best is None or (best["kind"] == "city" and cand["pop"] > best.get("pop", 0)):
                        best = cand
                elif best is None:
                    lon, lat = r.get("label") or [0, 0]
                    best = {"kind": "country" if kind == "countries" else "admin1", "name": r["name"], "lon": lon,
                            "lat": lat, "bbox": r.get("bbox"), "id": r.get("id"), "a3": r.get("a3") or r.get("id")}
        if best is not None and kind != "cities":
            break
    return best


def map_geo(place: dict, hi: dict = None, w: int = 3200, h: int = 1800) -> dict:
    """{w, h, land, lines, hi, pt} — the map around `place` in map pixels; `hi` (a region record) is lit red."""
    d, arcs = _topo()
    lon0, lat0 = float(place["lon"]), float(place["lat"])
    box = (hi or place).get("bbox") if (hi or place).get("kind") != "city" else None
    span = 7.0
    if box:
        span = max(3.0, min(70.0, (box[2] - box[0]) * 2.4, ))
        span = max(span, (_merc(box[3]) - _merc(box[1])) * 2.4 * w / h)
    k = w / span
    cx, cy = lon0, _merc(lat0)
    P = lambda lo, la: (round((lo - cx) * k + w / 2, 1), round(h / 2 - (_merc(la) - cy) * k, 1))
    lo_min, lo_max = cx - span * 0.75, cx + span * 0.75
    la_span = span * h / w * 0.75

    def inview(r):                                      # the ring's box meets the view (a big country's samples
        xs, ys = [p[0] for p in r], [_merc(p[1]) for p in r]   # may all lie outside it)
        return min(xs) <= lo_max and max(xs) >= lo_min and min(ys) <= cy + la_span and max(ys) >= cy - la_span

    def flat(r, step=2.5):
        out, last = [], None
        for lo, la in r:
            p = P(lo, la)
            if last is None or abs(p[0] - last[0]) + abs(p[1] - last[1]) >= step:
                out.extend(p)
                last = p
        return out
    land, lines, hip = [], [], []
    for gm in d["objects"]["countries"]["geometries"]:
        for r in _rings(gm, arcs):
            if inview(r):
                land.append(flat(r))
    for gm in d["objects"]["admin1"]["geometries"]:
        rings = _rings(gm, arcs)
        if hi and hi.get("kind") == "admin1" and gm.get("id") == hi.get("id"):
            hip += [flat(r, 1.5) for r in rings]
        for r in rings:
            if inview(r):
                lines.append(flat(r, 4.0))
    if hi and hi.get("kind") == "country":
        for gm in d["objects"]["countries"]["geometries"]:
            if str((gm.get("properties") or {}).get("id") or gm.get("id") or "") in (hi.get("id"), hi.get("a3")):
                hip += [flat(r, 1.5) for r in _rings(gm, arcs)]
    return {"w": w, "h": h, "land": land, "lines": lines, "hi": hip, "pt": [w / 2, h / 2]}


def prep(sc: dict) -> dict:
    """kits.build_html's prop step for this kit: a mapping scene without its ground gets one from its label."""
    if sc.get("type") == "mapping" and not sc.get("geo"):
        place = find_place(str(sc.get("place") or sc.get("label") or ""))
        if place:
            sc["geo"] = map_geo(place, hi=place if place["kind"] != "city" else None)
    return sc


# ── numbers as the narration SAYS them (spelled or digits; EN + CZ/PL/DE basics) ─────────────────────────────────────
_U = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
      "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
      "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
      "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
      # cs
      "jeden": 1, "jedna": 1, "jedno": 1, "dva": 2, "dve": 2, "tri": 3, "ctyri": 4, "pet": 5, "sest": 6, "sedm": 7,
      "osm": 8, "devet": 9, "deset": 10, "jedenact": 11, "dvanact": 12, "trinact": 13, "ctrnact": 14, "patnact": 15,
      "sestnact": 16, "sedmnact": 17, "osmnact": 18, "devatenact": 19, "dvacet": 20, "tricet": 30, "ctyricet": 40,
      "padesat": 50, "sedesat": 60, "sedmdesat": 70, "osmdesat": 80, "devadesat": 90,
      # pl
      "dwa": 2, "dwie": 2, "trzy": 3, "cztery": 4, "piec": 5, "szesc": 6, "siedem": 7, "osiem": 8, "dziewiec": 9,
      "dziesiec": 10, "jedenascie": 11, "dwanascie": 12, "trzynascie": 13, "czternascie": 14, "pietnascie": 15,
      "szesnascie": 16, "siedemnascie": 17, "osiemnascie": 18, "dziewietnascie": 19, "dwadziescia": 20,
      "trzydziesci": 30, "czterdziesci": 40, "piecdziesiat": 50, "szescdziesiat": 60, "siedemdziesiat": 70,
      "osiemdziesiat": 80, "dziewiecdziesiat": 90,
      # de
      "eins": 1, "ein": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "funf": 5, "sechs": 6, "sieben": 7, "acht": 8,
      "neun": 9, "zehn": 10, "elf": 11, "zwolf": 12, "zwanzig": 20, "dreissig": 30, "vierzig": 40, "funfzig": 50,
      "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}
_HUND = {"hundred": 100, "sto": 100, "ste": 100, "sta": 100, "set": 100, "hundert": 100,
         "dwiescie": 200, "trzysta": 300, "czterysta": 400, "piecset": 500, "szescset": 600, "siedemset": 700,
         "osiemset": 800, "dziewiecset": 900, "dwustu": 200, "trzystu": 300, "czterystu": 400, "pieciuset": 500,
         "szesciuset": 600, "siedmiuset": 700, "osmiuset": 800, "dziewieciuset": 900, "dveste": 200, "trista": 300,
         "ctyrista": 400, "petset": 500, "sestset": 600, "sedmset": 700, "osmset": 800, "devetset": 900}
_SCALE = {"thousand": 10 ** 3, "tisic": 10 ** 3, "tisice": 10 ** 3, "tysiac": 10 ** 3, "tysiace": 10 ** 3,
          "tysiecy": 10 ** 3, "tysiaca": 10 ** 3, "tausend": 10 ** 3, "million": 10 ** 6, "millions": 10 ** 6, "milion": 10 ** 6,
          "miliony": 10 ** 6, "milionu": 10 ** 6, "milionow": 10 ** 6, "millionen": 10 ** 6, "billion": 10 ** 9,
          "miliarda": 10 ** 9, "miliardy": 10 ** 9, "miliard": 10 ** 9, "miliardow": 10 ** 9, "milliarde": 10 ** 9,
          "milliarden": 10 ** 9, "trillion": 10 ** 12}
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
        "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15,
        "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19, "twentieth": 20, "thirtieth": 30}
CUR_WORDS = {"dollars": "$", "dollar": "$", "euros": "€", "euro": "€", "eur": "€", "pounds": "£", "korun": " Kč",
             "koruny": " Kč", "kc": " Kč", "zlotych": " zł", "zloty": " zł", "zl": " zł", "dolaru": "$", "dolary": "$",
             "dolarech": "$", "dolarow": "$", "dolarach": "$", "dolarami": "$", "dollar": "$", "pfund": "£",
             "funtow": "£", "liber": "£"}
TIME_UNITS = set("""second seconds minute minutes hour hours day days week weeks month months year years decade decades
century centuries sekund minut hodin hodiny dni dnu den tydnu tydny mesicu mesice let roku roky rok lat lata lata
miesiecy miesiace tygodni godzin sekunden minuten stunden tage tagen wochen monate monaten jahre jahren""".split())
_DIG = re.compile(r"^(?P<cur>US\$|\$|€|£)?(?P<n>\d{1,3}(?:[,   ]\d{3})+|\d+(?:[.,]\d+)?)(?P<tail>st|nd|rd|th|%|k|m|bn)?$", re.I)


def _key(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _fold(w))


def _de_compound(k: str):
    m = re.fullmatch(r"(ein|zwei|drei|vier|funf|sechs|sieben|acht|neun)und(zwanzig|dreissig|vierzig|funfzig|sechzig|siebzig|achtzig|neunzig)", k)
    return _U[m.group(1)] + _U[m.group(2)] if m else None


def numbers(text: str) -> list:
    """[{v, i0, i1, words, cur, pct, year, ordinal, dec}] — every number in a sentence as it is said, with the token
    span it takes (tokens = text.split()). "ninety-seven" -> 97, "2,300" -> 2300, "seven twenty-five" stays two."""
    toks = str(text or "").split()
    out, i = [], 0
    while i < len(toks):
        raw = toks[i].strip("\"'“”„()[]{}…;:!?")
        raw_c = raw.rstrip(".,")
        mc = re.fullmatch(r"(\d{1,2})[:.](\d{2})(?:\s*(am|pm|a\.m|p\.m))?", raw_c, re.I)
        if mc and int(mc.group(1)) <= 24 and int(mc.group(2)) < 60 and (":" in raw_c or (i and _key(toks[i - 1]) in ("at", "um", "o", "w", "v"))):
            out.append({"v": int(mc.group(1)) + int(mc.group(2)) / 100.0, "i0": i, "i1": i + 1, "cur": "", "pct": False,
                        "ordinal": False, "year": False, "dec": 2, "clock": f"{int(mc.group(1))}:{mc.group(2)}"})
            i += 1
            continue
        m = _DIG.match(raw_c)
        if m:
            n = m.group("n")
            grouped = bool(re.search(r"[,   ]\d{3}$", n)) and not re.fullmatch(r"\d+[.,]\d{1,2}", n)
            v = float(re.sub(r"[^\d]", "", n)) if grouped else float(n.replace(",", "."))
            dec = 0 if grouped or "." not in n.replace(",", ".") else len(n.replace(",", ".").split(".")[1])
            tail = (m.group("tail") or "").lower()
            j = i + 1
            if j < len(toks) and _key(toks[j]) in _SCALE:
                v *= _SCALE[_key(toks[j])]
                j += 1
            out.append({"v": v, "i0": i, "i1": j, "cur": m.group("cur") or "", "pct": tail == "%",
                        "ordinal": tail in ("st", "nd", "rd", "th"), "year": 1400 <= v <= 2100 and not grouped and dec == 0
                        and not tail, "dec": dec})
            i = j
            continue
        parts = [_key(p) for p in re.split(r"[-‐–]", raw_c) if p]
        if parts and all(p in _U or p in _HUND or p in _SCALE or p in _ORD or _de_compound(p) for p in parts) and \
                not (len(parts) == 1 and parts[0] in ("one", "ein", "eine", "jeden", "jedna", "jedno", "second") and
                     not (i + 1 < len(toks) and (_key(toks[i + 1]) in _SCALE or _key(toks[i + 1]) in _HUND))):
            j, seq = i, []
            while j < len(toks):
                ps = [_key(p) for p in re.split(r"[-‐–]", toks[j].strip("\"'“”„()…;:!?").rstrip(".,")) if p]
                if not ps or not all(p in _U or p in _HUND or p in _SCALE or p in _ORD or p in ("and", "a", "a") or
                                     _de_compound(p) for p in ps):
                    break
                if ps == ["and"] and not seq:
                    break
                seq += ps
                j += 1
                if re.search(r"[.,;:!?]$", toks[j - 1]):
                    break
            while seq and seq[-1] in ("and", "a"):
                seq.pop()
                j -= 1
            vals = [_U.get(p) or _de_compound(p) or _ORD.get(p) for p in seq]
            # a year said in halves: "nineteen thirty-seven", "twenty twenty-six"
            if len(seq) >= 2 and seq[0] in ("eighteen", "nineteen", "twenty", "seventeen", "sixteen") and \
                    all(p not in _HUND and p not in _SCALE for p in seq) and (vals[1] or 0) >= 10:
                v = vals[0] * 100 + sum(x or 0 for x in vals[1:])
                out.append({"v": float(v), "i0": i, "i1": j, "cur": "", "pct": False, "ordinal": False, "year": True, "dec": 0})
                i = j
                continue
            prev = _key(toks[i - 1]) if i else ""
            after = " ".join(_key(x) for x in toks[j:j + 3])
            if len(seq) >= 2 and seq[0] in _U and 1 <= _U[seq[0]] <= 12 and all(p in _U for p in seq[1:]) and \
                    10 <= sum(_U[p] for p in seq[1:]) <= 59 and (prev in ("at", "by", "until", "um", "o", "w") or
                                                                re.search(r"\b(am|pm|in the (morning|evening|afternoon|night)|oclock)\b", after)):
                mm = sum(_U[p] for p in seq[1:])        # a clock time: "seven twenty-five (in the evening)"
                out.append({"v": float(_U[seq[0]]) + mm / 100.0, "i0": i, "i1": j, "cur": "", "pct": False,
                            "ordinal": False, "year": False, "dec": 2, "clock": f"{_U[seq[0]]}:{mm:02d}"})
                i = j
                continue
            if j + 1 < len(toks) and _key(toks[j]) == "point" and _key(toks[j + 1]) in _U and _U[_key(toks[j + 1])] < 10:
                k2, digs = j + 1, ""                    # "two point three (million)"
                while k2 < len(toks) and _key(toks[k2]) in _U and _U[_key(toks[k2])] < 10:
                    digs += str(_U[_key(toks[k2])])
                    k2 += 1
                base = sum(_U.get(p) or 0 for p in seq) + float("0." + digs)
                if k2 < len(toks) and _key(toks[k2]) in _SCALE:
                    base *= _SCALE[_key(toks[k2])]
                    k2 += 1
                out.append({"v": base, "i0": i, "i1": k2, "cur": "", "pct": False, "ordinal": False, "year": False,
                            "dec": len(digs)})
                i = k2
                continue
            total, cur = 0, 0
            for p in seq:
                if p in _HUND:
                    cur = (cur or 1) * 100 if _HUND[p] == 100 else cur + _HUND[p]
                elif p in _SCALE:
                    total += (cur or 1) * _SCALE[p]
                    cur = 0
                elif p not in ("and", "a"):
                    cur += _U.get(p) or _de_compound(p) or _ORD.get(p) or 0
            v = total + cur
            if seq and v > 0:
                out.append({"v": float(v), "i0": i, "i1": j, "cur": "", "pct": False,
                            "ordinal": seq[-1] in _ORD, "year": False, "dec": 0})
            i = max(j, i + 1)
            continue
        i += 1
    for n in out:                                       # percent / currency said in words right after the number
        nxt = _key(toks[n["i1"]]) if n["i1"] < len(toks) else ""
        if nxt in ("percent", "procent", "procenta", "procent", "prozent"):
            n["pct"] = True
            n["i1"] += 1
        if not n["cur"] and nxt in CUR_WORDS:
            n["cur"] = CUR_WORDS[nxt]
            n["cur_word"] = True
            n["i1"] += 1
    return out


# ── the job: words on the acoustic clock, the narration's sentences, every script token on the voice ────────────────
def job_words(job: Path) -> list:
    """[{w, s, e}] — onset.retime's acoustic clock (cached as job/words_onset.json) when the voice is there."""
    try:
        import onset
        return onset.job_words(job, cache_dir=job)
    except Exception:                                   # noqa: BLE001 - whisper's own times then
        import storyshape
        return storyshape.load_words(job)


def _script(job: Path) -> str:
    for n in ("script.chapters.txt", "script.txt", "script.pasted"):
        if (job / n).exists():
            return (job / n).read_text(encoding="utf-8")
    return ""


def align(sents: list, words: list) -> None:
    """Every script token -> the heard word it was said as (sent["hw"] = [heard index | None per token]).
    Spelled numbers heard as digits ("ninety-seven" / "97") are a 'replace' block: paired in order, or spread."""
    import difflib
    toks, own = [], []
    for s in sents:
        s["toks"] = s["text"].split()
        s["hw"] = [None] * len(s["toks"])
        for k, w in enumerate(s["toks"]):
            toks.append(_key(w))
            own.append((s["i"], k))
    heard = [_key(w["w"]) for w in words]
    hw = [None] * len(toks)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, toks, heard, autojunk=False).get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for a, b in zip(range(i1, i2), range(j1, j2)):
                hw[a] = b
        elif tag == "replace" and j2 > j1:
            for a in range(i1, i2):                     # "seven twenty-five" heard as "7" ".25": spread in order
                hw[a] = j1 + min(j2 - j1 - 1, int((a - i1) * (j2 - j1) / max(1, i2 - i1)))
    by = {s["i"]: s for s in sents}
    for a, (si, k) in enumerate(own):
        by[si]["hw"][k] = hw[a]
    for s in sents:                                     # a token whisper missed takes its neighbour's word
        idx = s["hw"]
        for k in range(len(idx)):
            if idx[k] is None:
                idx[k] = next((idx[j] for j in range(k - 1, -1, -1) if idx[j] is not None),
                              next((x for x in idx[k + 1:] if x is not None), None))
        got = [x for x in idx if x is not None]
        s["h0"], s["h1"] = (min(got), max(got)) if got else (None, None)
        s["t0"] = words[s["h0"]]["s"] if got else None
        s["t1"] = words[s["h1"]]["e"] if got else None


def _on(s: dict, words: list, k: int) -> float:
    """The acoustic onset of script token k of sentence s."""
    h = s["hw"][min(k, len(s["hw"]) - 1)]
    return float(words[h]["s"]) if h is not None else float(s["t0"] or 0)


def _end(s: dict, words: list, k: int) -> float:
    h = s["hw"][min(k, len(s["hw"]) - 1)]
    return float(words[h]["e"]) if h is not None else float(s["t1"] or 0)


def _prev_end(words: list, s: dict) -> float:
    h = s.get("h0")
    return float(words[h - 1]["e"]) if h else 0.0


def _clean(ws) -> str:
    return " ".join(str(w).strip("\"'“”„()[]{}…;:!?,.") for w in ws).strip()


PEOPLE = re.compile(r"^(people|persons|men|women|children|kids|passengers|crew|crewmen|sailors|soldiers|troops|workers|"
                    r"miners|firefighters|firemen|victims|lives|dead|bodies|civilians|prisoners|inmates|residents|villagers|"
                    r"citizens|survivors|refugees|lidi|lide|osob|osoby|muzu|zen|deti|vojaku|cestujicich|obeti|mrtvych|"
                    r"ludzi|ofiar|zolnierzy|dzieci|kobiet|mezczyzn|pasazerow|zabitych|menschen|tote|toten|opfer|soldaten|"
                    r"kinder|passagiere)$")
DEATH = re.compile(r"\b(die|dies|died|dead|deaths?|killed|perish(ed)?|lost their lives|murdered|executed|drowned|"
                   r"zemrel\w*|zahynul\w*|zabit\w*|umrel\w*|mrtv\w*|zginel\w*|zginal\w*|zmarl\w*|starben|starb|getotet|"
                   r"ums leben)\b")
QUAL = ("nearly", "almost", "about", "around", "over", "more", "than", "only", "just", "roughly", "some", "at", "least",
        "skoro", "temer", "pres", "asi", "kolem", "pouze", "jen", "prawie", "ponad", "okolo", "tylko", "fast", "uber",
        "etwa", "nur", "rund")
MONTHS = ("january february march april may june july august september october november december leden unor brezen "
          "duben kveten cerven cervenec srpen zari rijen listopad prosinec ledna unora brezna dubna kvetna cervna "
          "cervence srpna zari rijna listopadu prosince styczen luty marzec kwiecien maj czerwiec lipiec sierpien "
          "wrzesien pazdziernik listopad grudzien stycznia lutego marca kwietnia maja czerwca lipca sierpnia wrzesnia "
          "pazdziernika listopada grudnia januar februar marz juni juli oktober dezember").split()
STOP = set("the a an of in on at to and or but is was were be been it its this that these those he she they his her "
           "their with for from by as into than then so over under about would could will them him we you i my "
           "sie od do za na w z o i a ze jest sa je se v ve s k ku po pro pri jak ale aby tak "
           "und der die das den dem von zu im am ist sind es er sie wir mit fur".split())
CONTRAST = re.compile(r"\b(while|whereas|compared|versus|vs|than|but|instead|only|just|zatimco|nez|ale|jen|pouze|"
                      r"podczas|niz|tylko|zas|wahrend|als|aber|nur)\b")
GENERIC_PLACE = set("west east north south central upper lower new old great little saint san santa la le the "
                    "georgia jordan chad victoria washington lincoln jackson florence".split())
FINDING = re.compile(r"^(the |a |an )?([\w'-]+ ){0,5}(inquiry|inquiries|investigation|investigators|report|commission|"
                     r"court|study|coroner|panel|tribunal|fbi|police|vysetrovani|komise|soud|sledztwo|komisja|"
                     r"untersuchung|kommission|gericht)\b.*?\b(blame[sd]?|"
                     r"conclude[sd]?|found|finds|ruled?|rules|determined?|declared?|says?|said|stated?|pinned|"
                     r"obvinil\w*|uzavrel\w*|stwierdzil\w*|ergab|stellte)\b", re.I)


# ── which sentences deserve a moment (each candidate: device, priority, fields, the token its beat lands on) ────────
def _unit_after(s: dict, i1: int, n: int = 4) -> str:
    """The words right after a number up to the clause's end (max n): "people die", "tons of fertilizer"."""
    if i1 > 0 and re.search(r"[.,;:!?)]$", s["toks"][i1 - 1]):
        return ""                                       # "$1,000, and later ..." — the clause ended on the number
    out = []
    for w in s["toks"][i1:i1 + n]:
        out.append(w)
        if re.search(r"[.,;:!?)]$", w):
            break
    return _clean(out)


def _unit3(s: dict, i1: int) -> str:
    """A counter's unit: up to 3 words to the clause's end, a dangling "of/z/von" trimmed."""
    ws = _unit_after(s, i1, 3).split()
    while ws and _key(ws[-1]) in STOP:
        ws.pop()
    if ws and (re.match(r"^\W*\d", ws[0]) or _key(ws[0]) in ("and", "but", "or", "so", "then", "i", "a", "ale", "oraz",
                                                                 "und", "aber", "nebo", "lub", "which", "who", "that")):
        return ""
    return " ".join(ws)


def _toll_unit(s: dict, i1: int) -> str:
    """The people noun, + the next word only when it closes the clause ("people die.", "people aboard,")."""
    ws = s["toks"][i1:i1 + 2]
    if not ws:
        return ""
    if re.search(r"[.,;:!?)]$", ws[0]) or len(ws) == 1:
        return _clean(ws[:1])
    return _clean(ws) if re.search(r"[.,;:!?)]$", ws[1]) and len(_key(ws[1])) <= 9 else _clean(ws[:1])


def _big(v: float, s: dict, n: dict):
    """(value, decimals, suffix) as the screen shows it: full digits under a billion (the y06 roll), above it the
    figure in billions with the scale word the narration used."""
    if v >= 10 ** 9:
        word = next((w for w in s["toks"][n["i0"]:n["i1"]] if _key(w) in _SCALE and _SCALE[_key(w)] >= 10 ** 9), "billion")
        x = v / 10 ** 9
        return x, (0 if float(x).is_integer() else 1), " " + word.strip(".,;:").upper()
    return v, (n["dec"] if not float(v).is_integer() else 0), ""


def _qual_before(s: dict, i0: int) -> str:
    q = []
    for w in reversed(s["toks"][max(0, i0 - 3):i0]):
        if _key(w) in QUAL:
            q.insert(0, w)
        else:
            break
    return _clean(q) if q and _key(q[-1]) not in ("at",) else ""


def candidates(sents: list, words: list, beats: list, total: float, hook_end: float) -> list:
    tags = {}
    for b in beats or []:
        tags.setdefault(_fold(b.get("sentence") or "")[:60], set()).add(b.get("tag"))
    out, people_counts = [], []
    for s in sents:
        if s.get("t0") is None:
            continue
        txt, fold = s["text"], _fold(s["text"])
        tg = tags.get(fold[:60], set())
        nums = [n for n in numbers(txt) if n["i0"] < len(s["toks"])]
        cold = s["t0"] < min(14.0, 0.25 * total) and s["i"] <= 1
        base = {"sent": s["i"], "sentence": txt, "t0": s["t0"], "t1": s["t1"]}
        # people: a death toll or a head count
        for n in nums:
            if n["year"] or n.get("clock") or n["ordinal"] or n["pct"] or n["cur"]:
                continue
            nxt = [_key(w) for w in s["toks"][n["i1"]:n["i1"] + 3]]
            if not any(PEOPLE.match(w or "-") for w in nxt) or n["v"] < 2:
                continue
            dead = bool(DEATH.search(fold))
            unit = _toll_unit(s, n["i1"])
            c = dict(base, type="toll", pri=100 if dead else 55, tok=n["i0"], tok_end=n["i1"] - 1,
                     f={"value": n["v"], "mode": "deaths" if dead else "count", "unit": unit,
                        "kicker": _qual_before(s, n["i0"])})
            if dead:
                vt = next((k for k in range(n["i1"], len(s["toks"])) if DEATH.search(_fold(s["toks"][k]))), None)
                c["verb_tok"] = vt
            else:
                people_counts.append((s["t0"], n["v"], _clean(s["toks"][n["i0"]:n["i1"]] and
                                                               [str(int(n["v"]))] + s["toks"][n["i1"]:n["i1"] + 2]), c))
            out.append(c)
        # money
        for n in nums:
            if n["cur"] and not n["year"]:
                cur = n["cur"]
                pre, suf = (cur, "") if cur in ("$", "US$", "€", "£", "¥") else ("", cur)
                v, dec, scale = _big(n["v"], s, n)
                unit = _unit3(s, n["i1"])
                out.append(dict(base, type="money", pri=70, tok=n["i0"], tok_end=n["i1"] - 1,
                                f={"value": v, "prefix": pre, "suffix": scale + suf, "decimals": dec, "unit": unit,
                                   "kicker": _qual_before(s, n["i0"]), "metal": "gold" if "gold" in fold else "bills"}))
        # compare: two figures of one kind in one sentence
        plain = [n for n in nums if not n["year"] and not n.get("clock") and not n["ordinal"]]
        rng = len(plain) == 2 and (plain[1]["i0"] - plain[0]["i1"] <= 1 or
                                   re.search(r"\b(from|between|od|mezi|von|zwischen)\b", _fold(" ".join(s["toks"][max(0, plain[0]["i0"] - 2):plain[0]["i0"]]))))
        if len(plain) == 2 and not rng and CONTRAST.search(fold) and bool(plain[0]["cur"]) == bool(plain[1]["cur"]) \
                and plain[0]["pct"] == plain[1]["pct"] and plain[0]["v"] != plain[1]["v"]:
            def label(n, lo):
                clause = re.split(r"[,;:]", " ".join(s["toks"][lo:n["i0"]]))[-1].split()
                ws = [w for w in clause if _key(w) not in STOP and not numbers(w)]
                return _clean(ws[-3:])
            la, lb = label(plain[0], 0), label(plain[1], plain[0]["i1"])
            if any(len(_key(w)) >= 4 for w in la.split()) and any(len(_key(w)) >= 4 for w in lb.split()):
                out.append(dict(base, type="compare", pri=75, tok=plain[1]["i0"], tok_a=plain[0]["i0"],
                                f={"a": {"label": la, "value": plain[0]["v"], "prefix": plain[0]["cur"].strip() if plain[0]["cur"] in ("$", "€", "£") else "",
                                         "suffix": "%" if plain[0]["pct"] else ""},
                                   "b": {"label": lb, "value": plain[1]["v"], "prefix": plain[1]["cur"].strip() if plain[1]["cur"] in ("$", "€", "£") else "",
                                         "suffix": "%" if plain[1]["pct"] else ""}}))
        # a big plain figure with its unit
        for n in plain:
            if n["cur"] or (n["v"] < 10 and not n["pct"]):
                continue
            nxt = [_key(w) for w in s["toks"][n["i1"]:n["i1"] + 3]]
            if any(PEOPLE.match(w or "-") for w in nxt) or (nxt and nxt[0] in TIME_UNITS and n["v"] < 100):
                continue
            unit = _unit3(s, n["i1"])
            if not unit and not n["pct"]:
                continue
            v, dec, scale = _big(n["v"], s, n)
            out.append(dict(base, type="counter", pri=60 if n["v"] >= 1000 or n["pct"] else 40, tok=n["i0"], tok_end=n["i1"] - 1,
                            f={"value": v, "decimals": dec, "suffix": scale + ("%" if n["pct"] else ""), "unit": unit,
                               "kicker": _qual_before(s, n["i0"])}))
        # clock times and dates
        for n in nums:
            if n.get("clock"):
                out.append(dict(base, type="date", pri=52, tok=n["i0"], tok_end=n["i1"] - 1,
                                f={"variant": "led", "text": n["clock"], "sub": _unit_after(s, n["i1"], 4)}))
            elif n["year"] and (n["i0"] <= 1 or "TIME_JUMP" in tg or cold or
                                any(_key(w) in MONTHS for w in s["toks"][max(0, n["i0"] - 3):n["i0"]])):
                k0 = n["i0"]
                for k in range(max(0, n["i0"] - 3), n["i0"]):
                    if _key(s["toks"][k]) in MONTHS:
                        k0 = k
                        break
                text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", " ".join(s["toks"][k0:n["i1"]]).strip(" .,;:!?\"'“”"))
                out.append(dict(base, type="date", pri=(46 if "TIME_JUMP" in tg else 40) if not cold else 58, tok=n["i0"], tok_start=k0,
                                f={"variant": "film" if k0 < n["i0"] else "ink", "text": text}))
        # the place the story stands in (cold open, chapter starts)
        if cold or s.get("chapter_start"):
            caps = [k for k, w in enumerate(s["toks"]) if w[:1].isupper() and _key(w) not in MONTHS]
            found = []
            for k in caps:                              # every capitalised run that is a place; the longest name wins
                for ln in (3, 2, 1):
                    name = _clean(s["toks"][k:k + ln])
                    if len(s["toks"][k:k + ln]) < ln or not name or any(not w[:1].isupper() for w in s["toks"][k:k + ln]) or \
                            (ln == 1 and _key(name) in GENERIC_PLACE):
                        continue
                    pl = find_place(name)
                    if pl:
                        found.append((ln, -k, k, name, pl))
                        break
            for ln, _, k, name, pl in sorted(found, reverse=True)[:1]:
                    said = _clean(s["toks"][:k]) if 0 < k <= 3 else ""     # "Lakehurst, New Jersey": the town
                    dc = next((c for c in out if c["type"] == "date" and (c["sent"] == s["i"] or (
                        c["sent"] == s["i"] - 1 and len(c["sentence"].split()) <= 5))), None)
                    d = dc["f"]["text"] if dc else ""
                    if dc:
                        dc["pri"] = 20                    # said with the place: the map carries it
                    sub = " · ".join(x for x in (said, d) if x)
                    out.append(dict(base, type="mapping", pri=64 if cold else 36, tok=k, tok_end=k + ln - 1,
                                    f={"label": pl["name"] if _fold(pl["name"]) == _fold(name) else name,
                                       "place": name, "sub": sub, "geo_place": pl}))
        # a finding with its source ("The American and German inquiries blame ...")
        mf = FINDING.search(fold)
        if mf and len(s["toks"]) <= 32:
            vk = next((k for k, w in enumerate(s["toks"]) if _fold(w).strip(".,") == mf.group(4).lower()), None)
            if vk and vk + 2 < len(s["toks"]):
                out.append(dict(base, type="quote", pri=50, tok=0, key_tok=vk + 1,
                                f={"text": _clean(s["toks"][vk + 1:]).rstrip(".") + ".", "key": _clean(s["toks"][vk + 1:vk + 6]),
                                   "source": _clean(s["toks"][:vk]), "style": "typed"}))
        # a line the narration quotes
        if "QUOTE" in tg:
            mq = re.search(r"[\"“„«](.{12,}?)[\"”“»]", txt)
            if mq and len(mq.group(1).split()) >= 6 and not mq.group(1).rstrip().endswith(","):
                q = mq.group(1).split()
                k0 = next((k for k, w in enumerate(s["toks"]) if re.match(r"[\"“„«]", w)), 0)
                out.append(dict(base, type="quote", pri=50, tok=k0, key_tok=k0 + max(0, len(q) - 4),
                                f={"text": " ".join(q), "key": _clean(q[-4:]), "style": "serif"}))
        # the thesis / a verdict in kinetic type
        n_w = len(s["toks"])
        if ({"VERDICT", "REVEAL", "HOOK_END"} & tg) and 2 <= n_w <= 8 and not nums and not re.search(r"[\"“”„«»]", txt):
            ks = [k for k, w in enumerate(s["toks"]) if len(_key(w)) >= 4 and _key(w) not in STOP]
            out.append(dict(base, type="kinetic", pri=56 if s["t0"] <= max(hook_end, 30) + 5 else 32, tok=0,
                            key=[ks[-1]] if ks else [n_w - 1], f={"line": [w for w in s["toks"]]}))
        # a list said in one breath: "A, B and C"
        body = txt.split(":", 1)[1] if ":" in txt else txt
        conj = r"and|or|i|lub|oraz|und|oder|nebo|ani" + ("|a" if _lang(txt) == "cs" else "")
        items = [i.strip() for i in re.split(r",\s*(?:(?:%s)\s+)?|\s+(?:%s)\s+" % (conj, conj), body.rstrip(".!?")) if i.strip()]
        if 3 <= len(items) <= 5 and all(1 <= len(i.split()) <= 4 for i in items) and body.count(",") >= 1 and n_w <= 22 \
                and (":" in txt or body.count(",") >= 2) and not nums and \
                re.search(r",?\s+(%s)\s+\S+[^,]*$" % conj, body.rstrip(".!?")):
            starts, k = [], 0
            for it in items:
                w0 = _key(it.split()[0])
                k = next((j for j in range(k, n_w) if _key(s["toks"][j]) == w0), None)
                if k is None:
                    break
                starts.append(k)
                k += 1
            if len(starts) == len(items):
                out.append(dict(base, type="list", pri=45, tok=starts[-1], items_tok=starts,
                                f={"items": [_clean(i.split()) for i in items]}))
    # a toll after a head count (97 aboard ... 36 die): the dead among everyone, everyone's number said earlier
    for c in out:
        if c["type"] == "toll" and c["f"]["mode"] == "deaths":
            prior = [p for p in people_counts if p[0] < c["t0"] and c["t0"] - p[0] <= 120 and p[1] > c["f"]["value"]]
            if prior:
                t_, v_, said, pc = prior[-1]
                c["f"]["total"], c["f"]["sub"] = v_, said
                pc["pri"] = 30
    return out


# ── timing on the word clock (EDIT_GRAMMAR §3: the picture lands 0-4 f before the number word; cut in the breath) ───
LEAD = 2 / FPS
BUILD = {"toll": 1.25, "counter": 0.95, "money": 1.2}
MAX_S = 6.5


def timing(c: dict, s: dict, words: list, total: float) -> bool:
    """Sets c start / dur / hit (+ the device's own beat times, silence, fps). False when it cannot be timed."""
    t, f = c["type"], c["f"]
    prev = _prev_end(words, s)
    floor = prev + 2 / FPS if s.get("h0") else 0.0
    breath = max(floor, float(s["t0"]) - 0.1 - 3 / FPS) if s.get("h0") else max(0.0, float(s["t0"]) - 0.1)
    on = _on(s, words, c["tok"])
    end_s = float(s["t1"])
    pause = on - (float(words[s["hw"][c["tok"]] - 1]["e"]) if s["hw"][c["tok"]] else 0.0)
    c["key_t"] = round(on, 3)
    if t in BUILD:
        B = BUILD[t]
        if c["tok"] <= 1:
            room = on - LEAD - floor
            c["room"] = round(room, 3)
            if room >= 0.45:
                start = on - LEAD - min(B, room)
                hit = on - LEAD - start
            else:                                       # no breath before the number: it rolls WHILE it is said and
                start = max(floor, on - 0.12)           # lands 0.25 s after it ends (y06 1218.1-1223.7)
                hit = _end(s, words, c.get("tok_end", c["tok"])) + 0.25 - start
        else:
            start = breath
            hit = on - LEAD - start
            if hit > 2.2:
                start, hit = on - LEAD - B, B
            elif hit < 0.45:
                hit = _end(s, words, c.get("tok_end", c["tok"])) + 0.25 - start
        if pause >= 0.35:                               # SOUND L8: the hole sits in the voice's own pause
            f["silence"] = round(min(0.6, pause - 0.12, hit - 0.2), 2)
        dur = max(end_s + 0.9 - start, hit + 2.2)
        if t == "toll" and f.get("mode") == "deaths":
            vt = c.get("verb_tok")
            fall = (_on(s, words, vt) - start) if vt is not None else hit + 0.9
            f["fall_at"] = round(max(hit + 0.45, fall), 3)
            dur = max(dur, f["fall_at"] + 1.7)
    elif t == "date":
        if f.get("variant") == "film":
            on0 = _on(s, words, c.get("tok_start", c["tok"]))
            start = max(floor, min(breath if c.get("tok_start", c["tok"]) <= 1 else on0 - 0.6, on - 1.2))
        else:
            start = max(floor, on - 1.0)
        hit = on - LEAD - start
        dur = max(end_s + 0.8 - start, hit + 1.8)
    elif t == "kinetic":
        start = max(floor, float(s["t0"]) - 0.25)
        f["word_at"] = [round(_on(s, words, k) - start, 3) for k in range(len(s["toks"]))]
        f["key"] = c.get("key") or []
        hit = (f["word_at"][f["key"][-1]] if f["key"] else f["word_at"][-1]) - LEAD
        kpause = _on(s, words, f["key"][-1]) - _end(s, words, f["key"][-1] - 1) if f["key"] and f["key"][-1] else 0
        if kpause >= 0.3:
            f["silence"] = round(min(0.5, kpause - 0.08), 2)
        dur = max(end_s + 1.1 - start, hit + 1.4)
    elif t == "list":
        start = max(floor, _on(s, words, c["items_tok"][0]) - 0.45)
        f["item_at"] = [round(_on(s, words, k) - start, 3) for k in c["items_tok"]]
        hit = f["item_at"][-1]
        dur = max(end_s + 1.2 - start, hit + 1.5)
    elif t == "quote":
        start = breath
        hit = 0.55
        kt = c.get("key_tok", 0)
        f["key_at"] = round(max(hit + 0.3, _on(s, words, kt) - start), 3)
        f["key_dur"] = round(max(0.5, _end(s, words, min(len(s["toks"]) - 1, kt + 4)) - _on(s, words, kt)), 3)
        dur = max(end_s + 1.0 - start, 4.0)
    elif t == "mapping":
        start = breath
        hit = max(0.85, on + 0.2 - start)
        dur = max(end_s + 0.8 - start, hit + 2.2)
    elif t == "compare":
        start = breath
        f["a_at"] = round(max(0.7, _on(s, words, c["tok_a"]) - LEAD - start), 3)
        hit = max(f["a_at"] + 0.8, on - LEAD - start)
        dur = max(end_s + 1.0 - start, hit + 2.0)
    else:
        return False
    start = max(0.0, start)
    lo = float(KIT_SPEC["min_s"].get(t, 2.5))
    nxt = s.get("next_t0")
    if nxt is not None:                                 # out in the breath before the next sentence (its words are
        dur = min(dur, max(nxt - 0.1 - start, hit + 1.2, lo))   # another picture), unless the beat needs the room
    dur = min(MAX_S, max(lo, dur), total - 0.3 - start)
    if dur < lo or hit >= dur - 0.6 or hit < 0.3:
        return False
    c["start"], c["dur"], c["f"]["hit"] = round(start, 3), round(dur, 3), round(hit, 3)
    return True


def select(cands: list, total: float, hook_end: float, max_n: int = 0) -> list:
    """Greedy by priority: no overlaps; in the hook a moment every >= 6 s with footage between (>= 1.8 s), in the body
    one every 20-40 s (start to start >= 20 s); a short film (< 90 s) is all hook."""
    hook = total if total < 90 else max(hook_end, min(60.0, 0.3 * total))
    keep = []
    for c in sorted(cands, key=lambda c: (-c["pri"], c["start"])):
        a, b = c["start"], c["start"] + c["dur"]
        in_hook = a < hook
        ok = True
        for k in keep:
            ka, kb = k["start"], k["start"] + k["dur"]
            gap = max(a - kb, ka - b)
            if gap < (1.8 if in_hook and ka < hook else 3.0):
                ok = False
            elif not (in_hook and ka < hook) and abs(a - ka) < 20.0:
                ok = False
            if not ok:
                break
        if ok and sum(1 for k in keep if k["type"] == c["type"] and abs(k["start"] - a) < 90) >= 2:
            ok = False                                  # variety: never three of one device in a minute and a half
        if ok and not any(k["sent"] == c["sent"] for k in keep):
            keep.append(c)
        if max_n and len(keep) >= max_n:
            break
    keep.sort(key=lambda c: c["start"])
    for i in range(1, len(keep)):                       # never the same device twice in a row (but a toll stays)
        if keep[i]["type"] == keep[i - 1]["type"] == "counter" and keep[i]["f"].get("look") is None:
            keep[i]["f"]["look"] = "red"
    return keep


# ── plan: job -> job/moments.json ───────────────────────────────────────────────────────────────────────────────────
def _duration(job: Path, words: list) -> float:
    import subprocess
    for n in ("audio.mp3", "voice.mp3", "audio.wav"):
        f = job / n
        if f.exists():
            try:
                r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                   capture_output=True, text=True, timeout=60)
                return float(r.stdout.strip())
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
    return float(words[-1]["e"]) + 0.5 if words else 0.0


def _lang(script: str) -> str:
    s = script.lower()
    if re.search(r"[řěůť]", s):
        return "cs"
    if re.search(r"[łąęśźżń]", s):
        return "pl"
    if re.search(r"[ßäöü]", s):
        return "de"
    return "en"


def plan(job, max_n: int = 0, stepped: str = "hook", log=print) -> dict:
    """The moments of one job (needs script + words; beats.json when storyshape wrote one). Writes job/moments.json."""
    import storyshape
    job = Path(job)
    script = _script(job)
    words = job_words(job)
    if not script or not words:
        raise SystemExit(f"moments: {job} has no script or no words")
    sents = storyshape.narration(script)
    align(sents, words)
    total = _duration(job, words)
    try:
        beats = json.loads((job / "beats.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        beats = []
    hook_end = next((float(b["t1"]) for b in beats if b.get("tag") == "HOOK_END" and b.get("t1")), 0.15 * total)
    by = {s["i"]: s for s in sents}
    timed = [s for s in sents if s.get("t0") is not None]
    for a, b in zip(timed, timed[1:]):
        a["next_t0"] = float(b["t0"])
    cands = []
    for c in candidates(sents, words, beats, total, hook_end):
        if timing(c, by[c["sent"]], words, total):
            cands.append(c)
    keep = select(cands, total, hook_end, max_n)
    lang = _lang(script)
    hook = total if total < 90 else max(hook_end, min(60.0, 0.3 * total))
    out, holes, pauses = [], [], []
    for k, c in enumerate(keep):
        f = dict(c["f"])
        geo_place = f.pop("geo_place", None)
        st = c["type"] in ("toll", "kinetic", "list") or (c["type"] == "date" and f.get("variant") == "ink")
        fps = 12 if st and (stepped == "all" or (stepped == "hook" and c["start"] < hook)) else 30
        m = {"k": k, "type": c["type"], "start": c["start"], "dur": c["dur"], "hit": f["hit"], "key_t": c["key_t"],
             "pri": c["pri"], "sentence": c["sentence"], "fps": fps, "lang": lang, "fields": f}
        if geo_place:
            m["geo_place"] = geo_place
        if f.get("silence"):
            t_hit = c["start"] + f["hit"]
            holes.append({"t0": round(t_hit - f["silence"], 3), "t1": round(t_hit, 3), "kind": "micro",
                          "depth_db": -24.0, "scope": "bed", "why": f"moments {k} {c['type']} pre-hit"})
        if c["type"] in ("toll", "counter", "money") and c.get("room") is not None and c["room"] < 0.8 and \
                by[c["sent"]].get("h0"):
            # the figures need a breath to arrive in: a voice-pause request for soundplan's step 1 (HOOKS H5)
            h = by[c["sent"]]["hw"][c["tok"]]
            if h:
                pauses.append({"after_word": h - 1, "after_t": round(float(words[h - 1]["e"]), 3),
                               "s": round(min(0.6, 0.8 - c["room"]), 2), "why": f"moments {k} {c['type']} pre-roll"})
        out.append(m)
    res = {"version": VERSION, "total": round(total, 3), "hook_end": round(hook_end, 3), "lang": lang,
           "candidates": len(cands), "moments": out, "holes": holes,
           "voice_pauses": pauses}
    (job / "moments.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"moments: {len(out)} of {len(cands)} candidates — " +
        ", ".join(f"{m['start']:.1f}s {m['type']}" for m in out))
    return res


def scene_of(m: dict, job: Path = None) -> dict:
    """The kit scene a planned moment renders as."""
    sc = dict(m["fields"])
    sc.update(type=m["type"], duration=float(m["dur"]), hit=float(m["hit"]), fps=int(m.get("fps") or 30),
              lang=m.get("lang") or "en", seed=17 + 7 * int(m.get("k") or 0))
    sc["shutter"] = 1 if sc["fps"] < 30 else 3          # S1 stepped cards: no motion blur (EDIT_GRAMMAR §6)
    if m["type"] == "mapping" and m.get("geo_place"):
        pl = m["geo_place"]
        sc["geo"] = map_geo(pl, hi=pl if pl.get("kind") != "city" else None)
    return sc


# ── render: the planned moments as kit scenes (kits.render) + their sounds ─────────────────────────────────────────
STRUCTURAL = {"hit", "sub_drop", "stamp_thud", "reverse_swell", "riser", "rumble", "whip", "ping"}


def _ground(job: Path, m: dict, tmp: Path, total: float = 0.0) -> str:
    """A footage frame of these seconds as a dim ground (counter / film date: the y06 look), or ""."""
    try:
        import docgfx
        pics = [p for p in docgfx._pictures(job, total or 1e9) if p[0] >= 0]
        if not pics:
            return ""
        at = float(m["start"]) + float(m["hit"])
        best = min(pics, key=lambda p: abs(p[0] - at))
        return docgfx.ground_uri(Path(best[1]), 3, 0.7, tmp, sat=0.6) if abs(best[0] - at) < 25 else ""
    except Exception:                                   # noqa: BLE001 - the device's own void then
        return ""


def render(job, force: bool = False, workers: int = 2, log=print, replan: bool = False) -> list:
    """[(start, path, dur)] — every planned moment drawn (job/motion/moment_NN_<type>.mp4 + .sfx.json); the sound
    marks also go to job/sound_marks.json (the v6 sound plan reads them: structural ones in every register)."""
    import hashlib
    import shutil
    import tempfile
    import kits
    kits.KITS.setdefault("moments", KIT_SPEC)
    job = Path(job)
    mf = job / "moments.json"
    pl = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() and not (force or replan) else plan(job, log=log)
    mo_dir = job / "motion"
    mo_dir.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="moments_"))
    segs, jobs, marks = [], [], []
    try:
        for m in pl.get("moments") or []:
            sc = scene_of(m, job)
            if m["type"] in ("counter",) or (m["type"] == "date" and sc.get("variant") == "film"):
                g = _ground(job, m, tmp, float(pl.get("total") or 0))
                if g:
                    sc["ground"] = g
            out = mo_dir / f"moment_{int(m['k']):02d}_{m['type']}.mp4"
            stamp = hashlib.sha1((json.dumps(sc, sort_keys=True, default=str) + str(VERSION) +
                                  str((HERE / "assets" / "kits" / "moments.js").stat().st_mtime)).encode()).hexdigest()[:16]
            st_f = out.with_suffix(".stamp")
            if force or not out.exists() or not st_f.exists() or st_f.read_text() != stamp:
                out.unlink(missing_ok=True)
                jobs.append((sc, out))
                st_f.write_text(stamp)
            sm = sound_marks(sc)
            out.with_suffix(".sfx.json").write_text(json.dumps(sm), encoding="utf-8")
            for at, name, db in sm:
                marks.append({"t": round(float(m["start"]) + at, 3), "name": name, "db": db,
                              "align": "end" if name in ("reverse_swell", "riser") else "attack",
                              "structural": name in STRUCTURAL, "why": f"moments {m['k']} {m['type']}", "src": "moments"})
            segs.append((round(float(m["start"]), 3), str(out), float(m["dur"])))
        if jobs:
            log(f"moments: drawing {len(jobs)} scene(s) in Chromium...")
            kits.render("moments", jobs, workers=max(1, min(workers, 3)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    smf = job / "sound_marks.json"
    try:
        old = [x for x in json.loads(smf.read_text(encoding="utf-8")) if x.get("src") != "moments"] if smf.exists() else []
    except (OSError, ValueError):
        old = []
    smf.write_text(json.dumps(old + marks, indent=1), encoding="utf-8")
    return [s for s in segs if Path(s[1]).exists()]


# ── the engine's door (SCENE_DLCS): the moments take their seconds; a regular graphic in the way gives way ─────────
PROTECTED = ("introcap", "map_", "headline_", "strip_", "tilt_", "press_", "spot_", "objects_", "moment_")


def enabled(look: dict) -> bool:
    v6 = (look or {}).get("v6")
    return isinstance(v6, dict) and bool(v6.get("moments"))


def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, workers: int = 2, engine=None) -> list:
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if engine else {}
    if engine is not None and not enabled(look):
        return segs
    log = getattr(engine, "log", print)
    cfg = (look.get("v6") or {}).get("moments") if isinstance(look.get("v6"), dict) else None
    cfg = cfg if isinstance(cfg, dict) else {}
    try:
        if force or not (Path(job) / "moments.json").exists():
            plan(job, max_n=int(cfg.get("max") or 0), stepped=str(cfg.get("stepped") or "hook"), log=log)
        mine = render(job, force=force, workers=workers, log=log)
    except (Exception, SystemExit) as e:                # noqa: BLE001 - a moment is never worth the video
        log(f"moments: skipped — {type(e).__name__}: {str(e)[:160]}")
        return segs
    blocked = [(float(s), float(s) + float(d)) for s, p, d in segs if Path(str(p)).name.startswith(PROTECTED)]
    ok = []
    for s, p, d in mine:
        if any(s < b1 + 0.2 and b0 < s + d + 0.2 for b0, b1 in blocked):
            log(f"  moments: {Path(p).stem} left out — a map / page is on screen there")
            continue
        ok.append((s, p, d))
    kept = [(s, p, d) for s, p, d in segs if Path(str(p)).name.startswith(PROTECTED) or
            not any(float(s) < b + e + 0.1 and b < float(s) + float(d) + 0.1 for b, _, e in ok)]
    log(f"moments: {len(ok)} on screen — " + ", ".join(f"{s:.1f}s {Path(p).stem.split('_', 2)[-1]}" for s, p, _ in ok))
    return sorted(kept + ok, key=lambda x: float(x[0]))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] not in ("plan", "render"):
        print(__doc__)
        return 2
    cmd, job = argv[0], Path(argv[1]).expanduser()
    mx = int(argv[argv.index("--max") + 1]) if "--max" in argv else 0
    stepped = argv[argv.index("--stepped") + 1] if "--stepped" in argv else "hook"
    if cmd == "plan":
        res = plan(job, max_n=mx, stepped=stepped)
        for m in res["moments"]:
            print(f"{m['start']:7.2f}s +{m['dur']:.2f}  {m['type']:8s} hit {m['hit']:.2f}  fps {m['fps']}  "
                  f"{json.dumps({k: v for k, v in m['fields'].items() if k not in ('word_at', 'item_at')}, ensure_ascii=False)[:150]}")
        return 0
    if "--replan" in argv or not (job / "moments.json").exists():
        plan(job, max_n=mx, stepped=stepped)
    segs = render(job, force="--force" in argv)
    for s in segs:
        print(f"{s[0]:7.2f}s +{s[2]:.2f}  {s[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
