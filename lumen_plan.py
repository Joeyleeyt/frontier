"""lumen_plan.py — the LUMEN director (bible STYLE_2D §11): sentence type -> device (§11.2, first match wins), world
grouping (a hard cut = a world change, <= 1 per ~20 s), and the plan JSON lumen_timeline reads.

Two paths, same output (job/lumen_plan.json):
  * claude_plan(): one call per ~60 s of script with DIRECTOR_PROMPT (registry + beats in the runtime's own layer
    format, word anchors "@word#n"); the result must pass lumen_timeline.build + validate, else one repair call.
  * rules_plan(): no AI — the §11.2 table as regexes over the script. Text on screen = narration keywords only
    (Robin rule R3: extra facts only from fact-checked research, with a source id).
"""
import json
import re
from pathlib import Path

import lumen_genome

# §11.2, first match wins. (device, regex over the sentence, note)
TABLE = [
    ("D53", r"^(chapter|part|kapitola|rozdział|kapitel)\b", "chapter card"),
    ("D01", r"^(on\s+)?(\d{1,2}(st|nd|rd|th)?\s+)?(january|february|march|april|may|june|july|august|september|october"
            r"|november|december|leden|únor|března|dubna|ledna|stycz|lut|marz|kwie|januar|februar|märz)\b|^(in\s+)?1[5-9]\d\d\b|^(in\s+)?20\d\d\b",
     "date (+ place) opening"),
    ("D31", r"[“\"„].{8,}[”\"“]|\b(said|wrote|posted|told|řekl|napsal|powiedział|sagte)\b", "quote"),
    ("D41", r"(,[^,]+){3,}\band\b", "spoken list 4+"),
    ("D03", r"\b(\d[\d,.]*\s*(%|percent|thousand|million|billion)?|hundreds|thousands|millions|dozens|tisíce|tysiące|tausende)\b", "number of things"),
    ("D11", r"\b(died|killed|destroyed|deleted|sank|shut down|zemřel|zničen|zginął|starb)\b", "death / shutdown"),
    ("D48", r"\b(warning|alarm|breach|failed|failing|varování|alarm|ostrzeżenie|warnung)\b", "warning"),
    ("D18", r"^(but|yet|however|ale|jenže|lecz|jednak|aber)\b|\b(secret|serious|impossible|tajn|nemožn)\w*", "turn / moral flip"),
    ("D49", r"\b(we don't know|nobody knows|hidden|unknown|nevíme|nie wiemy)\b", "we don't know"),
    ("D25", r"\b(reward|punish|judge|scan|approve|ban|odměn|tresc|nagrod|kara)\w*", "system acts"),
    ("D47", r"__PLACE__", "a real place (gazetteer)"),
]
BIG = {"D01", "D03", "D41", "D47", "D49", "D52", "D53"}           # never the same big device twice within 60 s


def sentences(script: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+", script.strip()) if s.strip()]


def _places() -> dict:
    try:
        gz = json.loads((Path(__file__).resolve().parent / "assets" / "maps" / "gazetteer.json").read_text(encoding="utf-8"))
        out = {}
        for c in gz.get("countries", []):
            for n in [c.get("name")] + list(c.get("names") or []):
                if n and len(n) > 3:
                    out[n.lower()] = (c["id"], c["label"])
        return out
    except (OSError, ValueError, KeyError):
        return {}


def classify(sentence: str, places: dict = None) -> tuple:
    low = sentence.lower()
    words = re.findall(r"[\w’']+", low)
    for dev, rx, note in TABLE[:2]:                 # chapter + date openers beat the short-verdict rule
        if re.search(rx, low):
            return dev, note
    if 0 < len(words) <= 5:
        return "D52", "verdict (<= 5 words)"
    for dev, rx, note in TABLE[2:]:
        if rx == "__PLACE__":
            for name, (iso, ll) in (places or {}).items():
                if re.search(r"\b" + re.escape(name) + r"\b", low):
                    return "D47", f"place {name} ({iso})"
            continue
        if re.search(rx, low):
            return dev, note
    return "X2", "in-world arrival on the key noun"


def anchors(script_sents: list) -> list:
    """Per sentence: [(word, '@word#n')] with n counted over the whole script — robust to whisper re-splitting."""
    seen, out = {}, []
    for s in script_sents:
        row = []
        for w in re.findall(r"[\w’'\-]+", s):
            k = w.lower()
            seen[k] = seen.get(k, 0) + 1
            row.append((w, f"@{w}#{seen[k]}"))
        out.append(row)
    return out


MONTHS = "january february march april may june july august september october november december".split()


def _key_noun(words: list) -> tuple:
    """(word, anchor) for the tag: a capitalised non-initial word, else the longest word (>= 5 letters)."""
    caps = [(w, a) for j, (w, a) in enumerate(words) if j and w[:1].isupper() and w.lower() not in ("i",)]
    if caps:
        return caps[0]
    long = sorted(words, key=lambda x: -len(x[0]))
    return long[0] if long and len(long[0][0]) >= 5 else (None, None)


def _void(g: dict, hue: str, k: int) -> dict:
    return {"world": f"void{k}", "cam": [{"t": 0, "x": 960, "y": 540, "z": 1.0}, {"t": "$", "x": 990 + 20 * (k % 2), "y": 525, "z": 1.08, "e": "soft"}],
            "layers": [{"d": "lamp", "z": 0, "p": {"x": 960, "y": 640, "r": 980, "col": hue, "a": 0.5}},
                       {"d": "actor", "z": 3, "p": {"x": 960, "y": 560, "s": 230, "shape": g["species"]["shape"], "c": [hue, L(hue)],
                                                     "rim": g["rim"], "seed": 3 + k, "steam": g["species"].get("steam", "pixels")}}]}


def L(h: str) -> str:                       # the darker stop of a 2-stop fill (<= 25 % luminance apart)
    r, gg, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02X%02X%02X" % (int(r * 0.55), int(gg * 0.55), int(b * 0.55))


def rules_plan(script: str, title: str = "", genome: dict = None, wps: float = 2.7) -> dict:
    """The §11.2 table without AI. Every on-screen word is a narration word (R3)."""
    g = genome or lumen_genome.pick(title)
    sents, places = sentences(script), _places()
    anc = anchors(sents)
    scenes, last_big, t, k, cur_t0 = [], {}, 0.0, 0, 0.0
    prev = None
    for i, s in enumerate(sents):
        dev, _ = classify(s, places)
        first, words = anc[i][0][1], anc[i]
        if prev == "D01" and len(words) <= 3:       # "New York." after the date = the PLACE line of D01 (Robin rule)
            for l in scenes[-1]["layers"]:
                if l["d"] == "decode":
                    l["p"]["lines"].append({"s": " ".join(w for w, a in words).upper().strip(".!?"), "t0": first + "-0.4", "y": 300})
            prev, t = "D01p", t + len(words) / wps
            continue
        if i == len(sents) - 1:
            dev = "D52"                                 # the last line: verdict picture (+ D57 hard stop in the sound)
        if dev in BIG and t - last_big.get(dev, -1e9) < 60:
            dev = "X2"
        prev = dev
        new = None
        if dev == "D53":
            new = {"world": "chapter", "layers": [{"d": "chapter", "space": "screen", "p": {"kicker": "", "title": s.upper()[:28], "t0": first + "-0.2"}}],
                   "cam": [{"t": 0, "x": 960, "y": 540, "z": 1}]}
        elif dev == "D52":
            new = {"world": "verdict", "cam": [{"t": 0, "x": 960, "y": 540, "z": 1}],
                   "layers": [{"d": "verdict", "p": {"x": 960, "y": 720}}] + _void(g, g["calm"], k)["layers"][1:]}
        elif dev == "D47":
            hit = next((n for n in places if re.search(r"\b" + re.escape(n) + r"\b", s.lower())), None)
            iso, ll = places[hit]
            name_w = next(((w, a) for w, a in words if w.lower() == hit.split()[0]), (hit, first))
            new = {"world": "map", "geo": {"box": [ll[0] - 25, ll[1] - 14, ll[0] + 25, ll[1] + 14], "width": 1900, "classes": {iso: "dest"}},
                   "cam": [{"t": 0, "x": 940, "y": 545, "z": 1.0}, {"t": "$", "x": 975, "y": 535, "z": 1.06, "e": "soft"}],
                   "layers": [{"d": "map", "p": {"cols": g["map"]}}, {"d": "lamp", "p": {"ll": ll, "r": 600, "col": g["calm"], "a": 0.35}},
                              {"d": "pin", "t0": name_w[1] + "-0.6", "p": {"ll": ll, "col": g["sys"]}},
                              {"d": "tag", "space": "screen", "t0": name_w[1] + "-0.65", "p": {"s": name_w[0].upper(), "anchor_ll": ll, "dy": 84, "px": 34, "h": 72, "cols": g["tagSys"], "ink": g["tagInkSys"]}}]}
        elif dev == "D31":
            q = re.search(r"[“\"„](.+?)[”\"“]", s)
            qw = (q.group(1) if q else s).split()
            qa = [a for w, a in words if any(w.lower() == x.strip(",.!?").lower() for x in qw)][: len(qw)]
            new = {"world": "post", "cam": [{"t": 0, "x": 960, "y": 540, "z": 1}, {"t": "$", "x": 960, "y": 540, "z": 1.03}],
                   "layers": [{"d": "post", "space": "screen", "t0": first + "-0.4", "p": {"words": [{"s": w, "t": a + "+0.3"} for w, a in zip(qw, qa)]}}]}
        elif dev in ("D01", "D03") or not scenes or t - cur_t0 > 22:
            k += 1
            new = _void(g, [g["calm"], g["sys"]][k % 2], k)
            if dev == "D01":
                date = [w for w, a in words if w.lower() in MONTHS or re.fullmatch(r"1[5-9]\d\d|20\d\d|\d{1,2}(st|nd|rd|th)?,?", w)]
                new["layers"].append({"d": "decode", "space": "screen", "p": {"lines": [{"s": " ".join(date).upper().replace(",", ""), "t0": first + "-0.4", "y": 220}]}})
            if dev == "D03":
                num = next(((w, a) for w, a in words if re.search(r"\d|hundred|thousand|million|dozen", w.lower())), words[0])
                new["layers"].append({"d": "crowd", "t0": num[1] + "-0.2", "p": {"n": 80, "dur": 2.6}})
        if new:
            new["cut"] = first
            scenes.append(new)
            cur_t0 = t
            if dev in BIG:
                last_big[dev] = t
        sc = scenes[-1]
        if sc["world"].startswith("void") and dev in ("X2", "D18", "D11", "D48", "D49", "D25", "D41"):
            w, a = _key_noun(words)
            if w:
                sc["layers"].append({"d": "tag", "space": "screen", "t0": a + "-0.6", "t1": words[-1][1] + ":e+0.3",
                                     "p": {"s": w.upper().strip(",.;:!?"), "x": 960, "y": 900, "cols": g["tagCols"]}})
            if dev in ("D18", "D11", "D48"):
                sc["layers"].append({"d": "stamp", "space": "screen", "t0": (a or first) + "+0.0", "p": {"s": (w or "!").upper().strip(",.;:!?"), "x": 1440, "y": 300}})
        t += len(words) / wps
    scenes[0].pop("cut", None)
    for j, sc in enumerate(scenes):
        for z, l in enumerate(sc["layers"]):
            l.setdefault("z", z)
    return {"title": title, "genome": g, "tail": 2.8, "scenes": scenes, "director": "rules",
            "sound": {"register": "essay", "bpm": 100, "key": "D", "hard_stop": anc[-1][-1][1] + ":e+0.7"}}


DIRECTOR_PROMPT = """You direct LUMEN: a film drawn entirely in code as ONE lamp-lit world of flat vector shapes on a near-black
canvas. Reply with ONLY a JSON object {"scenes": [...]} in the runtime's own format. Rules (non-negotiable):
- A scene = one WORLD; a new scene = a hard cut, only when the world/register changes (<= 1 per ~20 s, 3-6 cuts/min).
  Scene 1 has no "cut"; every later scene has "cut": "@word#n" = the FIRST word of the sentence that opens it.
- Anchors: "@word#n" = the n-th time that word (case-insensitive) is spoken in the WHOLE narration, counted by you
  from the script; add "+0.3"/"-0.6" offsets and ":e" for the word's end. "$" = the scene's end. Never anchor a digit.
- Inside a world objects ARRIVE, MORPH, RECOLOUR and get LABELLED on their words — one new mechanism per sentence,
  an event every 1.5-2.5 s, never > 3 s of nothing. Holds > 6 s need a camera move.
- Timing (vs the word): proper-noun/date tag -0.6 s; noun pop -0.3..0; action verb ON it; quote words +0.3 s;
  verdict picture static at the sentence onset; mood recolour starts 1.4 s before the emotion word.
- On-screen text = narration keywords, OR facts from RESEARCH below (each with its source id in "src"). Never invent.
  No subtitles. No logos, no real UI, no drawn likeness of a real person (a name tag instead).
- Last sentence: a "verdict" world, static, centred.
Layer = {"d": device, "z": int, "space": "world"|"screen", "t0": anchor, "t1": anchor, "p": {...}}. Devices + params:
lamp {x,y,r,col,a} · water {y,speed} · pier {x,y,w} · liner {x,y,w} (x may be keys [{t,v,e}]) · porthole {x,y,r(keys),
z0,morph:[a,b],lines:[{s,t0,dy,px}]} (D01 date+place decode on an object, then it shrinks into its parent) ·
gauge {x,y,r,pop,v(keys 0..1),redact(keys),red(keys)} · actor {x,y,s,shape,c:[c1,c2],mood,tint,tintK,pop,seed} ·
system {x,y,s,state:idle|gold|red,open(keys),beam:[dx,dy],beamA(keys)} · crowd {n,dur,box} (count by density) ·
tag {s,x,y|anchor:[x,y],dx,dy,align,cols,ink,px,h} (slit-open tag) · label {s,x,y,px} · stamp {s,x,y,rot} ·
decode {lines:[{s,t0,y}]} · timer {segs:[{s,t0}]} · footnote {s} (silent caveat) · map {cols} + scene "geo":
{box:[lon0,lat0,lon1,lat1],classes:{ISO3:"ours"|"dest"}} with pin {ll:[lon,lat]}, trail {path_ll:[[lon,lat]...],reach,e},
tag {anchor_ll} · post {words:[{s,t}],name,source} (public quote card) · chapter {kicker,title,k0,t0} · verdict {x,y} ·
ghost {x,y,w,a} · dim {a(keys)}. Camera: "cam": [{t,x,y,z,e}] with e in lin|io|out|css|tr|soft.
Colours: use the genome keys given (calm, sys, trans, alarm, ...) as literal hex values.
Sentence type -> device (first match): __TABLE__
"""


def claude_plan(engine, script: str, title: str, genome: dict, research: str = "", model: str = "") -> dict:
    import folio
    table = "; ".join(f"{d} = {n}" for d, _, n in TABLE) + "; <= 5 words = D52 verdict; else X2 arrival on the key noun"
    ex = Path(__file__).resolve().parent / "assets" / "lumen" / "examples" / "liner_test_plan.json"
    example = ex.read_text(encoding="utf-8") if ex.exists() else ""
    prompt = (DIRECTOR_PROMPT.replace("__TABLE__", table)
              + ("\nWORKED EXAMPLE — a 20-s film on another title, hand-directed; it uses the sentence-scoped anchor form "
                 "'@S/word' (S = 0-based sentence index), which also works. Copy its CRAFT (one porthole-style object that "
                 "decodes the date, a pull-out reveal, verbs on a glyph, a map world for the journey, a static verdict) — "
                 "never its content:\n" + example + "\n" if example else "")
              + f"\nTITLE: {title}\nGENOME: {json.dumps(genome)}\n"
              f"RESEARCH (fact-checked, with source ids):\n{research or '(none — narration keywords only)'}\n\nSCRIPT:\n{script}")
    raw = folio._ask(engine, prompt, 16000, model)
    plan = folio._json_from(raw)
    if not isinstance(plan, dict) or not plan.get("scenes"):
        raise ValueError("LUMEN director: no scenes in the reply")
    plan.update(genome=genome, title=title, tail=2.8, director="claude")
    return plan


def prepare(engine, script: str, job: Path, style: str, title: str = "", force: bool = False) -> Path:
    """Before/while the voice is made: genome + plan -> job/lumen_plan.json (Claude when available, else rules)."""
    out = job / "lumen_plan.json"
    if out.exists() and not force:
        return out
    look = ((getattr(engine, "STYLE_INFO", {}).get(style) or {}).get("look") or {}).get("lumen") or {}
    g = lumen_genome.pick(title, look.get("genome", ""))
    research = (job / "research.md").read_text(encoding="utf-8") if (job / "research.md").exists() else ""
    plan = None
    if look.get("director", "claude") == "claude" and engine is not None:
        try:
            plan = claude_plan(engine, script, title, g, research)
        except Exception as e:                                    # noqa: BLE001 - the rules always work
            (getattr(engine, "log", print))(f"LUMEN director: Claude plan failed ({str(e)[:120]}), using the rules")
    plan = plan or rules_plan(script, title, g)
    plan.setdefault("sound", {"register": "essay", "bpm": 100, "key": "D"})
    out.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def load(job: Path) -> dict:
    return json.loads((job / "lumen_plan.json").read_text(encoding="utf-8"))
