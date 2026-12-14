#!/usr/bin/env python3
"""xedit/bible.py — the EDIT BIBLE of a film (Robin 2026-10-21: "nemá to identitu, nemá to flow ten edit, žádnou
kreativitu, nic na sebe nenavazuje"). Before the director plans compositions part by part, the film gets ONE edit
language, decided once, in code (no model call), from the library's playbook and the style's identity:

  look       ONE look group carries the film (dark-archival / diorama / painted / page / screen-digital / paper-collage
             — the style's look.v6.xedit.look, else its home family's) and ONE second group for contrast; the
             playbook's own rule: "change the device, not the identity"
  grammar    beat -> the film's device for it (+ 1-2 alternates): every person's first appearance, every date + place,
             every number, document, quote, versus, list, turn ... looks the same way through the film, like a
             channel's lower thirds — never a new card each time (identity)
  motif      a running device that GROWS: the red-string board appears 2-3 times, each time with the people connected
             so far, the last time as the payoff (callback / flow)
  bookend    the film's last composition answers its cold open (same look, the payoff words)
  chapters   each chapter's opener (only where the style draws no chapter cards of its own) and its intensity
  moments    2-3 signature moments: the hook, the turn (~60 %) and the climax (~85 %), each of another family
  menu       the 16-26 templates this film uses: grammar + alternates + motif + bookend + moments + a few others
  reference  Robin's inspiration that fits the film's TOPIC and VIBE (xedit/inspirations/*.json, Robin 10-21 "vem si
             inspirace… podle topicu se to nauč… podle vibu"): its devices lead the grammar, its framing / type / notes
             reach the director; a ✨ look without its own look group takes the reference's

    build(job, pal, tpls, total, inventory=None, chapters=None, cinema_cards=False, intro="") -> bible
    part_text(bible, t0, t1, last=False) -> the director's lines for one part
    problems(comps, bible) -> repairs (same template twice in a row / within 90 s / a grammar device past its cap)
    save(job, bible) / load(job)

Every function is pure (tpls / playbook passed in or read from the library), so it is tested offline.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = "xedit-bible-1"

GROUPS = ("dark-archival", "diorama", "painted", "page", "screen-digital", "paper-collage", "flat-graphic")
FAMILY_GROUP = {"intel": "dark-archival", "dossier": "dark-archival", "casefile": "dark-archival",
                "roster": "dark-archival", "heads": "paper-collage", "cobra": "diorama", "faces": "diorama",
                "ember": "painted", "gallery": "painted", "showcase": "painted", "pages": "page",
                "meta": "screen-digital", "gambit": "paper-collage", "blueprint": "flat-graphic"}
# the beats the grammar fixes (the recurring ones); hook / turn / aftermath / outro are moments, chapter is per style
GRAMMAR_BEATS = ("person_intro", "place", "date_time", "number", "document", "quote", "versus", "list",
                 "cause_effect", "mystery")
BOARDS = ("intel.red_strings", "intel.network_arrows", "intel.evidence_board", "dossier.evidence_desk",
          "intel.spy_ring", "intel.org_chart", "showcase.network_board", "roster.string_board")   # short boards first
MODERN_ONLY = {"cobra.yt_proof", "cobra.yt_pair"}     # "proof it is big online" devices: a modern topic's only
# Robin 10-21 ("hnusný samolepky, takový ty rectangles … nikde nic šablonovitého, žádný text v obdélníku"): devices whose
# picture is a box / card / sheet of typed text are never in a film's grammar or menu
BOXY = {"showcase.notes_on_photo", "showcase.facts_on_photo", "casefile.desktop_caption", "meta.web_card",
        "casefile.fact_block", "gambit.surveillance",
        "dossier.question_box", "dossier.fracture_hook"}         # 10-22: the hook typed into a red label box
GAP_SAME_S = 90.0                     # playbook creativity: never the same template twice within 90 s
EXTRA = 6                             # templates beyond the grammar for the one-off beats


INSP = HERE / "inspirations"


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(s or "").lower()) if not unicodedata.combining(c))


def inspirations() -> list:
    out = []
    for f in sorted(INSP.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("id") and d.get("vibes"):
            out.append(d)
    return out


def pick_inspiration(title: str, text: str, groups: tuple = (), refs: list = None) -> tuple:
    """(inspiration, score, hits) — the reference whose vibe words the title (x3) and the script (x1) say most, a match
    of its look group with the film's +1 (a tie-break only). The topic decides: a reference needs ONE of its words in
    the title or FIVE in the script — 10-21 the Armáda film (North Korea's army) took the McDonald's map world for three
    script words (podnik, řetěz velení, zisk); else ({}, 0, [])."""
    t, x = _fold(title), _fold(text)
    best = ({}, 0, [])
    for r in refs if refs is not None else inspirations():
        hits, score, in_title = [], 0, 0
        for kw in dict.fromkeys(_fold(k) for k in r.get("vibes") or []):
            pat = re.compile(r"(?<![a-z0-9])" + re.escape(kw))
            if pat.search(t):
                hits.append(kw)
                score += 3
                in_title += 1
            elif pat.search(x):
                hits.append(kw)
                score += 1
        if not in_title and len(hits) < 5:
            continue
        if ((r.get("look") or {}).get("group")) in groups:
            score += 1
        if score > best[1]:
            best = (r, score, hits)
    return best


def _q(name: str, job, default):
    """One knob of this video's quality level (quality.py); the default (today's value) when the dial is not there."""
    try:
        import quality
        return quality.knob(name, job, default)
    except Exception:                                            # noqa: BLE001 - level 7 = today's behaviour
        return default


# the signature moments' words in the director's prompt; hook, turn and climax at every level, inciting and midpoint
# only when the quality level asks for more (quality knob bible_moments: 9-10 = 5)
MOMENT_WORDS = {"hook": "opening words", "inciting": "moment the story is set in motion",
                "midpoint": "midpoint, where the stakes change", "turn": "turn of the story", "climax": "climax"}


def _seed(s: str) -> int:
    return int(hashlib.md5(str(s).encode()).hexdigest()[:8], 16)


def playbook() -> dict:
    try:
        return json.loads((HERE / "library" / "playbook.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def groups_of(pal: dict, cfg: dict = None) -> tuple:
    """(primary, secondary) look groups: the switch's own "look"/"look2", else the home family's group and the first
    mix family of another group."""
    cfg = cfg or {}
    fam = str(pal.get("family") or "cobra")
    g1 = cfg.get("look") if cfg.get("look") in GROUPS else FAMILY_GROUP.get(fam, "diorama")
    g2 = cfg.get("look2") if cfg.get("look2") in GROUPS and cfg.get("look2") != g1 else ""
    if not g2:
        for m in list(cfg.get("mix") or pal.get("mix") or []):
            if FAMILY_GROUP.get(m) and FAMILY_GROUP[m] != g1:
                g2 = FAMILY_GROUP[m]
                break
    return g1, g2 or ("diorama" if g1 != "diorama" else "dark-archival")


def _ranked(pb: dict, beat: str, group: str, ok) -> list:
    return [t for t in ((pb.get("beats") or {}).get(beat, {}).get("rank") or {}).get(group) or [] if ok(t)]


def build(job, pal: dict, tpls: dict, total: float, inventory: dict = None, chapters: list = None,
          cinema_cards: bool = False, intro: str = "", cfg: dict = None, pb: dict = None,
          robust=None, needs=None, title: str = "", text: str = "", refs: list = None, recent: list = None) -> dict:
    """The film's bible. tpls = {id: template} the film may use (director.lib_templates minus weak ones);
    robust(tpl) -> bool and needs(tpl) -> {slot type: n} (director.robust / template_needs) decide whether a cut-out
    template can be planned with the clean cut-outs the inventory has. recent = the channel's last videos (variety.recent):
    a device one of the last two led a beat, the motif or the bookend with goes behind its alternates (Robin 10-22: no two
    videos look the same — the channel keeps its family, brand and look; its devices rotate)."""
    from xedit import variety as V
    last = [r for r in (recent or []) if isinstance(r, dict)][:2]
    pb = pb if pb is not None else playbook()
    if not (pb.get("beats") if isinstance(pb, dict) else None):
        return {}                                                # no playbook here: the director plans as R11 did
    inv = inventory or {}
    clean = sum(1 for r in (inv.get("people") or {}).values() if (r or {}).get("cutout"))
    people = list(inv.get("people") or {})
    total = float(total or 0)
    g1, g2 = groups_of(pal, cfg)
    forced = str((cfg or {}).get("reference") or "")
    pool = refs if refs is not None else inspirations()
    if forced and any(r.get("id") == forced for r in pool):     # a style that names its reference (EXPOSÉ)
        ref, rscore, rhits = next(r for r in pool if r.get("id") == forced), 99, ["style"]
    else:
        ref, rscore, rhits = pick_inspiration(title, text or pal.get("_text") or "", (g1, g2), pool)
    if ref and not (cfg or {}).get("look"):                     # a look without its own group (✨): the reference's
        rl = ref.get("look") or {}
        if rl.get("group") in GROUPS:
            g1 = rl["group"]
            g2 = rl.get("group2") if rl.get("group2") in GROUPS and rl.get("group2") != g1 else g2
    seed = _seed(f"{pal.get('_title') or ''}|{pal.get('family')}")

    def ok(t):
        tpl = tpls.get(t)
        if not tpl or t in BOXY or (t in MODERN_ONLY and not pal.get("modern")):
            return False
        if robust is not None and not robust(tpl):
            nd = needs(tpl) if needs is not None else {}
            if nd.get("cutout_object") or nd.get("document") or int(nd.get("cutout_person") or 0) > clean:
                return False
        return True

    taken = set()

    def pick(beat, n=3, groups=(g1, g2)):
        out = [t for t in ((ref.get("devices") or {}).get(beat) or []) if ok(t)
               and FAMILY_GROUP.get(t.split(".")[0]) in groups]       # the reference's device first, in the film's look
        for g in groups:
            for t in _ranked(pb, beat, g, ok):
                if t not in out:
                    out.append(t)
        if last and beat in GRAMMAR_BEATS:                     # the channel's last videos led this beat with it
            out = V.rotate(out, [(r.get("grammar") or {}).get(beat) for r in last])
        fresh = [t for t in out if t not in taken] + [t for t in out if t in taken]
        return fresh[:n]

    grammar = {}
    for beat in GRAMMAR_BEATS:
        got = pick(beat)
        if got:
            grammar[beat] = got
            taken.add(got[0])
    chapter_dev = [] if cinema_cards else pick("chapter", 2, (g1,)) or pick("chapter", 2)
    # moments: the hook (only when no built cold open), the turn and the climax — three different families
    moments, fams_used = [], set()

    def moment(at, beats, frac, groups):
        for beat in beats:
            for t in pick(beat, 8, groups):
                f = t.split(".")[0]
                if f in fams_used:
                    continue
                fams_used.add(f)
                moments.append({"at": at, "beat": beat, "template": t, "t": round(frac * total, 1)})
                return

    if intro not in ("dossier", "pages"):
        moment("hook", ("hook",), 0.0, (g1, g2))
    else:
        fams_used.add("dossier" if intro == "dossier" else "pages")
    if total >= 150:
        moment("turn", ("turn", "mystery"), 0.6, (g1, g2))
    if total >= 240:
        moment("climax", ("aftermath", "turn"), 0.86, (g2, g1))
    if int(_q("bible_moments", job, 3) or 3) > 3 and total >= 480:   # insane: inciting + midpoint as well, after
        moment("inciting", ("turn", "mystery", "cause_effect"), 0.24, (g1, g2))   # the turn and the climax took theirs
        moment("midpoint", ("aftermath", "mystery", "turn"), 0.44, (g2, g1))
        moments.sort(key=lambda m: m["t"])
    # the running motif: a board that grows (people and power)
    motif = {}
    if len(people) >= 3 and total >= 240:
        boards = [b for b in BOARDS if ok(b) and FAMILY_GROUP.get(b.split(".")[0]) in (g1, g2)] or \
                 [b for b in BOARDS if ok(b)]
        boards = V.rotate(boards, [r.get("motif") for r in last])
        if boards:
            fr = (0.3, 0.62, 0.9) if total >= 480 else (0.38, 0.84)
            if int(_q("bible_motif_n", job, 3) or 3) >= 4 and total >= 600:   # insane: the board grows in four steps
                fr = (0.22, 0.45, 0.68, 0.9)
            motif = {"template": boards[0], "appear": [round(f * total, 1) for f in fr], "people": people[:6]}
    outro = V.rotate(pick("outro", 3, (g1, g2)), [r.get("bookend") for r in last])
    bookend = {"template": outro[0], "t": round(max(0.0, total - 25.0), 1)} if outro and total >= 120 else {}
    # chapters: openers (when the style has no cards) + an intensity curve
    chs = []
    for i, c in enumerate(sorted(chapters or [], key=lambda c: float(c.get("t") or 0))):
        t0 = float(c.get("t") or 0)
        frac = t0 / total if total else 0
        inten = "peak" if i == 0 or 0.78 <= frac <= 0.92 else ("quiet" if frac > 0.92 else "build")
        chs.append({"n": c.get("n", i + 1), "t": round(t0, 1), "title": str(c.get("title") or "")[:60],
                    "mood": str(c.get("mood") or "")[:40], "intensity": inten,
                    "opener": chapter_dev[0] if chapter_dev and t0 >= 15 else ""})
    menu = []
    for lst in grammar.values():
        menu += [t for t in lst if t not in menu]
    for t in chapter_dev + [m["template"] for m in moments] + ([motif["template"]] if motif else []) + \
            ([bookend["template"]] if bookend else []):
        if t not in menu:
            menu.append(t)
    for t in (ref.get("extras") or []) if ref else []:              # the reference's own devices outside the grammar
        if ok(t) and t not in menu:                                  # (intel.red_x_card: only for someone pushed out)
            menu.append(t)
    base = len(menu)
    extra = int(_q("bible_extra", job, EXTRA) or EXTRA)          # insane: a wider menu (more devices, less repeats)
    for t in (t for g in (g1, g2) for b in ("turn", "aftermath", "cause_effect", "list", "number", "place")
              for t in _ranked(pb, b, g, ok)):
        if len(menu) >= base + extra:
            break
        if t not in menu:
            menu.append(t)
    minutes = total / 60.0
    rinfo = {k: ref.get(k) for k in ("id", "title", "notes")} if ref else {}
    if ref:
        rinfo.update({k: (ref.get("look") or {}).get(k) for k in ("framing", "type")}, score=rscore, hits=rhits[:8])
    return {"v": VERSION, "look": g1, "look2": g2, "reference": rinfo, "grammar": grammar, "chapter_device": chapter_dev,
            "cinema_cards": bool(cinema_cards), "moments": moments, "motif": motif, "bookend": bookend,
            "chapters": chs, "menu": menu, "grammar_max": min(8, max(2, int(math.ceil(minutes / 3.0)))),
            "total": round(total, 1)}


def _fmt_t(s: float) -> str:
    s = max(0, int(round(s)))
    return f"{s // 60}:{s % 60:02d}"


BEAT_WORDS = {"person_intro": "a person's first appearance (name + real photo)", "place": "a change of place",
              "date_time": "a date / a year that matters", "number": "a striking number",
              "document": "a real document or page", "quote": "a documented quote", "versus": "two sides facing off",
              "list": "a list (people, charges, steps)", "cause_effect": "who is connected to whom / what led to what",
              "mystery": "an open question"}


def grammar_text(bible: dict) -> str:
    rows = [f"THE FILM'S EDIT LANGUAGE — decided once for the whole film, keep it (it is the channel's identity, Robin "
            f"10-21: \"nemá to identitu… nic na sebe nenavazuje\"). Look: {bible['look']} (contrast moments: "
            f"{bible['look2']}). The same KIND of beat gets the same device through the film, like a channel's lower "
            f"thirds — the viewer learns the language:"]
    for beat, lst in bible.get("grammar", {}).items():
        alt = f" (alternate: {', '.join(lst[1:])})" if len(lst) > 1 else ""
        rows.append(f"- {BEAT_WORDS.get(beat, beat)} -> {lst[0]}{alt}")
    rf = bible.get("reference") or {}
    if rf:
        rows.append(f"THE FILM'S REFERENCE — Robin's inspiration for this topic and vibe: {rf.get('title')}. "
                    f"{rf.get('notes') or ''} Framing: {rf.get('framing') or '-'}. Type: {rf.get('type') or '-'}. Take its "
                    f"spirit into the compositions (devices, rhythm, what is shown), in this film's own brand.")
    rows.append("NEVER TEMPLATE-LOOKING TEXT (Robin 10-21): no text in a box or a rectangle, no lower third, nothing in the "
                "bottom-left corner, no paper notes or typed cards over a photo — a name stands big BESIDE the person, a place "
                "gets a pin on its real picture, a number sits on the picture it counts, a turn is one glowing line over a real "
                "photo; each time integrated differently.")
    rows.append(f"Use the device when its meaning fits the words (a fall for a falling number, a real record for a "
                f"document); when it does not, its alternate or another template of the menu. A grammar device appears "
                f"at most {bible['grammar_max']}x in the film and never twice within 90 s (then its alternate); never the "
                f"same template in two compositions in a row. Other beats: the menu's other templates, or a new design "
                f"in the same brand and look.")
    return "\n".join(rows)


def part_text(bible: dict, t0: float, t1: float, last: bool = False) -> str:
    """What one part of the film (t0..t1 s) must carry: its chapter openers, the motif / moments / bookend that fall
    into it — on top of the film's grammar."""
    rows = [grammar_text(bible), f"THIS PART ({_fmt_t(t0)}-{_fmt_t(t1)}) MUST CARRY:"]
    n0 = len(rows)
    for c in bible.get("chapters") or []:
        if t0 - 0.5 <= c["t"] < t1 and c.get("opener"):
            rows.append(f"- CHAPTER {c['n']} «{c['title']}» opens at {_fmt_t(c['t'])}: its first words get "
                        f"{c['opener']} (the same chapter device every time)")
    if bible.get("cinema_cards"):
        for c in bible.get("chapters") or []:
            if t0 - 0.5 <= c["t"] < t1 and c["t"] >= 15:
                rows.append(f"- the film draws its own chapter card at {_fmt_t(c['t'])} — no composition in the 8 s "
                            f"after it; chapter {c['n']} is '{c['intensity']}'")
    mo = bible.get("motif") or {}
    k = [i for i, a in enumerate(mo.get("appear") or []) if t0 <= a < t1]
    if mo and k:
        i = k[0]
        n = len(mo["appear"])
        role = "the PAYOFF: every person connected in the film" if i == n - 1 else (
            "its FIRST appearance: the first 2-3 people" if i == 0 else "it GROWS: the people so far + the newcomers")
        rows.append(f"- RUNNING MOTIF ({i + 1}/{n}): {mo['template']} once here, near {_fmt_t(mo['appear'][i])}, on the "
                    f"sentence that connects people — {role}. The same board through the film, never a new one")
    for m in bible.get("moments") or []:
        if t0 <= m["t"] < t1 or (m["at"] == "hook" and t0 < 1):
            rows.append(f"- SIGNATURE MOMENT ({m['at']}): the boldest composition of this part, near {_fmt_t(m['t'])} "
                        f"on the {MOMENT_WORDS.get(m['at'], 'climax')}"
                        f" — {m['template']} if its meaning fits, else another bold device of the menu; "
                        f"\"signature\": true; quiet real footage just before it")
    be = bible.get("bookend") or {}
    if be and (last or t0 <= be["t"] < t1):
        rows.append(f"- BOOKEND: the film's last composition is {be['template']} on its closing words — it answers "
                    f"the cold open (the same look, the payoff)")
    for c in bible.get("chapters") or []:
        if t0 <= c["t"] < t1 and c["intensity"] == "quiet":
            rows.append(f"- {_fmt_t(c['t'])} onward is quiet: one composition at most, let the footage breathe")
    if len(rows) == n0:
        rows.append("- nothing fixed: the grammar for its beats, plain footage between them")
    return "\n".join(rows)


def problems(comps: list, bible: dict) -> list:
    """[(k, problem)] across the whole film in time order: the same template twice in a row or within 90 s, a grammar
    device past its cap. The director repairs these (its own composition k)."""
    out, last_at, cnt = [], {}, {}
    gram = {lst[0] for lst in (bible.get("grammar") or {}).values() if lst}
    motif = (bible.get("motif") or {}).get("template")
    prev = None
    for c in sorted(comps, key=lambda c: float(c.get("t0") or 0)):
        t = str(c.get("template") or "")
        if not t:
            prev = None
            continue
        t0 = float(c.get("t0") or 0)
        if t == prev and t != motif:
            out.append((c.get("k"), f"{t} again right after itself — use the beat's alternate or another device"))
        elif t in last_at and t0 - last_at[t] < GAP_SAME_S and t != motif:
            out.append((c.get("k"), f"{t} again {t0 - last_at[t]:.0f} s after its last use (90 s at least) — use the "
                                    f"beat's alternate"))
        cnt[t] = cnt.get(t, 0) + 1
        if t in gram and cnt[t] > int(bible.get("grammar_max") or 2):
            out.append((c.get("k"), f"{t} is the grammar device but already {cnt[t] - 1}x in the film — its alternate"))
        last_at[t] = t0
        prev = t
    return out


def save(job, bible: dict) -> None:
    p = Path(job) / "xedit" / "bible.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(bible, indent=1, ensure_ascii=False), encoding="utf-8")


def load(job) -> dict:
    try:
        b = json.loads((Path(job) / "xedit" / "bible.json").read_text(encoding="utf-8"))
        return b if isinstance(b, dict) and b.get("v") == VERSION else {}
    except (OSError, ValueError):
        return {}
