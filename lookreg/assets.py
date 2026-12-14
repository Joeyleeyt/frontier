"""lookreg.assets — every creative asset Frontier keeps under assets/ (shipped or local-only), what it looks / sounds
like, which module draws it through which look key, what it costs, and WHEN it is motivated; plus the per-title ASSET
PALETTE the genome step composes from them (stdlib only; v22, 2026-10-04).

Robin 2026-10-04: "be creative a lot, when creating the style, think about using all the assets, like light leaks,
etc." — and his standing taste: effects only on motivated beats, never wallpaper (DOCUMENTARY-LOOK.md); dust belongs
to real archive, VHS to tape-era material, a light leak to a chapter turn or a warm memory, a film burn to a cut.

    CATALOG                    {id: entry}: kind, files (globs under assets/), desc (looked at: frames/sheet_assets*.jpg
                               in autostyle2/build/v22/extra_assets), used_by, look_key, cost, local_only, licence,
                               offer (the palette may pick it), when {rule: what the engine does}, motivated, pairs
                               (the sfx cues it brings), gates (fits / avoid / tier / tragedy_ok / requires)
    WHEN                       the where/when rules a palette entry carries
    REGISTRY / FROZEN          {"assets": offered entries, "when": WHEN} for lookreg's selftest and prefilter
    scan() / coverage()        files + sizes + shipped/local-only per entry; the asset files no entry describes
    menu(an, genome, pins)     the offered (id, when) pairs this title may use — the genome prompt's menu
    palette(raw, an, genome, pins)   3-6 entries {id, when, variant?, why, by}: the brief's first, then the model's,
                               then the story's motivated defaults, then the skins the film wears anyway; every one
                               validated here (gates, wallpaper rule, one overlay video, bans) -> (palette, notes)
    realize(palette, an)       {"look": {overlay, overlay_png, dust, leak}, "cinema": {...}, "transitions": [...]}
    adapt(genome, lang)        the look fragment of genome["assets"] (lookreg.adapt_all merges it): {} without one
    cinema_keys(genome)        what the palette sets in look.cinema (autostyle._cinema merges it)
    kit_assets()               the files a title kit (genkit kit.js) may embed as grounds / overlays
"""
import fnmatch
import os
import re
from pathlib import Path

from .common import entry

VERSION = "1.1-assets"
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
MAX_PALETTE = 6
MIN_PALETTE = 3
WALLPAPER = ("whole_film", "every_cut")

_ARCH = ["history_old", "history_modern", "war", "espionage", "regime", "biography", "politics"]
_WARM = ["nostalgic", "culture", "sports", "biography", "history_modern"]

WHEN = {
    "whole_film": entry("over every frame of the film (final mux) — WALLPAPER: only when the creator's brief asks "
                        "for it (DOCUMENTARY-LOOK: no dust over graphics; never wallpaper on the code's or the "
                        "model's own taste)", status="approved"),
    "every_cut": entry("into every footage cut — WALLPAPER: only when the creator's brief asks for it",
                       status="approved"),
    "archive_shots": entry("only the real shots the shot log calls archive / still (cinema.py)", status="approved"),
    "chapter_turn": entry("the chapter cards and the real-to-real cut nearest each chapter turn", status="approved"),
    "time_jump": entry("the cut nearest a jump in the years (>= 3 years) or a date label", status="approved"),
    "warm_memory": entry("the cut into a remembered past — a time jump back into the good years (nostalgic stories)",
                         status="approved"),
    "every_article": entry("every real article / old newspaper page the film shows (the headline device's skin)",
                           status="approved"),
    "every_named_person": entry("every named person's photo (the spotlight device's ground)", status="approved"),
    "every_map": entry("every map, satellite dive and route (the map device's skin)", status="approved"),
    "cuts_and_cards": entry("the sound of cuts, ticks, hits and chapter cards (the SFX flavour's swaps)",
                            status="approved"),
    "under_the_voice": entry("the music bed under the narration (a local shelf when Epidemic gives nothing)",
                             status="approved"),
}


def _a(desc, kind, files, used_by, look_key="", offer=False, when=None, motivated="", pairs=(), local_only=None,
       licence="", axis="", note="", fits=("any",), avoid=(), tier="documentary", tragedy_ok=True, requires=None,
       cost="free", status="approved", wallpaper_ok=None, medium=""):
    return entry(desc, fits=fits, avoid=avoid, tier=tier, tragedy_ok=tragedy_ok, requires=requires, cost=cost,
                 status=status, kind=kind, files=list(files), used_by=used_by, look_key=look_key, offer=bool(offer),
                 when=dict(when or {}), motivated=motivated, pairs=list(pairs), local_only=local_only,
                 licence=licence, axis=axis, note=note, wallpaper_ok=wallpaper_ok or "", medium=medium)


CATALOG = {
    # ── offered: the palette may pick these (each realised through look keys the engine already honours) ────────
    "lightleak": _a(
        "a 4.8 s 720p clip of two warm film burns — orange flaring to yellow-white, about 0-1.5 s and 2.4-4 s — on "
        "black, screen-blended so the black vanishes", "transition_clip", ["lightleak.mp4"],
        "cinema._leak_in (one flash on every docgfx chapter card, always); make_video astro segments (look.leak: a "
        "burn into EVERY footage slot); its procedural twin is the fx transition leak_burst (devices.py, riser cue)",
        look_key="look.leak / fx.transitions leak_burst / cinema.chapter_cards", offer=True,
        when={"chapter_turn": "chapter cards on (each docgfx card opens on one flash) + leak_burst on the real-to-real "
                              "cut nearest each chapter turn (max 4, >= 90 s apart)",
              "time_jump": "leak_burst on the cut nearest each jump in the years (max 3, >= 60 s apart)",
              "warm_memory": "leak_burst on the time-jump cuts into the remembered years (max 3, >= 60 s apart)",
              "every_cut": "look.leak true: the file's burn opens every footage slot (brief only)"},
        motivated="a chapter turn, a jump back into remembered years, a warm memory — never on a tragedy's dead, "
                  "never wallpaper", pairs=["riser", "film_burn"], fits=_WARM, avoid=["tragedy"], tragedy_ok=False,
        medium="film"),
    "overlay_dust": _a(
        "a 30 s 640x360 loop of sparse white specks and hairs on black, screen-blended — the dirt of a projected "
        "print", "overlay_video", ["overlay_dust.mp4"],
        "make_video._final_mux (look.dust: over the whole film; the documentary base has it off) and cinema._treat "
        "(look.cinema.dust_on_archive: on archive shots only — the v2 default unless the frame is film_gate)",
        look_key="look.dust / look.cinema.dust_on_archive", offer=True,
        when={"archive_shots": "cinema.dust_on_archive true: the dust rides only on real archive shots",
              "whole_film": "look.dust true: the final mux screens it over every frame"},
        motivated="real archive film and stills (it is the dirt of the print); the whole film only when the brief "
                  "asks", pairs=["crackle"], fits=_ARCH + ["nostalgic", "culture"],
        wallpaper_ok="film", medium="film"),
    "overlay_vhs": _a(
        "a 12 s 1080p tape-noise loop: black with a soft tracking band rolling through and faint chroma noise, "
        "screen-blended in place of the film dust", "overlay_video", ["overlay_vhs.mp4"],
        "make_video._final_mux (look.overlay replaces the dust video; it needs look.dust not false) — COURTSIDE's tape",
        look_key="look.overlay (+ look.dust true, look.cinema.vhs)", offer=True,
        when={"whole_film": "look.overlay overlay_vhs.mp4 + look.dust true (the final mux's overlay slot) + VHS year "
                            "cards (cinema.vhs)"},
        motivated="only a brief that asks for VHS (it is wallpaper: the code never picks it on its own)",
        pairs=["static", "tape"], fits=["sports", "culture", "nostalgic", "crime_org", "history_modern"],
        avoid=["tragedy", "history_old"], tier="stylised", tragedy_ok=False, requires={"era": ["1975-2005"]},
        wallpaper_ok="tape", medium="tape"),
    "vhs_lines": _a(
        "a 1920x1080 RGBA still: fine horizontal scanlines and a soft grey vignette, laid over every frame",
        "overlay_still", ["vhs_lines.png"], "make_video._final_mux (look.overlay_png) — COURTSIDE's scanlines",
        look_key="look.overlay_png", offer=True,
        when={"whole_film": "look.overlay_png vhs_lines.png over every frame"},
        motivated="with overlay_vhs only, when the brief asks for VHS / CRT scanlines",
        fits=["sports", "culture", "nostalgic", "crime_org", "history_modern"], avoid=["tragedy", "history_old"],
        tier="stylised", tragedy_ok=False, requires={"era": ["1975-2005"]}, wallpaper_ok="tape", medium="tape"),
    "tv_1960s": _a(
        "a 1960s valve TV set — walnut cabinet, small rounded CRT, fabric grille, bakelite knobs — on a dark "
        "sideboard against peeling wallpaper, warm side light; the green screen carries the shot",
        "tv_set", ["cinema/tv.jpg", "cinema/tv_mask.png", "cinema/tv_box.json"],
        "cinema._treat / _in_tv (look.cinema.tv \"tv\" + tv_every: every Nth archive shot plays inside the set)",
        look_key="look.cinema.tv + tv_every", offer=True,
        when={"archive_shots": "cinema.tv \"tv\", tv_every 6 (9 when the code picks it): the 2nd archive shot and "
                               "every 6th after it, >= 2.6 s"},
        motivated="state / family TV of 1950-1980: the broadcast an era watched", pairs=["static"],
        fits=_ARCH + ["culture", "sports", "nostalgic"], requires={"era": ["1950-1980"]}),
    "tv_dark": _a(
        "the same valve set in colder, darker grey-green light with dust — state television, a closed country",
        "tv_set", ["cinema/tv_dark.jpg", "cinema/tv_dark_mask.png", "cinema/tv_dark_box.json"],
        "cinema._treat / _in_tv (look.cinema.tv \"tv_dark\" + tv_every)", look_key="look.cinema.tv + tv_every",
        offer=True, when={"archive_shots": "cinema.tv \"tv_dark\", tv_every 6 (9 when the code picks it)"},
        motivated="regime / war / cold-war archive: what state TV broadcast", pairs=["static"],
        fits=["regime", "war", "espionage", "geopolitics", "politics", "history_modern"],
        requires={"era": ["1950-1995"]}),
    "tv_1970s": _a(
        "a 1970s American wood-cabinet console TV on shag carpet, wood-panelled room, lamp light, a trophy and a "
        "framed photo on top", "tv_set", ["cinema/tv_retro.jpg", "cinema/tv_retro_mask.png",
                                          "cinema/tv_retro_box.json"],
        "cinema._treat / _in_tv (look.cinema.tv \"tv_retro\" + tv_every)", look_key="look.cinema.tv + tv_every",
        offer=True, when={"archive_shots": "cinema.tv \"tv_retro\", tv_every 6 (9 when the code picks it)"},
        motivated="living-room television of 1968-1995: sport, pop culture, the evening news", pairs=["static"],
        fits=["sports", "culture", "nostalgic", "biography", "crime_org", "history_modern", "business"],
        avoid=["tragedy"], tragedy_ok=False, requires={"era": ["1968-1995"]}),   # a cosy living room, not a tragedy
    # ── the skins the film wears anyway (the palette names them with their rule; the genome axis picks the id) ──
    "headline_skin": _a(
        "the skin of every real article / old newspaper page (browser window, printed page on a desk lamp, "
        "microfilm negative, newsprint, clean web)", "skin", ["headlines/page.js", "headlines/v2.js"],
        "headlines.py (look.headlines.skin ← genome headlines.skin, lookreg.objects headline_skins)",
        look_key="look.headlines.skin", offer=True, axis="headline_skin",
        when={"every_article": "the genome's headline skin on every article the director places"},
        motivated="every film that shows a real page", cost="chromium"),
    "spot_ground": _a(
        "the ground round a named person's real photo (fade, colour pop, duotone, deep blur, halftone, paper)",
        "skin", ["photofx/page.js", "photofx/v2.js"],
        "photofx.py (look.photofx.spot_ground ← genome objects.spot_ground, lookreg.objects spot_grounds)",
        look_key="look.photofx.spot_ground", offer=True, axis="spot_ground",
        when={"every_named_person": "the genome's spotlight ground on every named person's photo"},
        motivated="every film that names people (Robin: a photo of every named person)", cost="chromium"),
    "map_skin": _a(
        "the map look (paper, engraved atlas, dark globe, newsprint halftone, ops map...) drawn from Natural Earth "
        "vectors and relief rasters", "skin", ["maps/*"],
        "maps.py / satzoom.py / satfx.py (look.maps.skin ← genome maps.look, lookreg.maps looks)",
        look_key="look.maps.skin", offer=True, axis="map_look",
        when={"every_map": "the genome's map look on every map, satellite dive and route"},
        motivated="every film with a place in it (Robin: name the place in the cold open)", cost="chromium"),
    "sfx_flavor": _a(
        "the sound of the edit: synthesised cues (whoosh, whip, riser, reverse swell, sub drop, braam, film burn, "
        "stamp, typewriter, radio tune, glitch, static...) swapped per flavour", "sfx_bank", [],
        "sfx.py BANK + _v2_cues (look.sound.sfx_flavor ← genome sfx.flavor, lookreg.sound sfx_flavors); every fx "
        "device mark brings its own cue", look_key="look.sound.sfx_flavor", offer=True, axis="sfx_flavor",
        when={"cuts_and_cards": "the genome's SFX flavour swaps the cues of cuts, ticks, hits and chapter cards"},
        motivated="every film with sound design on"),
    "music_shelf": _a(
        "the local music shelf the sound design borrows when Epidemic gives nothing (assets/music/<shelf>)",
        "music_shelf", ["music/*"], "sfx.py (look.music.shelf ← lookreg.sound SHELF / autostyle VIBE_MUSIC)",
        look_key="look.music.shelf", offer=True, axis="music_vibe", local_only=True,
        licence="Robin's licensed / Epidemic Sound tracks — local only, never shipped (buyers bring their own)",
        when={"under_the_voice": "the vibe's shelf under the narration when Epidemic finds nothing"},
        motivated="every film with music on"),
    # ── catalogued, not offered (the reason is in note) ──────────────────────────────────────────────────────────
    "vintage_overlay_green": _a(
        "184 s 640x360 25 fps: a rounded 4:3 film-gate / CRT vignette with a pure chroma-green window and a dark "
        "surround", "overlay_video", ["VINTAGE OVERLAY green screen.mp4"],
        "make_video.VINTAGE_OVERLAY is defined but never composited: an aged slot gets only the cheap grade "
        "(_vintage_vf, every VINTAGE_EVERY-th slot)", note="not offered: no chroma-key pass exists, and 360p would "
        "soften a 1080p film; the fx frame film_gate draws the same idea sharp", status="draft"),
    "textures": _a(
        "background 2.jpg: terracotta / cork grain (1376x768); background dark.png: a flat grey 300x150; paper "
        "earth.jpg: a newspaper-collage globe with a FAKE transparency checkerboard baked into the JPG",
        "texture", ["textures/*"], "no Frontier code reads them", note="not offered (no engine key); a title kit "
        "may use background 2 as a ground; never paper earth.jpg as a cut-out (the checkerboard shows)",
        status="draft"),
    "kit_frames": _a(
        "the grounds frames.py lays a shot on: taped paper, cork board, a news bar, an EVIDENCE stamp, monitor / CRT "
        "masks, a lit stage, a chart grid, a newsdesk studio, deck strips (assets/kits/frames, partly generated once "
        "as gen_*.jpg)", "frame_ground", ["kits/frames/*"],
        "frames.py treat() via look.cinema.frame (KINDS blurfill, print, page, stage, crt, monitor, news, paper, "
        "player, board, deck) — the hand-built look kits", look_key="look.cinema.frame",
        note="not offered: v2 frames real footage with the fx frames (devices.py), a second frame layer would fight "
             "them; a title kit may embed these grounds (kit_assets)"),
    "cutouts": _a(
        "43 vintage sticker PNGs: a holy bible, Jesus drawings, an ancient pillar, a moon on a hand, Sisyphus, blank "
        "labels, a paper clip...", "cutout", ["cutouts/*"], "motion.py collage scenes (CUTOUTS, NICHE_CUTOUTS)",
        note="never offered for a documentary look: Robin 2026-09-14 — stickers standing in for real things read "
             "cheap; a brief that asks for a collage gets the vox device (real photos) instead"),
    "memes": _a("54 reaction photos of real people (athletes, celebrities, internet faces)", "meme_photos",
                ["memes/*"], "no Frontier code reads them",
                note="never offered: real people's likeness, licence unknown", status="draft"),
    "icons": _a("Font Awesome icon paths (icons_fa.json)", "icon_set", ["icons_fa.json"],
                "motion.py graphics", note="not offered: DOCUMENTARY-LOOK — no icons / clip-art for real things"),
    "logos": _a("21 real AI / tech company logos, light and dark versions (index.json)", "logo_set", ["logos/*"],
                "logos.py (PULSE; the logo-aware graphics when a story names the company)",
                note="not a palette item: shown when the narration names the company (real things on screen)"),
    "cardtext": _a("a cream page with a rounded grey card window (bg.png + mask.png)", "frame_ground",
                   ["cardtext/*"], "make_video._render_cardtext_segment (the 'card' punch: the clip pulls back into "
                   "a rounded card, the line writes itself under it)",
                   note="not offered: Robin 2026-09-14 called the rounded card + retyped line cheap"),
    "vox_style": _a("the Vox collage reference sheets (headline card, cutout depth, map and pins, redacted figure) "
                    "and the vox device's own stills + defaults.json", "reference",
                    ["Vox Style/*", "vox/*"], "vox.py (director:vox — a 7-14 s hand-cut paper collage moment)",
                    note="a signature device, not a palette item; the reference sheets are local only"),
    "fonts": _a("every type family the engines can draw (assets/fonts + assets/kits/fonts), checked per engine and "
                "language in lookreg/fonts.json", "font_set", ["fonts/*", "kits/fonts/*"],
                "lookreg.pairings (genome fonts.pairing) -> docgfx / textfx / maps / kits",
                note="chosen through the pairing axis, not the palette"),
    "sfx_epidemic": _a("Epidemic Sound recordings: cinematic hit and riser, crowd cheers, camera shutters, a short "
                       "whoosh, and per-kit folders (almanac, cocina, pulse, strata, veil, workshop)", "sfx_files",
                       ["sfx/es/*"], "sfx.py (a look's recorded kit; epidemic_sound.prepare_sfx)", local_only=True,
                       licence="Robin's Epidemic Sound licence — local only, never shipped",
                       note="local only: buyers get the synthesised bank"),
    "sfx_files": _a("hit.mp3 + riser.mp3 (local), quest/ game sounds (achievement, banner, boss, coin tick, danger, "
                    "level up, item pop, land, final)", "sfx_files", ["sfx/hit.mp3", "sfx/riser.mp3", "sfx/quest/*",
                                                                     ],
                    "sfx.py (SFX_DIR) and quest.py (QUEST style)", note="hit / riser are shipignored (local only); "
                    "quest sounds belong to the QUEST style"),
    "three_d_refs": _a("3 stills of the white-mannequin 3D look (a bank vault with bound mannequins, a garage, an "
                       "office with a WANTED page on a monitor)", "reference", ["3d animations/*"],
                       "none (CASEFILE / 3D reference)", local_only=True, note="reference only, never in a video"),
    "channel_refs": _a("thumbnails / cards of reference channels (a skeleton samurai, a skeleton at dinner, an "
                       "astrology card, a sealed letter)", "reference", ["ASTROLOGY/*", "Machiavelli/*"],
                       "motion.py palette notes", local_only=True, note="references, never in a video"),
    "brand": _a("Frontier's own logos, banner and sample videos", "brand", ["brand/*"], "app.py / the product page",
                note="the product's, never in a video"),
    "presenters": _a("presenter photos, hosted characters, voice presets", "presenter",
                     ["avatars/*", "characters/*", "voices/*", "legend/*"], "avatar.py / voices.py / legend.py",
                     note="presenter and voice assets, not style assets"),
    "style_previews": _a("one preview still per shipped style for the app's style picker", "ui", ["styles/*"],
                         "ui.html", note="UI only"),
    "engines": _a("the HTML/JS engines and their own pictures: FOLIO, the look kits (kits/*.js and their folders: "
                  "hacker stickers, history paintings, horizon, kinetic, veil, workshop, lib), the kit preview ground "
                  "(a Concorde take-off still), headline / photofx / map pages", "engine",
                  ["folio/*", "kits/*", "headlines/*", "photofx/*"], "kits.py / folio.py / headlines.py / photofx.py",
                  note="engines, not palette items; a title kit may borrow fonts and grounds (kit_assets)"),
}

REGISTRY = {"assets": {k: v for k, v in CATALOG.items() if v.get("offer")}, "when": WHEN}
FROZEN = {"assets": ["lightleak", "overlay_dust", "overlay_vhs", "vhs_lines", "tv_1960s", "tv_dark", "tv_1970s"]}
SKINS = ("headline_skin", "spot_ground", "map_skin", "sfx_flavor", "music_shelf")
TV_NAME = {"tv_1960s": "tv", "tv_dark": "tv_dark", "tv_1970s": "tv_retro"}


# ── files ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _shipignore() -> list:
    try:
        rows = (ROOT / ".shipignore").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [r.strip() for r in rows if r.strip() and not r.strip().startswith("#")]


def _ignored(rel: str, rules: list) -> bool:
    p = "assets/" + rel
    return any(p == r or (r.endswith("/") and p.startswith(r)) for r in rules)


def _all_files() -> list:
    out = []
    if not ASSETS.is_dir():
        return out
    for dp, dn, fn in os.walk(ASSETS):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for f in fn:
            if f.startswith(".") or ".bak" in f:
                continue
            out.append(str(Path(dp, f).relative_to(ASSETS)))
    return sorted(out)


def _match(rel: str, pat: str) -> bool:
    return fnmatch.fnmatch(rel, pat) or (pat.endswith("/*") and rel.startswith(pat[:-1]))


def scan() -> dict:
    """{id: {"files": n, "bytes": n, "local_only": bool, "missing": [patterns with no file]}}."""
    files, rules, out = _all_files(), _shipignore(), {}
    for k, e in CATALOG.items():
        hit = [f for f in files if any(_match(f, p) for p in e.get("files") or [])]
        size = 0
        for f in hit:
            try:
                size += (ASSETS / f).stat().st_size
            except OSError:
                pass
        lo = e.get("local_only")
        if lo is None:
            lo = bool(hit) and all(_ignored(f, rules) for f in hit)
        out[k] = {"files": len(hit), "bytes": size, "local_only": bool(lo),
                  "missing": [p for p in e.get("files") or [] if not any(_match(f, p) for f in files)]}
    return out


def coverage() -> list:
    """The asset files no catalog entry describes ([] = every file is catalogued)."""
    pats = [p for e in CATALOG.values() for p in e.get("files") or []]
    return [f for f in _all_files() if not any(_match(f, p) for p in pats)]


def shelves() -> dict:
    """{shelf: {"tracks", "minutes", "moods", "bpm", "local_only"}} — the local music shelves described from
    assets/music/catalog.json (Epidemic Sound's own tags, found by title; listen-free metadata)."""
    import json
    try:
        rows = json.loads((ASSETS / "music" / "catalog.json").read_text(encoding="utf-8")).get("tracks") or []
    except (OSError, ValueError):
        rows = []
    out: dict = {}
    for r in rows if isinstance(rows, list) else []:
        files = [r.get("file") or ""] + list(r.get("copies") or [])
        for sh in {f.split("/", 1)[0] for f in files if "/" in f}:
            d = out.setdefault(sh, {"tracks": 0, "minutes": 0.0, "moods": {}, "bpm": [], "local_only": True})
            d["tracks"] += 1
            d["minutes"] += float(r.get("seconds") or 0) / 60.0
            for m in r.get("moods") or []:
                d["moods"][m] = d["moods"].get(m, 0) + 1
            if r.get("bpm"):
                d["bpm"].append(int(r["bpm"]))
    for d in out.values():
        d["minutes"] = round(d["minutes"], 1)
        d["moods"] = [m for m, _n in sorted(d["moods"].items(), key=lambda x: -x[1])[:4]]
        d["bpm"] = [min(d["bpm"]), max(d["bpm"])] if d["bpm"] else []
    return out


def kit_assets() -> dict:
    """{use: [paths under assets/]} a title kit (genkit kit.js) may embed: grounds, overlays, fonts."""
    files = _all_files()
    pick = lambda *pats: [f for f in files if any(_match(f, p) for p in pats)]  # noqa: E731
    return {"grounds": pick("kits/frames/gen_*.jpg", "kits/frames/paper.png", "textures/background 2.jpg",
                            "cinema/tv*.jpg"),
            "overlays": pick("vhs_lines.png", "kits/frames/scan*.png", "kits/frames/crt_mask.png"),
            "fonts": pick("kits/fonts/*.ttf", "fonts/*.ttf", "fonts/*.otf")}


# ── gates ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _years(an: dict) -> list:
    return [int(y) for y in re.findall(r"(1[5-9]\d\d|20[0-4]\d)", str((an or {}).get("era") or ""))]


def _era_ok(e: dict, an: dict) -> bool:
    spans = (e.get("requires") or {}).get("era")
    if not spans:
        return True
    ys = _years(an)
    if not ys:
        return False
    lo, hi = min(ys), max(ys)
    for s in spans:
        sy = [int(y) for y in re.findall(r"\d{4}", s)]
        if sy and lo <= max(sy) and hi >= min(sy):
            return True
    return False


def _tags(an: dict) -> set:
    return {str(x) for x in list((an or {}).get("genre") or []) + list((an or {}).get("tone") or [])}


def _asked(pins: dict, aid: str, when: str = "") -> bool:
    for a in (pins or {}).get("assets") or []:
        if a and a[0] == aid and (not when or len(a) < 2 or a[1] == when):
            return True
    return False


def check(aid: str, when: str, an: dict, genome: dict = None, pins: dict = None) -> str:
    """"" when the entry may stand in this title's palette, else the reason it may not."""
    e = CATALOG.get(aid)
    if not e or not e.get("offer"):
        return "not an offered asset"
    if when not in (e.get("when") or {}):
        return f"{aid} has no rule '{when}'"
    pins = pins or {}
    if aid in (pins.get("ban_assets") or []) or [aid, when] in (pins.get("ban_pairs") or []):
        return "the creator's brief rules it out"
    if _asked(pins, aid, when) or (_asked(pins, aid) and when not in WALLPAPER):
        return ""                                       # the creator asked for it: their taste wins (hard rules aside)
    if e.get("axis"):
        return ""                                       # a skin mirrored from the genome: always the film's own
    an = an or {}
    g = genome or {}
    tags = _tags(an)
    tragedy = bool(an.get("tragedy"))
    if tragedy and (not e.get("tragedy_ok", True) or "tragedy" in (e.get("avoid") or [])):
        return "never on a tragedy"
    if set(e.get("avoid") or []) & (tags - {"tragedy"}):
        return "the story's genre avoids it"
    if e.get("tier") == "stylised" and str(g.get("tier") or "documentary") != "stylised":
        return "a stylised asset in a documentary-tier look"
    if not _era_ok(e, an):
        return "outside its era"
    if when in WALLPAPER:
        return "wallpaper (over every frame / into every cut): only when the creator's brief asks for it"
    if when == "archive_shots" and str(an.get("footage_reality") or "") not in ("archive", "mixed"):
        return "a modern story has no archive run to carry it"
    fits = set(e.get("fits") or [])
    if (when != "archive_shots" or e.get("kind") == "tv_set") and "any" not in fits and not fits & tags:
        return "no motivated beat in this story (its genres / tones are not the asset's)"
    return ""


def menu(an: dict, genome: dict = None, pins: dict = None) -> list:
    """[(id, when, rule text, desc)] the offered pairs this title may use (the brief's asks included)."""
    out = []
    for k, e in CATALOG.items():
        if not e.get("offer") or e.get("axis"):
            continue
        for w, how in (e.get("when") or {}).items():
            if not check(k, w, an, genome, pins):
                out.append((k, w, how, e["desc"]))
    return out


def menu_text(an: dict, genome: dict = None, pins: dict = None, n: int = 110) -> str:
    rows = menu(an, genome, pins)
    if not rows:
        return "(none fits this story — the palette is the skins below)"
    return "\n".join(f"- {k} @ {w}: {how[:n]} — {d[:n]}" for k, w, how, d in rows)


# ── the palette ──────────────────────────────────────────────────────────────────────────────────────────────────
def _variant(aid: str, g: dict) -> str:
    g = g or {}
    try:
        if aid == "headline_skin":
            return str((g.get("headlines") or {}).get("skin") or "")
        if aid == "spot_ground":
            return str((g.get("objects") or {}).get("spot_ground") or "")
        if aid == "map_skin":
            return str((g.get("maps") or {}).get("look") or "")
        if aid == "sfx_flavor":
            return str((g.get("sfx") or {}).get("flavor") or "")
        if aid == "music_shelf":
            from . import sound as _s
            vibe = str((g.get("music") or {}).get("vibe") or "")
            shelf = _s.SHELF.get(vibe) or ""
            if not (shelf and (ASSETS / "music" / shelf).is_dir()):
                return ""
            d = shelves().get(shelf) or {}
            return shelf + (f" ({', '.join(d['moods'][:2])}; local only)" if d.get("moods") else " (local only)")
    except Exception:                                   # noqa: BLE001 - no variant = the skin is left out
        return ""
    return ""


def _defaults(an: dict, g: dict, pins: dict) -> list:
    """The story's own motivated picks (the code's taste; used when the model gave no palette, and to top it up)."""
    an, out = an or {}, []
    tags, ys = _tags(an), _years(an)
    real = str(an.get("footage_reality") or "")
    if real in ("archive", "mixed"):
        out.append(["overlay_dust", "archive_shots", "real archive carries its print dirt"])
        tv_story = real == "archive" or tags & {"regime", "war", "espionage", "sports", "culture", "nostalgic"}
        if ys and tv_story:                             # candidates best first; palette() keeps the first that
            if tags & {"regime", "war", "espionage"}:   # passes its gates (one TV set per film)
                out.append(["tv_dark", "archive_shots", "what state television broadcast"])
            out.append(["tv_1970s", "archive_shots", "the living-room screen of the era"])
            out.append(["tv_1960s", "archive_shots", "the valve set of the era"])
            out.append(["tv_dark", "archive_shots", "what state television broadcast"])
    if tags & set(_WARM) and not an.get("tragedy"):
        out.append(["lightleak", "chapter_turn", "a warm burn turns each chapter"])
        if "nostalgic" in tags:
            out.append(["lightleak", "warm_memory", "the jump back into the good years"])
    return out                                          # never wallpaper: VHS / whole-film dust only on the brief


def _norm_when(aid: str, when: str) -> str:
    """A model's rule written loosely ("whole film", "archive shots of the stores") -> the catalog's rule id."""
    w = re.sub(r"[^a-z0-9]+", "_", str(when or "").lower()).strip("_")
    rules = list(((CATALOG.get(aid) or {}).get("when") or {}))
    if w in rules:
        return w
    return next((r for r in rules if w.startswith(r) or r in w), w)


def _norm_row(r: dict) -> list:
    """[id, when, why, "model"] from a model's palette row, tolerant of "lightleak@chapter_turn" ids."""
    aid, when = str(r.get("id") or "").strip().lower(), str(r.get("when") or "").strip()
    if "@" in aid:
        aid, _at, w2 = aid.partition("@")
        aid = aid.strip()
        rules = list(((CATALOG.get(aid) or {}).get("when") or {}))
        if _norm_when(aid, w2) in rules or _norm_when(aid, when) not in rules:
            when = w2.strip()
    return [aid, _norm_when(aid, when), str(r.get("why") or "")[:120], "model"]


def palette(raw, an: dict, genome: dict = None, pins: dict = None) -> tuple:
    """(palette, notes): 3-6 validated entries {id, when, variant?, why, by} — the brief's asks first (by "brief":
    they win over taste, never over the hard rules), then the brief look's taste (by "brief_taste": "a warm look"
    suggests a warm-memory leak — through the normal gates), then the model's picks (or, when none of them stands,
    the story's motivated defaults, by "code"), then the skins the film wears anyway. Never wallpaper the brief did
    not ask for; one whole-film overlay video at most; a whole-film / every-cut rule makes the code's / model's
    narrower rules of the same asset redundant (the brief's own stay); no film asset inside a film the brief wraps in
    tape (and back); no extra dust on archive inside a film_gate frame unless the brief asks."""
    pins, g, notes = pins or {}, genome or {}, []
    brief_rows = [[a[0], a[1] if len(a) > 1 else "", "the creator's brief", "brief"] for a in pins.get("assets") or []
                  if isinstance(a, (list, tuple)) and a]
    taste_rows = [[a[0], a[1] if len(a) > 1 else "", "the look the brief describes", "brief_taste"]
                  for a in pins.get("suggest") or [] if isinstance(a, (list, tuple)) and a]
    frame = str(((g.get("footage") or {}) if isinstance(g.get("footage"), dict) else {}).get("frame") or "")
    model_rows = [_norm_row(r) for r in (raw if isinstance(raw, list) else []) if isinstance(r, dict)]
    out, seen = [], {"overlay": ""}
    # the medium the brief wraps the whole film in (tape or film): the code's / model's picks of the other medium
    # stay out (a film burn inside a VHS tape mixes two media)
    wall_medium = next((CATALOG[a[0]].get("medium") for a in pins.get("assets") or []
                        if a and a[0] in CATALOG and len(a) > 1 and a[1] in WALLPAPER and CATALOG[a[0]].get("medium")),
                       "")

    def take(rows):
        for aid, when, why, by in rows:
            e = CATALOG.get(aid)
            if e is None:
                notes.append(f"{aid or '?'}: unknown asset — dropped")
                continue
            if e.get("axis"):
                continue                                # the skins come from the genome below
            if not when:
                when = next(iter(e.get("when") or {}), "")
            why_not = check(aid, when, an, g, pins)
            if why_not:
                if by != "code":
                    notes.append(f"{aid}@{when} ({by}): {why_not}")
                continue
            if any(o["id"] == aid and o["when"] == when for o in out):
                continue
            if aid == "overlay_dust" and when == "archive_shots" and frame == "film_gate" and by != "brief":
                notes.append(f"{aid}@{when} ({by}): the film gate frame keeps its archive clean (autostyle._cinema)")
                continue
            if by != "brief" and e.get("medium") and wall_medium and e["medium"] != wall_medium:
                notes.append(f"{aid}@{when} ({by}): a {e['medium']} asset in a {wall_medium} film — left out")
                continue
            if e.get("kind") == "tv_set" and any(o.get("kind") == "tv_set" for o in out):
                if by not in ("code",):
                    notes.append(f"{aid}@{when} ({by}): one old TV set per film — "
                                 f"{next(o['id'] for o in out if o.get('kind') == 'tv_set')} keeps it")
                continue
            if when in WALLPAPER and e.get("kind") == "overlay_video":
                if seen["overlay"] and seen["overlay"] != aid:
                    notes.append(f"{aid}@{when} ({by}): one overlay video per film — {seen['overlay']} keeps the slot")
                    continue
                seen["overlay"] = aid
            if len(out) >= MAX_PALETTE - 1 and by != "brief":
                notes.append(f"{aid}@{when} ({by}): the palette is full")
                continue
            out.append({"id": aid, "when": when, "why": why, "by": by, "kind": e.get("kind")})
    take(brief_rows)
    take(taste_rows)
    take(model_rows)
    if not any(o["by"] == "model" for o in out):
        take([d + ["code"] for d in _defaults(an, g, pins)])
    # a whole-film / every-cut rule covers the code's / model's narrower ones of the same asset; what the creator
    # asked for by name stays ("light leaks at chapters" + "on every cut" keeps the chapter cards' flash)
    wide = {o["id"] for o in out if o["when"] in WALLPAPER}
    for o in [o for o in out if o["id"] in wide and o["when"] not in WALLPAPER and o["by"] != "brief"]:
        notes.append(f"{o['id']}@{o['when']} ({o['by']}): covered by its whole-film / every-cut rule")
    out = [o for o in out if o["id"] not in wide or o["when"] in WALLPAPER or o["by"] == "brief"]
    if any(o["id"] == "vhs_lines" for o in out) and not any(o["id"] == "overlay_vhs" for o in out) \
            and not _asked(pins, "vhs_lines"):
        out = [o for o in out if o["id"] != "vhs_lines"]
        notes.append("vhs_lines: only with the tape noise (overlay_vhs) — dropped")
    for aid, when in (("headline_skin", "every_article"), ("spot_ground", "every_named_person"),
                      ("map_skin", "every_map"), ("sfx_flavor", "cuts_and_cards"), ("music_shelf", "under_the_voice")):
        if len(out) >= MAX_PALETTE:
            break
        if len(out) >= MIN_PALETTE and aid in ("sfx_flavor", "music_shelf"):
            break
        v = _variant(aid, g)
        if not v:
            continue
        if aid == "spot_ground" and not ((an or {}).get("people") or (an or {}).get("main_person")):
            continue
        out.append({"id": aid, "when": when, "variant": v, "why": "the film's own skin for this device",
                    "by": "genome", "kind": "skin"})
    for o in out:
        o.pop("kind", None)
    return out[:max(MAX_PALETTE, len([o for o in out if o["by"] == "brief"]))], notes


def realize(pal: list, an: dict = None) -> dict:
    """{"look": {...}, "cinema": {...}, "transitions": [...]} — what the engine does for a palette."""
    look, cin, tx = {}, {}, []
    for o in pal or []:
        aid, when = o.get("id"), o.get("when")
        if aid == "lightleak":
            if when == "chapter_turn":
                cin["chapter_cards"] = True
                tx.append({"id": "leak_burst", "at": "chapter", "max": 4, "min_gap_s": 90.0})
            elif when in ("time_jump", "warm_memory"):
                tx.append({"id": "leak_burst", "at": "time_jump", "max": 3, "min_gap_s": 60.0})
            elif when == "every_cut":
                look["leak"] = True
        elif aid == "overlay_dust":
            if when == "archive_shots":
                cin["dust_on_archive"] = True
            elif when == "whole_film":
                look["dust"] = True
        elif aid == "overlay_vhs" and when == "whole_film":
            look["overlay"] = "overlay_vhs.mp4"
            look["dust"] = True                         # the final mux plays look.overlay in the dust slot
            cin["vhs"] = True
        elif aid == "vhs_lines" and when == "whole_film":
            look["overlay_png"] = "vhs_lines.png"
        elif aid in TV_NAME and when == "archive_shots":
            cin["tv"] = TV_NAME[aid]                    # the hand-tuned styles use 6-9; the code's own pick is the
            cin["tv_every"] = 9 if o.get("by") == "code" else 6   # sparse one
    seen, txs = set(), []
    for t in tx:
        k = (t["id"], t["at"])
        if k not in seen:
            seen.add(k)
            txs.append(t)
    return {"look": look, "cinema": cin, "transitions": txs}


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome["assets"] -> the look keys it sets (overlay, overlay_png, dust, leak); {} without a palette."""
    g = genome if isinstance(genome, dict) else {}
    pal = g.get("assets")
    if not isinstance(pal, list) or not pal:
        return {}
    return realize(pal, g.get("analysis") or {})["look"]


def cinema_keys(genome: dict) -> dict:
    """What the palette (and the brief's bans) set in look.cinema: tv / tv_every / vhs / dust_on_archive /
    chapter_cards. {} without a palette."""
    g = genome if isinstance(genome, dict) else {}
    pal = g.get("assets") if isinstance(g.get("assets"), list) else []
    out = realize(pal, g.get("analysis") or {})["cinema"] if pal else {}
    bans = ((g.get("brief") or {}).get("ban_assets") or []) if isinstance(g.get("brief"), dict) else []
    if "overlay_dust" in bans:
        out["dust_on_archive"] = False
    if any(o.get("id") == "overlay_vhs" and o.get("when") == "whole_film" for o in pal) and \
            not any(o.get("id") == "overlay_dust" for o in pal):
        out["dust_on_archive"] = False                  # a VHS-wrapped film: no projected-print dirt on its archive
    if any(b in bans for b in TV_NAME):
        out["tv_every"] = 0
    return out


# the footage devices of one medium that read wrong inside the other (a film weave inside a VHS tape)
MEDIUM_FX = {"film": {"treatments": ["film_gate_weave"], "transitions": ["leak_burst"], "finish": ["gate_weave_light"],
                      "frames": ["film_gate"]},
             "tape": {"treatments": ["vhs_tape"], "transitions": ["crt_off"], "finish": [], "frames": []}}


def medium_clash(pins: dict) -> dict:
    """{"treatments": [...], "transitions": [...], "finish": [...]} the fx ids to take out of a film the brief wraps
    in one medium (tape or film) — the other medium's devices, unless the brief named them. {} without one."""
    pins = pins or {}
    wall = next((CATALOG[a[0]].get("medium") for a in pins.get("assets") or []
                 if a and a[0] in CATALOG and len(a) > 1 and a[1] in WALLPAPER and CATALOG[a[0]].get("medium")), "")
    if not wall:
        return {}
    other = "film" if wall == "tape" else "tape"
    named = {t.get("id") for k in ("treatments", "transitions") for t in (pins.get("fx") or {}).get(k) or []
             if isinstance(t, dict)} | set((pins.get("fx") or {}).get("finish") or []) | \
        {str((pins.get("wants") or {}).get("frame") or "")}
    # the devices the brief's own asset asks bring ("VHS tape, light leaks at chapters": the chapter burn stays)
    named |= {t["id"] for t in realize([{"id": a[0], "when": a[1], "by": "brief"} for a in pins.get("assets") or []
                                        if isinstance(a, (list, tuple)) and len(a) > 1])["transitions"]}
    return {k: [i for i in v if i not in named] for k, v in MEDIUM_FX[other].items()}


def describe(pal: list) -> str:
    return " · ".join(f"{o['id']}{'=' + o['variant'] if o.get('variant') else ''}@{o['when']}" for o in pal or []) \
        or "(none)"
