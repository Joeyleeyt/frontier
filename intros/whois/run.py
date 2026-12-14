"""intros/whois/run.py — make a P12 WHO IS intro for any person, start to finish.

    python3 -m intros.whois.run "Sam Altman" --about "CEO of OpenAI" --work ~/x/altman --out ~/x/altman/intro.mp4
        [--key powerful] [--lang en] [--no-claude]

Steps (each cached in the work folder, so a re-run only redoes what changed):
  subject (Claude: spellings, namesake joke, key-word candidates) → voices (real people saying the name + one real
  sentence with a key word) → pages (real headlines with the name / the key word boxed, a public forum post) → photos
  (three real photos of the same face) → props (search page states, photo windows, desktop) → timeline (cuts from the
  voices) → film (the picture) → music (a dark beat dropping at 0.22 s) → mix (voices, beat, SFX at -14 LUFS).
Returns the mp4 path; writes work/report.json (sources, credits, timings) for the description and QC.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parents[1]


def _engine(use_claude: bool):
    if not use_claude:
        return None
    try:
        sys.path.insert(0, str(FRONTIER))
        import make_video as mv
        return mv
    except Exception as e:                                     # noqa: BLE001
        print(f"  whois: engine not loaded ({str(e)[:80]}) — running without Claude")
        return None


LINE_PROMPT = """A documentary intro about [INSERT WHO HERE] ([INSERT ABOUT HERE]) ends on ONE real TV sentence that
describes the person with a key word. These sentences were cut from real broadcasts:

[INSERT LINES HERE]

Which are usable? Usable = a complete, natural phrase (no word cut off at either end, no dangling 'and'), clearly
about [INSERT WHO HERE] himself/herself (not about a technology, a group or someone else), and it says the key word
about the person. Return ONLY a JSON array of the usable numbers, best first, e.g. [3, 1]. [] if none."""


def _rank_lines(mv, who: str, about: str, lines: list, log=print) -> list:
    """Claude reads the candidate sentences (the module's own gates cannot tell 'the most powerful and venerate-'
    from 'one of the most powerful people in tech'); unusable ones drop out, the rest keep Claude's order."""
    if mv is None or len(lines) < 1:
        return lines
    rows = "\n".join(f"{i + 1}. \"{l.get('text', '')}\" (key word: {l.get('key')})" for i, l in enumerate(lines))
    try:
        got = mv._json_items(LINE_PROMPT.replace("[INSERT WHO HERE]", who).replace("[INSERT ABOUT HERE]", about or "?")
                             .replace("[INSERT LINES HERE]", rows), max_tokens=200)
        order = [int(x) - 1 for x in got if str(x).strip().isdigit() and 1 <= int(x) <= len(lines)]
        if order:
            log(f"  whois: Claude kept {len(order)} of {len(lines)} lines — first: {lines[order[0]].get('text')!r}")
            return [lines[i] for i in order]
    except (Exception, SystemExit) as e:                        # noqa: BLE001 - the module's own order stands
        log(f"  whois: line check skipped ({str(e)[:80]})")
    return lines


def _freeze(vo: dict, folder: Path) -> dict:
    """Copy every clip the result points at to a content-named file: the voice module reuses fixed names (name_1.wav,
    line.wav) in its work folder, so a later search would overwrite the clips this intro was timed on."""
    import hashlib
    import shutil
    folder.mkdir(parents=True, exist_ok=True)
    def keep(item):
        if not item or not item.get("file") or not Path(item["file"]).exists():
            return item
        h = hashlib.sha1(Path(item["file"]).read_bytes()).hexdigest()[:12]
        dest = folder / f"{h}.wav"
        if not dest.exists():
            shutil.copy2(item["file"], dest)
        return dict(item, file=str(dest))
    out = dict(vo)
    out["names"] = [keep(n) for n in vo.get("names") or []]
    out["line"] = keep(vo.get("line"))
    out["spares"] = [keep(s) for s in vo.get("spares") or []]
    return out


def make(who: str, work: Path, out: Path = None, about: str = "", key: str = "", lang: str = "en", mv=None,
         log=print, stop_after: str = "") -> Path:
    from . import film, mix, music, photos, props, subject, timeline
    work = Path(work).expanduser()
    work.mkdir(parents=True, exist_ok=True)
    out = Path(out).expanduser() if out else work / "whois_intro.mp4"
    t0 = time.time()
    rep = {"who": who, "lang": lang}

    sub = subject.describe(mv, who, about, work, log)
    keys = ([key] if key else []) + [k for k in sub["keys"] if k != key]
    rep["subject"] = sub
    log(f"  whois: {who} — keys {keys[:5]}, joke {sub['joke']!r}")

    from . import voices
    vo_cache = work / "voices.json"
    if vo_cache.exists():
        vo = json.loads(vo_cache.read_text())
    else:
        vo = voices.montage(mv, who, keys, work / "voice", aliases=sub["aliases"], about=sub["about"], log=log)
        vo = _freeze(vo, work / "voices_kept")
        vo_cache.write_text(json.dumps(vo, indent=1))
    if len(vo.get("names") or []) < 2:
        raise RuntimeError(f"too few real voices saying {who!r} ({len(vo.get('names') or [])})")
    rep["voices"] = vo
    if stop_after == "voices":
        return None

    # the boxed word must be the spoken word: try the voice lines in order until real pages carry that word
    from . import pages
    lines = [vo["line"]] if vo.get("line") else []
    lines += [s for s in vo.get("spares") or [] if s.get("kind") == "line" and s.get("key")]
    lines = _rank_lines(mv, who, sub.get("about", ""), lines, log)
    if key:
        lines.sort(key=lambda l: l.get("key") != key)
    pg, chosen = None, None
    for ln in lines[:3] or [None]:
        kw = (ln or {}).get("key") or keys[0]
        pg_cache = work / f"pages_{kw.replace(' ', '_')}.json"
        if pg_cache.exists():
            got = json.loads(pg_cache.read_text())
        else:
            got = pages.find(mv, who, kw, work / "pages" / kw.replace(" ", "_"), lang=lang, aliases=sub["aliases"],
                             about=sub["about"], log=log)
            pg_cache.write_text(json.dumps(got, indent=1))
        n = len([h for h in got.get("heads") or [] if h])
        log(f"  whois: key {kw!r} → {n} headline slot(s), post {'yes' if got.get('post') else 'no'}")
        if n >= 4:
            pg, chosen = got, ln
            break
        if pg is None or n > len([h for h in pg.get("heads") or [] if h]):
            pg, chosen = got, ln
    heads = [h for h in (pg or {}).get("heads") or [] if h]
    if len(heads) < 4:
        raise RuntimeError(f"only {len(heads)} usable headlines for {who!r}")
    if chosen is not vo.get("line"):
        vo = dict(vo, line=chosen)
    rep["pages"] = pg
    log(f"  whois: {len(vo['names'])} names + line {((vo.get('line') or {}).get('text') or '—')!r}")

    ph = photos.find(who, work, sub["aliases"], log=log)
    rep["photos"] = ph["picks"]

    build = work / "build"
    pspec = {"build": str(build), "name": who, "first": sub["first"], "joke": sub["joke"],
             "photos": [{"file": w["file"], "crop": w["crop"]} for w in ph["windows"]]}
    if not (build / "windows.json").exists():
        props.windows(pspec)
    if not (build / "wall.jpg").exists():
        props.wallpaper(build / "wall.jpg")
    if not (build / "search.json").exists():
        props.search_states(pspec)                             # one short browser run behind Frontier's gate

    tl = timeline.plan(vo)
    T = tl["T"]
    rep["timing"] = T
    spec = {"out": str(work / "picture.mp4"), "build": str(build), "timing": T, "seed": 7,
            "photos_s4": ph["dive"], "heads": heads[:4], "post": pg.get("post")}
    if not spec["post"]:                                       # no forum post: the last key-word headline holds
        spec["post"] = dict(heads[3], box="black")
    (work / "film_spec.json").write_text(json.dumps(spec, indent=1))
    film.render(spec, log=log)

    mu = music.pick(log)
    mx = {"video": spec["out"], "out": str(out), "dur": T["END"], "voice": tl["voice"], "sfx": timeline.sfx(T),
          "lufs": -14}
    if mu:
        mx["music"] = {"file": mu["file"], "start": mu["start"], "db": -17, "duck_db": -6, "fade_in": 0.01,
                       "fade_out": 0.35}
    (work / "mix.json").write_text(json.dumps(mx, indent=1))
    mix.run(mx)
    rep["music"] = mu
    rep["seconds"] = round(time.time() - t0, 1)
    (work / "report.json").write_text(json.dumps(rep, indent=1, default=str))
    log(f"  whois: done {out} ({T['END']:.1f} s film) in {rep['seconds']:.0f} s")
    return out


def main():
    a = sys.argv[1:]
    who = a[0]
    opt = lambda k, d="": a[a.index(k) + 1] if k in a else d   # noqa: E731
    work = Path(opt("--work", f"~/frontier_whois/{who.replace(' ', '_')}")).expanduser()
    mv = _engine("--no-claude" not in a)
    make(who, work, opt("--out") or None, about=opt("--about"), key=opt("--key"), lang=opt("--lang", "en"), mv=mv,
         stop_after=opt("--stop-after"))


if __name__ == "__main__":
    main()
