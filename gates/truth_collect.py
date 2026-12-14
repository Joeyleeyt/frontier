"""gates/truth_collect.py — every string the modules will draw, read from the job's plan files with the path it lives at,
its time, and what a failing string may cost (a blanked field, a dropped list element, the whole item); and the patcher
that writes the verdicts back. Used by gates/truth.py."""
import json
from pathlib import Path

# keys that are never drawn (search terms, timing, layout, ids) — docgfx/kits/maps/photofx/headlines/director shapes
NOT_TEXT = {
    "words", "query", "q", "q2", "need", "search", "url", "photo", "path", "tool", "kind", "style", "type", "cue",
    "end_cue", "at_s", "dur", "t", "t0", "t1", "accent", "stage", "paper", "highlight", "mutual", "action", "t_v5",
    "lat", "lon", "jfk", "lang", "claim", "names", "country", "city", "layout", "end_words", "shot", "icon", "subject",
    "things", "thing", "n", "_rows", "_w", "_t", "_end", "color", "colour", "id", "mode", "preset", "font", "align",
    "position", "pos", "reveal", "on", "offset", "screen", "t_in", "t_out", "src", "image", "video", "clip", "sfx",
    "media", "footage", "ground", "frame", "palette", "seed", "shutter", "duration", "skin", "side", "anchor", "camera",
    "band", "grade", "group", "point", "hero", "open", "open_at", "pull_at", "stamp_at", "split_at", "sub_at", "at",
    "logo", "cut", "bill", "stack", "prop", "board", "wall", "variant", "decimals", "tally_seed", "misregister", "trim",
    "cutout", "portrait", "zoom", "level", "via", "a3", "targets_frame", "draw_s", "hit", "stops", "brand", "beat",
    "sentence", "musts", "notes", "disclosure", "relight", "set", "fps", "sub_n", "scale", "pov", "layers", "look",
    "world", "structures", "transition", "power", "shows", "cast", "groups", "heading", "elev", "parts", "speed",
    "livery", "era", "fire", "funnels", "length", "h", "size", "glow", "drift", "density", "intensity", "angle",
    "cookie", "cookie_opts", "beam", "dust", "flicker", "practical", "y", "target", "count", "altitude", "radius",
    "query_hint", "source_hint", "mood", "role_hint", "kit", "variant_of", "label_pos", "pin", "route", "e", "s",
    "lead", "fn", "device", "slot", "word", "vo", "t_end", "off_f", "highlight_word", "dir", "hl"}
NUM_TEXT = {"value", "v", "year", "date", "time"}          # numbers drawn as they are
SOURCES = (     # (tool, file, how to find its items)
    ("label", "overlays.json", "list"), ("graphic", "motion/doc_scenes.json", "items"),
    ("map", "maps/moments.json", "list"), ("photo", "photofx/moments.json", "list"),
    ("page", "headlines/moments.json", "list"), ("3d", "threed/board_director.json", "board"),
    ("intro", "intro_plan.json", "intro"), ("chapter", "chapters.json", "list"))
DRAWN_ONLY = {"photo": {"text", "line", "caption", "title", "label", "quote"},
              "page": {"headline", "text", "outlet", "title", "quote", "byline"},
              "chapter": {"title"}}
CORE = {"dateline": {"date"}, "number": {"value", "unit", "prefix", "suffix"}, "quote": {"quote", "who"},
        "pull": {"text"}, "pivot": {"line"}, "question": {"line"}, "card": {"title", "line", "text"},
        "machine": {"name"}, "chart": {"unit"}, "timeline": set(), "place": {"place", "name", "line"},
        "step": {"line", "text"}, "social": {"text"}, "table": set()}
CORE_DEFAULT = {"line", "text", "quote", "value", "headline", "title", "name"}
MIN_ELEMS = {"bars": 2, "events": 2, "places": 1}
REPORT_ONLY = {"intro", "chapter"}         # narration / the script's own chapter heads: reported, never patched


def _rd(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def leaves(x, path=(), drawn=None):
    """[(path, text)] — every drawn string (and drawn number) under x"""
    out = []
    if isinstance(x, dict):
        for k, v in x.items():
            if k in NOT_TEXT or (drawn is not None and not path and k not in drawn):
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if k in NUM_TEXT:
                    out.append((path + (k,), str(v)))
                continue
            out += leaves(v, path + (k,), drawn)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                continue
            out += leaves(v, path + (i,), drawn)
    elif isinstance(x, str) and x.strip() and not x.startswith(("http://", "https://", "data:", "#", "/")):
        out.append((path, x.strip()))
    return out


def role(tool: str, kind: str, sub: tuple) -> tuple:
    """(what a failing string costs, the list element path when that is 'elem')"""
    if tool in REPORT_ONLY:
        return "report", None
    ints = [i for i, k in enumerate(sub) if isinstance(k, int)]
    if tool == "3d":
        return ("elem", sub[:ints[0] + 1]) if sub and sub[0] == "labels" and ints else ("blank", None)
    if ints:
        return "elem", sub[:ints[0] + 1]
    top = sub[0] if sub else ""
    if tool == "label":
        return ("core" if top == "text" else "opt"), None
    if tool == "map":
        return "opt", None
    core = CORE.get(kind, CORE_DEFAULT)
    return ("core" if top in core else "opt"), None


TEXT3D = {"text", "text2", "caption", "title", "label", "sub"}
DRAWN3D = ("archive.", "sign", "fx.", "detail.", "ship.", "card", "text", "label", "marker.")


def _items(tool: str, data, how: str):
    """[(root path, item)] of one plan file"""
    if how == "items":
        if isinstance(data, dict):
            return [(("items", i), it) for i, it in enumerate(data.get("items") or []) if isinstance(it, dict)]
        return [((i,), it) for i, it in enumerate(data or []) if isinstance(it, dict)]
    if how == "list":
        return [((i,), it) for i, it in enumerate(data or []) if isinstance(it, dict)]
    return []


def _time(it: dict, default=0.0):
    for k in ("at_s", "t", "at", "t0"):
        v = it.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return default


def collect(job: Path, clock=None, only=None) -> list:
    """every drawn string of the job's plan files as rows {id, tool, kind, file, root, sub, text, t, t1, role, elem,
    words, item}"""
    job, rows = Path(job), []

    def add(tool, kind, f, root, sub, text, t, t1, words, item, role_=None):
        r, elem = role_ or role(tool, kind, sub)
        rows.append({"id": f"t{len(rows) + 1}", "tool": tool, "kind": kind, "file": f, "root": tuple(root),
                     "sub": tuple(sub), "text": text, "t": round(t, 2), "t1": round(t1, 2), "role": r,
                     "elem": tuple(elem) if elem else None, "words": str(words or "")[:200], "item": item})

    for tool, f, how in (only or SOURCES):
        data = _rd(job / f)
        if data is None:
            continue
        if how == "board":
            tm = {}
            for k, m in enumerate(_rd(job / "threed" / "moments.json", []) or []):
                tm[m.get("id", k)] = (float(m.get("t0") or 0), float(m.get("t1") or 0), str(m.get("text") or ""))
            for i, m in enumerate(((data.get("board") or {}).get("moments")) or []):
                t0, t1, said = tm.get(m.get("id", i), tm.get(i, (0.0, 0.0, "")))
                for j, sc in enumerate(m.get("scenes") or []):
                    base = ("board", "moments", i, "scenes", j)
                    for k, lab in enumerate(sc.get("labels") or []):
                        for p, v in leaves(lab, (), TEXT3D):
                            add("3d", "label", f, base, ("labels", k) + p, v, t0, t1, said, lab)
                    for k, ob in enumerate(sc.get("objects") or []):
                        if str(ob.get("kind") or "").startswith(DRAWN3D):
                            keys = TEXT3D | ({"name"} if str(ob.get("kind")).startswith("ship.") else set()) \
                                | ({"time"} if "clock" in str(ob.get("kind")) else set())
                            for key in keys:
                                v = ob.get(key)
                                if isinstance(v, str) and v.strip():
                                    add("3d", str(ob.get("kind")), f, base, ("objects", k, key), v.strip(), t0, t1,
                                        said, ob, ("blank", None))
            continue
        if how == "intro":
            for i, sl in enumerate(data.get("slots") or []):
                if isinstance(sl, dict) and str(sl.get("text") or "").strip():
                    add("intro", str(sl.get("fn") or ""), f, ("slots", i), ("text",), str(sl["text"]).strip(),
                        float(sl.get("t") or 0), float(sl.get("t_end") or sl.get("t") or 0), sl.get("text"), sl)
            continue
        for root, it in _items(tool, data, how):
            kind = str(it.get("type") or it.get("style") or it.get("kind") or it.get("shot") or "")
            t = _time(it, None)
            if t is None:                       # a kit's own design: "at" = the words it starts on
                said = it.get("at") if isinstance(it.get("at"), str) else it.get("words")
                t = (clock.find(str(said)) if clock is not None and said else None) or 0.0
            t1 = t + float(it.get("dur") or (4.0 if tool == "label" else 5.5))
            tool_ = "kit" if tool == "graphic" and not isinstance(data, dict) else tool
            for sub, v in leaves(it, (), DRAWN_ONLY.get(tool)):
                add(tool_, kind, f, root, sub, v, t, t1, it.get("words") or it.get("text"), it)
    return rows


def _sortkey(p):
    return [(0, x, "") if isinstance(x, int) else (1, 0, str(x)) for x in p]


def _get(data, path):
    for k in path:
        data = data[k]
    return data


def _set(data, path, value):
    _get(data, path[:-1])[path[-1]] = value


def apply(job: Path, rows: list, backup_dir: Path = None) -> dict:
    """write the verdicts back: row["action"] in (keep, set, blank, drop_elem, drop_item); returns counts per file.
    The untouched original of each patched file goes to backup_dir first."""
    job, done = Path(job), {}
    by_file = {}
    for r in rows:
        if r.get("action") in ("set", "blank", "drop_elem", "drop_item") and r["role"] != "report":
            by_file.setdefault(r["file"], []).append(r)
    for f, rs in by_file.items():
        p = job / f
        data = _rd(p)
        if data is None:
            continue
        if backup_dir is not None:
            dst = Path(backup_dir) / f
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                dst.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        drops = set()
        for r in rs:
            full = r["root"] + r["sub"]
            try:
                if r["action"] == "set":
                    _set(data, full, r["new"])
                elif r["action"] == "blank":
                    _set(data, full, " " if r["tool"] == "3d" else "")
                elif r["action"] == "drop_elem":
                    drops.add(r["root"] + r["elem"])
                else:
                    drops.add(r["root"])
            except (KeyError, IndexError, TypeError):
                continue
        # a list element whose parent item is dropped goes with it; a container left too thin goes too
        for d in list(drops):
            lst_path, elem_key = d[:-1], (d[-2] if len(d) >= 2 else None)
            if elem_key in MIN_ELEMS:
                try:
                    lst = _get(data, lst_path)
                    left = sum(1 for k in range(len(lst)) if lst_path + (k,) not in drops)
                    if left < MIN_ELEMS[elem_key]:
                        drops.add(lst_path[:-1])
                except (KeyError, IndexError, TypeError):
                    pass
        for d in sorted(drops, key=_sortkey, reverse=True):
            if any(d[:n] in drops for n in range(1, len(d))):
                continue
            try:
                parent = _get(data, d[:-1])
                if isinstance(parent[d[-1]], dict) and "part" in parent[d[-1]] and len(d) <= 2:
                    parent[d[-1]] = {"part": parent[d[-1]]["part"], "type": "none"}   # a kit keeps one row per part
                else:
                    del parent[d[-1]]
            except (KeyError, IndexError, TypeError):
                pass
        tmp = p.with_suffix(p.suffix + ".truth.tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        done[f] = len(rs)
    return done
