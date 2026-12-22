#!/usr/bin/env python3
"""MERIDIAN director: narration (word clock) -> map runs, each a scene spec the engine renders.

One Claude call per part of narration (<= PART_S seconds) chooses WHAT to show and WHEN (word indices, place names,
device kinds, texts). Python decides WHERE: it resolves every place (maps.resolve over Natural Earth), frames the camera
so everything a beat needs is on screen, times each beat on its word (with the reference's lead), lays elements out,
clears them when the camera moves on, caps how many are on screen, fetches photos (free licences only) and emoji, and
writes one scene spec per run.

  python3 director.py dryrun words.json "Title" out_dir [--model M] [--parts 1]
      words.json = [{"w": "word", "s": t0, "e": t1}, ...]  ->  out_dir/plan.json + out_dir/run_XX.json
"""
import argparse, hashlib, json, math, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(FRONTIER))

W, H = 1920, 1080
PART_S = 150.0
MODEL = "claude-opus-5-6"

# ── colour roles (STYLE_BIBLE §colour; measured on the reference) ─────────────────────────────────────────────────────
ROLES = {
    "red": {"color": "#e0281e", "chip": "#d42a1f"},        # the story's country, always red
    "green": {"color": "#2ed14f", "chip": "#25c94a"},      # the neighbour / the good side
    "blue": {"color": "#2f7cff", "chip": "#2a6be0"},
    "purple": {"color": "#8a3cff", "chip": "#7a34e6"},
    "teal": {"color": "#2fd6c0", "chip": "#20b8a5"},
    "yellow": {"color": "#f2c21a", "chip": "#d9a514"},
    "orange": {"color": "#ff8a1a", "chip": "#e87a12"},
    "white": {"color": "#f4f4f4", "chip": "#ffffff"},
}
ROUTE_COLORS = {"yellow": "#ffd21f", "white": "#ffffff", "orange": "#ff9c1a", "blue": "#3aa0ff", "red": "#ff2a2a",
                "green": "#39e85a", "purple": "#b45cff", "teal": "#43f0c8"}

# ── timing craft (measured: learned/STYLE_BIBLE.md §timing) ──────────────────────────────────────────────────────────
LEAD = {"fill": 0.10, "label": 0.05, "chip": 0.8, "ring": 0.10, "route": 0.15, "icons": 0.05, "emoji": 0.05,
        "photo": 0.20, "counter": 0.35, "caption": 0.05, "xout": 0.0, "progress": 0.30, "compare": 0.30, "frame": 0.45,
        "dim": 0.2, "highlight": 0.1}
MAX_OVERLAYS = 4          # non-fill elements on screen at once
MIN_RUN_S = 3.0

PROMPT = r"""You are the director of MERIDIAN, a map-animation style for geography explainer videos: a dark satellite
world map (near-black ocean, real satellite land) where the story's country glows red with a bright outline, other
countries light up in neon green, blue, purple, teal, yellow or orange, chunky white CAPS labels curve along the
geography, coloured chips name places, round icons pop onto the map, real photos pop up with a white border and a
leader line to the place they show, routes draw themselves on, numbers count up on the spoken word, and a second map
can slide in as a split panel to compare. The camera flies from the world to the country and eases from place to place,
always drifting a little, never still.

You get the narration as numbered words with times. Decide where a MAP is on screen (runs) and what happens on it
(beats), each beat on the exact word it illustrates. Between runs the video shows real footage, so a run should cover
the sentences where geography, distances, routes, borders, numbers or places are the point; leave pure people/scenery
moments to footage. Aim for maps on about {MAP_SHARE}% of the narration, runs of 6-40 s, at least 4 s of footage
between two runs.

RULES (from the reference, keep them):
- Something new appears every 1.5-3 s while a map is on screen, always ON the word it illustrates (the word index of
  the noun/number, not the start of the sentence).
- The story's subject country is "red" for the whole video. Pick other colours by role and keep them consistent: the
  neighbour or good side "green", a second neighbour "blue", an empire/foreign power "purple" or "yellow", water/trade
  "teal" or "orange".
- First beat of a run: "frame" the place the sentence is about (fly from far away for the first run of the video).
  Then fill/label it. Re-"frame" only when the story moves to a place that is off screen or much smaller/bigger.
- Text on the map is SHORT: 1-4 words, CAPS, facts not narration ("ONLY ISTHMIC COUNTRY", "4,300 KM", "1903").
  Numbers the voice says go on screen as "counter" (counting up) or as a label.
- Use the whole toolbox, but each beat must mean something: routes for journeys/railways/canals/trade/migration,
  icons for people/ships/money/disease/goods, emoji for a reaction (thinking face, money bag, skull), photos for what a
  place looks like, "compare" to put a second place beside the first, "xout" to cross out something that failed,
  "progress" for a percentage, "ring" to point at something small at world scale, "dim" to focus.
- Never more than 4 labels/icons/photos on screen; a re-frame clears the previous labels, icons and photos.
- Chapters: when the narration starts a new numbered fact/chapter, give it a "chapter" card (3 s, its own words).
- Every number on screen must be one the narration says (or the same figure restated: "four thousand two hundred
  and seventy" -> 4,270). Never invent a more precise figure ("almost a quarter" is NOT 24 %: show "1/4" or "~25 %").

OUTPUT: one JSON object, nothing else:
{
 "subject": "<country name>",
 "roles": {"<place>": "<colour>", ...},
 "chapters": [{"w": <word index>, "text": "<CHAPTER TITLE, <= 6 words>"}],
 "runs": [
  {"from": <first word index>, "to": <last word index>,
   "beats": [ <beat>, ... ]}
 ]
}
Beat kinds (fields in [] are optional):
 {"w": i, "do": "frame", "places": ["Chile", "Argentina"], ["how": "fly"|"ease"|"cut"], ["tight": true]}
 {"w": i, "do": "fill", "place": "Chile", "color": "red", ["chip": "CHILE"], ["outline_only": true]}
 {"w": i, "do": "label", "text": "ONLY ISTHMIC COUNTRY", "place": "Panama", ["style": "curve"|"straight"|"around"|"ocean"], ["size": "xl"|"l"|"m"]}
      ("ocean" = a sea or ocean name in the water, two lines: "PACIFIC OCEAN" -> PACIFIC / OCEAN)
 {"w": i, "do": "chip", "text": "COLOMBIA", "place": "Colombia", ["color": "green"], ["kind": "box"|"pin"]}
 {"w": i, "do": "caption", "text": "NO INDEPENDENCE FOR YOU!"}        (black on a white box, bottom of the screen)
 {"w": i, "do": "ring", "place": "Panama", ["color": "red"]}
 {"w": i, "do": "route", "from": "Colón", "to": "Panama City", ["via": ["..."]], ["style": "solid"|"dash"|"dot"|"flow"], ["color": "yellow"], ["label": "47 MILES"], ["arc": true]}
 {"w": i, "do": "icons", "icon": "<font-awesome name>", ("places": ["...", "..."] | "within": "Panama", "n": 8), ["style": "white"|"black"|"red"|"green"]}
 {"w": i, "do": "swarm", "icon": "plane"|"ship", "n": 6}     (white pictograms flying in from the edges: tourism, trade, migration)
 {"w": i, "do": "stream", "from": ["<place>", ...], "to": "<place>", "icon": "coins"|"ship"|"person"|"box"|..., ["for": 6]}
      (a lane of round icon bubbles flowing from one place to another for ~6 s: goods shipped, people moving, money flowing)
 {"w": i, "do": "emoji", "name": "thinking face"|"money bag"|"skull"|"fire"|"party popper"|..., "place": "..."}
 {"w": i, "do": "photo", "query": "<what the photo shows, e.g. 'Atacama Desert landscape'>", ["wiki": "<English Wikipedia article of a specific landmark / historic event>"], "place": "<what the leader line points at>", ["caption": "BARU VOLCANO"]}
 {"w": i, "do": "counter", "to": 8200, ["prefix": "$"], ["suffix": " SHIPS"], ["decimals": 1], ["place": "..."], ["box": "none"|"green"|"red"|"caption"]}
 {"w": i, "do": "progress", "value": 20, ["icon": "tent"], ["place": "..."]}
 {"w": i, "do": "measure", "place": {"name": "Ojos del Salado", "lon": -68.54, "lat": -27.11}, "text": "6,893 M", ["sub": "(22,615 FT)"], ["photo": "<what the photo shows>"]}
      (a height or a depth: a photo of the place slides in beside the map and a dashed yellow line measures it)
 {"w": i, "do": "xout", "target": <index of an earlier beat in this run (0-based)>}
 {"w": i, "do": "dim", "keep": ["Panama"]}
 {"w": i, "do": "compare", "place": "<second place>", ["color": "purple"], ["label": "3,011 MILES"], ["side": "right"]}
 {"w": i, "do": "truesize", "place": "Chile", "to": {"name": "North Cape", "lon": 25.8, "lat": 71.1}}   (the country's true-size
      outline lifts off and slides onto another part of the world, its top landing on "to"; use it for "drop X onto Y",
      "X is as long as...", size comparisons; the camera frames both ends by itself)
Font Awesome icon names you may use: person, users, person-walking, ship, sailboat, anchor, plane, train, truck, car,
road, money-bill, coins, sack-dollar, dollar-sign, crown, landmark, building, city, house, industry, oil-well, hammer,
virus, skull, skull-crossbones, handshake, file-contract, gavel, scale-balanced, map, globe, mountain, volcano, water,
droplet, tree, fish, cow, wheat-awn, sun, cloud-rain, fire, bomb, flag, tent, hospital, graduation-cap, passport,
briefcase, box, clock, calendar, chart-line, percent, ban, check, xmark, umbrella-beach, person-hiking, helicopter.
Places: real names. Countries, states/provinces, big cities, seas, oceans and continents can be plain strings. EVERY
other place (an island, cape, mine, mountain, volcano, canal, lake, small town, border point, building) MUST be an
object with your best coordinates: {"name": "Easter Island", "lon": -109.35, "lat": -27.12} — a plain string for those
gets dropped.
{CHAPTERS}

TITLE: {TITLE}
NARRATION ({N} words, {DUR:.0f} s; index:word@time):
{WORDS}
"""


def log(*a):
    print("[meridian.director]", *a, file=sys.stderr, flush=True)


# ── Mercator camera helpers (same maths as engine/camera.js) ─────────────────────────────────────────────────────────
def mx(lon):
    return (lon + 180.0) / 360.0


def my(lat):
    lat = max(-85.05112878, min(85.05112878, lat))
    s = math.sin(math.radians(lat))
    return 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)


def lat_of(y):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y))))


def frame_bbox(bbox, pad=1.35, margin=(140, 120, 140, 170), zmax=11.5, zmin=2.92):
    """camera {lon, lat, zoom} that shows bbox [lon0,lat0,lon1,lat1] inside the screen minus margins (l,t,r,b px)"""
    lon0, lat0, lon1, lat1 = bbox
    if lon1 < lon0:
        lon1 += 360
    x0, x1 = mx(lon0), mx(lon1)
    y0, y1 = my(lat1), my(lat0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    aw, ah = W - margin[0] - margin[2], H - margin[1] - margin[3]
    bw, bh = max(1e-9, (x1 - x0) * pad), max(1e-9, (y1 - y0) * pad)
    z = math.log2(min(aw / (bw * 256), ah / (bh * 256)))
    z = max(zmin, min(zmax, z))
    # centre the box in the margin-reduced area: shift the camera so the box centre sits at the area's centre
    ox = (margin[0] - margin[2]) / 2
    oy = (margin[1] - margin[3]) / 2
    k = 256 * 2 ** z
    lon = (cx - ox / k) * 360 - 180
    lat = lat_of(cy - oy / k)
    return {"lon": round(((lon + 180) % 360) - 180, 4), "lat": round(lat, 4), "zoom": round(z, 3)}


def keep_north(cam, box, floor=-61.0):
    """slide the camera north (zooming in if needed) so the screen's bottom edge stays above `floor` latitude"""
    if box and box[1] < floor + 2:
        return cam
    k = 256 * 2 ** cam["zoom"]
    bottom = lat_of(my(cam["lat"]) + (H / 2) / k)
    if bottom >= floor:
        return cam
    cy = my(floor) - (H / 2) / k                         # centre y that puts the bottom edge on the floor
    top_needed = my(box[3]) if box else cy
    if top_needed < cy - (H / 2) / k + 60 / k:           # the box would lose its top: zoom in a little instead
        z = cam["zoom"] + 0.25
        return keep_north({**cam, "zoom": round(z, 3)}, box, floor)
    return {**cam, "lat": round(lat_of(cy), 4)}


def project(cam, lon, lat):
    k = 256 * 2 ** cam["zoom"]
    dx = mx(lon) - mx(cam["lon"])
    if dx > 0.5:
        dx -= 1
    elif dx < -0.5:
        dx += 1
    return W / 2 + dx * k, H / 2 + (my(lat) - my(cam["lat"])) * k


def unproject(cam, x, y):
    k = 256 * 2 ** cam["zoom"]
    lon = (mx(cam["lon"]) + (x - W / 2) / k) * 360 - 180
    return [round(((lon + 180) % 360) - 180, 4), round(lat_of(my(cam["lat"]) + (y - H / 2) / k), 4)]


def on_screen(cam, lon, lat, m=40):
    x, y = project(cam, lon, lat)
    return m <= x <= W - m and m <= y <= H - m


def screen_dist(a, b):
    """how far apart two framings are, in screens at the wider of the two"""
    z = min(a["zoom"], b["zoom"])
    k = 256 * 2 ** z
    dx = (mx(a["lon"]) - mx(b["lon"]))
    dx = (dx + 0.5) % 1 - 0.5
    return math.hypot(dx * k / W, (my(a["lat"]) - my(b["lat"])) * k / H)


# ── places ────────────────────────────────────────────────────────────────────────────────────────────────────────────
_PLACES = {}


def place(p):
    """name or {name, lon, lat, type, country} -> resolved target dict (maps.resolve) or None"""
    import maps
    key = json.dumps(p, sort_keys=True) if isinstance(p, dict) else str(p)
    if key in _PLACES:
        return _PLACES[key]
    q = p if isinstance(p, dict) else {"name": str(p)}
    try:
        r = maps.resolve(q)
    except Exception as e:                                       # noqa: BLE001
        log(f"place {p!r}: {e}")
        r = None
    if r and r.get("level") == "group":
        r = dict(r)
    _PLACES[key] = r
    return r


def feature_ids(t):
    """engine feature ids for a resolved target (groups expand to their members)"""
    if not t:
        return []
    if t.get("level") in ("group",) or t.get("group"):
        return list(t.get("ids") or [])
    if t.get("level") in ("country", "countries"):
        return [t.get("a3") or t.get("id")]
    if t.get("level") in ("admin1", "water", "region"):
        return [t["id"]]
    return []


def anchor(t):
    if not t:
        return None
    if t.get("label"):
        return [float(t["label"][0]), float(t["label"][1])]
    if t.get("frame") and t["frame"][2] < t["frame"][0]:          # antimeridian
        f = t["frame"]
        lon = (f[0] + f[2] + 360) / 2
        return [((lon + 180) % 360) - 180, (f[1] + f[3]) / 2]
    if t.get("lon") is not None:
        return [float(t["lon"]), float(t["lat"])]
    f = t.get("frame")
    return [(f[0] + f[2]) / 2, (f[1] + f[3]) / 2] if f else None


def bbox_of(t):
    if not t:
        return None
    f = t.get("frame")
    if f:
        f = list(f)
        if f[2] < f[0]:                              # crosses the antimeridian
            f[2] += 360
        return f
    a = anchor(t)
    return [a[0] - 1.5, a[1] - 1.0, a[0] + 1.5, a[1] + 1.0] if a else None


def is_big(t):
    """oceans, seas, continents, mountain ranges: labelled where they show, never framed"""
    if not t:
        return False
    if t.get("level") == "water" or t.get("group") and t.get("obj") == "water":
        return True
    f = bbox_of(t)
    return bool(f and (f[2] - f[0] > 50 or f[3] - f[1] > 45) and t.get("level") != "country")


def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


# ── LLM ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _json_of(raw: str) -> dict:
    s = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("no JSON object in the reply")
    return json.loads(s[i:j + 1])


def ask(engine, prompt, model=MODEL, max_tokens=32000, tries=3):
    last = None
    for k in range(tries):
        try:
            raw = engine.claude(prompt, model, max_tokens=max_tokens)
            return _json_of(raw)
        except Exception as e:                                   # noqa: BLE001
            last = e
            log(f"director call {k + 1} failed: {str(e)[:200]}")
            time.sleep(3 * (k + 1))
    raise RuntimeError(f"director: no plan ({last})")


def words_block(words, i0=0):
    return " ".join(f"{i0 + i}:{w['w']}@{w['s']:.2f}" for i, w in enumerate(words))


# ── photos / emoji ───────────────────────────────────────────────────────────────────────────────────────────────────
_NOT_PHOTO = re.compile(r"map|satellite|locator|location|relief|topograph|nasa|landsat|sentinel|diagram|flag|coat_of_arms|"
                        r"\.svg|chart|graph|logo|seal|emblem|montage|collage", re.I)


def _pexels_photo(query, dest: Path):
    import os, requests
    key = os.environ.get("PEXELS_API_KEY", "")
    if not key:
        return None, None
    try:
        r = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": key}, timeout=30,
                         params={"query": query, "orientation": "landscape", "per_page": 10, "size": "large"})
        if r.status_code != 200:
            return None, None
        photos = r.json().get("photos") or []
    except Exception:                                            # noqa: BLE001
        return None, None
    words = [w for w in re.findall(r"[a-z]{4,}", query.lower()) if w not in ("landscape", "photo", "aerial", "view")]
    def rel(p):
        alt = (p.get("alt") or "").lower()
        return sum(1 for w in words if w in alt)
    photos.sort(key=lambda p: -rel(p))
    for p in photos:
        if words and rel(p) == 0:
            continue
        url = (p.get("src") or {}).get("large2x") or (p.get("src") or {}).get("large")
        if not url:
            continue
        try:
            b = requests.get(url, timeout=60).content
            dest.write_bytes(b)
            return dest, {"source": "Pexels", "photographer": p.get("photographer", ""), "url": p.get("url", ""),
                          "license": "Pexels License"}
        except Exception:                                        # noqa: BLE001
            continue
    return None, None


def fetch_photo(title, folder: Path, query=None):
    """a real photograph: the Wikipedia lead image when it is a free-licence PHOTO (not a map/satellite/diagram),
    else a Pexels photo for the query (free licence, commercial use)"""
    folder.mkdir(parents=True, exist_ok=True)
    key_s = title or query or "photo"
    slug = re.sub(r"[^a-z0-9]+", "_", key_s.lower()).strip("_")[:60] or "photo"
    dest = folder / f"{slug}.jpg"
    meta = folder / f"{slug}.json"
    if dest.exists() and meta.exists():
        return dest, json.loads(meta.read_text())
    p, credit = None, None
    if title:
        try:
            import vox
            p, credit = vox.wiki_photo(title, dest, log=lambda *a: None)
        except Exception as e:                                   # noqa: BLE001
            log(f"photo {title!r}: {e}")
            p, credit = None, None
        if p and credit and _NOT_PHOTO.search(credit.get("file", "")):
            log(f"photo {title!r}: Wikipedia's lead is not a photograph ({credit.get('file')}) - trying Pexels")
            p, credit = None, None
    if not p:
        p, credit = _pexels_photo(query or title, dest)
    if p:
        meta.write_text(json.dumps(credit or {}))
        return p, credit
    return None, None


EMOJI = {  # Microsoft Fluent Emoji (MIT): folder name in the repo
    "thinking face": "Thinking face", "money bag": "Money bag", "skull": "Skull", "fire": "Fire",
    "party popper": "Party popper", "face screaming in fear": "Face screaming in fear", "crying face": "Crying face",
    "grinning face": "Grinning face", "smiling face with sunglasses": "Smiling face with sunglasses",
    "pile of poo": "Pile of poo", "warning": "Warning", "check mark button": "Check mark button",
    "cross mark": "Cross mark", "rocket": "Rocket", "crown": "Crown", "gem stone": "Gem stone", "ship": "Ship",
    "world map": "World map", "mountain": "Mountain", "volcano": "Volcano", "palm tree": "Palm tree",
    "red question mark": "Red question mark", "exploding head": "Exploding head", "face with monocle": "Face with monocle",
    "dollar banknote": "Dollar banknote", "hundred points": "Hundred points", "flexed biceps": "Flexed biceps",
    "handshake": "Handshake", "airplane": "Airplane", "locomotive": "Locomotive", "anchor": "Anchor",
}


def fetch_emoji(name, folder: Path):
    import urllib.parse, urllib.request
    key = str(name).lower().strip()
    fold = EMOJI.get(key) or key.capitalize()
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (re.sub(r"[^a-z0-9]+", "_", key) + ".png")
    if dest.exists():
        return dest
    fn = fold.lower().replace(" ", "_") + "_3d.png"
    url = ("https://raw.githubusercontent.com/microsoft/fluentui-emoji/main/assets/"
           + urllib.parse.quote(fold) + "/3D/" + urllib.parse.quote(fn))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Frontier MERIDIAN"})
        b = urllib.request.urlopen(req, timeout=30).read()
        dest.write_bytes(b)
        return dest
    except Exception as e:                                       # noqa: BLE001
        log(f"emoji {name!r}: {e}")
        return None


# ── compile: raw plan -> scene specs ─────────────────────────────────────────────────────────────────────────────────
def _w(words, i):
    i = max(0, min(len(words) - 1, int(i)))
    return words[i]


def _sample_within(t, n, seed=1, min_km=None):
    """n points inside a target's polygons (rejection sampling over its rings), spread out"""
    import random
    import scene as SC
    ids = feature_ids(t)
    rings = []
    for fid in ids:
        try:
            rings += SC.feature(fid, 7)["rings"]
        except KeyError:
            pass
    bb = bbox_of(t)
    if not rings or not bb:
        a = anchor(t)
        return [a] * n if a else []

    def inside(lon, lat):
        c = False
        for r in rings:
            j = len(r) - 1
            for i in range(len(r)):
                xi, yi = r[i]; xj, yj = r[j]
                if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
                    c = not c
                j = i
        return c
    rnd = random.Random(seed)
    span = max(bb[2] - bb[0], bb[3] - bb[1])
    min_d = min_km or span / (n ** 0.5) * 0.45
    pts, tries = [], 0
    while len(pts) < n and tries < 4000:
        tries += 1
        lon, lat = rnd.uniform(bb[0], bb[2]), rnd.uniform(bb[1], bb[3])
        if inside(lon, lat) and all(math.hypot(lon - p[0], lat - p[1]) > min_d for p in pts):
            pts.append([round(lon, 4), round(lat, 4)])
        if tries % 800 == 0:
            min_d *= 0.75
    return pts


ROLL0 = [0.0, -3.0, 2.5, -4.0, 3.5]


def compile_run(run, words, plan, job_dir: Path, idx: int, roles_map: dict):
    """one raw run -> scene spec (times relative to the run start) + its placement in the video"""
    beats_raw = sorted(run.get("beats") or [], key=lambda b: b.get("w", 0))
    if not beats_raw:
        return None
    w0 = max(0, int(run.get("from", beats_raw[0].get("w", 0))))
    w1 = min(len(words) - 1, int(run.get("to", beats_raw[-1].get("w", w0))))
    t_start = max(0.0, _w(words, w0)["s"] - 0.35)
    t_end = _w(words, w1)["e"] + 0.45
    if t_end - t_start < MIN_RUN_S:
        return None
    dur = round(t_end - t_start, 3)

    def at(i, kind):
        return round(max(0.0, _w(words, i)["s"] - LEAD.get(kind, 0.05) - t_start), 3)

    subject = place(plan.get("subject")) if plan.get("subject") else None
    spec = {"duration": dur, "fps": 30, "seed": 7 + idx, "imagery": "esri", "look": "dark", "images": {},
            "custom_features": {}, "camera": {"start": None, "moves": []}, "beats": [], "post": {"vignette": {"amount": 0.32}}}
    photos_dir, emoji_dir = job_dir / "photos", job_dir / "emoji"

    # ---- camera: frames from "frame" beats, widened to fit what the following beats need -----------------------------
    frames = [b for b in beats_raw if b.get("do") == "frame"]
    if not frames or frames[0].get("w", w0) > beats_raw[0].get("w", w0):
        first_places = [b.get("place") for b in beats_raw if b.get("place")][:1] or ([plan.get("subject")] if plan.get("subject") else [])
        frames.insert(0, {"w": w0, "do": "frame", "places": first_places, "how": "cut"})
    # a "truesize" moves the camera itself: it ends the camera segment before it
    bounds = sorted({b.get("w", 0) for b in beats_raw if b.get("do") == "truesize"})
    segs = []
    for k, fb in enumerate(frames):
        nxt = frames[k + 1]["w"] if k + 1 < len(frames) else w1 + 1
        nxt = min([nxt] + [x for x in bounds if x > fb["w"]])
        base = [place(p) for p in (fb.get("places") or [])]
        base = [t for t in base if t]
        if not base and subject:
            base = [subject]
        small = [t for t in base if not is_big(t)]
        box = union([bbox_of(t) for t in (small or base)])
        if not box:
            box = bbox_of(subject) or [-30, -40, 60, 60]
        # points the segment's beats need (chips, badges, route ends, photos' places) widen the frame only when they
        # would be off screen; a filled country may run off the edge (the reference zooms in past its borders)
        pts = []
        for b in beats_raw:
            if not (fb["w"] <= b.get("w", 0) < nxt) or b.get("do") in ("frame", "compare", "caption", "counter", "chapter",
                                                                         "fill", "dim", "truesize", "label"):
                continue
            for key in ("place", "from", "to", "within"):
                if b.get(key):
                    tt = place(b[key])
                    if tt and not is_big(tt):
                        pts.append(anchor(tt))
            for pp in (b.get("places") or []) + (b.get("via") or []):
                tt = place(pp)
                if tt and not is_big(tt):
                    pts.append(anchor(tt))
        pts = [q for q in pts if q]
        if pts:
            box = union([box] + [[q[0] - 0.4, q[1] - 0.3, q[0] + 0.4, q[1] + 0.3] for q in pts])
        # tiny targets (a city) get a regional framing, not a street view
        w_deg = box[2] - box[0]
        if w_deg < 2.5:
            c = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
            box = [c[0] - 2.5, c[1] - 1.6, c[0] + 2.5, c[1] + 1.6]
        cam = frame_bbox(box, pad=1.15 if fb.get("tight") else 1.35)
        cam = keep_north(cam, box)
        segs.append({"w": fb["w"], "cam": cam, "how": fb.get("how"), "until_w": nxt})

    # first camera: the very first run of the video flies in from the world
    first = segs[0]
    if idx == 0 and (first.get("how") in (None, "fly")):
        spec["camera"]["start"] = {"lon": round(first["cam"]["lon"] * 0.35, 3), "lat": 28.0, "zoom": 2.95}
        spec["camera"]["moves"].append({"t": 0.15, "type": "fly", "dur": 2.6, **first["cam"], "ease": "dive"})
        spec["camera"]["moves"].append({"t": 2.75, "type": "drift", "dz_per_s": 0.03})
    else:
        spec["camera"]["start"] = dict(first["cam"], zoom=round(first["cam"]["zoom"] - 0.35, 3), rot=0.0)
        first_room = (at(segs[1]["w"], "frame") if len(segs) > 1 else dur)
        spec["camera"]["moves"].append({"t": 0.0, "type": "ease", "dur": round(min(7.0, max(1.6, first_room * 0.95)), 2),
                                        **first["cam"], "rot": 0.0})
    clear_at = []                                 # times the camera moves on (labels/icons/photos clear there)
    prev = first["cam"]
    ROLLS = [-4.5, 3.5, -6.0, 5.0, -2.5, 7.0, -5.5, 2.0]
    seg_t = [at(sg["w"], "frame") for sg in segs[1:]] + [dur]
    for k, sg in enumerate(segs[1:]):
        # the cold open banks like a 3D camera (seg0: rolls -6.5..+20 deg); later runs stay level (seg1: pure zoom+pan)
        sg["cam"]["rot"] = ROLLS[k % len(ROLLS)] if idx == 0 else 0.0
        t0 = at(sg["w"], "frame")
        d = screen_dist(prev, sg["cam"])
        dz = abs(sg["cam"]["zoom"] - prev["zoom"])
        how = sg.get("how") or ("fly" if (dz > 2.2 or d > 1.6) else "ease")
        room = seg_t[k + 1] - t0                                 # time until the next leg (or the end of the run)
        mdur = min(7.0, max(2.2 if how == "fly" else 1.6, room * 0.92))
        if how == "cut":
            spec["camera"]["moves"].append({"t": t0, "type": "cut", **sg["cam"]})
            mdur = 0
        else:
            spec["camera"]["moves"].append({"t": t0, "type": how, "dur": round(mdur, 2), **sg["cam"],
                                            "ease": "dive" if how == "fly" else "cam"})
        if room > mdur + 0.4:                                    # a leg that ends early keeps drifting until the next
            spec["camera"]["moves"].append({"t": round(t0 + mdur + 0.02, 3), "type": "drift", "dz_per_s": 0.03})
        clear_at.append(t0)
        prev = sg["cam"]

    ghost_cams = []                                # (t, framing) the camera takes after a truesize move

    def cam_at(t):
        cur, cur_t = segs[0]["cam"], -1.0
        for sg, ct in zip(segs[1:], clear_at):
            if t >= ct:
                cur, cur_t = sg["cam"], ct
        for gt, gc in ghost_cams:
            if t >= gt - 0.2 and gt > cur_t:
                cur = gc
        return cur

    def clear_after(t):
        for ct in clear_at:
            if ct > t + 0.2:
                return round(ct + 0.1, 3)
        return None

    # ---- layout: screen boxes of everything placed, so nothing lands on anything else -------------------------------
    placed = []                                    # [t0, t1, x0, y0, x1, y1]

    def box_at(cx, cy, w, h):
        return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]

    def cost(bx, t0, t1, avoid=()):
        c = 0.0
        sx0, sy0, sx1, sy1 = 50, 50, W - 50, H - 60
        c += max(0, sx0 - bx[0]) + max(0, bx[2] - sx1) + max(0, sy0 - bx[1]) + max(0, bx[3] - sy1)   # off the safe area
        for p0, p1, *pb in placed:
            if p1 is not None and p1 <= t0 or p0 >= (t1 if t1 is not None else 1e9):
                continue
            ix = max(0, min(bx[2], pb[2]) - max(bx[0], pb[0])); iy = max(0, min(bx[3], pb[3]) - max(bx[1], pb[1]))
            c += ix * iy / 400.0
        for ab in avoid:
            ix = max(0, min(bx[2], ab[2]) - max(bx[0], ab[0])); iy = max(0, min(bx[3], ab[3]) - max(bx[1], ab[1]))
            c += ix * iy / 1600.0
        return c

    def place_box(cands, w, h, t0, t1, avoid=()):
        best = None
        for i, (cx, cy) in enumerate(cands):
            bx = box_at(cx, cy, w, h)
            c = cost(bx, t0, t1, avoid) + i * 0.5          # earlier candidates are preferred a little
            if best is None or c < best[0]:
                best = (c, cx, cy, bx)
        placed.append([t0, t1] + best[3])
        return best[1], best[2]

    def screen_box(cam, tg):
        bb = bbox_of(tg)
        if not bb:
            return None
        xs, ys = [], []
        for lo, la in ((bb[0], bb[1]), (bb[2], bb[3]), (bb[0], bb[3]), (bb[2], bb[1])):
            x, y = project(cam, lo, la); xs.append(x); ys.append(y)
        return [min(xs), min(ys), max(xs), max(ys)]

    def text_w(txt, size):
        return 0.82 * size * len(txt) + 14            # Montserrat Black caps run ~0.8 em wide

    def place_near(cam, tg, w, h, t0, t1, keep_off_subject=True):
        sb = screen_box(cam, tg) if tg and not is_big(tg) else None
        subj = screen_box(cam, subject) if (keep_off_subject and subject) else None
        cands = []
        if sb:
            cx_, cy_ = (sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2
            cands += [(sb[2] + w / 2 + 40, cy_), (sb[0] - w / 2 - 40, cy_), (cx_, sb[3] + h / 2 + 30), (cx_, sb[1] - h / 2 - 30)]
        cands += [(W * 0.74, H * 0.42), (W * 0.26, H * 0.42), (W * 0.5, H * 0.8), (W * 0.5, H * 0.2), (W * 0.76, H * 0.75), (W * 0.24, H * 0.75)]
        avoid = [b_ for b_ in (sb, subj) if b_]
        return place_box(cands, w, h, t0, t1, avoid)

    # ---- beats -----------------------------------------------------------------------------------------------------
    out = []
    # the story's country stays red from run to run (the reference never un-lights it)
    if plan.get("_subject_lit") and subject:
        ids0 = feature_ids(subject)
        a0 = anchor(subject)
        if ids0 and a0:
            out.append({"t": 0.0, "device": "fill", "target": ids0 if len(ids0) > 1 else ids0[0], "look": "red",
                        "outline": {"draw": 0.0}, "in": 0.0})
    overlays = []                                  # (t, until) of non-fill elements, to cap simultaneous ones
    filled = set()

    def role(name, default="green"):
        c = (name or "").lower()
        return c if c in ROLES else default

    for bi, b in enumerate(beats_raw):
        kind = b.get("do")
        if kind == "frame":
            continue
        t = at(b.get("w", w0), kind)
        if t > dur - 0.4:
            continue
        until = None if kind in ("fill", "dim") else clear_after(t)
        tgt = place(b["place"]) if b.get("place") else None
        cam = cam_at(t)
        if kind == "fill":
            if not tgt:
                continue
            ids = feature_ids(tgt)
            if not ids:
                continue
            col = role(b.get("color") or roles_map.get(tgt.get("name", ""), "green"), "green")
            if tgt is subject or (subject and tgt.get("a3") == subject.get("a3") and tgt.get("level") == subject.get("level")):
                col = "red"
            for fid in ids:
                if fid in filled:
                    continue
                filled.add(fid)
            if col == "red" and any(o.get("device") == "fill" and o.get("look") == "red" and
                                    (o.get("target") == ids or o.get("target") == ids[0]) for o in out):
                continue                                    # already lit (carried over from the run before)
            beat = {"t": t, "device": "fill", "target": ids if len(ids) > 1 else ids[0], "look": col, "role": col}
            if col == "red":
                plan["_subject_lit"] = True
            if col == "red" and not any(o.get("device") == "fill" and o.get("look") == "red" for o in out):
                beat["sweep"] = 1.4                     # the first time the subject lights up, a light runs round its border
            if b.get("outline_only"):
                beat["outline_only"] = True
            out.append(beat)
            if b.get("chip"):
                a = anchor(tgt)
                if a and on_screen(cam, *a, m=120):
                    cu = clear_after(t)
                    out.append({"t": round(t + 0.25, 3), "device": "chip", "text": b["chip"], "at": a, "bg": ROLES[col]["chip"],
                                "until": cu, "rot": -3})
                    overlays.append((t + 0.25, cu))
        elif kind in ("label",):
            a = anchor(tgt) if tgt else anchor(subject)
            if not a:
                continue
            style = b.get("style") or ("ocean" if tgt and tgt.get("level") == "water" else "curve")
            size = {"xl": 92, "l": 70, "m": 50}.get(b.get("size") or ("xl" if style == "ocean" else "l"), 70)
            txt = b.get("text", "")
            beat = {"t": t, "device": "label", "text": txt, "size": size, "anim": "write", "in": round(len(txt) / 39 + 0.4, 2),
                    "until": until}
            if style == "ocean":
                wds = txt.split()
                if len(wds) >= 2:
                    beat["text"] = " ".join(wds[:-1]) + "\n" + wds[-1]
                beat.update({"anim": "ocean", "in": 0.9, "size": 104, "shadow": None})
            if style == "around":
                bb = bbox_of(tgt)
                x0, y0 = project(cam, bb[0], bb[3]); x1, y1 = project(cam, bb[2], bb[1])
                r = max(60, min(260, max(abs(x1 - x0), abs(y1 - y0)) * 0.55))
                beat["around"] = {"at": a, "r": round(r, 1), "side": b.get("side") or "bottom"}
            else:
                txt = b.get("text", "")
                if len(txt.split()) > 4 or len(txt) > 26:      # too long for the map: shorten to its last 3 words
                    txt = " ".join(txt.split()[-3:])
                    beat["text"] = txt
                sb = screen_box(cam, tgt) if tgt and not is_big(tgt) else None
                tw_, th_ = text_w(txt, size), size * 1.1
                if sb:
                    cx_, cy_ = (sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2
                    cands = [(cx_, sb[3] + th_ * 0.75), (cx_, sb[1] - th_ * 0.6), (cx_, cy_),
                             (sb[2] + tw_ / 2 + 30, cy_), (sb[0] - tw_ / 2 - 30, cy_)]
                    avoid = [] if (sb[2] - sb[0]) > tw_ else [sb]
                else:
                    ax_, ay_ = project(cam, *a)
                    cands = [(ax_, ay_), (min(max(ax_, tw_ / 2 + 60), W - tw_ / 2 - 60), min(max(ay_, 140), H - 160))]
                    if tgt:                                   # the middle of the part of a big place that is on screen
                        bsb = screen_box(cam, tgt)
                        if bsb:
                            vx0, vy0, vx1, vy1 = max(60, bsb[0]), max(80, bsb[1]), min(W - 60, bsb[2]), min(H - 80, bsb[3])
                            if vx1 > vx0 and vy1 > vy0:
                                cands.insert(0, ((vx0 + vx1) / 2, (vy0 + vy1) / 2))
                    avoid = []
                for shrink in (1.0, 0.75, 0.56):
                    tw2, th2 = text_w(txt, size * shrink), size * shrink * 1.1
                    best_c, best_xy = None, None
                    for i, (cx_, cy_) in enumerate(cands):
                        bx = box_at(cx_, cy_, tw2, th2)
                        c = cost(bx, t, until, list(avoid)) + i * 0.5
                        if best_c is None or c < best_c:
                            best_c, best_xy = c, (cx_, cy_)
                    if best_c < 40 or shrink == 0.56:
                        break
                x_, y_ = best_xy
                if size * shrink < 40:                        # never a label too small to read: drop it instead
                    continue
                placed.append([t, until] + box_at(x_, y_, tw2, th2))
                if shrink < 1.0:
                    beat["size"] = round(size * shrink, 1)
                # labels lie straight on the map (they only look curved because the camera rolls); a slight tilt
                rot = (-4 if (len(out) % 2) else 3) if style == "curve" else 0
                beat.update({"at": unproject(cam, x_, y_), "rot": rot, "bend": 0})
            out.append(beat)
            overlays.append((t, until))
        elif kind == "chip":
            a = anchor(tgt)
            if not a:
                continue
            col = role(b.get("color"), "green")
            k = b.get("kind") or ("pin" if tgt and tgt.get("level") in ("point", "city") else "box")
            ax_, ay_ = project(cam, *a)
            cw, ch = text_w(b.get("text", ""), 30 if k == "box" else 15) + 24, 46 if k == "box" else 30
            px_, py_ = place_box([(ax_, ay_), (ax_, ay_ + 50), (ax_, ay_ - 50), (ax_ + cw / 2 + 20, ay_), (ax_ - cw / 2 - 20, ay_)], cw, ch, t, until)
            out.append({"t": t, "device": "chip", "kind": k, "text": b.get("text", ""),
                        "at": a if (abs(px_ - ax_) < 1 and abs(py_ - ay_) < 1) else unproject(cam, px_, py_),
                        "bg": ROLES[col]["chip"] if k == "box" else "#ffffff", "until": until, "rot": -3 if k == "box" else 0})
            overlays.append((t, until))
        elif kind == "caption":
            cu = until or round(min(dur, t + 3.2), 3)
            placed.append([t, cu, 100, 820, W - 100, 950])
            out.append({"t": t, "device": "caption", "text": b.get("text", ""), "until": cu})
            overlays.append((t, until))
        elif kind == "ring":
            a = anchor(tgt)
            if not a:
                continue
            col = role(b.get("color"), "red")
            bb = bbox_of(tgt)
            x0, y0 = project(cam, bb[0], bb[3]); x1, y1 = project(cam, bb[2], bb[1])
            r = max(34, min(240, max(abs(x1 - x0), abs(y1 - y0)) * 0.75))
            if cam["zoom"] < 4.5:                         # at world scale: sonar pings round a small country (seg0 B2.4)
                out.append({"t": t, "device": "ring", "mode": "ping", "at": a, "r0": round(max(16, r * 0.3), 1), "r": round(max(60, r * 1.2), 1),
                            "color": "#ff0000", "until": until or round(min(dur, t + 4.2), 3)})
            else:
                out.append({"t": t, "device": "ring", "at": a, "r": round(r, 1), "color": ROLES[col]["color"], "until": until})
            overlays.append((t, until))
        elif kind == "route":
            pa, pb = place(b.get("from")), place(b.get("to"))
            if not pa or not pb:
                continue
            vias = [anchor(place(v)) for v in (b.get("via") or [])]
            pts = [anchor(pa)] + [v for v in vias if v] + [anchor(pb)]
            style = b.get("style") or "solid"
            col = ROUTE_COLORS.get((b.get("color") or "").lower(), "#ffd21f")
            beat = {"t": t, "device": "route", "style": style, "color": col, "draw": 1.4 if style != "flow" else 1.8,
                    "until": until}
            if b.get("arc") or (len(pts) == 2 and math.hypot(pts[0][0] - pts[1][0], pts[0][1] - pts[1][1]) > 12):
                beat.update({"from": pts[0], "to": pts[-1], "bend": -0.18})
            else:
                beat["path"] = pts
            if b.get("label"):
                beat["label"] = {"text": b["label"], "size": 44, "at": 0.5, "italic": True}
                mid = pts[len(pts) // 2] if len(pts) > 2 else [(pts[0][0] + pts[-1][0]) / 2, (pts[0][1] + pts[-1][1]) / 2]
                mx_, my_ = project(cam, *mid)
                lw_ = text_w(b["label"], 44)
                placed.append([t, until, mx_ - lw_ / 2, my_ - 70, mx_ + lw_ / 2, my_ + 30])
            out.append(beat)
            overlays.append((t, until))
        elif kind == "icons":
            icon = b.get("icon") or "person"
            pts = []
            if b.get("within"):
                pts = _sample_within(place(b["within"]), max(1, min(14, int(b.get("n") or 8))), seed=bi + 3)
            else:
                pts = [anchor(place(p)) for p in (b.get("places") or [])]
                pts = [p for p in pts if p]
                if not pts and tgt:
                    pts = [anchor(tgt)]
            if not pts:
                continue
            out.append({"t": t, "device": "icon", "icon": icon, "style": b.get("style") or "black", "size": 66 if len(pts) > 3 else 92,
                        "at": pts, "stagger": 0.06 if len(pts) > 4 else 0.12, "until": until})
            overlays.append((t, until))
        elif kind == "measure":
            if not tgt:
                continue
            mu = until or round(min(dur, t + 4.5), 3)
            q = b.get("photo") or (tgt.get("name") if tgt else None)
            img = None
            if q:
                p_, cr_ = fetch_photo(b.get("wiki") or "", photos_dir, query=q)
                if p_:
                    img = f"photo_{bi}"
                    spec["images"][img] = str(p_)
            if img:
                # seg0 B3.4/B3.5: a photo slides in on the right behind a white bar, the dashed line measures it
                out.append({"t": t, "device": "split", "image": img, "camera": {"start": {**cam}}, "beats": [], "until": mu})
                out.append({"t": round(t + 0.75, 3), "device": "measure", "x": 1500, "y0": 254, "y1": 839,
                            "right": b.get("text", ""), "left": b.get("sub", ""), "until": mu, "z": 95})
            else:
                ax_, ay_ = project(cam, *anchor(tgt))
                out.append({"t": t, "device": "measure", "x": round(min(W - 200, ax_ + 140), 1), "y0": round(max(120, ay_ - 380), 1),
                            "y1": round(ay_, 1), "right": b.get("text", ""), "left": b.get("sub", ""), "until": mu})
            placed.append([t, mu, W * 0.46, 0, W, H])
            overlays.append((t, mu))
        elif kind == "stream":
            dest = place(b.get("to")) if b.get("to") else None
            srcs = [place(p) for p in (b.get("from") if isinstance(b.get("from"), list) else [b.get("from")]) if p]
            srcs = [anchor(x) for x in srcs if x]
            if not dest or not srcs:
                continue
            su = until or round(min(dur, t + float(b.get("for") or 6.0)), 3)
            out.append({"t": t, "device": "stream", "from": srcs, "to": anchor(dest), "icon": b.get("icon") or "box",
                        "until": su, "size": 74})
            overlays.append((t, su))
        elif kind == "swarm":
            out.append({"t": t, "device": "swarm", "icon": b.get("icon") or "plane", "n": int(b.get("n") or 6), "until": until})
            overlays.append((t, until))
        elif kind == "emoji":
            p = fetch_emoji(b.get("name") or "thinking face", emoji_dir)
            if not p:
                continue
            key = f"emoji_{bi}"
            spec["images"][key] = str(p)
            a = anchor(tgt) if tgt else None
            beat = {"t": t, "device": "icon", "image": key, "style": "plain", "size": 120, "wobble": True, "until": until}
            if a:
                ax_, ay_ = project(cam, *a)
                ex_, ey_ = place_box([(ax_ + 70, ay_ - 80), (ax_ - 70, ay_ - 80), (ax_ + 90, ay_ + 60), (ax_, ay_ - 110)], 130, 130, t, until)
                beat["at"] = unproject(cam, ex_, ey_)
            else:
                ex_, ey_ = place_near(cam, None, 130, 130, t, until)
                beat.update({"x": round(ex_, 1), "y": round(ey_, 1)})
            out.append(beat)
            overlays.append((t, until))
        elif kind == "photo":
            p, credit = fetch_photo(b.get("wiki") or "", photos_dir, query=b.get("query") or b.get("wiki") or b.get("place"))
            if not p:
                continue
            key = f"photo_{bi}"
            spec["images"][key] = str(p)
            a = anchor(tgt) if tgt else None
            pu = until or round(min(dur, t + 4.0), 3)
            if not tgt or b.get("inset"):
                # no place to point at: the big centred photo card over the map (seg1: ~93 % of the height)
                beat = {"t": t, "device": "photo", "image": key, "kind": "inset", "until": pu, "grow": 0.9}
                placed.append([t, pu, 60, 40, W - 60, H - 40])
                out.append(beat)
                overlays.append((t, pu))
                if b.get("caption"):
                    beat["caption"] = {"text": b["caption"]}
                if credit:
                    beat["credit"] = credit
                continue
            px_, py_ = place_near(cam, tgt, 600, 420, t, pu)
            beat = {"t": t, "device": "photo", "image": key, "x": round(px_, 1), "y": round(py_, 1), "w": 560,
                    "rot": -4 if px_ > 960 else 3, "until": pu}
            if a and on_screen(cam, *a):
                beat["leader"] = {"to": a}
            if b.get("caption"):
                beat["caption"] = {"text": b["caption"]}
            if credit:
                beat["credit"] = credit
            out.append(beat)
            overlays.append((t, beat["until"]))
        elif kind == "counter":
            a = anchor(tgt) if tgt else None
            box = b.get("box") or "none"
            beat = {"t": t, "device": "counter", "to": float(b.get("to") or 0), "prefix": b.get("prefix", ""), "suffix": b.get("suffix", ""),
                    "decimals": int(b.get("decimals") or 0), "size": 66, "until": until or round(min(dur, t + 3.5), 3)}
            if box in ("green", "red"):
                beat.update({"box": "color", "bg": ROLES[box]["chip"]})
            elif box == "caption":
                beat["box"] = "caption"
            label_txt = f'{b.get("prefix", "")}{b.get("to")}{b.get("suffix", "")}'
            cx_, cy_ = place_near(cam, tgt, text_w(label_txt, 66) + 40, 84, t, beat["until"])
            beat["at"] = unproject(cam, cx_, cy_)
            out.append(beat)
            overlays.append((t, beat["until"]))
        elif kind == "progress":
            a = anchor(tgt) if tgt else None
            beat = {"t": t, "device": "progress", "value": float(b.get("value") or 50), "r": 150, "until": until or round(min(dur, t + 3.5), 3)}
            if b.get("icon"):
                beat["icon"] = b["icon"]
            cx_, cy_ = place_near(cam, tgt, 190, 250, t, beat["until"])
            beat["at"] = unproject(cam, cx_, cy_)
            out.append(beat)
            overlays.append((t, beat["until"]))
        elif kind == "xout":
            j = b.get("target")
            ref = None
            if isinstance(j, int) and 0 <= j < len(beats_raw):
                rb = beats_raw[j]
                ref = next((o for o in reversed(out) if o.get("_src") == j), None)
            if ref is None and out:
                ref = next((o for o in reversed(out) if o["device"] in ("icon", "photo", "progress", "chip", "label", "counter")), None)
            if not ref:
                continue
            xb = {"t": t, "device": "xout", "w": 200, "h": 160, "until": ref.get("until")}
            if ref.get("at") and not isinstance(ref["at"][0], list):
                xb["at"] = ref["at"]
            elif ref.get("at"):
                xb["at"] = ref["at"][0]
            else:
                xb.update({"x": ref.get("x", 960), "y": ref.get("y", 540)})
            out.append(xb)
        elif kind == "dim":
            keep = []
            for p in b.get("keep") or []:
                keep += feature_ids(place(p))
            out.append({"t": t, "device": "dim", "amount": 0.38, "keep": keep, "until": until})
        elif kind == "compare":
            pt = place(b.get("place"))
            if not pt:
                continue
            bb = bbox_of(pt)
            pc = frame_bbox(bb, pad=1.3, margin=(80, 120, 80, 160))
            # the panel is ~38 % of the width: zoom out to fit the box in it
            pc["zoom"] = round(pc["zoom"] - math.log2(1 / 0.5), 3)
            col = role(b.get("color"), "purple")
            nested = []
            ids = feature_ids(pt)
            if ids:
                nested.append({"t": 0.3, "device": "fill", "target": ids if len(ids) > 1 else ids[0], "look": col})
            if b.get("label"):
                nested.append({"t": 0.9, "device": "label", "text": b["label"], "at": anchor(pt), "size": 58, "anim": "fade", "in": 0.5,
                               "shadow": {"color": "rgba(0,0,0,0.35)", "blur": 10, "dx": 0, "dy": 0}})
            # comparing countries: the panel's stroke takes the compared country's hue (seg4 C4); 12 px, no glow
            out.append({"t": t, "device": "split", "side": b.get("side") or "right",
                        "camera": {"start": {**pc}, "moves": [{"t": 0, "type": "drift", "dz_per_s": 0.03}]},
                        "beats": nested, "border": {"color": ROLES[col]["color"], "width": 12, "top": 6},
                        "in": 1.0, "out": 0.5, "until": until or round(min(dur, t + 5.6), 3)})
        elif kind == "truesize":
            if not tgt or not b.get("to"):
                continue
            dest = place(b["to"])
            ids = feature_ids(tgt)
            if not dest or not ids:
                continue
            bb = bbox_of(tgt)
            top = [round((bb[0] + bb[2]) / 2, 3), bb[3]]
            d = anchor(dest)
            out.append({"t": t, "device": "ghost", "target": ids if len(ids) > 1 else ids[0], "from": top, "to": d,
                        "dur": 2.6, "color": ROLES["red"]["color"]})
            # the camera follows: a wide frame holding both ends while it travels, then the destination
            span_lat = bb[3] - bb[1]
            dest_box = [d[0] - (bb[2] - bb[0]) * 2.2, d[1] - span_lat, d[0] + (bb[2] - bb[0]) * 2.2, d[1]]
            spec["camera"]["moves"].append({"t": round(t + 0.2, 3), "type": "ease", "dur": 2.4,
                                            **frame_bbox(union([bb, dest_box]), pad=1.15)})
            dest_cam = frame_bbox(dest_box, pad=1.3)
            spec["camera"]["moves"].append({"t": round(t + 3.1, 3), "type": "ease", "dur": 1.6, **dest_cam})
            ghost_cams.append((round(t + 3.1, 3), dest_cam))
            spec["camera"]["moves"].append({"t": round(t + 4.75, 3), "type": "drift", "dz_per_s": 0.03})
            spec["camera"]["moves"].sort(key=lambda m: m["t"])
            clear_at.append(round(t + 0.2, 3))
        if out:
            out[-1]["_src"] = bi

    # nothing lands while the camera is flying: a beat inside a fly is moved to the landing (screen-space captions excepted)
    flies = [(m["t"], m["t"] + m.get("dur", 0)) for m in spec["camera"]["moves"] if m.get("type") == "fly"]
    for o in out:
        if o["device"] in ("caption", "chapter"):
            continue
        for a0, a1 in flies:
            if a0 - 0.05 <= o["t"] < a1 - 0.25:
                shift = round(a1 - 0.25 - o["t"], 3)
                o["t"] = round(a1 - 0.25, 3)
                if o.get("until") is not None and o["until"] <= o["t"] + 0.8:
                    o["until"] = round(o["t"] + 0.8 + shift * 0, 3)
    # cap simultaneous overlays: the oldest one leaves early when a fifth arrives
    live = []
    for o in out:
        if o["device"] in ("fill", "dim", "xout", "split"):
            continue
        live = [x for x in live if (x.get("until") or 1e9) > o["t"]]
        live.append(o)
        if len(live) > MAX_OVERLAYS:
            old = live.pop(0)
            old["until"] = round(o["t"] + 0.05, 3)
    for o in out:
        o.pop("_src", None)
        o.pop("role", None)
        if o.get("until") is None:
            o.pop("until", None)
    spec["beats"] = out
    if not spec["images"]:
        spec.pop("images")
    return {"start": round(t_start, 3), "duration": dur, "spec": spec, "words": [w0, w1]}


def shift_run(r, d):
    """start a run d seconds earlier: everything inside it moves d later on its own clock (the camera holds)"""
    sp = r["spec"]
    r["start"] = round(r["start"] - d, 3)
    r["duration"] = round(r["duration"] + d, 3)
    sp["duration"] = r["duration"]
    for m in sp["camera"].get("moves", []):
        m["t"] = round(m["t"] + d, 3)
    for b in sp.get("beats", []):
        if b.get("device") == "fill" and b.get("t", 0) == 0 and b.get("in") == 0.0:
            continue                                   # a carried-over fill stays lit from the first frame
        b["t"] = round(b["t"] + d, 3)
        if b.get("until") is not None:
            b["until"] = round(b["until"] + d, 3)


def plan_part(engine, words, title, i0, model, share=60, chapters=None):
    ch = ""
    if chapters:
        ch = ("The script already has chapter cards (they sit in pauses of the voice, do not add others): "
              + "; ".join(f'"{c["text"]}" before word {c["w"]}' for c in chapters) + ". Return \"chapters\": [].")
    prompt = (PROMPT.replace("{MAP_SHARE}", str(share)).replace("{TITLE}", title).replace("{CHAPTERS}", ch)
              .replace("{N}", str(len(words))).replace("{DUR:.0f}", f"{words[-1]['e'] - words[0]['s']:.0f}")
              .replace("{WORDS}", words_block(words, i0)))
    return ask(engine, prompt, model)


def direct(engine, words, title, job_dir: Path, model=MODEL, share=60, part_s=PART_S, chapters=None):
    """whole narration -> {"runs": [...placed scene specs...], "chapters": [...]}"""
    job_dir = Path(job_dir).resolve()
    job_dir.mkdir(parents=True, exist_ok=True)
    parts, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if w["e"] - words[cur[0]]["s"] >= part_s and re.search(r"[.!?]$", w["w"]):
            parts.append(cur); cur = []
    if cur:
        parts.append(cur)
    raws = []
    for pi, idx in enumerate(parts):
        cache = job_dir / f"raw_{pi:02d}.json"
        sig = hashlib.sha1((title + "|" + " ".join(words[i]["w"] for i in idx) + f"|{model}|{share}").encode()).hexdigest()[:12]
        if cache.exists():
            d = json.loads(cache.read_text())
            if d.get("_sig") == sig:
                raws.append(d); continue
        log(f"part {pi + 1}/{len(parts)}: {len(idx)} words, asking {model}...")
        t0 = time.time()
        chs_in = [c for c in (chapters or []) if idx[0] <= c["w"] <= idx[-1] + 1]
        d = plan_part(engine, [words[i] for i in idx], title, idx[0], model, share, chs_in)
        d["_sig"] = sig
        cache.write_text(json.dumps(d, indent=1))
        log(f"  part {pi + 1} planned in {time.time() - t0:.0f} s: {len(d.get('runs', []))} runs")
        raws.append(d)
    subject = next((r.get("subject") for r in raws if r.get("subject")), None)
    roles = {}
    for r in raws:
        roles.update(r.get("roles") or {})
    plan = {"subject": subject, "roles": roles}
    runs, llm_chapters = [], []
    for r in raws:
        llm_chapters += r.get("chapters") or []
        for run in r.get("runs") or []:
            c = compile_run(run, words, plan, job_dir, len(runs), roles)
            if c:
                runs.append(c)
    # runs never overlap: a later run starts after the earlier one ends (+0.1 s)
    runs.sort(key=lambda r: r["start"])
    clean = []
    for r in runs:
        if clean and r["start"] < clean[-1]["start"] + clean[-1]["duration"] + 0.1:
            continue
        clean.append(r)
    chs = []
    # the script's own chapter cards win over the director's
    chapters = [dict(c) for c in chapters] if chapters else llm_chapters
    for c in chapters:
        if c.get("t") is not None:                  # a script chapter sits in its own pause of the voice
            chs.append({"t": round(float(c["t"]), 3), "text": c.get("text", ""), "duration": float(c.get("dur") or 2.8)})
            continue
        t = _w(words, c.get("w", 0))["s"]
        chs.append({"t": round(max(0.0, t - 0.2), 3), "text": c.get("text", ""), "duration": 2.8})
    # a map run never runs into a chapter card: it is cut where the card starts
    for r in clean:
        for c in chs:
            if r["start"] < c["t"] < r["start"] + r["duration"]:
                r["duration"] = round(c["t"] - r["start"], 3)
                r["spec"]["duration"] = r["duration"]
    clean = [r for r in clean if r["duration"] >= MIN_RUN_S]
    ends = sorted([(c["t"] + c["duration"]) for c in chs] + [(r["start"] + r["duration"]) for r in clean])
    for r in clean:
        prev = [e for e in ends if e <= r["start"] + 1e-6]
        if prev and 0.05 < r["start"] - prev[-1] < 3.0:
            d = round(r["start"] - prev[-1], 3)
            shift_run(r, d)
    result = {"subject": subject, "roles": roles, "runs": clean, "chapters": chs}
    (job_dir / "plan.json").write_text(json.dumps(result, indent=1))
    for i, r in enumerate(clean):
        (job_dir / f"run_{i:02d}.json").write_text(json.dumps(r["spec"], indent=1))
    log(f"{len(clean)} map runs ({sum(r['duration'] for r in clean):.0f} s of {words[-1]['e']:.0f} s), {len(chs)} chapter cards")
    return result


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dryrun"); d.add_argument("words"); d.add_argument("title"); d.add_argument("out")
    d.add_argument("--model", default=MODEL); d.add_argument("--share", type=int, default=60)
    d.add_argument("--chapters", help="chapters.json [{t, text}] of the script (cards sit in voice pauses)")
    a = ap.parse_args()
    words = json.loads(Path(a.words).read_text())
    chs = None
    if a.chapters:
        chs = []
        for c in json.loads(Path(a.chapters).read_text()):
            wi = next((i for i, w in enumerate(words) if w["s"] >= c["t"]), len(words) - 1)
            chs.append({"w": wi, "text": c["text"], "t": c["t"], "dur": c.get("dur")})
    import make_video as mv
    direct(mv, words, a.title, Path(a.out), a.model, a.share, chapters=chs)


if __name__ == "__main__":
    main()
