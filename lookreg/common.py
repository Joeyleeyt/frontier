"""lookreg.common — the shared enums every autostyle v2 registry speaks (stdlib only, imports nothing from Frontier).

Written by Phase 0 (2026-10-03); owned afterwards by the text workstream. A workstream may ADD ids; never drop one
without telling the brain (LOG.md + the orchestrator). Entries carry status "draft" until the reviewer approves them.

Contents
  TAGS            genre / tone tags used in every registry's fits / avoid (SPEC 2)
  GLOW_FAMILIES   the ONE glow family a title uses (SPEC 7.6) — textfx, creative, photofx, maps implement every family
  TEXTURES        surface textures of full-screen graphics (creative)
  CASES           letter case of on-screen type
  PLACEMENTS      where text over footage sits (textfx)
  SAFE_AREA       per fx FRAME: the picture rectangle text may use (= devices.SAFE_AREA; fx owns the numbers)
  SOUNDS          cue names fx / text / kits may emit into fx_marks.json / *.sfx.json (unknown names are ignored by sfx)
  FFMPEG51        video filters that exist in Debian bookworm ffmpeg 5.1 (farm pods) — n5.1 libavfilter/allfilters.c
  check_vf()      problems of an ffmpeg filter fragment for 5.1 ([] = fine); assert_vf() raises
  entry()         builds one registry entry with the standard fields; validate() checks a registry axis
"""
import re

VERSION = "0.3-text"

# ── tags (SPEC section 2) ────────────────────────────────────────────────────────────────────────────────────
GENRES = ("true_crime", "espionage", "war", "history_old", "history_modern", "tech", "business", "finance_scandal",
          "science", "space", "disaster", "sports", "mystery", "biography", "geopolitics", "regime", "internet",
          "gaming", "nature", "health", "crime_org", "politics", "culture")
TONES = ("tragedy", "serious", "tense", "curious", "upbeat", "playful", "nostalgic")
TAGS = frozenset(GENRES + TONES + ("any",))
TIERS = ("documentary", "stylised")
COSTS = ("free", "cheap", "chromium", "paid")
STATUSES = ("draft", "approved")
ENTRY_KEYS = ("desc", "fits", "avoid", "tier", "tragedy_ok", "requires", "excludes", "cost", "status", "params")


def entry(desc: str, fits=("any",), avoid=(), tier: str = "documentary", tragedy_ok: bool = True, requires=None,
          excludes=None, cost: str = "free", status: str = "draft", params=None, **extra) -> dict:
    """One registry entry. requires / excludes = {axis: [ids]} cross-axis compatibility, e.g.
    {"world": ["paper_desk", "newsprint"]} — the brain pre-filters menus with them."""
    e = {"desc": str(desc), "fits": list(fits), "avoid": list(avoid), "tier": tier, "tragedy_ok": bool(tragedy_ok),
         "requires": dict(requires or {}), "excludes": dict(excludes or {}), "cost": cost, "status": status,
         "params": dict(params or {})}
    e.update(extra)
    return e


def validate(axis: dict, name: str = "") -> list:
    """Problems of one registry axis ({id: entry}); [] = fine."""
    out = []
    for k, e in (axis or {}).items():
        where = f"{name}.{k}" if name else str(k)
        if not re.fullmatch(r"[a-z0-9][a-z0-9_]*", str(k)):
            out.append(f"{where}: id must be lower_snake_case")
        if not isinstance(e, dict):
            out.append(f"{where}: not a dict")
            continue
        if not str(e.get("desc") or "").strip():
            out.append(f"{where}: no desc")
        for f in ("fits", "avoid"):
            bad = [t for t in (e.get(f) or []) if t not in TAGS]
            if bad:
                out.append(f"{where}: unknown {f} tags {bad}")
        if e.get("tier") not in TIERS:
            out.append(f"{where}: tier {e.get('tier')!r}")
        if e.get("cost") not in COSTS:
            out.append(f"{where}: cost {e.get('cost')!r}")
        if e.get("status") not in STATUSES:
            out.append(f"{where}: status {e.get('status')!r}")
        for f in ("requires", "excludes"):
            if not isinstance(e.get(f, {}), dict):
                out.append(f"{where}: {f} must be {{axis: [ids]}}")
    return out


# ── glow (SPEC 7.6: ONE family per title, strength from genome.glow.strength) ───────────────────────────────────
_GLOW_WORLDS = ["void_black", "navy_falloff", "glass_dark", "charcoal_light"]          # creative GROUNDS ids
# params.layers = the text WS's reference implementation (textfx.py, libass), so creative / photofx / maps can match
# it: per layer (colour source, opacity at strength 0.6, outline radius and blur, both as a fraction of the type
# size). Opacity scales linearly with strength (strength / 0.6); colour "glow" = genome palette glow (accent lighter).
GLOW_FAMILIES = {
    "none": entry("no glow at all: crisp type and objects, the documentary default",
                  params={"layers": [], "core": "drop shadow 0.028 size, 55 % black, blur 0.4"}),
    "soft": entry("a wide soft DARK blur halo around the letters (black, 34 % at strength 0.6) that only lifts type "
                  "off busy footage — a shadow, not a light",
                  params={"layers": [["#000000", 0.34, 0.16, 0.32]], "core": "as none"}),
    "bloom": entry("bright parts bleed light: threshold, quarter-res blur, screen blend; for night / screen-lit "
                   "material", tier="stylised", tragedy_ok=False, avoid=["tragedy"],
                   requires={"world": _GLOW_WORLDS},
                   params={"layers": [["glow+35% white", 0.42, 0.05, 0.12], ["glow", 0.24, 0.2, 0.42]]}),
    "neon": entry("tight saturated tube glow in the accent hue around strokes and type; tech, internet, nightlife",
                  fits=["tech", "internet", "gaming", "crime_org"], avoid=["tragedy", "history_old"],
                  tier="stylised", tragedy_ok=False, requires={"world": _GLOW_WORLDS},
                  params={"layers": [["glow saturated", 0.62, 0.035, 0.05], ["glow saturated", 0.38, 0.11, 0.18],
                                     ["glow saturated", 0.2, 0.28, 0.5]], "core": "fill = glow + 72 % white"}),
    "halo": entry("a soft round light behind a subject or a number, like a museum spot", tragedy_ok=True,
                  params={"layers": [], "shape": "ellipse 1.24 w x 1.9 h behind the block, blur 0.7 radius, "
                                                 "glow + 25 % white at 32 % (strength 0.6)"}),
    "rim": entry("a thin bright edge light on the outline of an object or letter (cut-outs, maps' coast line)",
                 params={"layers": [["#000000", 0.32, 0.1, 0.22]], "core": "outline 0.022 size, glow + 25 % white"}),
    "halation": entry("film halation: warm red-orange fringe around highlights, the analog-film glow; strength "
                      "capped at 0.3 on paper worlds and tragedies", fits=["history_modern", "history_old", "any"],
                      params={"max_strength_tragedy": 0.3,
                              "layers": [["#FF5A1E", 0.42, 0.04, 0.08], ["#FF7A30", 0.2, 0.13, 0.3]],
                              "core": "fill warmed toward #FFE7CC"}),
}
GLOW_STRENGTH = (0.0, 1.0)            # genome.glow.strength range; worlds cap it

# ── textures of full-screen graphics (creative.TEXTURES, SPEC 2.1) ──────────────────────────────────────────────
TEXTURES = {
    "none": entry("clean digital surface"),
    "grain": entry("fine moving film grain over the graphic (<= 6 %)"),
    "paper": entry("paper fibre and tooth under the ink", requires={"world": ["paper_desk", "newsprint", "cork_board",
                                                                             "light_table"]}),
    "film_gate": entry("the graphic as a projected frame: soft gate edge, slight weave, flicker", tier="stylised"),
    "halftone": entry("print halftone dots in shadows and photos, newspaper reproduction",
                      fits=["history_modern", "politics", "crime_org", "any"]),
    "vhs": entry("analog tape: chroma bleed, head-switch line, soft — ONLY for material that really was tape "
                 "(1975-2005)", tier="stylised", tragedy_ok=False, avoid=["tragedy", "history_old"],
                 requires={"era": ["1975-2005"]}),
}

CASES = {
    "upper": entry("CAPITALS with tracking — labels, datelines, stamps"),
    "title": entry("Title Case — names and headings"),
    "sentence": entry("Sentence case — quiet editorial type"),
}

# ── where text over footage sits (textfx.PLACEMENTS, SPEC 7.10) ─────────────────────────────────────────────────
PLACEMENTS = {
    "lower_left": entry("classic lower-left name/role block above the caption zone"),
    "centre_small": entry("small centred line in the lower middle, very quiet"),
    "dateline_credit": entry("top-left place / date stamp like a news dateline"),
    "right_panel": entry("a column from 60 % of the width over a long feathered dark gradient, a thin accent rule "
                         "beside the block only"),
    "full_bleed": entry("one huge line filling the frame for a beat (numbers, a single word)", tier="stylised"),
    "vertical_side": entry("type set vertically along the left edge (bottom-to-top, from above the captions), or the "
                           "right edge (top-to-bottom) when the shot's logo sits on the left", tier="stylised",
                           tragedy_ok=False),
    "letterbox_bar": entry("text living inside the black scope bars (needs a scope frame)",
                           requires={"frame": ["scope_239", "scope_200"]}),
    "hud_corners": entry("data in the four corners like a camera / ops HUD", tier="stylised", tragedy_ok=False,
                         fits=["tech", "war", "espionage", "space", "gaming"]),
    "top_centre": entry("one line top centre, like a chapter running head"),
}

# ── safe area per footage FRAME (the fx workstream measures and owns the numbers; = devices.SAFE_AREA) ──────────
# x0, y0, x1, y1 of the PICTURE inside the 1920x1080 output; text should also keep a 5 % title-safe inset inside it.
SAFE_AREA = {     # fx 10-03: = devices.SAFE_AREA, the exact picture rectangles devices.py draws (measured on renders)
    "full": {"x0": 0, "y0": 0, "x1": 1920, "y1": 1080},
    "scope_239": {"x0": 0, "y0": 138, "x1": 1920, "y1": 942},       # bars 138 px (2.39:1 picture 804 px tall)
    "scope_200": {"x0": 0, "y0": 60, "x1": 1920, "y1": 1020},       # bars 60 px (2.00:1 picture 960 px tall)
    "pillar_43_on_blurred_self": {"x0": 240, "y0": 0, "x1": 1680, "y1": 1080},   # 1440x1080 picture
    "inset_keyline": {"x0": 110, "y0": 62, "x1": 1810, "y1": 1018},  # 1696x952 picture + 2 px keyline
    "film_gate": {"x0": 64, "y0": 36, "x1": 1856, "y1": 1044},       # 1792x1008 gate, corners rounded r 40
}
TITLE_SAFE = 0.05

# ── sound cue names (sfx.BANK today + cue names sfx.mix knows + the new synth voices the sound WS adds) ────────
SOUNDS_EXISTING = ("whoosh", "whoosh_out", "hit", "riser", "tap", "paper", "shutter", "click", "tape", "static",
                   "typekey", "boing", "ping", "sting", "cash", "pop", "hum", "bd808", "sd808", "cp808", "ch808",
                   "oh808", "cb808", "rs808", "tom808", "kickac", "crackle", "scribble", "tapestick", "crowd",
                   "hit_file", "riser_file", "whoosh_file", "shutter_file", "click_file", "crowd_file")
SOUNDS_NEW = ("glitch", "braam", "sub_drop", "whip", "reverse", "heartbeat", "clock_tick", "radio", "film_burn",
              "teletype", "blip8", "coin", "cassette_stop", "servo", "flash", "stamp", "rumble")
SOUNDS = {n: {"status": "existing"} for n in SOUNDS_EXISTING}
SOUNDS.update({n: {"status": "planned"} for n in SOUNDS_NEW})     # until sound adds them, sfx ignores the name
# a mark may also name a recording directly: "file:sfx/es/strata/montage_tick_1.wav" (path under assets/)

# ── ffmpeg 5.1 video filter allowlist ───────────────────────────────────────────────────────────────────────────
# Source: https://raw.githubusercontent.com/FFmpeg/FFmpeg/n5.1/libavfilter/allfilters.c (ff_vf_*, ff_vsrc_*, ff_avf_*),
# fetched 2026-10-03. Hardware variants (_opencl/_vulkan/_cuda/_qsv/_vaapi/_npp/_videotoolbox), coreimage and the
# filters that need optional external libraries (libplacebo, lensfun, frei0r, libvmaf, ocr, ocv, zmq, dnn_*, sr,
# vidstab*, zscale) are left OUT: a pod or a buyer's build may not have them. Also out (checked against the Mac's
# ffmpeg 8.1 `-filters` on 10-03): derain (dnn), iccdetect/iccgen (lcms2) and pp (libpostproc, gone in 8.x) — shipped
# code must run on 5.1 pods AND on current builds. vstack added after a diff with the fetched list.
_VF_51 ="""addroi alphaextract alphamerge amplify ass atadenoise avgblur bbox bench bilateral bitplanenoise
blackdetect blackframe blend blockdetect blurdetect bm3d boxblur bwdif cas chromahold chromakey chromanr
chromashift ciescope codecview colorbalance colorchannelmixer colorcontrast colorcorrect colorize colorkey colorhold
colorlevels colormap colormatrix colorspace colortemperature convolution convolve copy cover_rect crop cropdetect cue
curves datascope dblur dctdnoiz deband deblock decimate deconvolve dedot deflate deflicker dejudder delogo
deshake despill detelecine dilation displace doubleweave drawbox drawgraph drawgrid drawtext edgedetect elbg entropy
epx eq erosion estdif exposure extractplanes fade feedback fftdnoiz fftfilt field fieldhint fieldmatch fieldorder
fillborders find_rect floodfill format fps framepack framerate framestep freezedetect freezeframes fspp gblur geq
gradfun graphmonitor grayworld greyedge guided haldclut hflip histeq histogram hqdn3d hqx hstack hsvhold hsvkey hue
huesaturation hwdownload hwmap hwupload hysteresis identity idet il inflate interlace interleave
kerndeint kirsch lagfun latency lenscorrection limitdiff limiter loop lumakey lut lut1d lut2 lut3d lutrgb lutyuv
maskedclamp maskedmax maskedmerge maskedmin maskedthreshold maskfun mcdeint median mergeplanes mestimate metadata
midequalizer minterpolate mix monochrome morpho mpdecimate msad multiply negate nlmeans nnedi noformat noise
normalize null oscilloscope overlay owdenoise pad palettegen paletteuse perms perspective phase photosensitivity
pixdesctest pixelize pixscope pp7 premultiply prewitt pseudocolor psnr pullup qp random readeia608 readvitc
realtime remap removegrain removelogo repeatfields reverse rgbashift roberts rotate sab scale scale2ref scdet scharr
scroll segment select selectivecolor sendcmd separatefields setdar setfield setparams setpts setrange setsar settb
shear showinfo showpalette shuffleframes shufflepixels shuffleplanes sidedata signalstats signature siti smartblur
sobel split spp ssim stereo3d streamselect subtitles super2xsai swaprect swapuv tblend telecine thistogram threshold
thumbnail tile tinterlace tlut2 tmedian tmidequalizer tmix tonemap tpad transpose trim unpremultiply unsharp untile
uspp v360 vaguedenoiser varblur vectorscope vflip vfrdet vibrance vif vignette vmafmotion vstack w3fdif waveform weave
xbr xcorrelate xfade xmedian xstack yadif yaepblur zoompan"""
_VSRC_51 = """allrgb allyuv cellauto color colorchart colorspectrum gradients haldclutsrc life mandelbrot mptestsrc
nullsrc pal75bars pal100bars rgbtestsrc sierpinski smptebars smptehdbars testsrc testsrc2 yuvtestsrc"""
_AVF_51 = """abitscope adrawgraph agraphmonitor ahistogram aphasemeter avectorscope concat showcqt showfreqs
showspatial showspectrum showspectrumpic showvolume showwaves showwavespic"""
FFMPEG51 = frozenset((_VF_51 + " " + _VSRC_51 + " " + _AVF_51).split())
FORBIDDEN = {"bloom": "no such filter in any ffmpeg: glow = split + gblur + blend",
             "libplacebo": "external library, not on the pods",
             "zscale": "needs libzimg; use colorspace / scale",
             "lensfun": "external library", "frei0r": "external library"}


def _split_graph(fragment: str) -> list:
    """The filter elements of a filtergraph fragment: split on , and ; outside quotes, honouring \\ escapes."""
    parts, cur, quote, esc = [], [], False, False
    for ch in str(fragment or ""):
        if esc:
            cur.append(ch)
            esc = False
            continue
        if ch == "\\":
            cur.append(ch)
            esc = True
            continue
        if ch == "'":
            quote = not quote
            cur.append(ch)
            continue
        if ch in ",;" and not quote:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def filters_in(fragment: str) -> list:
    """[(name, args)] of every filter in a fragment (leading/trailing [labels] removed)."""
    out = []
    for el in _split_graph(fragment):
        el = re.sub(r"^(\s*\[[^\]]*\]\s*)+", "", el)
        el = re.sub(r"(\s*\[[^\]]*\]\s*)+$", "", el)
        m = re.match(r"([A-Za-z0-9_]+)(?:@[A-Za-z0-9_]+)?\s*(?:=(.*))?$", el, re.S)
        if m:
            out.append((m.group(1), m.group(2) or ""))
        elif el:
            out.append((el, ""))
    return out


def check_vf(fragment: str) -> list:
    """Problems of an ffmpeg filter fragment on ffmpeg 5.1 ([] = fine): a filter outside FFMPEG51, a forbidden one,
    drawtext without fontfile=. A leading comma (hook fragments start with ",") is fine."""
    probs = []
    for name, args in filters_in(str(fragment or "").lstrip(",")):
        low = name.lower()
        if low in FORBIDDEN:
            probs.append(f"{name}: {FORBIDDEN[low]}")
        elif low.endswith(("_videotoolbox", "_opencl", "_vulkan", "_cuda", "_qsv", "_vaapi", "_npp")):
            probs.append(f"{name}: hardware filter, not on every machine")
        elif low not in FFMPEG51:
            probs.append(f"{name}: not in ffmpeg 5.1 (farm pods run Debian bookworm 5.1)")
        if low == "drawtext" and "fontfile" not in args:
            probs.append("drawtext without fontfile= (pods have no system fonts)")
    return probs


def assert_vf(fragment: str) -> str:
    """The fragment itself, or ValueError naming what ffmpeg 5.1 would not run."""
    probs = check_vf(fragment)
    if probs:
        raise ValueError("; ".join(probs))
    return fragment
