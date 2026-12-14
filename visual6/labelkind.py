"""visual6/labelkind.py - what a NAME label names: a person, a place or a thing (gates, 2026-10-14).

make_video._label_check asked every style-'name' label as a PERSON, so "SS GRANDCAMP" over the burning freighter came
back "a ship name, mislabeled as person" and was dropped (s2_3d). A ship, aircraft, vehicle, building, organisation,
operation, document or other object is a THING: the vision check asks whether the picture plausibly shows that thing.

kind(item, context="") -> "person" | "place" | "thing" | None (None: not a name/place label, never checked)
ask_word(item)          -> "PERSON" | "PLACE" | "THING"   (the line the vision prompt gets)
key_style(item)         -> "name" | "place" | "thing"     (label_check.json key: a thing never reuses a person verdict)
"""
from __future__ import annotations

import re

SHIP_PREFIX = re.compile(r"^(SS|S\.S\.|RMS|HMS|HMHS|USS|USNS|USCGC|MV|M/V|MS|SMS|HMAS|HMCS|HNLMS|RV|FV|SY|TS|CSS|"
                         r"KRI|INS|ORP|ARA|NS|SV)\s+\S", re.I)
THING = (r"\b(ship|freighter|liner|ocean liner|tanker|vessel|steamer|steamship|cargo ship|submarine|u-boat|carrier|"
         r"cruiser|destroyer|battleship|frigate|warship|tug|tugboat|ferry|boat|yacht|schooner|aircraft|airplane|plane|"
         r"airliner|bomber|jet|helicopter|airship|zeppelin|blimp|rocket|missile|satellite|probe|spacecraft|capsule|"
         r"module|lander|shuttle|station|train|locomotive|car|truck|tank|building|tower|bridge|dam|reactor|plant|"
         r"factory|mine|hotel|embassy|prison|camp|base|bunker|company|corporation|firm|agency|bank|newspaper|"
         r"magazine|network|program|programme|operation|mission|project|document|memo|report|cable|treaty|"
         r"law|bomb|weapon|rifle|gun|device|computer|machine|synthesi[sz]er|synth|sampler|drum machine|"
         r"instrument|album|song|film|movie|book|brand|ministry|department|commission|"
         r"committee|council|university|school|hospital|church|cathedral|palace|castle|stadium|airport|canal|"
         r"pipeline|vehicle|ship's)\b")
THING_X = (r"(loď|lodi|lodí|parník|ponork|letadl|vrtulník|raket|vlak|tank|budov|most|přehrad|továrn|firm|společnost|"
           r"agentur|noviny|okręt|statek|statku|łódź|łodzi|samolot|śmigłow|rakiet|pociąg|czołg|budyn|zakład|fabryk|"
           r"spółk|agencj|gazet|schiff|frachter|dampfer|flugzeug|hubschrauber|rakete|\bzug\b|panzer|gebäude|brücke|"
           r"fabrik|unternehmen|konzern|zeitung|operace|operacj|operation)")
PERSON = (r"\b(president|prime minister|minister|king|queen|prince|princess|emperor|empress|leader|dictator|general|"
          r"colonel|captain|admiral|commander|officer|agent|spy|soldier|pilot|astronaut|engineer|designer|architect|"
          r"founder|ceo|chairman|inventor|scientist|physicist|doctor|nurse|lawyer|judge|senator|governor|mayor|"
          r"ambassador|journalist|reporter|writer|author|actor|actress|singer|musician|producer|survivor|witness|"
          r"victim|wife|husband|son|daughter|mother|father|brother|sister|widow|born|died|aged|\d+-year-old|"
          r"he|she|his|her|him|who)\b|(prezident|ministr|král|generál|kapitán|pilot|inženýr|manžel|dcera|syn|"
          r"prezydent|minister|król|generał|kapitan|żona|córka|präsident|kanzler|kapitän|ehefrau|tochter|sohn)")
_QUOTED = re.compile(r"^[\"“'‘].+[\"”'’]$")


def _low(x) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip().lower()


def kind(it: dict, context: str = "") -> str | None:
    """person / place / thing for a name or place label; `context` = the words spoken around the label's word
    (the director's phrase, or the sentence). An explicit it['kind'] wins."""
    if not isinstance(it, dict):
        return None
    st = str(it.get("style") or "")
    if st == "place":
        return "place"
    if st != "name":
        return None
    k = str(it.get("kind") or "").lower()
    if k in ("person", "place", "thing"):
        return k
    text, sub = str(it.get("text") or "").strip(), _low(it.get("sub"))
    if SHIP_PREFIX.search(text) or _QUOTED.match(text):
        return "thing"
    thing_sub, person_sub = bool(re.search(THING, sub) or re.search(THING_X, sub)), bool(re.search(PERSON, sub))
    if thing_sub and not person_sub:
        return "thing"
    if person_sub:
        return "person"
    ctx = _low(context)
    name = _low(text)
    if ctx and name:
        first = name.split()[0]
        m = re.search(r"((?:\S+\s+){0,3})" + re.escape(first), ctx)
        before = m.group(1) if m else ""
        if before and (re.search(THING, before) or re.search(THING_X, before)) and not re.search(PERSON, before):
            return "thing"                       # "the French freighter Grandcamp", "the liner United States"
    return "person"


def ask_word(it: dict) -> str:
    return {"thing": "THING", "place": "PLACE"}.get(kind(it) or "person", "PERSON")


def key_style(it: dict) -> str:
    k = kind(it)
    return "thing" if k == "thing" else str(it.get("style") or "")


PROMPT_RULE = """- A THING label (a ship, aircraft, vehicle, building, organisation, operation, document or other named object):
  could the picture plausibly show that thing - its type, era and setting? (A ship's name over a ship or a dock
  = yes; over a person, a crowd or an unrelated place = no.) Never judge a THING label as a person."""
