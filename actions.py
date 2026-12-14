#!/usr/bin/env python3
"""actions.py — ACTIONS: designed 2D action animations on the spoken verb (engine v6).

Robin: "make 2D animations — when it says 'was arrested', a 2D animation of him going behind bars"; "2D animations
are fast to make, motion graphics — they change the whole video". When the narration says someone WAS ARRESTED, SHOT,
FIRED, FLED, FLEW somewhere, MET someone, SIGNED, BURNED or DESTROYED papers, HID or LEAKED them, SPIED, BUGGED a
phone, DIED, was ELECTED, BOUGHT or SOLD, BUILT, a ship SANK, something EXPLODED, someone TESTIFIED, a market
CRASHED, someone RESIGNED — this module finds the sentence, maps the verb to its device in the kit `actions`
(assets/kits/actions.js, KITS["actions"] in kits.py), fills ONLY what the sentence says (who / what / where — never an
invented fact; a pronoun leaves the label empty), times it so the action PEAKS on the verb (the picture lands 0-4 f
before the word, EDIT_GRAMMAR §3.2 "VERB action ON the verb"), renders it through kits.render and hands the
timeline [(start, path, dur)] like kits.generate / moments.render do.

    python actions.py plan JOB [--max N]      -> JOB/actions.json (device, fields, start, hit, why)
    python actions.py render JOB [--force]    -> JOB/motion/action_NN_<device>.mp4 + .sfx.json, JOB/sound_marks.json

Engine hook (HOOKS/actions.md): SCENE_DLCS gets "actions" (add_to_timeline below) behind look.v6.actions.
"""

import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FPS = 30
VERSION = 1
DEVICES = ("arrested", "jailed", "shot", "fired", "fled", "flew", "met", "signed", "burned", "destroyed", "hid",
           "leaked", "spied", "bugged", "died", "voted", "bought", "built", "sank", "exploded", "testified", "crashed",
           "resigned")

# ── the kit (registered by kits.py: KITS["actions"] = actions.KIT_SPEC) ─────────────────────────────────────────────
KIT_SPEC = {
    "label": "ACTIONS",
    "fonts": [("Ac Num", "Anton-Regular.ttf", "400", "normal"), ("Ac Cond", "Oswald.ttf", "200 700", "normal"),
              ("Ac Sans", "Inter-Bold.ttf", "700", "normal"), ("Ac Black", "Inter-Black.ttf", "900", "normal"),
              ("Ac Stamp", "SpecialElite.ttf", "400", "normal"), ("Ac Hand", "Caveat.ttf", "400 700", "normal"),
              ("Ac Mono", "SpaceMono-Bold.ttf", "700", "normal"), ("Ac Serif", "EB-Garamond.ttf", "400 800", "normal")],
    "palette": {"bg": "#07090D", "pool": "#3A4856", "wall": "#121821", "floor": "#0B0F15", "ink": "#F3EEE4",
                "fig": "#0E1219", "key": "#E3B25B", "cool": "#5E93AE", "hot": "#D9412E", "paper": "#E9E1CD",
                "metal": "#B4BCC6", "wood": "#5B3B27", "water": "#123247", "green": "#4FA36A"},
    "types": {d: 4.0 for d in DEVICES},
    "min_s": {d: 2.5 for d in DEVICES},
    "prompt": "",
}


# ── FLEW's ground: the real map between two places (Frontier's own Natural Earth data via moments' gazetteer) ───────
def route_geo(a: dict, b: dict, w: int = 3200, h: int = 1800) -> dict:
    """{w, h, land, a, b} — both places in one Mercator view (b alone when a is None: the arc enters from the west)."""
    import moments
    d, arcs = moments._topo()
    pa = (float(a["lon"]), moments._merc(float(a["lat"]))) if a else None
    pb = (float(b["lon"]), moments._merc(float(b["lat"])))
    if pa is None:
        pa = (pb[0] - 9.0, pb[1] + 1.5)
    dx, dy = abs(pb[0] - pa[0]), abs(pb[1] - pa[1])
    span = max(8.0, dx * 1.9, dy * 1.9 * w / h)                  # the two points fill ~half of the map's width
    k = w / span
    cx, cy = (pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2
    P = lambda lo, my: (round((lo - cx) * k + w / 2, 1), round(h / 2 - (my - cy) * k, 1))
    lo_min, lo_max, my_span = cx - span * 0.8, cx + span * 0.8, span * h / w * 0.8
    land = []
    for gm in d["objects"]["countries"]["geometries"]:
        for r in moments._rings(gm, arcs):
            xs, ys = [p[0] for p in r], [moments._merc(p[1]) for p in r]
            if min(xs) > lo_max or max(xs) < lo_min or min(ys) > cy + my_span or max(ys) < cy - my_span:
                continue
            out, last, step = [], None, max(2.0, span / 12.0)
            for lo, la in r:
                p = P(lo, moments._merc(la))
                if last is None or abs(p[0] - last[0]) + abs(p[1] - last[1]) >= step:
                    out.extend(p)
                    last = p
            if len(out) >= 6:
                land.append(out)
    return {"w": w, "h": h, "land": land, "a": list(P(*pa)), "b": list(P(*pb))}


def prep(sc: dict) -> dict:
    """kits.build_html's prop step for this kit: FLEW gets its map from the two place names; a photo given as a file
    path is inlined (the page cannot open files)."""
    if sc.get("type") == "flew" and not sc.get("geo") and sc.get("to"):
        import moments
        b = moments.find_place(str(sc.get("to") or ""))
        a = moments.find_place(str(sc.get("from") or "")) if sc.get("from") else None
        if b:
            sc["geo"] = route_geo(a, b)
    ph = sc.get("photo")
    if ph and not str(ph).startswith("data:"):
        sc["photo"] = photo_uri(ph)
        if not sc["photo"]:
            sc.pop("photo")
    return sc


def photo_uri(path, max_h: int = 1000) -> str:
    """A cut-out PNG (RGBA) as a data URI, at most max_h tall; "" when it cannot be read or has no alpha."""
    import base64
    import io
    try:
        from PIL import Image
        im = Image.open(path).convert("RGBA")
        a = im.getchannel("A")
        box = a.point(lambda v: 255 if v > 40 else 0).getbbox()
        if not box:
            return ""
        im = im.crop(box)
        if im.height > max_h:
            im = im.resize((max(1, round(im.width * max_h / im.height)), max_h), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:                                   # noqa: BLE001 - the drawn figure then
        return ""


# ── what each device needs from the voice: seconds of build before the action peaks, seconds after it ───────────────
PRE = {"arrested": 1.0, "jailed": 1.0, "shot": 1.0, "fired": 1.3, "fled": 1.0, "flew": 0.6, "met": 1.3, "signed": 1.4,
       "burned": 1.1, "destroyed": 1.1, "hid": 1.2, "leaked": 1.0, "spied": 1.2, "bugged": 1.1, "died": 0.9,
       "voted": 1.3, "bought": 1.2, "built": 1.5, "sank": 1.6, "exploded": 1.0, "testified": 1.2, "crashed": 1.5,
       "resigned": 1.2}
MIN_PRE = {"arrested": 0.5, "jailed": 0.55, "shot": 0.75, "fired": 0.6, "fled": 0.4, "flew": 0.3, "met": 0.7,
           "signed": 0.8, "burned": 0.65, "destroyed": 0.8, "hid": 0.75, "leaked": 0.5, "spied": 0.6, "bugged": 0.5,
           "died": 0.3, "voted": 0.8, "bought": 0.6, "built": 0.9, "sank": 1.0, "exploded": 0.4, "testified": 0.8,
           "crashed": 0.9, "resigned": 0.75}
POST = {"arrested": 2.0, "jailed": 2.0, "shot": 2.0, "fired": 1.8, "fled": 1.6, "flew": 2.4, "met": 1.8, "signed": 1.7,
        "burned": 2.2, "destroyed": 2.0, "hid": 2.0, "leaked": 2.0, "spied": 1.8, "bugged": 2.0, "died": 2.4,
        "voted": 1.8, "bought": 1.8, "built": 1.8, "sank": 2.0, "exploded": 2.2, "testified": 1.8, "crashed": 1.8,
        "resigned": 2.0}
STRENGTH = {"shot": 10, "exploded": 10, "arrested": 9, "sank": 9, "burned": 8, "destroyed": 8, "died": 8, "jailed": 8,
            "fled": 7, "flew": 7, "signed": 7, "leaked": 7, "bugged": 7, "fired": 7, "crashed": 7, "resigned": 7,
            "hid": 6, "spied": 6, "testified": 6, "met": 6, "voted": 6, "bought": 6, "built": 6}
PHOTO_DEVICES = ("arrested", "jailed", "shot", "died", "testified")
KIT_SPEC["types"] = {d: round(PRE[d] + POST[d], 2) for d in DEVICES}
KIT_SPEC["min_s"] = {d: 2.5 for d in DEVICES}
KIT_SPEC["prompt"] = """- graphic — an ACTIONS device (2.5-5 s; actions.py places them itself on the spoken verb), one of:
  {"tool": "graphic", "type": "arrested", "who": "Lee Harvey Oswald", "where": "Dallas", "when": "22 November 1963", "hit": 1.0}
  {"tool": "graphic", "type": "shot", "who": "Lee Harvey Oswald", "falls": true, "variant": "gun|quiet", "hit": 1.0}
  {"tool": "graphic", "type": "flew", "who": "Charles Lindbergh", "from": "New York", "to": "Paris", "hit": 0.6, "arrive": 2.4}
  {"tool": "graphic", "type": "signed", "who": "Lyndon B. Johnson", "what": "Executive Order 11130", "hit": 1.4}
  {"tool": "graphic", "type": "met", "who": "John F. Kennedy", "who2": "Nikita Khrushchev", "where": "Vienna", "hit": 1.3}
  arrested | jailed (years) | shot | fired (role) | fled (to) | flew (from, to) | met (who2) | signed (what) | burned (what)
  | destroyed (what: torn up) | hid (what) | leaked (what) | spied | bugged | died | voted (variant elected) | bought
  (who2, what, price) | built (what, thing: building|tower|bridge|wall|factory) | sank (ship: liner|warship|boat) |
  exploded (thing) | testified | crashed (what: a market) | resigned (role). The action PEAKS at hit (s). Every name,
  place, date and object must be the narration's own words in that sentence.""" 


# ── the sound of each device on the seconds its page gives each beat (sfx.py BANK names) ─────────────────────────────
def sound_marks(sc: dict) -> list:
    t, d, hit = str(sc.get("type") or ""), float(sc.get("duration", 4.0)), float(sc.get("hit", 1.0))
    out = []

    def m(at, name, db):
        if -0.05 <= at < d:
            out.append((round(max(0.0, at), 3), name, float(db)))
    f1 = 1 / FPS
    if t == "arrested":
        m(hit - 0.3, "whoosh", -13); m(hit + f1, "hit", -2); m(hit + f1, "stamp_thud", -6); m(hit + 0.05, "rumble", -14)
        m(hit + 0.42, "click", -6); m(hit + 0.5, "click", -8)
    elif t == "jailed":
        m(hit - 0.45, "whoosh", -12); m(hit + f1, "hit", -2); m(hit + f1, "stamp_thud", -5); m(hit + 0.08, "rumble", -13)
        if sc.get("years"):
            for k in range(min(int(sc["years"]), 12)):
                m(hit + 0.15 + k / 14, "scribble", -22)
    elif t == "shot":
        if sc.get("variant") == "quiet":
            m(hit - 0.6, "reverse_swell", -9); m(hit + f1, "hit", -1); m(hit + f1, "sub_drop", -4)
        else:
            m(hit - 0.65, "whoosh", -17); m(hit, "flash", -8); m(hit + f1, "hit", -1); m(hit + f1, "sub_drop", -5)
        m(hit + 0.12, "rumble", -14)
        if sc.get("falls"):
            m(hit + 0.66, "stamp_thud", -9)
    elif t == "fired":
        for k in range(4):
            m(hit - 0.16 - 0.38 * (k + 1), "tap", -18)
        m(hit - 0.16, "whoosh", -15); m(hit + f1, "hit", -3); m(hit + f1, "stamp_thud", -6)
        m(hit + 0.1, "paper", -11); m(hit + 0.45, "paper", -14)
    elif t == "fled":
        k, at = 0, hit - 2.0
        while at < d and k < 30:
            m(at, "tap", -16 - 2 * (k % 2)); at += math.pi / 13.0; k += 1
        m(hit - 0.4, "whoosh", -15); m(hit + f1, "whip", -8)
    elif t == "flew":
        arr = float(sc.get("arrive") or hit + 1.7)
        m(hit - 0.1, "whoosh", -10); m(hit + 0.1, "hum", -18); m(arr - 0.3, "whoosh", -16); m(arr + f1, "ping", -9)
    elif t == "met":
        for k in range(4):
            m(hit - 0.32 - 0.35 * (k + 1), "tap", -19)
        m(hit + f1, "pop", -8); m(hit + f1, "stamp_thud", -12)
    elif t == "signed":
        t0 = max(0.05, hit - 1.05)
        m(t0, "scribble", -12); m(hit - 0.15, "whoosh", -17); m(hit + f1, "stamp_thud", -2); m(hit + f1, "hit", -8)
        m(hit + 0.05, "paper", -12)
    elif t == "burned":
        t0 = max(0.1, hit - 0.6)
        m(t0, "flash", -16); m(t0 + 0.02, "crackle", -10); m(hit - 0.2, "whoosh", -10); m(hit + f1, "film_burn", -6)
        m(hit + 0.3, "crackle", -12)
    elif t == "destroyed":
        m(hit - 0.7, "whoosh", -18); m(hit + f1, "paper", -2); m(hit + 0.03, "stamp_thud", -12); m(hit + 0.45, "paper", -6)
        m(hit + 0.6, "paper", -14)
    elif t == "hid":
        m(hit - 0.45, "whoosh", -14); m(hit + f1, "hit", -4); m(hit + f1, "stamp_thud", -6)
        m(hit + 0.38, "tap", -12); m(hit + 0.62, "click", -4)
    elif t == "leaked":
        m(hit - 0.6, "riser", -14); m(hit + f1, "hit", -5); m(hit + f1, "whoosh", -8)
        for k in range(4):
            m(hit + 0.08 + 0.12 * k, "paper", -9 - 2 * k)
    elif t == "spied":
        m(0.0, "hum", -20); m(hit - 0.25, "whoosh", -16)
        for k, s in enumerate((hit, hit + 0.42, hit + 0.7)):
            m(s, "shutter", -5 - 3 * k)
    elif t == "bugged":
        m(0.0, "radio", -20); m(hit - 0.25, "whoosh", -16); m(hit + f1, "click", -3); m(hit + 0.05, "static", -12)
        m(hit + 0.15, "tape", -10)
    elif t == "died":
        m(hit - 0.55, "reverse_swell", -10); m(hit + f1, "sub_drop", -6); m(hit + 0.1, "reverse", -16)
    elif t == "voted":
        m(hit - 0.8, "scribble", -14); m(hit - 0.4, "paper", -12); m(hit + f1, "stamp_thud", -3); m(hit + f1, "hit", -9)
        if sc.get("variant") == "elected":
            m(hit + 0.1, "sting", -10)
    elif t == "bought":
        m(hit - 0.42, "whoosh", -15); m(hit + f1, "cash", -4)
        for k in range(5):
            m(hit + 0.02 + 0.08 * k, "coin", -10 - k)
        if sc.get("price"):
            m(hit + f1, "hit", -6)
    elif t == "built":
        n = 9
        for k in range(n):
            m(hit * 0.42 + (hit - hit * 0.42) * (k + 1) / n, "tap", -14 - (k % 2))
        m(hit + f1, "stamp_thud", -3); m(hit + f1, "hit", -9)
    elif t == "sank":
        m(max(0.05, hit - 1.3), "rumble", -10); m(hit - 0.3, "whoosh", -12); m(hit + f1, "sub_drop", -4)
        for k in range(3):
            m(hit + 0.2 + 0.25 * k, "pop", -20)
    elif t == "exploded":
        m(hit - 0.5, "reverse_swell", -10); m(hit, "flash", -6); m(hit + f1, "hit", 0); m(hit + f1, "sub_drop", -2)
        m(hit + 0.06, "rumble", -6); m(hit + 0.4, "crackle", -12)
    elif t == "testified":
        m(0.05, "hum", -22); m(hit - 0.25, "whoosh", -18); m(hit + f1, "hit", -3); m(hit + f1, "stamp_thud", -5)
        m(hit + 0.22, "tap", -16)
    elif t == "crashed":
        k, at = 0, 0.08
        while at < hit - 0.1 and k < 16:
            m(at, "teletype", -20); at += 0.11; k += 1
        m(hit, "glitch", -7); m(hit + f1, "sub_drop", -3); m(hit + f1, "hit", -5)
    elif t == "resigned":
        m(hit - 0.45, "tap", -12); m(hit, "whoosh", -12); m(hit + 0.75, "click", -6); m(hit + 0.78, "hum", -24)
    return sorted(out)


# ── the verbs (accent-folded, ł -> l, ß -> ss; EN / CZ / PL / DE). kind: "pass" = the subject suffers it ("was
# arrested"; an active form with an object flips to the object), "self" = the subject does it ("fled") ────────────
def fold(s: str) -> str:
    import unicodedata
    s = str(s or "").replace("ł", "l").replace("Ł", "L").replace("ß", "ss")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()


V = {
    "arrested": (r"arrested|detained|apprehended|taken into custody|handcuffed|zatcen[aoiy]?|zatkl[aio]?|zadrzen[aoiy]?|"
                 r"aresztowan[aoiy]?|aresztowal[aoiy]?|zatrzyman[aoiy]?|verhaftet[e]?|festgenommen", "pass"),
    "jailed": (r"jailed|imprisoned|locked up|sent to (?:prison|jail)|thrown (?:in|into) (?:prison|jail)|uveznen[aoiy]?|"
               r"uveznil[aoi]?|zavren[aoiy]? do vezeni|uwiezion[aoyi]?|osadzon[aoyi]? w wiezieniu|inhaftiert|eingesperrt", "pass"),
    "shot": (r"shot (?:and killed|dead|down)|shot|gunned down|zastrelen[aoiy]?|zastrelil[aoi]?|postrelen[aoiy]?|"
             r"postrelil[aoi]?|zastrzelon[aoyi]?|zastrzelil[aoi]?|postrzelon[aoyi]?|postrzelil[aoi]?|erschossen|erschoss|"
             r"angeschossen", "pass"),
    "assassinated": (r"assassinated|murdered|zavrazden[aoiy]?|zavrazdil[aoi]?|zamordowan[aoyi]?|zamordowal[aoi]?|"
                     r"ermordet[e]?", "pass"),
    "fired": (r"fired|dismissed|sacked|ousted|propusten[aoiy]?|propustil[aoi]?|vyhozen[aoiy]?|odvolan[aoiy]?|odvolal[aoi]?|"
              r"zwolnion[aoyi]?|zwolnil[aoi]?|odwolan[aoyi]?|odwolal[aoi]?|entlassen|entliess|gefeuert", "pass"),
    "fled": (r"fled|escaped|ran away|went into hiding|defected|uprchl[aoi]?|utekl[aoi]?|emigroval[aoi]?|uciekl[aoi]?|"
             r"zbiegl[aoi]?|floh(?:en)?|geflohen|fluchtete|gefluchtet|entkam(?:en)?", "self"),
    "flew": (r"flew|flown|took a flight|boarded a (?:plane|flight)|travell?ed|letel[aoi]?|odletel[aoi]?|priletel[aoi]?|"
             r"cestoval[aoi]?|odcestoval[aoi]?|polecial[aoi]?|polecieli|przylecial[aoi]?|podrozowal[aoi]?|flog(?:en)?|"
             r"geflogen|reiste[n]?|gereist", "self"),
    "met": (r"met with|met|held talks with|shook hands with|negotiated with|sat down with|setkal[aoi]? se|sesel se|"
            r"jednal[aoi]? s|spotkal[aoi]? sie|spotkali sie|negocjowal[aoi]?|traf(?:en)?|getroffen|verhandelte[n]?", "self"),
    "signed": (r"signed|podepsal[aoi]?|podepsan[aoyi]?|podpisal[aoi]?|podpisan[aoyi]?|unterzeichnet[e]?|unterschrieb(?:en)?", "self"),
    "burned": (r"burned|burnt|set fire to|torched|incinerated|spalil[aoi]?|spalen[aoyi]?|spalon[aoyi]?|verbrannt[e]?|"
               r"verbrannten", "self"),
    "destroyed": (r"destroyed|tore up|tore|torn up|shredded|ripped up|flushed|got rid of|znicil[aoi]?|znicen[aoyi]?|"
                  r"roztrhal[aoi]?|skartoval[aoi]?|skartovan[aoyi]?|zniszczyl[aoi]?|zniszczon[aoyi]?|podarl[aoi]?|"
                  r"vernichtet[e]?|zerstort[e]?|zerriss(?:en)?|geschreddert|schredderte", "self"),
    "hid": (r"hid|hidden|concealed|covered up|withheld|kept secret|kept hidden|suppressed|ukryl[aoi]?|skryl[aoi]?|"
            r"zatajil[aoi]?|utajil[aoi]?|zatajen[aoyi]?|utajen[aoyi]?|zatail[aoi]?|zatajon[aoyi]?|utajnil[aoi]?|"
            r"versteckt[e]?|verheimlicht[e]?|vertuscht[e]?|verschwieg(?:en)?", "self"),
    "leaked": (r"leaked|declassified|revealed|disclosed|released|published|made public|zverejnil[aoi]?|zverejnen[aoyi]?|"
               r"odtajnil[aoi]?|odtajnen[aoyi]?|vyzradil[aoi]?|ujawnil[aoi]?|ujawnion[aoyi]?|odtajnil[aoi]?|"
               r"opublikowal[aoi]?|wyciekl[aoi]?|enthullt[e]?|veroffentlicht[e]?|freigegeben|geleakt", "self"),
    "spied": (r"spied on|spying on|under surveillance|surveilled|tailed|kept watch on|staked out|wiretapped|watched|"
              r"sledoval[aoi]?|spehoval[aoi]?|sledovan[aoyi]?|sledzil[aoi]?|szpiegowal[aoi]?|inwigilowal[aoi]?|"
              r"inwigilowan[aoyi]?|uberwacht[e]?|beschattet[e]?|bespitzelt", "pass"),
    "bugged": (r"bugged|wiretapped|tapped (?:his|her|their|the) (?:phone|phones|line|lines|calls)|eavesdropped on|"
               r"odposlouchaval[aoi]?|odposlouchavan[aoyi]?|podsluchiwal[aoi]?|podsluchiwan[aoyi]?|abgehort|verwanzt", "pass"),
    "died": (r"died|passed away|pronounced dead|lost (?:his|her) life|perished|was found dead|zemrel[aoi]?|umrel[aoi]?|"
             r"zahynul[aoi]?|zesnul[aoi]?|zmarl[aoi]?|umarl[aoi]?|zginal|zginela|starb(?:en)?|gestorben|verstarb|"
             r"verstorben|kam ums leben", "self"),
    "voted": (r"re-elected|elected|won the (?:election|presidency|vote)|zvolen[aoyi]?|wybran[aoyi]?|gewahlt|wiedergewahlt", "pass"),
    "bought": (r"bought|purchased|acquired|sold|koupil[aoi]?|prodal[aoi]?|kupil[aoi]?|sprzedal[aoi]?|kaufte[n]?|gekauft|"
               r"verkaufte[n]?|verkauft", "self"),
    "built": (r"built|constructed|erected|postavil[aoi]?|postaven[aoyi]?|vybudoval[aoi]?|vybudovan[aoyi]?|zbudowal[aoi]?|"
              r"wybudowal[aoi]?|zbudowan[aoyi]?|wybudowan[aoyi]?|baute[n]?|gebaut|errichtet[e]?", "self"),
    "sank": (r"sank|sunk|went down|capsized|foundered|potopil[aoi]? se|potopen[aoyi]?|zatonul[aoi]?|zatonal|zatonela|"
             r"zatonely|zatopion[aoyi]?|versank|gesunken|kenterte|gekentert|sank", "self"),
    "exploded": (r"exploded|blew up|detonated|was blown up|were blown up|vybuchl[aoi]?|explodoval[aoi]?|wybuchl[aoi]?|"
                 r"eksplodowal[aoi]?|wysadzil[aoi]?|wysadzon[aoyi]?|explodierte[n]?|explodiert|gesprengt|sprengte[n]?", "self"),
    "testified": (r"testified|testifying|gave testimony|took the stand|svedcil[aoi]?|vypovidal[aoi]?|vypovedel[aoi]?|"
                  r"zeznawal[aoi]?|zeznal[aoi]?|ausgesagt|bezeugte", "self"),
    "crashed": (r"crashed|collapsed|plunged|plummeted|nosedived|zkrachoval[aoi]?|zhroutil[aoi]? se|propadl[aoi]? se|"
                r"zalamal[aoi]? sie|runal[aoi]?|brach(?:en)? ein|eingebrochen", "self"),
    "resigned": (r"resigned|stepped down|stood down|left office|rezignoval[aoi]?|odstoupil[aoi]?|abdikoval[aoi]?|"
                 r"zrezygnowal[aoi]?|ustapil[aoi]?|podal[aoi]? sie do dymisji|zuruckgetreten|trat(?:en)? zuruck", "self"),
}
VRX = {k: re.compile(r"(?<![\w-])(?:" + v[0] + r")(?![\w-])") for k, v in V.items()}
DOC = re.compile(r"(?<![\w])(note|notes|memo|memos|memorandum|letter|letters|file|files|document|documents|record|records|"
                 r"papers|paper|report|reports|transcript|transcripts|tape|tapes|photo|photos|photographs|negatives|"
                 r"evidence|diary|diaries|notebook|notebooks|cable|cables|dossier|archive|archives|ledger|list|recording|"
                 r"recordings|correspondence|minutes|dokument\w*|spis\w*|zaznam\w*|zprav\w*|dopis\w*|poznamk\w*|pask\w*|"
                 r"fotografi\w*|svazk\w*|svazek|archiv\w*|akt[aach]*|teczk\w*|notatk\w*|raport\w*|nagran\w*|tasm\w*|"
                 r"zdjec\w*|akte|akten|unterlagen|brief\w*|notiz\w*|bericht\w*|protokoll\w*|bander|fotos)(?![\w])")
SHIP = re.compile(r"(?<![\w])(ship|ships|liner|vessel|boat|submarine|ferry|tanker|freighter|battleship|cruiser|destroyer|"
                  r"carrier|warship|frigate|yacht|steamer|u-boat|lod|lodi|parnik\w*|ponork\w*|statek|statku|okret\w*|lodz\w*|"
                  r"prom|transatlantyk\w*|krazownik\w*|pancernik\w*|schiff\w*|dampfer|u-boot|boot|kreuzer|frachter|fahre)(?![\w])")
WARSHIP = re.compile(r"battleship|cruiser|destroyer|warship|frigate|carrier|krizni|bitevni|krazownik|pancernik|okret wojenny|kreuzer|schlachtschiff|zerstorer")
SMALLBOAT = re.compile(r"(?<![\w])(boat|yacht|ferry|lodka|lodz|boot|clun)(?![\w])")
MARKET = re.compile(r"(?<![\w])(market|markets|stock|stocks|shares|share price|prices|economy|currency|dollar|ruble|rouble|"
                    r"index|dow|nasdaq|exchange|banks|bitcoin|crypto|bubble|trh|akcie|burz\w*|men[ay]|kurz\w*|ekonomik\w*|"
                    r"rynek|rynk\w*|akcj\w*|gield\w*|walut\w*|kurs\w*|gospodark\w*|markt|borse|aktien?|wahrung|wirtschaft)(?![\w])")
STRUCT = {"tower": r"tower|mast|antenna|vez|wiez|turm", "bridge": r"bridge|most|brucke",
          "wall": r"wall|fence|barrier|zed|mur|mauer|zaun", "factory": r"factory|plant|mill|refinery|works|tovarn\w*|fabryk\w*|fabrik\w*|werk",
          "building": r"building|house|palace|bunker|prison|base|dam|embassy|headquarters|hotel|church|cathedral|fortress|"
                      r"castle|stadium|monument|mansion|villa|complex|skyscraper|laboratory|reactor|silo|airport|station|"
                      r"budov\w*|dum|palac\w*|vezeni|zakladn\w*|budyn\w*|dom|palac|wiezieni\w*|gebaude|haus|palast|gefangnis"}
STRUCT_RX = {k: re.compile(r"(?<![\w])(?:" + v + r")(?![\w])") for k, v in STRUCT.items()}
GUN = re.compile(r"(?<![\w])(shots?|rounds?|bullets?|missiles?|rockets?|rifle|gun|guns|weapon|cannon|torpedo\w*|salvo|volley|"
                 r"artillery|warning shot)(?![\w])")
NEG = re.compile(r"(?<![\w])(not|never|n't|no one|nobody|neither|nor|nearly|almost|ne|nikdy|nikdo|nie|nigdy|nikt|nicht|nie|"
                 r"niemand|kein\w*|beinahe|fast|malem|prawie|omal)(?![\w])")
MODAL = re.compile(r"(?<![\w])(would|could|might|may|should|must|shall|will|wanted|planned|plans|tried|attempted|threatened|"
                   r"if|whether|unless|to be|chtel\w*|mohl\w*|mel\w*|by|aby|kdyby|chcial\w*|mogl\w*|mial\w*|gdyby|zeby|"
                   r"wurden|würde|würden|könnte|sollte|wollte|wollten|möchte|falls|wenn)(?![\w])")
DEATH = re.compile(r"(?<![\w])(died|dead|killed|fatally|mortally|killing|zemrel\w*|mrtv\w*|zabit\w*|zabil\w*|zmarl\w*|zgin\w*|"
                   r"martw\w*|zabity|tot|tote|toten|getotet|starb)(?![\w])")
AUX = re.compile(r"(?<![\w])(was|were|been|being|is|are|be|got|get|gets|had been|has been|have been|byl[aoiy]?|jsou|je|"
                 r"zostal[aoiy]?|zostali|byl[aoiy]?|jest|sa|wurde[n]?|ist|sind|war|waren|worden)(?![\w])")
