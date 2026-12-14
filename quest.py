"""quest.py — QUEST, the 3D video game style: the narration played as a level-up video game.

The 3D is Frontier 3D (threed.py) under the engine's `game` look (chibi figures with faces, a low-poly toy world, the
game set pieces of threed/engine/lib/game). This module adds the GAME around it:

  add_to_timeline(segs, srt, job, style, force, workers, engine)
      a scene DLC that runs right before threed (make_video.SCENE_DLCS): one Claude call turns the timed narration into a
      PLAYTHROUGH — the levels and their ranks, the hero's outfit at every level (one CastDef each, the same face), the
      three stats, the items, quests, unlocks, the boss and the achievements — and writes
        job/quest/plan.json        the playthrough as Claude wrote it (sentence-indexed)
        job/quest/game.json        the HUD timeline on the voice's clock (quest_hud.py draws it)
        job/beats.md               the 3D director's notes: the hero's CastDefs, the level-up shot, per-level sets, and
                                   the must-shows of every sentence (threed.load_beats reads it)
        job/motion/overlay_cues.json   the HUD's sounds for the mix (sfx.mix reads them through mentor.cues)
      The timeline comes back unchanged: the 3D fills the video.
  hud_pass(job, video, style, log)
      the HUD over the FINISHED film, in place, once (job/quest/hud_applied.json stamps the result, so a re-run of the
      job never lays a second HUD over the first). make_video._maybe_avatar calls it before the presenter.

    python quest.py plan "<job>"     # (re)write the playthrough of a job whose voice is done
    python quest.py hud "<job>" "<video>"
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STYLE_KEY = "quest"            # look.quest marks a QUEST channel (any style that has it gets the playthrough + HUD)

STATS_DEFAULT = [{"id": "pay", "label": "PAY", "icon": "coin", "color": "#E9B44C"},
                 {"id": "danger", "label": "DANGER", "icon": "warning", "color": "#E0383A"},
                 {"id": "prestige", "label": "PRESTIGE", "icon": "laurel", "color": "#8B6CF0"}]
UI = {"English": {"level": "LEVEL", "xp": "XP", "final": "FINAL LEVEL", "new_item": "NEW ITEM", "unlocked": "UNLOCKED",
                  "quest_done": "COMPLETE", "achievement": "ACHIEVEMENT", "boss": "BOSS", "locked": "LOCKED", "new_area": "NEW AREA"},
      "Czech": {"level": "ÚROVEŇ", "xp": "XP", "final": "POSLEDNÍ ÚROVEŇ", "new_item": "NOVÝ PŘEDMĚT", "unlocked": "ODEMČENO",
                "quest_done": "SPLNĚNO", "achievement": "ÚSPĚCH", "boss": "BOSS", "locked": "ZAMČENO", "new_area": "NOVÁ OBLAST"},
      "Polish": {"level": "POZIOM", "xp": "XP", "final": "OSTATNI POZIOM", "new_item": "NOWY PRZEDMIOT", "unlocked": "ODBLOKOWANO",
                 "quest_done": "UKOŃCZONO", "achievement": "OSIĄGNIĘCIE", "boss": "BOSS", "locked": "ZABLOKOWANE", "new_area": "NOWY OBSZAR"},
      "German": {"level": "LEVEL", "xp": "EP", "final": "LETZTES LEVEL", "new_item": "NEUER GEGENSTAND", "unlocked": "FREIGESCHALTET",
                 "quest_done": "ERLEDIGT", "achievement": "ERFOLG", "boss": "BOSS", "locked": "GESPERRT", "new_area": "NEUES GEBIET"}}
ICONS = ("sword shield round_shield spear bow axe hammer pickaxe shovel stick staff torch scroll book quill coin coins bag "
         "chest key crown ring gem helmet armor boots horse flag eagle laurel star heart skull potion map compass anchor "
         "wheel gear wrench rifle pistol bomb rocket plane ship tent house castle clock hourglass warning check lock medal "
         "trophy person people dollar briefcase phone laptop flask camera microphone globe food fire water swords").split()
LEVEL_LINE = re.compile(r"\b(level|úroveň|uroven|poziom|stufe)\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|"
                        r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)\b|"
                        r"\b(final level|poslední úroveň|ostatni poziom|letzte level)\b", re.I)
EVENT_TYPES = ("item", "quest", "quest_done", "toast", "unlock", "boss", "achievement", "banner", "stats", "danger")


def _log(engine, msg: str) -> None:
    (engine.log if engine is not None and hasattr(engine, "log") else print)(f"QUEST: {msg}")


def _style_info(engine, style: str) -> dict:
    return ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}) if engine is not None else {}


def enabled(engine, style: str) -> bool:
    """a QUEST channel: its look has a `quest` block (the HUD + playthrough) and runs the game look in 3D"""
    look = _style_info(engine, style).get("look") or {}
    return isinstance(look.get(STYLE_KEY), dict) and look[STYLE_KEY].get("on", True) is not False


def _style_of_job(job: Path) -> str:
    f = Path(job) / "style.txt"
    try:
        return f.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


# ── the playthrough: one Claude call ─────────────────────────────────────────────────────────────────────────────────
PLAN_PROMPT = """You are the game designer of a YouTube channel that tells real history, real careers and real lives as a
VIDEO GAME the viewer plays ("Every level of …"): a chibi 3D hero levels up while a calm narrator speaks. The 3D scenes
are being directed by another team from your plan; a game HUD (level badge + rank + XP bar top-left, three stat bars
top-right, quest cards under them, a 6-slot item hotbar at the bottom, level-up cards, item toasts, unlocks, a boss bar,
achievements) is drawn from your plan on top of the film.

TITLE: [TITLE]
LANGUAGE OF EVERY ON-SCREEN WORD: [LANGUAGE]

THE NARRATION, sentence by sentence ([index] start-end seconds  text):
[SENTENCES]

Return ONE JSON object (no prose, no markdown fences):
{
 "stats": [3 x {"id": "short_id", "label": "ONE WORD IN CAPS", "icon": "<icon>", "color": "#hex"}],
     // three meters that change with the levels and fit THIS story (army: PAY / DANGER / PRESTIGE; a pharaoh's builder:
     // FOOD / DANGER / SKILL; a shark's life: SIZE / SPEED / DANGER). Colours: gold #E9B44C, red #E0383A, purple #8B6CF0
     // unless the story wants others. Icons from: [ICONS]
 "hero": {"hair": "curly|short|side|spiky|long|ponytail|bun|braids|topknot|afro|bald", "hair_color": "brown|dark|black|blond|ginger|grey|white",
          "skin": "light|fair|medium|tan|brown|dark", "beard": "none|mustache|full|long", "gender": "m|f"},
     // the face that stays the same at every level (true to the place and the era)
 "levels": [{"n": 1, "rank": "RANK IN CAPS (<= 18 chars)", "sentence": <index of the sentence that SAYS "Level one" (or "And the final level") — not the rank's own sentence>,
             "chibi": {<the hero's whole outfit at this level, see below>},
             "stats": {"<stat id>": 0-10, ...},
             "set": "where this level plays, in one line for the 3D team: biome (meadow|autumn|desert|snow|beach|volcano|moon), time of day, the set pieces"},
            ... the last level (the one the narration calls the final level, if any) has "n": "FINAL" and "final": true],
 "events": [{"type": "item|quest|quest_done|toast|unlock|boss|achievement|banner|stats|danger", "sentence": <index>,
             "word": "<the word of that sentence it lands on>", ...fields}],
     // item: {"slot": 0-5, "name": "CAPS", "icon": "<icon>"} — the gear of the level, in hotbar order (a new level may
     //        replace a slot); toast: an important item picked up, shown big {"slot", "name", "icon"};
     // quest: {"id": "q1", "text": "CAPS GOAL WITH ITS NUMBER", "count": [0, 20] (when there is a number to count),
     //         "timer": true (when it is a time limit), "end_sentence": <index>} ; quest_done: {"id": "q1"};
     // unlock: {"text": "CAPS"} (a status, a privilege, a door that opens); boss: {"name": "CAPS", "counter": {"from": 0,
     //         "to": <number>, "unit": "CAPS"}, "end_sentence": <index>} (the big final thing: an army, a rival, a disaster);
     // achievement: {"text": "CAPS", "sub": "one short line"} (a record, a twist); banner: {"text": "NEW AREA: PLACE", "sub": "YEAR"}
     // (a move to a new place or era); stats: {"values": {"<stat id>": 0-10}} (a meter jumps mid-level); danger: {"stat": "<id>"}.
     // 2-4 events per level, each on the words that name it; every number on screen must be the narration's number.
     // Every on-screen text (names, quests, unlocks, banners) is SHORT: at most 24 characters, a game's words ("SERVE
     // THE LORD'S TABLE", "MARCH 20 MILES"), never a cut-off sentence. At most one unlock every two levels and at most
     // two achievements in the whole video (the twist is one).
 "beats": [{"sentence": <index>, "musts": ["what the 3D must show during this sentence, concrete: who, doing what, where"]}],
     // one row for EVERY sentence: the hero (say "the hero"), the named things, the scale (numbers of people as
     // formations), the game devices (chest, ring, gate, camp building itself, level map, selection box, name plates)
 "npcs": [{"id": "short_id", "name": "Name", "chibi": {...}}]   // recurring other people (the centurion, the king), or []
}

The hero's "chibi" outfit vocabulary (use only these values): outfit tunic|armor_bands|mail|plate|cuirass|robe|toga|coat|
uniform|suit|dress|shirt|apron|spacesuit|labcoat|kimono|samurai|rags|fur; top "#hex"; legs "#hex"; accent "#hex";
metal "#hex"; wear galea|nasal_helm|kettle|great_helm|crown|laurel|hood|nemes|kabuto|stahlhelm|m1|brodie|hard_hat|shako|kepi|
top_hat|bowler|fedora|cowboy|straw|pith|tricorn|bicorne|turban|fez|beret|cap|bandana|headband|wizard|chef|mitre|bubble|none;
crest none|transverse|long; crest_color; cape "#hex"; tabard "#hex"; sash "#hex"; stripe "#hex"; medals true;
held gladius|sword|longsword|katana|spear|pilum|trident|pitchfork|staff|vine_stick|torch|flag|standard|aquila|hammer|pickaxe|
axe|shovel|sickle|scroll|book|lantern|bag|coin_bag|musket|rifle|pistol|bow|quill|cup|briefcase|phone; held_l scutum|
round_shield|parma|buckler|hoplon|heater|kite|book|lantern|scroll|torch; back furca|backpack|quiver|oxygen;
expression neutral|happy|determined|worried|angry|surprised|sad. Make every level's outfit VISIBLY richer than the one
before (more armour, a crest, a cape, medals, a better weapon): the viewer must see the promotion at a glance.
The hero's FACE must always show (it is the hero): never great_helm or bubble on the hero — an open helmet (galea,
nasal_helm, kettle, kabuto, stahlhelm…), a hat or a crown instead.
Everything true: only facts the narration states or that are certain; ranks and numbers exactly as the narration says them.
"""


def _sent_rows(sents: list) -> str:
    return "\n".join(f"[{i}] {a:6.1f}-{b:6.1f}  {t}" for i, (a, b, t) in enumerate(sents))


def _parse_obj(raw: str):
    raw = re.sub(r"```(?:json)?", "", raw or "")
    a, b = raw.find("{"), raw.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(raw[a:b + 1])
    except ValueError:
        try:                                                     # a trailing comma or a // comment the model left in
            s = re.sub(r"//[^\n]*", "", raw[a:b + 1])
            s = re.sub(r",\s*([}\]])", r"\1", s)
            return json.loads(s)
        except ValueError:
            return None


def _word_time(words: list, a: float, b: float, word: str) -> float:
    """the start of `word` inside [a, b] on the voice's clock (the sentence start when it is not heard)"""
    w = re.sub(r"[^\w]", "", str(word or "").lower())
    if w:
        for tok, t0, _t1 in words:
            if a - 0.05 <= t0 <= b + 0.05 and re.sub(r"[^\w]", "", tok.lower()).startswith(w[:max(3, len(w) - 1)]):
                return float(t0)
    return float(a)


def _levels_by_regex(sents: list, lang: str) -> list:
    """fallback: the sentences that open a level ("Level 3.", "Úroveň 3.", "Poziom 3.", "the final level")"""
    words = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
             "eighteen nineteen twenty").split()
    pat = re.compile(r"\b(level|úroveň|uroven|poziom|stufe)\s+(\d{1,2}|" + "|".join(words) + r")\b", re.I)
    out = []
    for i, (_a, _b, t) in enumerate(sents):
        m = pat.search(t)
        if m:
            v = m.group(2).lower()
            out.append({"n": int(v) if v.isdigit() else words.index(v) + 1, "rank": "", "sentence": i})
        elif re.search(r"\b(final level|poslední úroveň|ostatni poziom|letzte level)\b", t, re.I):
            out.append({"n": "FINAL", "final": True, "rank": "", "sentence": i})
    return out


def plan(engine, job: Path, srt: Path, style: str, title: str, force: bool = False) -> dict:
    """the playthrough of this job: plan.json (Claude), then game.json, beats.md and the HUD sounds. Cached by the
    narration's text (a new voice re-plans)."""
    import threed
    job = Path(job)
    qd = job / "quest"
    qd.mkdir(parents=True, exist_ok=True)
    info = _style_info(engine, style)
    lang = str(info.get("language") or "English")
    sents = threed.sentences(engine, job, srt)
    words = threed.word_clock(engine, job, srt)
    if not sents:
        raise RuntimeError("no narration to plan from")
    key = hashlib.sha1(json.dumps(["v1", title, lang, [s[2] for s in sents]]).encode()).hexdigest()[:12]
    pf = qd / "plan.json"
    got = None
    if pf.exists() and not force:
        try:
            d = json.loads(pf.read_text(encoding="utf-8"))
            if d.get("key") == key:
                got = d["plan"]
                _log(engine, f"playthrough — cached ({len(got.get('levels') or [])} levels)")
        except (OSError, ValueError, KeyError):
            got = None
    if got is None:
        cfg = threed._cfg(engine, style)
        prompt = (PLAN_PROMPT.replace("[TITLE]", title).replace("[LANGUAGE]", lang)
                  .replace("[SENTENCES]", _sent_rows(sents)).replace("[ICONS]", " ".join(ICONS)))
        ask = threed._ask(engine, cfg.get("model") or threed.MODEL)
        _log(engine, f"playthrough — Claude designs the levels, stats and quests of {len(sents)} sentences...")
        for attempt in range(2):
            got = _parse_obj(ask(prompt, 24000))
            if isinstance(got, dict) and got.get("levels"):
                break
            _log(engine, "playthrough — the answer was not a plan, asking again")
            got = None
        if got is None:
            got = {"levels": _levels_by_regex(sents, lang), "events": [], "beats": [], "stats": STATS_DEFAULT, "hero": {}}
            _log(engine, f"playthrough — Claude gave no plan; {len(got['levels'])} levels found in the words, no events")
        pf.write_text(json.dumps({"key": key, "plan": got}, indent=1, ensure_ascii=False), encoding="utf-8")
    game = build_game(got, sents, words, lang, total=float(sents[-1][1]) + 1.0)
    (qd / "game.json").write_text(json.dumps(game, indent=1, ensure_ascii=False), encoding="utf-8")
    (job / "beats.md").write_text(beats_md(got, sents, title), encoding="utf-8")
    _write_cues(job, game, engine)
    _log(engine, f"playthrough — {len(game['levels'])} levels ({', '.join(str(l['rank']) for l in game['levels'])}), "
                 f"{len(game['events'])} HUD events, beats.md for the 3D director")
    return game


def _cap(s, n=28) -> str:
    """CAPS, at most n characters, cut at a word (never "BEFORE EVERY ")"""
    t = re.sub(r"\s+", " ", str(s or "")).strip().upper()
    if len(t) <= n:
        return t
    cut = t[:n + 1].rsplit(" ", 1)[0].rstrip(" ,;:-—")
    return cut if len(cut) >= n * 0.5 else t[:n]


def build_game(p: dict, sents: list, words: list, lang: str, total: float) -> dict:
    """plan.json (sentence-indexed) -> game.json (seconds on the voice's clock), clamped and cleaned"""
    n = len(sents)
    idx = lambda v, d=0: max(0, min(n - 1, int(v))) if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()) else d
    stats = [s for s in (p.get("stats") or []) if isinstance(s, dict) and s.get("id")][:3] or STATS_DEFAULT
    for s in stats:
        s["label"] = _cap(s.get("label") or s["id"], 14)
        s["icon"] = s.get("icon") if s.get("icon") in ICONS else "star"
        s["color"] = s.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(s.get("color") or "")) else "#E9B44C"
    ids = [s["id"] for s in stats]
    levels = []
    for L in p.get("levels") or []:
        if not isinstance(L, dict):
            continue
        i = idx(L.get("sentence"), 0)
        # the card lands on "Level two." — when Claude pointed at the rank's own sentence, step back to the level line
        if i > 0 and not LEVEL_LINE.search(sents[i][2]) and LEVEL_LINE.search(sents[i - 1][2]):
            i -= 1
        L["sentence"] = i
        t = 0.0 if not levels and i == 0 else float(sents[i][0])
        row = {"n": L.get("n", len(levels) + 1), "rank": _cap(L.get("rank"), 18), "t": round(t, 2)}
        if L.get("final") or str(L.get("n")).upper() == "FINAL":
            row["n"], row["final"] = "FINAL", True
        st = {k: max(0, min(10, int(v))) for k, v in (L.get("stats") or {}).items() if k in ids and isinstance(v, (int, float))}
        if st:
            row["stats"] = st
        levels.append(row)
    levels.sort(key=lambda r: r["t"])
    if levels:
        levels[0]["t"] = min(levels[0]["t"], 0.0) if levels[0]["t"] < 1.0 else levels[0]["t"]
    events = []
    for e in p.get("events") or []:
        if not isinstance(e, dict) or e.get("type") not in EVENT_TYPES:
            continue
        i = idx(e.get("sentence"), 0)
        a, b = float(sents[i][0]), float(sents[i][1])
        row = {k: v for k, v in e.items() if k not in ("sentence", "word", "end_sentence")}
        row["t"] = round(_word_time(words, a, b, e.get("word")), 2)
        if "end_sentence" in e:
            row["t_end"] = round(float(sents[idx(e["end_sentence"], i)][1]) + 0.3, 2)
        for k in ("name", "text"):
            if k in row:
                row[k] = _cap(row[k], 30)
        if "icon" in row and row["icon"] not in ICONS:
            row["icon"] = "gem"
        if row["type"] == "boss" and isinstance(row.get("counter"), dict):
            row["counter"]["unit"] = _cap(row["counter"].get("unit"), 14)
            row["counter"].setdefault("t_end", round(min(row.get("t_end", row["t"] + 3), row["t"] + 3.0), 2))
        if row["type"] == "stats":
            row["values"] = {k: max(0, min(10, int(v))) for k, v in (row.get("values") or {}).items() if k in ids and isinstance(v, (int, float))}
        events.append(row)
    if levels:                                                     # the HUD slides in once the first level card has landed
        events.append({"t": 0.0, "type": "hide", "t_end": round(float(levels[0]["t"]) + 1.3, 2)})
    events.sort(key=lambda r: r["t"])
    code = {"english": "en", "czech": "cs", "polish": "pl", "german": "de", "spanish": "es", "french": "fr"}.get(str(lang).lower(), "en")
    return {"lang": code, "language": lang, "dur": round(total, 2), "ui": UI.get(lang, UI["English"]), "stats": stats, "slots": 6,
            "levels": levels, "events": events}


def _chibi_def(cid: str, name: str, chibi: dict, hero: dict) -> dict:
    c = {k: v for k, v in (chibi or {}).items() if v not in (None, "")}
    if c.get("wear") in ("great_helm", "bubble_closed"):         # the hero's face always shows
        c["wear"] = "nasal_helm"
    for k in ("hair", "hair_color", "skin", "beard"):
        if hero.get(k) and k not in c:
            c[k] = hero[k]
    if hero.get("gender") == "f" and "hair" not in (chibi or {}) and c.get("hair") in (None, "short", "spiky", "curly"):
        c["hair"] = hero.get("hair") or "long"
    c["seed"] = 7                                                  # the same face at every level
    return {"id": cid, "name": name, "chibi": c}


def beats_md(p: dict, sents: list, title: str) -> str:
    """the 3D director's notes (threed.load_beats): a header of global notes, a section per level, and every sentence's
    must-shows in the structured format (`NNN "sentence" Must-show:` + bullets)"""
    hero = p.get("hero") or {}
    levels = [L for L in p.get("levels") or [] if isinstance(L, dict)]
    out = [f"# QUEST — {title}: the playthrough (notes for the whole film)", ""]
    out.append("- THE HERO is the viewer (\"you\"): a chibi figure, ONE CastDef per level, the same face at every level. "
               "Put these CastDefs in \"cast\" exactly as written and use the ref of the level being narrated:")
    for k, L in enumerate(levels):
        cid = f"hero_l{k + 1}"
        out.append("  " + json.dumps(_chibi_def(cid, f"You — {_cap(L.get('rank'), 18)}", L.get("chibi") or {}, hero), ensure_ascii=False))
    for npc in p.get("npcs") or []:
        if isinstance(npc, dict) and npc.get("id"):
            out.append("- Recurring character: " + json.dumps({"id": npc["id"], "name": npc.get("name", npc["id"]),
                                                              "chibi": npc.get("chibi") or {}}, ensure_ascii=False))
    out.append("- Every level OPENS with THE LEVEL-UP SHOT on its first words (the cookbook's recipe: the hero doing "
               "`levelup`, a game.burst at his feet, a game.beam), then 2-5 s shots of the level's facts.")
    out.append("- The opening shot of the film and the closing shot: game.level_map from above (levels = the number of "
               "levels, current 1 at the start; at the end progress to the last level" + (", crossed [1] when the ending "
               "says the top was never reachable from level 1" if any(isinstance(e, dict) and e.get("type") == "achievement" for e in p.get("events") or []) else "") + ").")
    out.append("- The HUD is drawn on top by Frontier: keep the hero out of the top-left and top-right corners and off the "
               "bottom-centre hotbar; no story text of your own.")
    out.append("")
    first = {}
    for k, L in enumerate(levels):
        try:
            first[int(L.get("sentence"))] = (k, L)
        except (TypeError, ValueError):
            pass
    musts = {}
    for b in p.get("beats") or []:
        try:
            musts.setdefault(int(b.get("sentence")), []).extend(str(x) for x in (b.get("musts") or []) if str(x).strip())
        except (TypeError, ValueError, AttributeError):
            continue
    num = 0
    for i, (_a, _b, text) in enumerate(sents):
        if i in first:
            k, L = first[i]
            out += ["", f"## Level {L.get('n', k + 1)} — {_cap(L.get('rank'), 18)}",
                    f"The hero is hero_l{k + 1} for this whole level. Set: {L.get('set') or 'game_meadow, daylight'}.", ""]
        ms = musts.get(i) or []
        if i in first:
            ms = [f"THE LEVEL-UP SHOT: hero_l{first[i][0] + 1} doing levelup, a game.burst and a game.beam"] + ms
        if not ms:
            continue
        num += 1
        out.append(f"{num:03d} \"{text.strip()}\" Must-show:")
        out += [f"- {m.strip().rstrip('.')};" for m in ms[:5]]
    return "\n".join(out) + "\n"


def _write_cues(job: Path, game: dict, engine=None) -> None:
    """the HUD's sounds for the mix: job/motion/overlay_cues.json rows [t, sound, dB, "quest"] (mentor.cues reads them)"""
    try:
        import quest_hud
        rows = [list(r) for r in quest_hud.cues(game)]
    except Exception as e:                                         # noqa: BLE001 - the mixer's own synthesised bank
        _log(engine, f"HUD sounds from the stock bank ({type(e).__name__}: {str(e)[:80]})")
        rows = []
        for L in game.get("levels") or []:
            rows += [[L["t"] + 0.05, "riser", -14.0, "quest"], [L["t"] + 0.25, "sting", -9.0, "quest"], [L["t"] + 1.5, "whoosh", -14.0, "quest"]]
        snd = {"item": ("pop", -13.0), "toast": ("ping", -11.0), "quest": ("tap", -13.0), "quest_done": ("cash", -11.0),
               "unlock": ("hit", -10.0), "boss": ("hit", -7.0), "achievement": ("sting", -9.0), "banner": ("whoosh", -12.0),
               "stats": ("click", -15.0), "danger": ("boing", -14.0)}
        for e in game.get("events") or []:
            if e.get("type") in snd:
                rows.append([e["t"], snd[e["type"]][0], snd[e["type"]][1], "quest"])
    mo = Path(job) / "motion"
    mo.mkdir(parents=True, exist_ok=True)
    f = mo / "overlay_cues.json"
    try:
        old = [r for r in json.loads(f.read_text(encoding="utf-8")) if len(r) > 3 and r[3] != "quest"] if f.exists() else []
    except (OSError, ValueError):
        old = []
    f.write_text(json.dumps(sorted(old + rows), indent=1), encoding="utf-8")


# ── scene DLC entry (make_video._with_scene_dlcs, before threed) ─────────────────────────────────────────────────────
def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, workers: int = 1, engine=None) -> list:
    if engine is None:
        engine = sys.modules.get("__main__")
    if not enabled(engine, style):
        return segs
    tf = Path(job) / "title.txt"
    title = (tf.read_text(encoding="utf-8").strip().splitlines() or [Path(job).name])[0].strip() if tf.exists() else Path(job).name
    try:
        plan(engine, Path(job), Path(srt), style, title, force=force)
    except Exception as e:                                         # noqa: BLE001 - the 3D still runs without it
        _log(engine, f"playthrough skipped — {type(e).__name__}: {str(e)[:200]}")
    return segs


# ── the HUD over the finished film ───────────────────────────────────────────────────────────────────────────────────
def _probe(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1",
                          str(video)], capture_output=True, text=True, timeout=120).stdout
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


def _stamp(p: Path) -> list:
    st = p.stat()
    return [st.st_size, int(st.st_mtime)]


def hud_pass(job: Path, video: Path, style: str = "", log=print) -> bool:
    """lay the game HUD over `video` in place (the audio copied, the length kept). No-op (False) for any other style,
    without a game.json, or when this very file already carries the HUD."""
    job, video = Path(job), Path(video)
    gf = job / "quest" / "game.json"
    if not gf.exists() or not video.exists():
        return False
    af = job / "quest" / "hud_applied.json"
    try:
        if af.exists() and json.loads(af.read_text(encoding="utf-8")).get("stamp") == _stamp(video):
            log("  QUEST: the HUD is already on this film")
            return False
    except (OSError, ValueError):
        pass
    try:
        import quest_hud
    except Exception as e:                                         # noqa: BLE001
        log(f"  QUEST: no HUD — quest_hud.py missing ({str(e)[:80]})")
        return False
    game = json.loads(gf.read_text(encoding="utf-8"))
    dur = _probe(video)
    if dur <= 0:
        return False
    game["dur"] = dur
    frames = job / "quest" / "hud_frames"
    tmp = video.with_name(video.stem + "_hud" + video.suffix)
    try:
        lst = quest_hud.render_overlay(game, dur, frames, log=log)
        ok = quest_hud.overlay(video, Path(lst), tmp, log=log)
        if not ok:
            raise RuntimeError("the overlay did not come out whole")
        os.replace(tmp, video)
        af.write_text(json.dumps({"stamp": _stamp(video), "levels": len(game.get("levels") or []),
                                  "events": len(game.get("events") or [])}), encoding="utf-8")
    except Exception as e:                                         # noqa: BLE001 - the film without its HUD is still the film
        tmp.unlink(missing_ok=True)
        log(f"  QUEST: HUD not laid — {type(e).__name__}: {str(e)[:200]}")
        return False
    finally:
        import shutil
        shutil.rmtree(frames, ignore_errors=True)
    log(f"  QUEST: game HUD over the film — {len(game.get('levels') or [])} levels, {len(game.get('events') or [])} events")
    return True


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["hud"] and len(args) >= 3:
        print(hud_pass(Path(args[1]), Path(args[2]), _style_of_job(Path(args[1]))))
    elif args[:1] == ["plan"] and len(args) >= 2:
        sys.path.insert(0, str(HERE))
        import make_video as mv                                     # noqa: E402
        j = Path(args[1])
        st = _style_of_job(j)
        mv._STYLE_NOW = st
        srt = next((p for p in (j / "voiceover.srt", j / "captions.srt") if p.exists()), None) or next(j.glob("*.srt"))
        tf = j / "title.txt"
        title = tf.read_text(encoding="utf-8").strip().splitlines()[0] if tf.exists() else j.name
        print(json.dumps(plan(mv, j, srt, st, title, force="--force" in args), indent=1, ensure_ascii=False)[:3000])
    else:
        print(__doc__)
