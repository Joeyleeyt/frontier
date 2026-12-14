"""xedit/dossier_open.py — the film's own cold open (R10, Robin 10-16: "intro musí být nejlepší … jako ten dossier";
10-22: "custom na intra na každý video, aby každý intro a videa nevypadaly stejně" — five reviewed sequences built
from the same material, rotated per channel: OPENERS below, xedit/variety.py).

The r05 Wallenberg replica as a film's first 12-14 seconds (library template dossier.x_r05_teaser): an evidence desk
of three labelled prints round a framed print that strobes red -> torn onto the main person's face -> ink floods the
desk into the map of the region -> the frame empties and the decoded words land. Built for any film from:
  - its OWN opening: the three labels are names / places / years the narrator says in the first sentences, the decoded
    words are short words of the line closest to the title (both pass director.unspoken: never a word not said);
  - REAL pictures only: one utility-model call names what the opening shows as an archive titles it (three subjects,
    the main person, the region's map, one more print); assets.py sources and verifies them like any composition's
    (cached per job, never an AI plate — a request that only finds a plate leaves the cold open to PAGES);
  - the film's brand: the composition is re-skinned like every XEDIT composition (dlc.brand_skin).
A film about an OBJECT, a place or an event (no person in the opening, 10-23) gets one of OBJECT_OPENERS instead — the
dateline spotlight, the era montage into a framed print, the evidence desk without the face — built from the opening's
real pictures (its own footage frames count, vision-checked against the subject) and the words the narrator says.
build() returns [composition] (normalised like a director composition, t0/t1 in film seconds) or [] — the caller
(dlc.plan) then uses the PAGES cold open as before. XEDIT_DOSSIER_OPEN=0 turns it off.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

TEMPLATE = "dossier.x_r05_teaser"
OPEN_S = 14.5                    # the sequence's words: the narration's first ~14 s (the template runs 11.5-14 s)
HOOK_S = 60.0                    # the decoded words come from the line closest to the title in the first minute
STOP = {"ale", "a", "i", "je", "jsou", "the", "and", "but", "kdy", "když", "kdo", "co", "jak", "ten", "ta", "to", "už",
        "jeho", "její", "this", "that", "with", "from", "jako", "pro", "pod", "nad", "byl", "byla", "bylo", "není", "než",
        "jen", "aby", "což", "ani", "nebo", "však", "tak", "tam", "tady", "ještě", "of", "in", "on", "to", "is", "was"}

ASK = """A documentary's cold open will be built from REAL archive photographs. Film title: "[TITLE]". Its first
sentences (the narrator, [LANG]): "[HEAD]"
Name what these sentences show, as an archive or Wikimedia Commons titles it (English, specific, no adjectives):
- "cards": exactly 3 photo subjects the opening names or shows (places, events, objects, groups — e.g. "Kim Il-sung
  Square", "Korean People's Army parade", "Hwasong-17 missile")
- "portrait": the full name of the ONE person the film is about (or "" when it is about no person)
- "portrait_said": that name exactly as the narrator writes it above
- "map": the map of the region the story happens in (e.g. "Korean Peninsula map")
- "print": one more photo subject (the most dramatic one)
Return ONLY JSON: {"cards": ["…", "…", "…"], "portrait": "…", "portrait_said": "…", "map": "…", "print": "…"}"""

LABELS = """Three photographs lie on a desk in a documentary's cold open: [CARDS]. The narrator ([LANG]) says: "[HEAD]"
Give each photograph a label: 1-2 WHOLE words the narrator says that name what that photograph shows, copied exactly
as written above (their own spelling and case), at most 16 characters, never cut or abbreviated.
Return ONLY JSON: {"labels": ["…", "…", "…"]}"""


def _fold(s: str) -> str:
    import unicodedata
    n = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in n if not unicodedata.combining(c))


def _nm(s: str) -> str:
    """A name compared whatever its hyphens and spaces ("Kim Jong Un" = "Kim Jong-un")."""
    return re.sub(r"[\s-]+", " ", _fold(s)).strip()


def _clean(t: str) -> str:
    return re.sub(r"^[\"'„“”(]+|[\"'„“”),.;:!?…—–-]+$", "", str(t or ""))


def labels_of(sents: list, n: int = 3) -> list:
    """Three labels from the opening's own words (the SCRIPT's tokens of the sentences said in the first OPEN_S
    seconds — never the recogniser's spelling): names and places (capitalised runs inside a sentence; its first word
    only as a dateline "Pyongyang, …" or when a name runs on), then the longest words — each at most 16 characters."""
    out, longs = [], []
    for snt in sents:
        if float(snt.get("t0") or 0) >= OPEN_S:
            break
        raw = [str(t) for t in snt.get("toks") or []]
        toks = [_clean(t) for t in raw]
        run = []
        for i, w in enumerate(toks):
            nxt = toks[i + 1] if i + 1 < len(toks) else ""
            first_ok = i > 0 or nxt[:1].isupper() or raw[i].endswith(",")
            if w[:1].isupper() and first_ok:
                run.append(w)
                if raw[i].endswith((",", ".", ";", ":")):
                    out.append(" ".join(run))
                    run = []
                continue
            if run:
                out.append(" ".join(run))
                run = []
        if run:
            out.append(" ".join(run))
        longs += [w for w in toks if w.isalpha() and len(w) >= 7 and _fold(w) not in STOP]
    # a lone capitalised adjective ("Korejské" of "Korejské lidové armády") names nothing on a print
    out = [w for w in out if " " in w or "-" in w or not re.search(r"(?:sk|ck|n)(?:[éáýí]|ého|ých|ému|ým)$", w)]
    out += sorted(longs, key=lambda w: -len(w))
    seen, picks = set(), []
    for w in out:
        k = _fold(w)
        if w and 3 <= len(w) <= 16 and k not in seen:
            seen.add(k)
            picks.append(w)
    return picks[:n]


def hook_words(sents: list, title: str) -> list:
    """2-3 short words (<= 7 letters) of the first minute's line closest to the title, in the order said — the
    decoded words the sequence ends on."""
    tw = {w for w in re.findall(r"[a-z0-9-]+", _fold(title)) if len(w) > 2}
    best, score = None, -1.0
    for s in sents:
        if float(s.get("t0") or 0) > HOOK_S:
            break
        toks = [_clean(t) for t in s.get("toks") or []]
        short = [t for t in toks if t.isalpha() and 2 <= len(t) <= 7 and _fold(t) not in STOP]
        if len(short) < 2:
            continue
        ov = sum(1 for t in toks if _fold(t)[:5] and any(_fold(t)[:5] == w[:5] for w in tw))
        sc = ov - 0.05 * len(toks)
        if sc > score:
            best, score = short, sc
    return [w.upper() for w in (best or [])[-3:]][-3:] if best else []


def _ask_subjects(engine, title: str, head: str, lang: str, log) -> dict:
    prompt = ASK.replace("[TITLE]", title[:200]).replace("[HEAD]", head[:700]).replace("[LANG]", lang)
    step = getattr(engine, "claude_step", None)
    model = getattr(engine, "UTILITY_MODEL", "claude-sonnet-5")
    try:
        if step:
            with step("xedit.dossier_open"):
                txt = engine.claude(prompt, model, max_tokens=500)
        else:
            txt = engine.claude(prompt, model, max_tokens=500)
        m = re.search(r"\{.*\}", str(txt or ""), re.S)
        return json.loads(m.group(0)) if m else {}
    except Exception as e:                                       # noqa: BLE001
        log(f"    dossier cold open: no subjects ({type(e).__name__}: {str(e)[:90]})")
        return {}


def _toks(s: str) -> set:
    """Folded words, hyphenated names whole ("kim jong-un" is never "kim jong-il")."""
    return {w for w in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", _fold(s)) if len(w) > 2} - \
        {"the", "and", "map", "photo", "official"}


def _own(job: Path, req: dict):
    """The request of a REAL picture this job already has for the same subject (xedit/assets cache: most of the
    subject's words, the same kind of thing) — a cache hit, no search. None when there is none."""
    from xedit import assets as A
    want = _toks(req.get("name") or req.get("query") or "")
    is_map = "map" in _fold(req.get("query") or "")
    best, score, best_rec = None, 0.0, None
    name = _nm(req.get("name") or "")
    for k, r in A._db(Path(job)).items():
        if not isinstance(r, dict) or r.get("error") or r.get("ai") or k.startswith("_") or \
                r.get("source") == "job footage":                # a real photograph, never a frame of the film
            continue
        q = (r.get("req") or {})
        if str(q.get("kind") or r.get("kind")) not in ("photo", "place"):
            continue                                             # a whole picture, never a cut-out or a prop
        text = str(q.get("name") or q.get("query") or "")
        if name and name not in _nm(" ".join([str(q.get("name") or ""), str(q.get("query") or "")])):
            continue                                             # a person's own picture, by their whole name
        if is_map != ("map" in _fold(text)) or not Path(str(r.get("src") or "")).exists():
            continue
        if min(int(r.get("w") or 0), int(r.get("h") or 0)) < 500:
            continue
        got = _toks(text)
        ov = len(want & got) / max(1, len(want)) + (0.1 if r.get("source") != "job footage" else 0.0)
        if ov > score and (ov >= 0.6 or (want and want <= got)):
            best, score, best_rec = dict(q), ov, dict(r)
    return (best, best_rec) if best else None


def _real_pool(job: Path, text: str) -> list:
    """[(request, record)] of the job's real photographs (not frames of the film), the ones sharing most words with
    `text` first."""
    from xedit import assets as A
    want = _toks(text)
    rows = []
    for k, r in A._db(Path(job)).items():
        if not isinstance(r, dict) or r.get("error") or r.get("ai") or k.startswith("_") or \
                r.get("source") == "job footage" or not Path(str(r.get("src") or "")).exists():
            continue
        q = r.get("req") or {}
        if str(q.get("kind") or r.get("kind")) not in ("photo", "place") or "map" in _fold(q.get("query") or ""):
            continue
        if min(int(r.get("w") or 0), int(r.get("h") or 0)) < 500:
            continue
        rows.append((len(want & _toks(str(q.get("name") or q.get("query") or ""))), dict(q), dict(r)))
    rows.sort(key=lambda x: -x[0])
    return [(q, r) for n, q, r in rows if n > 0]


def _whole_label(x: str, spoken: set, script: str = "") -> bool:
    """A label of whole words the narrator says (no "přehl.", no "Kim Il" cut from "Kim Il-sunga"), at most 16
    characters: without digits it is a phrase of the script itself, ending where a word ends."""
    from xedit import director as D
    x = str(x or "").strip()
    if not x or len(x) > 16 or x.endswith(".") or x.endswith("…"):
        return False
    toks = D.tokens(x)
    if not toks or not all(t in spoken or (D._inflected(t, spoken) and len(t) >= 4) for t in toks):
        return False
    if script and not re.search(r"\d", x):
        return bool(re.search(r"(?<![\w-])" + re.escape(_fold(x)) + r"(?![\w-])", _fold(script)))
    return True


def _labels_for(engine, cards: list, head: str, lang: str, log) -> list:
    prompt = (LABELS.replace("[CARDS]", "; ".join(f"{i + 1}. {c}" for i, c in enumerate(cards)))
              .replace("[HEAD]", head[:700]).replace("[LANG]", lang))
    try:
        step = getattr(engine, "claude_step", None)
        model = getattr(engine, "UTILITY_MODEL", "claude-sonnet-5")
        if step:
            with step("xedit.dossier_open"):
                txt = engine.claude(prompt, model, max_tokens=300)
        else:
            txt = engine.claude(prompt, model, max_tokens=300)
        m = re.search(r"\{.*\}", str(txt or ""), re.S)
        got = json.loads(m.group(0)).get("labels") if m else []
        return [str(x).strip() for x in got][:3] if isinstance(got, list) else []
    except Exception as e:                                       # noqa: BLE001
        log(f"    dossier cold open: no labels asked ({type(e).__name__})")
        return []


def _first_real(engine, job: Path, reqs: list, look, log):
    """(request, record) of the first request assets.py finds a REAL picture for (never an AI plate), else None."""
    from xedit import assets as A
    for req in reqs:
        try:
            rec = A.resolve(engine, Path(job), dict(req), family="dossier", look=look or {}, log=log)
        except Exception:                                        # noqa: BLE001
            rec = None
        if rec and not rec.get("ai") and rec.get("source") != "job footage":
            return dict(req), dict(rec)
    return None


# Robin 10-22: "dělal custom na intra na každý video, aby každý intro a videa nevypadaly stejně" — the material stays
# the opening's own real pictures and spoken words; the SEQUENCE rotates per channel (xedit/variety.py): the r05
# evidence desk, the desk that floods into the map, the person in their world, the hero whose colour drains, the glitch
# onto the face with the year. Preference order here; a channel's recent videos' openers go behind (least recent first).
OPENERS = ("dossier.x_r05_teaser", "cobra.x_person_open", "roster.x_hero_drain", "dossier.x_desk_to_map",
           "dossier.x_glitch_year")
# 10-23 (render-speed bench, Concorde: "xedit cold open: trying …" then "no page found" → no cold open, in every run): all
# five need the PERSON the film is about, so a film about an object, a place or an event opened on nothing. These three
# are built from the opening's own real pictures and spoken words alone; they are tried AFTER every person sequence
# (a film with a person opens exactly as before) and rotate per channel like the others:
#   cobra.iris_flashback  the dateline: from black a spotlight opens on the opening's place, its year types in serif
#   gallery.x_leak_print  the era in photos through film-burn leaks, the last one shrinks into a framed print on a wall
#   dossier.evidence_desk the r05 desk without the face: three labelled real prints round the framed one that strobes
OBJECT_OPENERS = ("cobra.iris_flashback", "gallery.x_leak_print", "dossier.evidence_desk")
OPEN_LEN = {"dossier.x_r05_teaser": OPEN_S, "dossier.x_desk_to_map": 8.0, "cobra.x_person_open": 8.0,
            "roster.x_hero_drain": 8.0, "dossier.x_glitch_year": 6.0,       # the narration seconds each one runs over
            "cobra.iris_flashback": 3.8, "gallery.x_leak_print": 8.0, "dossier.evidence_desk": 4.6}
YEAR = re.compile(r"^(1[6-9]\d\d|20\d\d)$")


class _Material:
    """The opening's material, sourced once and only as far as the sequences tried need it: the subjects one utility
    call names (three prints, the person, the region's map, one more print), their REAL pictures (assets.py, cached per
    job), the person's clean cut-out, the spoken labels / decoded words / year."""

    def __init__(self, engine, job, title, pal, look, log, sents, words, total, script, sub, head, lang):
        self.engine, self.job, self.title, self.pal, self.look, self.log = engine, job, title, pal, look or {}, log
        self.sents, self.words, self.total, self.script = sents, words, total, script
        self.sub, self.head, self.lang = sub, head, lang
        self.cards = [str(x).strip() for x in (sub.get("cards") or []) if str(x).strip()][:3]
        self.person = str(sub.get("portrait") or "").strip()
        self.said = str(sub.get("portrait_said") or "").strip()
        self.region = str(sub.get("map") or "").strip()
        self.got, self.used = {}, set()
        self._spare = None

    def spare(self) -> list:
        if self._spare is None:
            who = _nm(self.person)
            self._spare = [(q, r) for q, r in _real_pool(self.job, " ".join([self.title, self.head]))
                           if who not in _nm(" ".join([str(q.get("name") or ""), str(q.get("query") or "")]))]
        return self._spare

    def want(self, aid: str) -> list:
        if aid.startswith("c"):
            return [{"kind": "photo", "query": self.cards[int(aid[1:])]}] if int(aid[1:]) < len(self.cards) else []
        if aid == "po":
            return [{"kind": "photo", "name": self.person, "query": self.person}] if self.person else []
        if aid == "pr":
            return [{"kind": "photo", "query": str(self.sub.get("print") or (self.cards or [""])[0]).strip()}]
        if aid == "mp" and self.region:
            base = re.sub(r"(?i)\b(map|location map|political map)\b", "", self.region).strip(" ,-") or self.region
            return [{"kind": "place", "query": self.region}, {"kind": "photo", "query": f"{base} map"},
                    {"kind": "photo", "query": f"Map of {base}"}, {"kind": "place", "query": f"{base} location map"}]
        return []

    def photo(self, aid: str):
        """(request, record) of a REAL picture for aid (the film's own verified pictures first, then a search; a print
        the archive did not give takes another real photo of the opening), never one photograph twice; None."""
        if aid in self.got:
            return self.got[aid]
        reqs = self.want(aid)
        got = None
        if reqs:
            got = _own(self.job, reqs[0]) or _first_real(self.engine, self.job, reqs, self.look, self.log)
        if got and str(got[1].get("src")) in self.used:
            got = None
        if not got and (aid.startswith("c") or aid == "pr"):
            got = next(((q, r) for q, r in self.spare() if str(r.get("src")) not in self.used), None)
            if got and aid.startswith("c") and int(aid[1:]) < len(self.cards):
                self.cards[int(aid[1:])] = str(got[0].get("query") or got[0].get("name") or self.cards[int(aid[1:])])
        if got:
            self.used.add(str(got[1].get("src")))
        self.got[aid] = got
        return got

    def real_or_frame(self, aid: str, at: float):
        """(request, record) for an OBJECT opener: a real photograph as photo() finds it (its subject's words, not a
        loose cache match), else the film's OWN footage at `at` seconds or the job's pictures when a vision look says
        they show the subject (an archive frame of the hangar is as real as a print of it) — exposed for the frame gate
        (_exposed), never an AI plate, never a picture used twice; None."""
        reqs = self.want(aid)
        if not reqs:
            return None
        got = self.photo(aid)
        if got and _strict_fit(reqs[0], got[0]):
            lit = self._exposed(aid, reqs[0], got[1])
            if lit:
                return lit
        if got:                                                  # a loose cache match (live 10-23: "Concorde 001" got
            self.used.discard(str(got[1].get("src")))            # an empty-cabin photo): given back, the film's own
            self.got.pop(aid, None)                              # footage of these words instead
        from xedit import assets as A
        ask = {"kind": "place", "query": str(reqs[0].get("query") or ""), "footage": True}
        try:
            rec = A.resolve(self.engine, self.job, dict(ask), family="dossier", look=self.look, at=float(at),
                            log=self.log)
        except Exception:                                        # noqa: BLE001
            rec = None
        if not rec or rec.get("ai") or not Path(str(rec.get("src") or "")).exists() or str(rec.get("src")) in self.used:
            return None
        return self._exposed(aid, reqs[0], rec)

    def _exposed(self, aid: str, req: dict, rec: dict):
        """The picture as the opener shows it: a dark archive frame (live 10-24: the 1962 hangar, mean 37 of 255,
        failed the stills gate as "a dark, empty frame" twice) is exposed like a colourist would — levels + a gentle
        gamma, the same picture of the same thing, never another one; one that stays dark, or looks like a picture
        the sequence already has, is not used."""
        src = str(rec.get("src") or "")
        if not _bright(src):
            lit = _lift(src, self.job / "xedit" / "assets" / "cold_open")
            if not lit:
                self.log(f"    cold open: the picture for {aid} stays too dark for the frame gate "
                         f"(mean {_luma(src):.0f} of 255)")
                return None
            self.log(f"    cold open: the picture for {aid} exposed for the frame gate (mean {_luma(src):.0f} -> "
                     f"{_luma(lit):.0f})")
            rec = dict(rec, src=lit, lifted_from=src)
        if any(_near_dup(str(rec.get("src")), str(r[1].get("src"))) for a, r in self.got.items() if r and a != aid):
            self.log(f"    cold open: the picture for {aid} looks like one the sequence already has — not used twice")
            return None
        self.used.add(str(rec.get("src")))
        self.got[aid] = (dict(req), dict(rec))                   # the slot keeps its photo request; the file is the frame
        return self.got[aid]

    def cutout(self, family: str):
        """(request, record) of the person's clean cut-out (assets.resolve: real photographs only, cut on this Mac
        when the services cannot), else None."""
        if "pc" in self.got:
            return self.got["pc"]
        got = None
        if self.person:
            from xedit import assets as A
            req = {"kind": "person", "name": self.person, "query": self.person}
            try:
                rec = A.resolve(self.engine, self.job, dict(req), family=family, look=self.look, log=self.log)
            except Exception:                                    # noqa: BLE001
                rec = None
            if rec and not rec.get("ai"):
                got = (req, dict(rec))
        self.got["pc"] = got
        return got

    def year(self) -> str:
        """The first year the narrator says in the opening (as written in the script), else ""."""
        for snt in self.sents:
            if float(snt.get("t0") or 0) >= OPEN_S + 6:
                break
            for t in snt.get("toks") or []:
                t = _clean(t)
                if YEAR.match(t):
                    return t
        return ""

    def script_name(self) -> str:
        """The person's name as the SCRIPT writes it — its shortest form in the script (the nominative "Kim Čong-un",
        not "Kim Čong-unovi", never the recogniser's "Kim Chong Un" the opening's words carry), else the model's."""
        from xedit import assets as A
        best = ""
        for snt in self.sents:
            toks = [_clean(t) for t in snt.get("toks") or []]
            for i in range(len(toks)):
                for n in (2, 3):
                    run = toks[i:i + n]
                    nm = " ".join(run)
                    if len(run) == n and all(t[:1].isupper() for t in run) and A.same_person(nm, self.person):
                        if not best or len(nm) < len(best):
                            best = nm
        return best or self.said or self.person

    def name_lines(self, width: int, min_lines: int = 1) -> list:
        """The person's name as the script writes it, in lines of at most `width` characters (min_lines..3 lines: a
        stacked name gets one word a line)."""
        words = self.script_name().split()
        lines, cur = [], ""
        for w in words:
            if cur and len(cur) + 1 + len(w) > width:
                lines.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        if cur:
            lines.append(cur)
        if len(lines) < min_lines <= len(words):
            lines = words
        return lines if min_lines <= len(lines) <= 3 and all(len(x) <= width for x in lines) else []


def _finish(M: _Material, tid: str, slots: dict, ids: list, why: str, note: str):
    """The composition of one sequence: validated like a director composition, its pictures the records found, every
    required one resolved — else None (the next sequence is tried)."""
    from xedit import director as D
    words = M.words
    w1 = max(i for i, w in enumerate(words) if float(w["s"]) < OPEN_LEN.get(tid, OPEN_S))
    assets = {aid: M.got[aid][0] for aid in ids}
    recs = {aid: M.got[aid][1] for aid in ids}
    raw = {"template": tid, "w0": 0, "w1": w1, "beat": "cold open", "why": why, "slots": slots, "assets": assets}
    ctx = {"words": words, "pal": dict(M.pal or {}, extra_templates=[tid]), "range": (0, len(words)),
           "total": M.total, "blocked": [], "spoken": D.spoken_set(M.script), "k": 0,
           "people": {M.person.lower()} if M.person else set()}
    norm, probs = D.validate(raw, ctx)
    if not norm or norm.get("fatal"):
        M.log(f"    cold open {tid}: not valid ({'; '.join(probs)[:160]})")
        return None
    norm["nodes"] = [n for n in norm.get("nodes") or [] if not n.get("_bad")]
    norm["recs"] = recs
    norm = D._drop_unresolved(norm, M.log)
    if not norm:
        M.log(f"    cold open {tid}: a picture could not be used")
        return None
    norm.update(k=0, intro="dossier", opener=tid, trusted=True)
    M.log(f"  xedit cold open {tid}: {norm['t0']:.1f}-{norm['t1']:.1f} s — {note}")
    return norm


def _desk(M: _Material, tid: str):
    """r05 teaser / desk to map: three labelled prints round the framed print, the person's face, the region's map."""
    labels = labels_of(M.sents)
    hook = hook_words(M.sents, M.title)
    if len(labels) < 3 or (tid == TEMPLATE and len(hook) < 2):
        M.log(f"    cold open {tid}: the opening gives {len(labels)} label(s) and {len(hook)} decoded word(s)")
        return None
    if len(M.cards) < 3 or not M.person or not M.region:
        M.log(f"    cold open {tid}: the opening names no person / map / three subjects")
        return None
    for aid in ("c0", "c1", "c2", "po", "pr", "mp"):
        if not M.photo(aid):
            M.log(f"    cold open {tid}: no real picture for {aid} ({(M.want(aid) or [{}])[0].get('query')!r})")
            return None
    sp = _spoken(M)
    lab2 = _labels_for(M.engine, M.cards, M.head, M.lang, M.log)
    if len(lab2) == 3 and all(_whole_label(x, sp, M.script) for x in lab2):
        labels = lab2
    else:                                                        # the person has the framed print, not a desk label
        said = {_nm(M.person), _nm(M.said)} - {""}
        rest = [x for x in labels_of(M.sents, 6) if _nm(x) not in said]
        labels = (rest + labels)[:3] if len(rest) >= 3 else labels
    slots = {"cards": ["c0", "c1", "c2"], "labels": labels, "print": "pr", "portrait": "po", "map": "mp"}
    if tid == TEMPLATE:
        slots["words"] = hook
    why = ("the DOSSIER cold open (r05): the evidence desk -> torn onto the face -> the map -> the decoded words"
           if tid == TEMPLATE else "the desk to map cold open: glide onto the evidence, the print strobes, ink floods "
                                   "the desk into the region's map")
    return _finish(M, tid, slots, ["c0", "c1", "c2", "po", "pr", "mp"], why,
                   f"prints {', '.join(M.cards)}; {M.person}; labels {labels}"
                   + (f"; decoded {hook}" if tid == TEMPLATE else ""))


def _spoken(M: _Material) -> set:
    from xedit import director as D
    return D.spoken_set(M.script)


def _person_open(M: _Material):
    """cobra.x_person_open: the place enters as a glow card -> the person, the name (and the year) in their world."""
    names = M.name_lines(13, 2)                                  # the template stacks the name: 2-3 lines
    if not M.person or not names:
        M.log("    cold open cobra.x_person_open: no person / their name does not fit")
        return None
    if not (M.photo("c0") and M.photo("pr") and M.cutout("cobra")):
        M.log("    cold open cobra.x_person_open: no place card / place / clean cut-out of the person")
        return None
    slots = {"place_card": "c0", "place": "pr", "person": "pc", "name_lines": names}
    y = M.year()
    if y:
        slots["date"] = y
    return _finish(M, "cobra.x_person_open", slots, ["c0", "pr", "pc"],
                   "the person-in-their-world cold open (r06): the place as a glow card, then the person and name",
                   f"{M.cards[0] if M.cards else '-'} -> {M.person} {names}" + (f" {y}" if y else ""))


def _hero_drain(M: _Material):
    """roster.x_hero_drain: the subject rises big, the real name types on, the colour drains out of them."""
    name = M.script_name().strip()
    if not name or len(name) > 26 or not M.cutout("roster"):
        M.log("    cold open roster.x_hero_drain: no clean cut-out of the person / a name over 26 characters")
        return None
    return _finish(M, "roster.x_hero_drain", {"hero": "pc", "name": name}, ["pc"],
                   "the hero cold open (r13): the subject rises big, the name types on, the colour drains",
                   f"{M.person} '{name}'")


def _glitch_year(M: _Material):
    """dossier.x_glitch_year: a corrupted-file glitch snaps onto the face -> the opening's year pops beside it."""
    y = M.year()
    if not M.person or not y or not M.photo("po"):
        M.log("    cold open dossier.x_glitch_year: no year said in the opening / no real portrait")
        return None
    slots = {"portrait": "po", "year": y}
    lab = [x for x in labels_of(M.sents, 6) if len(x) <= 22 and _nm(x) not in {_nm(M.person), _nm(M.said),
                                                                                  _nm(M.script_name())}]
    if lab:
        slots["caption"] = lab[0]
    return _finish(M, "dossier.x_glitch_year", slots, ["po"],
                   "the glitch cold open (r04): a corrupted-file glitch onto the face, the year pops huge beside it",
                   f"{M.person} {y}" + (f" '{lab[0]}'" if lab else ""))


DARK_LUMA = 55.0       # 10-23/24 live: the Concorde hangar frame (mean 37 of 255) failed both gates — through the
                       # leaks "mostly black/empty for 1.5 s", under the iris "a dark, empty frame"; the fuselage frames
                       # (83, 139) pass


def _bright(src: str) -> bool:
    """Bright enough for an object opener: framegate.dark (mean < 40 and spread < 25) with a margin, because the
    openers darken their picture (iris edge, vignette, leaks) — live 10-24: the dateline on the hangar frame (mean 37)
    failed the stills gate as "a dark, empty frame" twice."""
    return _luma(src) >= DARK_LUMA


def _lift(src: str, folder: Path) -> str:
    """A dark picture exposed for the screen: auto levels (1 % clip) and a gamma lift until its mean reaches 80 of 255
    (at most gamma 0.45) — the file's path, or "" when it stays dark (a night shot, a black card)."""
    try:
        from PIL import Image, ImageOps, ImageStat
        im = ImageOps.autocontrast(Image.open(src).convert("RGB"), cutoff=1)
        out, g = im, 1.0
        while ImageStat.Stat(out.convert("L")).mean[0] < 80 and g > 0.45:
            g *= 0.85
            lut = [min(255, int(round(255 * (i / 255.0) ** g))) for i in range(256)]
            out = im.point(lut * 3)
        folder.mkdir(parents=True, exist_ok=True)
        dst = folder / f"{Path(src).stem}_exposed.jpg"
        out.save(dst, quality=92)
        return str(dst) if _bright(str(dst)) else ""
    except Exception:                                            # noqa: BLE001 - unreadable: not used
        return ""


def _luma(src: str) -> float:
    try:
        from PIL import Image, ImageStat
        return ImageStat.Stat(Image.open(src).convert("L").resize((64, 36))).mean[0]
    except Exception:                                            # noqa: BLE001 - unreadable: too dark to use
        return 0.0


def _near_dup(a: str, b: str, limit: float = 14.0) -> bool:
    """Two pictures that look the same (a 32x18 grey thumbnail differs by under `limit` of 255 on average): two frames
    of one shot, or the same clip the footage plan gave two subjects (live 10-23: the crash print = the fuselage card)."""
    try:
        from PIL import Image, ImageChops, ImageStat
        x, y = (Image.open(p).convert("L").resize((32, 18)) for p in (a, b))
        return ImageStat.Stat(ImageChops.difference(x, y)).mean[0] < limit
    except Exception:                                            # noqa: BLE001 - unreadable: not a duplicate
        return False


def _strict_fit(want: dict, have: dict) -> bool:
    """An object opener's picture names (nearly) all the subject's words: 2 of 3, all of 2, the one of 1."""
    w = _toks(want.get("name") or want.get("query") or "")
    h = _toks(" ".join([str(have.get("name") or ""), str(have.get("query") or "")]))
    need = len(w) if len(w) <= 2 else -(-len(w) * 2 // 3)
    return bool(w) and len(w & h) >= need


def _place_said(M: _Material) -> str:
    """The opening's place as the narrator says it (a dateline "Toulouse, France." / a capitalised run), <= 22
    characters, never the year nor the film's person."""
    who = {_nm(M.person), _nm(M.said)} - {""}
    sp = _spoken(M)
    for x in labels_of(M.sents, 6):
        if YEAR.match(x) or _nm(x) in who or len(x) > 22 or not x[:1].isupper():
            continue
        if _whole_label(x, sp, M.script):
            return x
    return ""


def _dateline(M: _Material):
    """cobra.iris_flashback: from black a soft spotlight opens on the opening's first real picture while it pulls back,
    the year the narrator says types in, the place under it — a film that opens on "Toulouse, France. 1962."."""
    y = M.year()
    if not y:
        M.log("    cold open cobra.iris_flashback: no year said in the opening")
        return None
    aid = "c0"                                                   # the opening's FIRST subject: the place of the dateline
    if not M.real_or_frame(aid, 0.5):
        M.log(f"    cold open cobra.iris_flashback: no real picture of {(M.want(aid) or [{}])[0].get('query')!r}")
        return None
    slots = {"photo": aid, "date": y}
    place = _place_said(M)
    if place:
        slots["caption"] = place
    return _finish(M, "cobra.iris_flashback", slots, [aid],
                   "the dateline cold open: from black a spotlight opens on the opening's own real picture, the year "
                   "types in", f"{(M.want(aid) or [{}])[0].get('query')} {y}" + (f" '{place}'" if place else ""))


def _era_print(M: _Material):
    """gallery.x_leak_print: the opening's real photographs cut through film-burn light leaks, the most dramatic one
    shrinks into a framed print on a gallery wall (no label plate: the narrator says the words)."""
    ids = [a for a, at in (("c0", 1.0), ("c1", 4.0), ("c2", 7.0)) if M.real_or_frame(a, at)]   # bright ones only
    if len(ids) < 2:
        M.log(f"    cold open gallery.x_leak_print: {len(ids)} real picture(s) of the opening (2 needed)")
        return None
    return _finish(M, "gallery.x_leak_print", {"photos": ids, "picture": ids[-1]}, ids,     # the montage's last
                   "the era cold open: the opening's real photos through film-burn leaks, the last one becomes a "
                   "framed print on a gallery wall", f"photos {', '.join(M.cards[:len(ids)])}")


def _evidence(M: _Material):
    """dossier.evidence_desk: the r05 desk without the face — three labelled real prints (labels the narrator says)
    round the framed print of the place / event the story starts from, which strobes red."""
    if len(labels_of(M.sents)) < 3 or len(M.cards) < 3:
        M.log(f"    cold open dossier.evidence_desk: the opening gives too few names / {len(M.cards)} subject(s)")
        return None
    for aid, at in (("c0", 0.5), ("c1", 2.0), ("c2", 3.5), ("pr", 5.0)):
        if not M.real_or_frame(aid, at):
            M.log(f"    cold open dossier.evidence_desk: no real picture for {aid} ({(M.want(aid) or [{}])[0].get('query')!r})")
            return None
    sp = _spoken(M)
    labels = _labels_for(M.engine, M.cards, M.head, M.lang, M.log)
    if len(labels) != 3 or not all(_whole_label(x, sp, M.script) for x in labels):
        M.log(f"    cold open dossier.evidence_desk: no spoken label for each print ({labels}) — a print never "
              f"carries another print's word")
        return None
    return _finish(M, "dossier.evidence_desk", {"cards": ["c0", "c1", "c2"], "labels": labels, "print": "pr"},
                   ["c0", "c1", "c2", "pr"], "the evidence-desk cold open: three labelled real prints round the framed "
                   "print the story starts from", f"prints {', '.join(M.cards)}; labels {labels}")


BUILD = {"dossier.x_r05_teaser": lambda M: _desk(M, TEMPLATE),
         "dossier.x_desk_to_map": lambda M: _desk(M, "dossier.x_desk_to_map"),
         "cobra.x_person_open": _person_open, "roster.x_hero_drain": _hero_drain, "dossier.x_glitch_year": _glitch_year,
         "cobra.iris_flashback": _dateline, "gallery.x_leak_print": _era_print, "dossier.evidence_desk": _evidence}


def build(engine, job, title: str, pal: dict, look: dict = None, log=print, avoid=(), exclude=()) -> list:
    """[composition] of this film's own cold open, or [] (the caller then uses the PAGES cold open). avoid = the
    openers of the channel's recent videos, newest first (variety.recent): they are tried last. exclude = openers that
    failed a gate in this run (dlc's cover round): never tried again, so the next sequence gets its turn."""
    if engine is None or os.environ.get("XEDIT_DOSSIER_OPEN", "1") == "0" or not hasattr(engine, "claude"):
        return []
    from xedit import director as D
    from xedit import variety as V
    job = Path(job)
    avail = D.lib_templates(dict(pal or {}, extra_templates=list(OPENERS) + list(OBJECT_OPENERS)))
    order = [t for t in V.rotate(list(OPENERS), list(avoid or [])) if t in avail]     # benched ones are left out
    order += [t for t in V.rotate(list(OBJECT_OPENERS), list(avoid or [])) if t in avail]   # no person: these
    order = [t for t in order if t not in set(exclude or ())]
    if not order:
        return []
    sents, words, total, script = D.timed(job)
    n_open = sum(1 for w in words if float(w["s"]) < OPEN_S)
    if total < 40.0 or n_open < 12:
        return []
    head = " ".join(str(w["w"]) for w in words[:n_open + 20])
    lang = "English"
    try:
        lang = str(json.loads((job / "language.json").read_text(encoding="utf-8")).get("name") or "English")
    except (OSError, ValueError, AttributeError):
        pass
    sub = _ask_subjects(engine, title, head, lang, log)
    if not sub:
        return []
    M = _Material(engine, job, title, pal, look, log, sents, words, total, script, sub, head, lang)
    last = ", ".join(a for a in avoid or [] if a)
    log(f"  xedit cold open: trying {', '.join(order)}" + (f" (the channel's last: {last})" if last else ""))
    n_cand = max(1, int(D._q("open_candidates", job, 1) or 1))  # quality 9-10: every sequence that fits, judged
    cands = []
    for tid in order:
        try:
            comp = BUILD[tid](M)
        except Exception as e:                                   # noqa: BLE001 - the next sequence then
            log(f"    cold open {tid}: {type(e).__name__}: {str(e)[:120]}")
            comp = None
        if comp and n_cand <= 1:
            return [comp]
        if comp:
            cands.append(comp)
            if len(cands) >= n_cand:
                break
    if len(cands) <= 1:
        return cands
    return [cands[judge_open(engine, job, title, head, lang, cands, list(avoid or []), log)]]


OPEN_JUDGE = """A documentary's cold open — the first seconds of the film — can be one of [N] sequences, each built from
the film's own real pictures. Film: "[TITLE]". The narrator ([LANG]) opens with: "[HEAD]"

[CANDS]

Which one makes the strongest cold open for THESE words? It shows what the words say (the right person, place, object,
year), it grabs from the first second (the person the story is about, a mystery, a date that matters), it carries the
film's feeling, and it does not feel like a template. A sequence the channel's last videos opened with is the weaker
choice unless it is clearly the best.
Return JSON only: {"pick": <number>, "why": "at most 25 words"}"""


def judge_open(engine, job, title: str, head: str, lang: str, cands: list, avoid: list, log) -> int:
    """The index of the cold open a judge picks among the built ones (0 = the channel's rotation order when there is
    no verdict); the verdict is kept in job/xedit/open_judge.json."""
    from xedit import director as D
    rows = []
    for i, c in enumerate(cands):
        tid = str(c.get("opener") or c.get("template") or "")
        pics = [str((r or {}).get("query") or (r or {}).get("name") or "") for r in (c.get("assets") or {}).values()
                if isinstance(r, dict)]
        texts = [t for v in (c.get("slots") or {}).values() for t in D._texts(v) if t not in (c.get("assets") or {})]
        rows.append(f"{i + 1}. {tid} — {str(c.get('why') or '')[:200]}; pictures: {', '.join(pics)[:200]}; "
                    f"on screen: {' / '.join(texts)[:120] or '-'}; {c['t0']:.1f}-{c['t1']:.1f} s"
                    + (" (the channel's last videos opened with this)" if tid in avoid[:2] else ""))
    got = D._ask_json(engine, OPEN_JUDGE.replace("[N]", str(len(cands))).replace("[TITLE]", title or "")
                      .replace("[LANG]", lang or "English").replace("[HEAD]", head[:700])
                      .replace("[CANDS]", "\n".join(rows)), log, "xedit.open_judge", 2000)
    try:
        i = int(got.get("pick")) - 1
    except (TypeError, ValueError):
        i = -1
    i = i if 0 <= i < len(cands) else 0
    log(f"  xedit cold open: {len(cands)} built, the judge picks {cands[i].get('opener')} — "
        f"{str(got.get('why') or 'no verdict, the rotation order')[:160]}")
    try:
        (Path(job) / "xedit").mkdir(parents=True, exist_ok=True)
        (Path(job) / "xedit" / "open_judge.json").write_text(json.dumps(
            {"built": [c.get("opener") for c in cands], "pick": cands[i].get("opener"), "why": got.get("why"),
             "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return i
