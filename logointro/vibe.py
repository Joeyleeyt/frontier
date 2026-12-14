"""logointro/vibe.py — which intros fit a channel, from what the channel is (Robin 10-21: "podle topicu se to nauč…
jakoby podle vibu": a dark true-crime or political-scandal channel opens in neon or a glitch out of the dark, a brand or
business channel on a golden globe and a map, Czech crime or history on a metal chapter title over a red collage).

    read(style, niche="", titles=())   what we know: the style's label, description, look.brand, XEDIT look, language,
                                       the creator's words about the channel, video titles
    rules(info)                        the vibe and the variants ranked, from words and look (offline, instant)
    direct(info, claude=True)          rules, then Claude reads the same facts once and may reorder, and writes the
                                       pictures' prompts (opening world, sky, collage), globe places and the channel's
                                       line in its own language — cached per channel; rules alone when Claude is not set up

The prompts never name the channel or a real person and never ask for text or logos (director.py draws them).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from . import VARIANTS

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent if (HERE.parent / "make_video.py").exists() else Path.home() / "Desktop" / "Frontier"
CACHE = Path(os.environ.get("FRONTIER_LOGOINTRO_DIR") or (Path.home() / ".frontier" / "logointro")) / "vibe"

# vibe → the words that mean it (any language Frontier writes: en, cs, pl, de) and how much each variant suits it
VIBES = {
    "dark_crime": {"name": "dark true crime & scandal",
                   "words": r"crime|murder|killer|serial|mystery|myster|scandal|corrupt|mafia|cartel|gang|heist|scam|fraud|"
                            r"spy|spies|espionage|secret|conspira|investigat|prison|camp|defector|dictator|regime|kim |"
                            r"north korea|state capture|power|money laundering|vražd|zločin|tajn|špion|vězen|mafi|skandál|"
                            r"korupc|zbrodn|morderst|szpieg|tajemn|więzien|verbrech|mord|geheim",
                   "variants": {"neon": 1.0, "glitch": 0.85, "chapter": 0.8, "smoke": 0.7, "extrude": 0.3, "globe": 0.25,
                                "gold": 0.2, "ink": 0.15, "film": 0.7, "particles": 0.4, "vhs": 0.45}},
    "history": {"name": "history & war",
                "words": r"history|historic|war|battle|empire|dynasty|ancient|medieval|cold war|ww2|wwii|soviet|"
                         r"revolution|king|queen|emperor|army|siege|histori|válk|bitv|říš|dějin|wojn|bitw|histor|krieg|"
                         r"schlacht|kaiser|1940|1950|1960|19th|century",
                "variants": {"chapter": 1.0, "smoke": 0.85, "gold": 0.7, "ink": 0.6, "extrude": 0.45, "globe": 0.4,
                             "neon": 0.25, "glitch": 0.15, "film": 0.95, "particles": 0.3, "vhs": 0.2}},
    "geo_brand": {"name": "brands, business & geography",
                  "words": r"brand|company|companies|business|empire of|economy|economic|market|billion|million|ceo|"
                           r"startup|corporat|country|countries|border|map|geograph|nation|travel|city|cities|world|"
                           r"global|trade|firma|značk|byznys|ekonom|země|státy|mapa|firm|kraj|państw|gospodar|"
                           r"unternehmen|wirtschaft|länder|karte",
                  "variants": {"globe": 1.0, "gold": 0.8, "extrude": 0.75, "chapter": 0.45, "glitch": 0.35, "neon": 0.3,
                               "smoke": 0.25, "ink": 0.2, "film": 0.3, "particles": 0.5, "vhs": 0.15}},
    "tech": {"name": "tech, AI & internet",
             "words": r"\btech|technolog|\bai\b|artificial intelligence|robot|hacker|hack|cyber|internet|software|app\b|"
                      r"youtube|creator|platform|gaming|game|crypto|bitcoin|computer|startup|silicon|online|digital|"
                      r"umělá inteligence|technolog|internet|hra|cyfrow|technik|künstliche|90s|nineties|2000s|retro|nostalg|vhs|mtv",
             "variants": {"glitch": 1.0, "neon": 0.75, "extrude": 0.7, "globe": 0.35, "chapter": 0.3, "smoke": 0.25,
                          "gold": 0.25, "ink": 0.1, "film": 0.15, "particles": 0.85, "vhs": 0.7}},
    "wisdom": {"name": "wisdom, psychology & spirit",
               "words": r"wisdom|teaching|philosoph|stoic|psycholog|jung|mind|spiritual|religio|buddh|zen|bible|god|"
                        r"myth|mytholog|meditat|soul|ancient wisdom|self|moudr|filozof|psycholog|duch|mądro|filozof|"
                        r"weisheit|philosoph|seele",
               "variants": {"gold": 1.0, "ink": 0.9, "smoke": 0.75, "chapter": 0.45, "extrude": 0.35, "neon": 0.25,
                            "globe": 0.15, "glitch": 0.1, "film": 0.4, "particles": 0.55, "vhs": 0.1}},
    "science": {"name": "science, space & nature",
                "words": r"science|space|planet|universe|earth|deep time|dinosaur|fossil|nature|animal|ocean|physics|"
                         r"chemistry|biology|volcano|climate|věda|vesmír|příroda|nauka|kosmos|przyrod|wissenschaft|"
                         r"weltraum|natur",
                "variants": {"globe": 0.9, "smoke": 0.85, "extrude": 0.7, "gold": 0.5, "glitch": 0.45, "ink": 0.35,
                             "neon": 0.3, "chapter": 0.25, "film": 0.3, "particles": 0.85, "vhs": 0.15}},
    "people_sport": {"name": "sport, celebrities & music",
                     "words": r"nba|football|soccer|sport|athlete|player|champion|celebrit|rapper|music|singer|band|golf|"
                              r"boxing|ufc|f1|formula|famous|star\b|fotbal|hokej|sportow|piłk|fußball|musik",
                     "variants": {"extrude": 1.0, "neon": 0.85, "glitch": 0.7, "chapter": 0.5, "gold": 0.45, "smoke": 0.3,
                                  "globe": 0.25, "ink": 0.15, "film": 0.6, "particles": 0.6, "vhs": 0.65}},
    "money": {"name": "money, hustle & finance",
              "words": r"money|hustle|side hustle|income|invest|stock|finance|financ|rich|wealth|millionaire|passive|"
                       r"budget|peníze|bohat|investic|pieniąd|inwest|geld|reich",
              "variants": {"extrude": 1.0, "gold": 0.9, "glitch": 0.65, "neon": 0.55, "globe": 0.45, "chapter": 0.4,
                           "smoke": 0.2, "ink": 0.15, "film": 0.3, "particles": 0.6, "vhs": 0.35}},
    "craft_home": {"name": "cooking, home & crafts",
                   "words": r"cook|recipe|kitchen|food|home|house|garden|craft|diy|workshop|wood|repair|dog|cat|pet|"
                            r"vaření|recept|kuchyn|zahrad|domov|gotow|przepis|kochen|rezept|garten",
                   "variants": {"ink": 1.0, "gold": 0.75, "extrude": 0.6, "smoke": 0.4, "chapter": 0.35, "globe": 0.3,
                                "neon": 0.2, "glitch": 0.15, "film": 0.5, "particles": 0.3, "vhs": 0.2}},
}
# an edit look of the style (look.v6.xedit.look) and the brand's colours nudge the vibe
XLOOK = {"dark-archival": {"dark_crime": 0.6, "history": 0.5}, "diorama": {"history": 0.4, "geo_brand": 0.25},
         "painted": {"history": 0.5, "wisdom": 0.35}, "screen-digital": {"tech": 0.7, "money": 0.3},
         "page": {"tech": 0.5, "people_sport": 0.2}}
ALL = ["neon", "smoke", "glitch", "gold", "globe", "ink", "extrude", "chapter", "particles", "film", "vhs"]


def _style(style: str) -> dict:
    try:
        return json.loads((FRONTIER / "styles" / f"{style}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read(style: str, niche: str = "", titles=(), name: str = "") -> dict:
    d = _style(style) if style else {}
    look = d.get("look") or {}
    v6 = look.get("v6") if isinstance(look.get("v6"), dict) else {}
    xed = v6.get("xedit") if isinstance(v6.get("xedit"), dict) else {}
    brand = look.get("brand") if isinstance(look.get("brand"), dict) else {}
    return {"style": style, "label": str(d.get("label") or ""), "description": str(d.get("description") or "")[:600],
            "language": str(d.get("language") or "English"), "xlook": str(xed.get("look") or ""),
            "brand": {k: brand.get(k) for k in ("ground", "accent", "accent2", "glow", "display") if brand.get(k)},
            "niche": str(niche or "")[:400], "titles": [str(t)[:140] for t in (titles or [])][:12], "name": name[:80]}


def _hue(hex_: str) -> str:
    h = str(hex_ or "").lstrip("#")
    if len(h) != 6:
        return ""
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if max(r, g, b) - min(r, g, b) < 28:
        return "grey"
    if r >= g and r >= b:
        return "red" if g < 110 else "gold"
    return "green" if g >= b else "blue"


_COUNTRIES = None


def _countries(text: str) -> set:
    """The countries a text names (Natural Earth names in eight languages, assets/maps/gazetteer.json)."""
    global _COUNTRIES
    if _COUNTRIES is None:
        _COUNTRIES = []
        try:
            g = json.loads((FRONTIER / "assets" / "maps" / "gazetteer.json").read_text(encoding="utf-8"))
            for c in g.get("countries") or []:
                names = {str(c.get("name") or "")} | {str(n) for n in (c.get("names") or [])}
                names = [n.lower() for n in names if len(n) >= 5 and "," not in n and "." not in n]
                if names:
                    _COUNTRIES.append((c.get("a3") or c.get("name"), re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b")))
        except (OSError, ValueError):
            pass
    return {cid for cid, rx in _COUNTRIES if rx.search(text)}


# how a style is MADE is not what the channel is ABOUT ("real YouTube footage", "AI pictures", "map animations")
CRAFT = re.compile(r"(real |the |stock |archive |archival )?(youtube|stock|archive|archival|drone|game) (footage|clips?)|"
                   r"\bai[- ](pictures|images|stills|footage|photos|voice)|map animations?|motion graphics|"
                   r"\b(2d|3d|2\.5d)\b|footage|thumbnails?|captions?|voice-?over|narrat\w*")


def rules(info: dict) -> dict:
    """{"vibe", "vibe_name", "scores": {vibe: s}, "ranked": [variant…], "why": "…"} — no network."""
    style_text = CRAFT.sub(" ", " ".join([info.get("label", ""), info.get("description", "")]).lower())
    own = CRAFT.sub(" ", " ".join([info.get("niche", ""), info.get("name", "")] + list(info.get("titles") or [])).lower())
    text = style_text + " " + own
    scores = {}
    for v, spec in VIBES.items():
        # the creator's own words and the video titles count three times the style's description
        scores[v] = 0.7 * len(re.findall(spec["words"], style_text)) + 2.0 * len(re.findall(spec["words"], own))
    for v, w in XLOOK.get(info.get("xlook", ""), {}).items():
        scores[v] = scores.get(v, 0) + w * 2
    places = _countries(text)
    if len(places) >= 2:                                   # a channel about several countries is about the map too
        scores["geo_brand"] += 1.2 * min(3, len(places))
    hue = _hue((info.get("brand") or {}).get("accent", ""))
    if hue == "red":
        scores["dark_crime"] += 0.6
        scores["history"] += 0.3
    elif hue == "gold":
        scores["wisdom"] += 0.5
        scores["history"] += 0.3
        scores["geo_brand"] += 0.3
    elif hue == "blue":
        scores["tech"] += 0.5
        scores["geo_brand"] += 0.3
    total = sum(max(0.0, s) for s in scores.values())
    if total <= 0:
        scores["history"] = 1.0                   # nothing to go on: the documentary default
        total = 1.0
    weights = {v: max(0.0, s) / total for v, s in scores.items()}
    best = max(weights, key=weights.get)
    vs = {k: 0.0 for k in ALL}
    for v, w in weights.items():
        for k, a in VIBES[v]["variants"].items():
            vs[k] += w * a
    ranked = sorted(ALL, key=lambda k: -vs[k])
    words = list(dict.fromkeys(w.strip() for w in re.findall(VIBES[best]["words"], text)))[:4]
    why = VIBES[best]["name"] + (" (" + ", ".join(words) + ")" if words else "")
    return {"vibe": best, "vibe_name": VIBES[best]["name"], "scores": {k: round(v, 3) for k, v in weights.items()},
            "ranked": ranked, "fit": {k: round(vs[k], 3) for k in ranked}, "why": why}


PROMPT = """You are the art director of a YouTube channel's LOGO INTRO (a 5-6 second sting before its videos).
Facts about the channel:
{facts}

The intro variants Frontier can render (pick by the channel's topic and vibe, not at random):
{catalogue}

Rules from the creator: a dark true-crime or political-scandal channel opens in neon or a glitch out of the dark; a brand,
business or geography channel on a golden globe and a map; Czech crime or history on a metal chapter title over a red
collage. Nothing generic or template-like: the pictures must belong to THIS channel's world.

Answer with JSON:
{{"vibe": "a few words", "ranked": [all variant ids, best first], "why": "one sentence",
 "room": "prompt for a dark atmospheric opening picture of the channel's world (photo, 16:9, no text, no logos, no faces in focus)",
 "sky": "prompt for a dramatic painted backdrop in the brand colours (16:9, no text, no people)",
 "collage": "prompt for a top-down high-contrast black-and-white collage of the objects of the channel's stories (16:9, no readable text, no faces in focus)",
 "pins": [[lat, lon, "place"], …] places the channel is about, the most important first ([] if it is not about places),
 "line": "the channel's line, 3-6 words, in {lang}, from its own facts (no invented claims), or \\"\\""}}"""


def direct(info: dict, claude: bool = True, log=print) -> dict:
    """rules() + (when Claude is set up) one art-director read: reorder, prompts, pins, line. Cached per channel."""
    r = rules(info)
    if not claude:
        return r
    key = hashlib.sha1(json.dumps(info, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    cp = CACHE / f"{key}.json"
    try:
        got = json.loads(cp.read_text(encoding="utf-8"))
        r.update(got)
        return r
    except (OSError, ValueError):
        pass
    facts = json.dumps({k: v for k, v in info.items() if v}, ensure_ascii=False, indent=1)
    cat = "\n".join(f"- {k}: {VARIANTS[k]['what']} (suits {VARIANTS[k]['suits']})" for k in ALL if k in VARIANTS)
    try:
        import sys
        if str(FRONTIER) not in sys.path:
            sys.path.insert(0, str(FRONTIER))
        import channels
        ans = channels.ask_json(PROMPT.format(facts=facts, catalogue=cat, lang=info.get("language") or "English"),
                                max_tokens=2000) or {}
    except Exception as e:                               # noqa: BLE001 - the rules alone still pick by topic
        log(f"logointro: art direction by rules only ({str(e)[:100]})")
        return r
    out = {}
    ranked = [v for v in (ans.get("ranked") or []) if v in ALL]
    if ranked:
        out["ranked"] = ranked + [v for v in r["ranked"] if v not in ranked]
    for k in ("vibe", "why", "room", "sky", "collage", "line"):
        if isinstance(ans.get(k), str) and ans[k].strip():
            out["claude_" + k if k in ("vibe", "why") else k] = ans[k].strip()[:600]
    pins = []
    for p in ans.get("pins") or []:
        try:
            if isinstance(p, list) and len(p) >= 2 and -90 <= float(p[0]) <= 90 and -180 <= float(p[1]) <= 180:
                pins.append([float(p[0]), float(p[1]), str(p[2]) if len(p) > 2 else ""])
        except (TypeError, ValueError):
            continue
    if pins:
        out["pins"] = pins[:12]
    CACHE.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    r.update(out)
    return r
