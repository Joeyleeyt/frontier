"""intros/whois/subject.py — who the intro is about, in the shape the other modules need: the name as typed, its other
spellings, one line saying who it is (to reject namesakes), the namesake joke the search autocomplete offers first
("Who is Kim" → "kim kardashian married to", the reference had "daryl hannah married to"), and candidate key words
the real voices and headlines may share ("powerful", "genius"…).

One Claude call through the engine's JSON helper (mv._json_items); without the engine, plain defaults.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

KEYS_DEFAULT = ["powerful", "dangerous", "genius", "richest", "mysterious", "feared", "influential", "controversial"]

PROMPT = """A documentary intro opens on someone typing "Who is [INSERT NAME HERE]" into a search box. The film is about:
[INSERT NAME HERE] — [INSERT ABOUT HERE]

Return ONLY a JSON array with one object:
[{"name": "the name exactly as people search it",
  "aliases": ["other spellings of the SAME name only (e.g. 'Kim Yo-jong'), never the name plus a title or company"],
  "about": "one line: who this is (role, country) — used to reject namesakes",
  "first": "the part typed before the autocomplete jumps in (usually the first name as written)",
  "joke_person": "a much more famous, DIFFERENT real person whose name also starts with that same first word",
  "joke_suffix": "a harmless, very common search ending for that famous person: 'married to', 'net worth', 'age', 'height' or 'kids'",
  "keys": ["6-8 single adjectives (or 'most X' superlatives as one word: 'powerful', 'richest') that news anchors and
           headlines really use about THIS person, most common first — they will be boxed on real headlines"]}]"""


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def describe(mv, who: str, about: str = "", work: Path = None, log=print) -> dict:
    cache = Path(work) / "subject.json" if work else None
    if cache and cache.exists():
        try:
            return json.loads(cache.read_text())
        except ValueError:
            pass
    first = who.split()[0]
    out = {"name": who, "aliases": [], "about": about, "first": first, "joke": "", "keys": list(KEYS_DEFAULT)}
    if mv is not None:
        try:
            got = mv._json_items(PROMPT.replace("[INSERT NAME HERE]", who).replace("[INSERT ABOUT HERE]", about or "?"),
                                 max_tokens=800)
            d = got[0] if got and isinstance(got[0], dict) else {}
            # spellings only: "Sam Altman OpenAI" (the name + a company) is not another name and would make the
            # pages' namesake filter drop every page
            al = []
            for a in d.get("aliases") or []:
                a = _clean(a)
                if not a or a.lower() == who.lower() or who.lower() in a.lower() or re.search(r"\d", a):
                    continue
                if len(a.split()) > len(who.split()) + 1:
                    continue
                al.append(a)
            out["aliases"] = al[:4]
            out["about"] = _clean(d.get("about")) or about
            f = _clean(d.get("first")) or first
            out["first"] = f if who.lower().startswith(f.lower()) else first
            jp, js = _clean(d.get("joke_person")), _clean(d.get("joke_suffix"))
            # the joke completes the typed first word: "Kim" + " kardashian married to"
            out["joke_raw"] = [jp, js]
            fl = out["first"].lower()
            if jp and jp.lower() != who.lower() and jp.lower().startswith(fl):
                rest = jp[len(fl):]                              # "Kim Kardashian" → " kardashian"; "Samuel L. Jackson"
                if rest and (rest[0] == " " or rest[0].isalpha()):  # → "uel l. jackson" (the word is completed)
                    out["joke"] = rest.lower() + (" " + js.lower() if js else "")
            keys = [re.sub(r"[^a-z\- ]", "", k.lower()).strip() for k in d.get("keys") or []]
            keys = [k for k in keys if k and len(k.split()) <= 2]
            if keys:
                out["keys"] = keys + [k for k in KEYS_DEFAULT if k not in keys]
        except (Exception, SystemExit) as e:                    # noqa: BLE001 - defaults stand
            log(f"  whois subject: Claude unavailable ({str(e)[:80]}) — defaults")
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out, indent=1))
    return out
