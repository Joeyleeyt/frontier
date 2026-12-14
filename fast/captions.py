"""FAST / SURGE captions — the one caption line of the FAST style: mid-frame, hard on the spoken word, riding over
every cut, flash and black frame (one ASS file, burned by make_video._final_mux over the finished film).

  glow    CAP-A  italic serif + ONE bold-sans stress word per page, white #FCFCFB, 5-layer soft white halo,
                 baseline 538 @1080; the page is laid out once and its words switch on IN PLACE
  shadow  CAP-B  heavy italic grotesk (Inter Black, slanted), white + hard black drop shadow (+4.5,+4.5) blur 1.5,
                 baseline 556 @1080; the page swaps whole
  paper          black-on-white karaoke pages (K1 grey blurred preview -> words snap black, K2 word build, K3 one
                 word per beat, punch = the word alone at 2.0x/3.2x) on a flat #FEFEFE or a scanline-disc page, the
                 canvas painted in the ASS itself (canvas "none" when the renderer paints it)
Fitted on the two FAST references (frontier_refs/fast/captions: LOG.md, cmp_*.jpg). Pages: 1-3 words of one phrase.

API
  build_captions(words, mode, out, w=1920, h=1080, plan=None, lang="", cap=None) -> Path
      words  [{"w","s","e"}] | [(word, start, end)] | a words.json / words_heard.json path
      mode   "glow" (CAP-A) | "shadow" (CAP-B); paper pages come from plan["paper"] in either mode
      plan   dict from the FAST timeline, every key optional, times in seconds, y in px @1080:
               mute   [[a,b]]  no caption: the picture spells the words (title card, headline, screen with the name)
               wash   [[a,b]]  a white burn / light leak washes the caption out (it sits under them)
               bright [[a,b]]  CAP-A over a bright plate: fill #080300, no glow
               paper  [{"t0","t1","kind":"K1|K2|K3|punch","canvas":"flat|disc|none","scale","carry","text"}]
               hero   [{"t0","t1"}]  the word said in the span alone at 3.2x (serif, 3-frame bloom entry)
               split  [{"t0","t1"}]  the page's words pushed to the frame edges (a centred face)
               y      [{"t0","t1","y"}]  baseline moved to clear on-screen text
               stress [word index | word start s]  the director's stress words (CAP-A), replaces the picker
               chips  [{"t0","t1","name","fact","side"}]  r3 entity chips ("TSMC · Taiwan", top-left pill, >= 1.2 s;
                      chip_plan(edl items) makes them from the items' entity/class/fact; side left|right|auto)
               family, accent  the chip rule's colour (chip_accent)
               breath [[a,b]]  breath canvases: the current page holds over them (law 7), never muted
               plate + items   plate_scan() of the film + the EDL shots [{id,f0,f1}] (fps): CAP-A ink per frame
                               under the page's own box, pages moved off on-screen text / yielding to their own
                               words (tesseract optional); replaces "bright"; r3: + YuNet faces (face_scan) —
                               a page on a face splits to the edges, slides aside or moves down (_face_move)
  captions(eng, srt, out_ass, mute, style, cap) -> Path   the make_video hook (look.captions.mode "fast")
  srt_words(eng, srt) -> [(word, start, end)]              the subtitle words on the voice's clock
  pages(words, mode="glow", lang="") -> [page dicts]       the page logic alone (tests, the timeline)
"""
from __future__ import annotations

import json
import re
from pathlib import Path

FRONTIER = Path(__file__).resolve().parent.parent
FONTS = FRONTIER / "assets" / "fonts"
F = 1.0 / 30                      # one frame: words come up 2 f before they are said (t1 -0.05 s, t2 -0.10 s median)

# ── CAP-A glow duo (t1). Sizes are the EM @1080; libass sizes a font by its win line height, so fs = em * ratio ──
A_EM = 76.0                       # fitted 10-13 on t1 5.47/36.22/3.90/1.00 s (widths; x-height then ~4 % tall)
A_BASE = 538                      # baseline @1080 on every page (0.499 H)
A_FILL = "FCFCFB"
A_SERIF_SP = 3.5                  # serif letter-spacing px @1080 (the ref "into" is ~7 % wider than Georgia)
A_SERIF_BOLD = 1.3                # fill-coloured outline px: thickens a 400 serif (Georgia/Lora) to the ref's ~600
# (border, blur, outline alpha) of the halo copies under the fill — re-fitted 10-13 on t1 5.20 s: mean |err| 1.4/255
A_GLOW = ((1, 3, 0x60), (6, 14, 0xC4), (26, 40, 0xD2), (110, 100, 0xF4), (220, 100, 0xF0))
A_SANS_GLOW = (0.45, 0.55)        # stress-word halo opacity = a + b * its share of the page width: "$5 trillion."
                                  # was d45 50 vs t1 43 (fitted 10-14 on $5 trillion./three engineers/Nvidia.)
A_SANS_WEIGHT = 800               # the stress word: Inter ExtraBold (700 = Inter Bold, 900 = Inter Black)
A_DARK = "080300"                 # fill on a bright plate (no glow)
VEIL, VEIL_A = (9, 16), 0xB4       # fix-v4 10-14: dark veil (border, blur px @1080, alpha) under the glow
# ── CAP-B shadow italic (t2) ──
B_EM = 46.3                       # fitted 10-13 on t2 13.0/41.0/47.0 s: white box within 2 px, shadow within 4
B_BASE = 556                      # 0.515 H
B_SHADOW = (4.5, 4.5, 1.5)        # dx, dy, blur px @1080, #000000 100 %
B_SLANT = 0.0                     # \fax shear of the upright Inter Black (0 = libass's own synthetic italic)
# ── PAPER pages (t2) ──
P_EM, P_EM_DISC = 52.0, 42.0      # fitted 10-13 on t2 8.45 / 56.30 s by line width (cap ~37 / ~30 px)
P_SP = -4.6                       # tracking px @1080 at P_EM (scaled with the size): the ref is very tight
P_BASE = 553
P_GREY = "C6C6C6"                 # unspoken preview core, blurred
P_GREY_BLUR = 2.5
PAPER_BG, DISC_BG = "FEFEFE", "FBFBFB"
PUNCH_CAP_CENTRE = 538

PAGE_MAX_WORDS = 3
PAGE_CHARS = {"glow": 22, "shadow": 18}


def _font_info(path: Path, index: int = 0):
    """(line ratio, descent, cap height, x-height) in em of a font file, from its OS/2 table (libass uses win metrics)."""
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(str(path), fontNumber=index, lazy=True)
        upm, os2 = float(f["head"].unitsPerEm), f["OS/2"]
        return ((os2.usWinAscent + os2.usWinDescent) / upm, os2.usWinDescent / upm,
                (getattr(os2, "sCapHeight", 0) or 0.7 * upm) / upm, (getattr(os2, "sxHeight", 0) or 0.5 * upm) / upm)
    except Exception:                                   # noqa: BLE001 - a fair default
        return 1.2, 0.24, 0.72, 0.53


_FACES: dict = {}


def faces(cap: dict | None = None) -> dict:
    """{role: {"fn": libass family, "tags": ass tags, "file": Path, "ratio", "desc", "capr", "xh"}} — the faces this
    machine can render. serif: Gelasio Italic (when bundled) > Georgia Italic (macOS system) > Lora Italic (bundled)."""
    cap = cap or {}
    key = json.dumps({k: cap.get(k) for k in ("serif_font", "sans_font", "sans_weight")}, sort_keys=True)
    if key in _FACES:
        return _FACES[key]
    out = {}

    def put(role, fn, tags, path, index=0, thick=0.0):
        r, d, c, x = _font_info(Path(path), index) if path and Path(path).exists() else (1.2, 0.24, 0.72, 0.53)
        out[role] = {"fn": fn, "tags": tags, "file": Path(path) if path else None, "ratio": r, "desc": d,
                     "capr": c, "xh": x, "thick": thick}

    gel = sorted(FONTS.glob("Gelasio-*Italic*.ttf"), key=lambda p: (0 if "SemiBold" in p.name else
                                                                   1 if "Medium" in p.name else 2))
    georgia = [p for p in (Path("/System/Library/Fonts/Supplemental/Georgia Italic.ttf"),
                           Path("/Library/Fonts/Georgia Italic.ttf"),
                           Path("/usr/share/fonts/truetype/msttcorefonts/Georgia_Italic.ttf"),
                           Path("/usr/share/fonts/truetype/msttcorefonts/georgiai.ttf")) if p.exists()]
    if cap.get("serif_font"):
        put("serif", str(cap["serif_font"]), "\\i1\\b0", None, thick=float(cap.get("serif_thick") or 0))
    elif gel:                                           # a 500-600 cut needs no thickening
        put("serif", _family(gel[0]), "\\i1\\b0", gel[0], thick=0.0 if re.search("Medium|SemiBold", gel[0].name) else A_SERIF_BOLD)
    elif georgia:
        put("serif", "Georgia", "\\i1\\b0", georgia[0], thick=A_SERIF_BOLD)
    else:
        put("serif", "Lora", "\\i1\\b0", FONTS / "Lora-Italic.ttf", thick=A_SERIF_BOLD)
    sw = int(cap.get("sans_weight") or A_SANS_WEIGHT)
    fn, tags, fp = {700: ("Inter", "\\i0\\b1", "Inter-Bold.ttf"), 800: ("Inter ExtraBold", "\\i0\\b0", "Inter-ExtraBold.ttf"),
                    900: ("Inter Black", "\\i0\\b0", "Inter-Black.ttf")}.get(sw, ("Inter", "\\i0\\b1", "Inter-Bold.ttf"))
    put("sans", str(cap.get("sans_font") or fn), tags, FONTS / fp)
    put("shadow", "Inter Black", ("\\i0\\b0\\fax%.3f" % -B_SLANT) if B_SLANT else "\\i1\\b0", FONTS / "Inter-Black.ttf")
    disp = FONTS / "InterDisplay-ExtraBold.ttf"
    if disp.exists():
        put("paper", "Inter Display ExtraBold", "\\i0\\b0", disp)
    else:
        put("paper", "Inter", "\\i0\\b1", FONTS / "Inter-Bold.ttf")
    put("punch", "Inter Display Black", "\\i0\\b0", FONTS / "InterDisplay-Black.ttf")
    put("chip", "Inter", "\\i0\\b1", FONTS / "Inter-Bold.ttf")             # r3: the entity chip's name / fact
    put("chip2", _family(FONTS / "Inter-SemiBold.ttf") if (FONTS / "Inter-SemiBold.ttf").exists() else "Inter",
        "\\i0\\b0", FONTS / "Inter-SemiBold.ttf")
    _FACES[key] = out
    return out


def _family(path: Path) -> str:
    """The legacy family name (name ID 1) libass matches on — "\\fnInter\\b900" silently falls back otherwise."""
    try:
        from fontTools.ttLib import TTFont
        return str(TTFont(str(path), lazy=True)["name"].getDebugName(1))
    except Exception:                                   # noqa: BLE001
        return path.stem.split("-")[0]


# ── words ────────────────────────────────────────────────────────────────────────────────────────────────────────
def load_words(src) -> list:
    """[(word, start, end)] from a words.json ({"w","s","e"} / {"word","start","end"}), a words_heard.json
    ([word, start, end]) or a list of either. A whisper split ("U" ".S.", "11" ".5") is glued back to its word."""
    if isinstance(src, (str, Path)):
        src = json.loads(Path(src).read_text(encoding="utf-8"))
    out = []
    for x in src or []:
        if isinstance(x, dict):
            w, s, e = x.get("w", x.get("word", x.get("text", ""))), x.get("s", x.get("start")), x.get("e", x.get("end"))
        else:
            w, s, e = x[0], x[1], x[2]
        w = str(w).strip()
        if not w or s is None:
            continue
        s, e = float(s), float(e if e is not None else s + 0.2)
        if out and (re.match(r"^[.,%'’]\S", w) or re.fullmatch(r"[^\w$€£]+", w)):
            pw, ps, _pe = out[-1]
            out[-1] = (pw + w, ps, max(e, ps))
            continue
        out.append((w, s, max(e, s + 0.02)))
    return out


_STOP = {
    "en": "a an the and or but so of to in on at by for with from into onto as is are was were be been being am it its "
          "it's he she they we you i his her their our your my me him them us this that these those there here who whom "
          "which what when where why how not no do does did have has had will would can could should may might must just "
          "than then also very too all any each every some such up out over about again once only even still if because "
          "while he's she's they're we're you're i'm that's there's it'll",
    "cs": "a i ale nebo že se si je jsou byl byla bylo byli být to ten ta to ty tu na v ve do z ze s k ke o od po pro při "
          "za před pod nad u jak jako když kde co kdo který která které jeho její jejich jsem jsi jsme jste by aby už "
          "ještě jen také tak než ani tam tady on ona oni my vy já mu mi mě ho jí jim nás vás svůj své svou",
    "pl": "i a ale lub albo że się to ten ta te tę w we na do z ze o od po przez dla przy za przed pod nad u jak jako gdy "
          "kiedy gdzie co kto który która które jego jej ich jest są był była było byli być by aby już jeszcze tylko też "
          "tak niż ani tam tu nie on ona oni my wy ja mu mi mnie go jej im nas was swój swoje",
    "de": "der die das den dem des ein eine einen einem einer eines und oder aber dass sich es ist sind war waren sein "
          "zu in im an am auf aus bei mit nach von vom zum zur für über unter vor wie als wenn wo was wer welche welcher "
          "er sie wir ihr ich du nicht noch nur auch so dann schon hat haben hatte wird werden kann man ihm ihn uns",
}
_STOP = {k: set(v.split()) for k, v in _STOP.items()}
_CONJ = set("and but because which who that while so when if a i ale protože který která které že když a ale bo "
            "który która które że gdy und aber weil der die das dass wenn".split())
_SCALE = re.compile(r"^(thousand|million|billion|trillion|percent|%|tisíc\w*|milion\w*|miliard\w*|bilion\w*|procent\w*|"
                    r"tysi\w*|mln|mld|bln|tys\.?|mio\.?|mrd\.?|millionen|milliarden|billionen|prozent|tausend|"
                    r"dollars?|dolar\w*|euro|eur|korun\w*|kč|złot\w*|zł|years?|let|lat|jahre\w*|kilomet\w*|km|"
                    r"square|sq|feet|ft|metr\w*|m²|meter\w*)[,.;:!?]*$", re.I)
_END = re.compile(r"[.!?…]['\"”’»)]*$")
_BREAK = re.compile(r"[,.;:!?…—–]['\"”’»)]*$")
# spelled numbers: "thirty days", "three engineers", "tens of thousands" stay on one page (fix-captions 10-14)
_NUMW = set("""zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred hundreds thousand thousands
million millions billion billions trillion trillions dozen dozens tens half
nula dva dvě tři čtyři pět šest sedm osm devět deset jedenáct dvanáct třináct patnáct dvacet třicet
čtyřicet padesát šedesát sedmdesát osmdesát devadesát sto sta set tisíc tisíce milion miliony milionů miliarda miliardy
miliard desítky stovky tisíce statisíce
dwa dwie trzy cztery pięć sześć siedem osiem dziewięć dziesięć dwanaście dwadzieścia trzydzieści czterdzieści
pięćdziesiąt tysiąc tysiące tysięcy milionów miliony miliardów dziesiątki setki
eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf zwanzig dreißig vierzig fünfzig hundert tausend
millionen milliarde milliarden dutzend dutzende hunderte tausende zehntausende""".split())
_NUM_PLURAL = set("tens hundreds thousands millions billions dozens desítky stovky tisíce statisíce dziesiątki setki "
                  "tysiące hunderte tausende dutzende".split())
_NUM_OF = {"of", "z", "ze", "von"}
_ARTICLE = set("a an the der die das den dem des ein eine einen einem einer".split())


def _numeric(w: str) -> bool:
    return bool(re.search(r"\d", w)) or _bare(w) in _NUMW


def _lang(lang: str) -> str:
    low = str(lang or "").lower()
    for code, names in (("cs", ("cs", "cz", "czech", "češ")), ("pl", ("pl", "polish", "pols")),
                        ("de", ("de", "german", "deutsch", "něm"))):
        if low.startswith(names) or any(n in low for n in names[2:]):
            return code
    return "en"


def _bare(w: str) -> str:
    return re.sub(r"[^\w'’]", "", w.lower()).replace("’", "'")


def _is_func(w: str, lang: str) -> bool:
    b = _bare(w)
    return b in _STOP.get(lang, _STOP["en"])


def _bound(a: str, b: str, lang: str, a_sentence_start: bool) -> bool:
    """No page break between a and b: a number and its scale/unit, or a name ("Elon Musk", "Federal Reserve")."""
    if (re.search(r"\d", a) or _SCALE.match(a)) and (_SCALE.match(b) or re.match(r"^[\d.,]+[%²]?[,.;:!?]*$", b)) \
            and not _BREAK.search(a):
        return True
    if _BREAK.search(a):
        return False
    if _numeric(a) and (_numeric(b) or not _is_func(b, lang)):
        return True                                     # "thirty days", "three engineers", "One server"
    if lang == "de":
        return False
    if lang == "en" and re.search(r"['’]s$", a) and not _is_func(b, lang):
        return True                                     # "Denny's booth", "TSMC's factories"
    cap_a, cap_b = a[:1].isupper(), b[:1].isupper()
    return cap_a and cap_b and not _is_func(a, lang) and not _is_func(b, lang) and (not a_sentence_start or len(a) > 2)


_MONTHS = set("""january february march april may june july august september october november december
ledna února března dubna května června července srpna září října listopadu prosince leden únor březen duben květen
červen červenec srpen říjen listopad prosinec stycznia lutego marca kwietnia maja czerwca lipca sierpnia września
października listopada grudnia januar februar märz april mai juni juli august september oktober november dezember""".split())


def _ordinal(W: list, k: int) -> bool:
    """ "29." in "29. listopadu" / "28. Dezember" / "o 2. w nocy" is a day or an ordinal, not a sentence end."""
    if k + 1 >= len(W) or not re.fullmatch(r"\d{1,2}\.", W[k][0]):
        return False
    b = W[k + 1][0]
    return b[:1].islower() or _bare(b) in _MONTHS


def _glued(W: list, k: int, lang: str, starts: set) -> bool:
    """no page break between word k and k+1 — _bound plus the counted-quantity chain "tens of thousands"."""
    a, b = W[k][0], W[k + 1][0]
    if _ordinal(W, k):
        return True
    if _bound(a, b, lang, k in starts):
        return True
    if _BREAK.search(a):
        return False
    nxt = W[k + 2][0] if k + 2 < len(W) else ""
    if _bare(a) in _NUM_PLURAL and _bare(b) in _NUM_OF and _numeric(nxt):
        return True                                     # "tens | of" ...
    if _bare(a) in _NUM_OF and _numeric(b) and k > 0 and _bare(W[k - 1][0]) in _NUM_PLURAL:
        return True                                     # ... "of | thousands"
    return False


def _chunk(toks: list, mode: str, lang: str, starts: set) -> list:
    """Split one phrase (indices into the word list) into pages of 1-3 words: 2 is the default (glow mean 2.0,
    shadow 1.8), a lone leftover is avoided, names/numbers never split, a page does not end on an article."""
    n = len(toks)
    if n <= 1:
        return [toks] if toks else []
    one, three = (0.5, 0.6) if mode == "glow" else (0.3, 0.9)     # t1: 28 one-word : 27 three-word pages; t2 37 : 12
    limit = PAGE_CHARS.get(mode, 20)
    W = _CHUNK_WORDS

    def cost(i, j):
        L = j - i
        if L > PAGE_MAX_WORDS:
            return 1e9
        ws = [W[k] for k in toks[i:j]]
        chars = sum(len(w[0]) for w in ws) + L - 1
        c = {1: one, 2: 0.0, 3: three}[L]
        if chars > limit and L > 1:
            c += (chars - limit) * 0.15
        span = ws[-1][2] - ws[0][1]
        if span > 1.1 and L > 1:
            c += span - 1.1
        if j < n:                                        # the cut after this page
            a, b = W[toks[j - 1]][0], W[toks[j]][0]
            if _glued(W, toks[j - 1], lang, starts):
                c += 5.0                                 # never split a name, a number or a counted noun
            elif j >= 2 and _numeric(W[toks[j - 2]][0]) and not _BREAK.search(W[toks[j - 2]][0]) \
                    and not _is_func(a, lang) and not _is_func(b, lang) and not _BREAK.search(a):
                c += 0.4                                 # "One server | rack": the counted noun may be a compound
            if _is_func(a, lang) and len(_bare(a)) <= 4 and not _BREAK.search(a):
                c += 1.5 if _bare(a) in _ARTICLE else 0.8   # "the | toxic": an article/preposition leads, never ends
            if _bare(b) in _CONJ:
                c -= 0.2
            c -= min(0.3, max(0.0, W[toks[j]][1] - W[toks[j - 1]][2]) * 2.0)   # the voice's own micro-pause
        if L == 1 and n >= 2:
            if _is_func(W[toks[i]][0], lang) and not _BREAK.search(W[toks[i]][0]):
                c += 0.4                                 # "und |": a lone function word is no beat
            if j == n:
                c += 0.6                                 # a lone leftover joins the page before it (bible 4.0)
            elif i == 0 and not _is_func(W[toks[0]][0], lang) and not _is_func(W[toks[1]][0], lang):
                c += 0.3                                 # "Crypto | miners": a lone lead word splits its phrase
            elif i > 0 and not _BREAK.search(W[toks[i]][0]) and not _is_func(W[toks[i - 1]][0], lang):
                c += 0.3                                 # "server | rack |", "German | stock": a lone middle word
        return c

    best = [0.0] + [1e18] * n
    back = [0] * (n + 1)
    for j in range(1, n + 1):
        for i in range(max(0, j - PAGE_MAX_WORDS), j):
            v = best[i] + cost(i, j)
            if v < best[j]:
                best[j], back[j] = v, i
    out, j = [], n
    while j > 0:
        out.append(toks[back[j]:j])
        j = back[j]
    return out[::-1]


_CHUNK_WORDS: list = []


def pages(words, mode: str = "glow", lang: str = "", stress=None, drop_and: bool = True) -> list:
    """The caption pages: [{"words": [{"w","s","e","i","on"}], "on", "off", "stress": local index or -1}].
    on = first word - 2 f, or loaded into a pause 0.15 s after the last word; off = the next page's on, or the last
    word + 0.05 s before a pause > 0.35 s. glow: a word gets its own reveal unless it follows < 4 f after the
    previous reveal (or a short function word < 6 f before); shadow: the page comes up whole."""
    global _CHUNK_WORDS
    W = load_words(words)
    lang = _lang(lang)
    _CHUNK_WORDS = W
    starts = {0} | {k + 1 for k, w in enumerate(W) if _END.search(w[0]) and not _ordinal(W, k)}
    keep = [k for k, w in enumerate(W)
            if not (drop_and and lang == "en" and k in starts and _bare(w[0]) == "and" and k + 1 < len(W))]
    phrases, cur = [], []
    for n, k in enumerate(keep):
        cur.append(k)
        nxt = keep[n + 1] if n + 1 < len(keep) else None
        if nxt is None or (_BREAK.search(W[k][0]) and not _ordinal(W, k)) or W[nxt][1] - W[k][2] > 0.35 \
                or nxt in starts:
            phrases.append(cur)
            cur = []
    chunks = [c for ph in phrases for c in _chunk(ph, mode, lang, starts)]
    out = []
    for c in chunks:
        out.append({"words": [{"w": W[k][0], "s": W[k][1], "e": W[k][2], "i": k} for k in c], "stress": -1})
    for n, p in enumerate(out):
        first = p["words"][0]
        on = first["s"] - 2 * F
        if first["i"] > 0:
            prev_e = W[first["i"] - 1][2]
            on = min(on, prev_e + 0.15) if first["s"] - prev_e > 0.25 else on
        if n:
            on = max(on, out[n - 1]["on"] + 2 * F)
        p["on"] = max(0.0, on)
        last_r = p["on"]
        for j, w in enumerate(p["words"]):
            r = p["on"] if not j else max(p["on"], w["s"] - 2 * F)
            if j and (mode != "glow" or r - last_r < 0.1 or
                      (_is_func(p["words"][j - 1]["w"], lang) and len(_bare(p["words"][j - 1]["w"])) <= 3
                       and r - last_r < 0.25)):
                r = last_r
            w["on"] = last_r = r
    for n, p in enumerate(out):
        last_e = p["words"][-1]["e"]
        if n + 1 < len(out):
            nxt = out[n + 1]
            gap = nxt["words"][0]["s"] - last_e
            p["off"] = min(nxt["on"], last_e + 0.05) if gap > 0.35 else nxt["on"]
        else:
            p["off"] = last_e + 0.6
        p["off"] = max(p["off"], p["on"] + F)
    _pick_stress(out, lang, stress, mode)
    return out


def _pick_stress(out: list, lang: str, stress, mode: str) -> None:
    """CAP-A: the ONE bold-sans word of a page — the stressed content word (noun, number, name, action verb), mostly
    the page's last word; ~1 page in 2.2 gets one (t1: 52 of 228 words), connective pages stay all serif.
    stress = the director's list (word indices or start times) replaces the picker."""
    if mode != "glow":
        return
    if stress:
        idx = {int(x) for x in stress if isinstance(x, int)}
        ts = [float(x) for x in stress if isinstance(x, float)]
        for p in out:
            for j, w in enumerate(p["words"]):
                if w["i"] in idx or any(abs(w["s"] - t) < 0.04 for t in ts):
                    p["stress"] = j
        return
    scored = []
    for n, p in enumerate(out):
        best, bj = -1.0, -1
        for j, w in enumerate(p["words"]):
            b = _bare(w["w"])
            if _is_func(w["w"], lang) or len(b) < 3 and not re.search(r"\d", b):
                continue
            sc = 1.0 + min(len(b), 10) * 0.12 + (0.8 if j == len(p["words"]) - 1 else 0.0)
            if re.search(r"\d", b):
                sc += 2.0
            if w["w"][:1].isupper() and (lang == "de" or j or n and not _END.search(out[n - 1]["words"][-1]["w"])):
                sc += 0.5 if lang == "de" else 1.2
            if _BREAK.search(w["w"]):
                sc += 0.3
            if sc > best:
                best, bj = sc, j
        scored.append((best, n, bj))
    ranked = sorted((s for s in scored if s[2] >= 0), reverse=True)
    for best, n, bj in ranked[:int(round(len(out) / 2.2))]:
        out[n]["stress"] = bj


# ── ASS ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _ts(t: float) -> str:
    cs = int(max(0.0, t) * 100 + 1e-4)                 # floor: a switch on frame f/30 shows ON that frame, not after
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _c(rgb: str) -> str:
    h = str(rgb).lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&"


def _esc(w: str) -> str:
    return str(w).replace("\\", "").replace("{", "(").replace("}", ")")


def _spans(plan: dict, key: str) -> list:
    out = []
    for x in plan.get(key) or []:
        try:
            if isinstance(x, dict):
                out.append(dict(x, t0=float(x["t0"]), t1=float(x["t1"])))
            else:
                out.append({"t0": float(x[0]), "t1": float(x[1])})
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    return out


def _minus(a: float, b: float, holes: list) -> list:
    """[a,b) without the holes — the windows a page is really on screen."""
    segs = [(a, b)]
    for h in holes:
        nxt = []
        for x, y in segs:
            if h["t1"] <= x or h["t0"] >= y:
                nxt.append((x, y))
                continue
            if h["t0"] > x:
                nxt.append((x, h["t0"]))
            if h["t1"] < y:
                nxt.append((h["t1"], y))
        segs = nxt
    return [(x, y) for x, y in segs if y - x >= 0.02]


def _at(t: float, spans: list):
    return next((s for s in spans if s["t0"] <= t < s["t1"]), None)


class _Ass:
    def __init__(self, w: int, h: int):
        self.w, self.h, self.ev = w, h, []
        self.k = min(w / 1920.0, h / 1080.0)            # type size (a 9:16 frame keeps the 16:9 width's size)
        self.ky = h / 1080.0                            # vertical positions: mid-frame stays mid-frame

    def add(self, layer: int, a: float, b: float, text: str):
        if b - a >= 0.01:
            self.ev.append(f"Dialogue: {layer},{_ts(a)},{_ts(b)},F,,0,0,0,,{text}")

    def write(self, out: Path, extra_styles=(), extra_events=()) -> Path:
        head = ("[Script Info]\nScriptType: v4.00+\n"
                f"PlayResX: {self.w}\nPlayResY: {self.h}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
                "YCbCr Matrix: None\n\n"
                "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
                "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
                "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                "Style: F,Inter,48,&H00FFFFFF,&H000000FF,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,0,0,0,1\n"
                + "".join(s + "\n" for s in extra_styles)
                + "\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        out = Path(out)
        out.write_text(head + "\n".join(list(self.ev) + list(extra_events)) + "\n", encoding="utf-8")
        return out


def _face_tag(f: dict, em: float, k: float, sp: float = 0.0) -> str:
    return "{\\fn%s%s\\fs%.1f\\fsp%.2f}" % (f["fn"], f["tags"], em * f["ratio"] * k, sp * k)


def _glow_state(A: _Ass, a: float, b: float, words: list, shown: int, stress: int, fc: dict, x: float, base: float,
                scale: float = 1.0, dark: bool = False, layer0: int = 10, glow=A_GLOW, fill_alpha: str = "00",
                extra: str = ""):
    """One CAP-A state: the whole page laid out at (x, baseline), words < shown visible, the halo copies under it."""
    k = A.k
    em = A_EM * scale
    desc = max(fc["serif" if j != stress else "sans"]["desc"] * em for j in range(len(words)))
    y = base + desc * k
    pos = "{\\an2\\pos(%.1f,%.1f)%s}" % (x, y, extra)

    def face(j):
        return _face_tag(fc["sans"], em, k) if j == stress else _face_tag(fc["serif"], em, k, A_SERIF_SP * scale)
    ks = kr = 1.0                                       # halo opacity factor of the sans run / the serif run
    if not dark and 0 <= stress < shown and shown > 1:
        # libass draws the sans word and the serif words as two runs whose halos ADD where they overlap (one run
        # saturates): the smaller run's halo copies are dimmed by its share of the line (fitted 10-14, see A_SANS_GLOW)
        wd = [_measure(fc["sans" if j == stress else "serif"], A_EM, w, 0 if j == stress else A_SERIF_SP)
              for j, w in enumerate(words[:shown])]
        share = wd[stress] / max(1.0, sum(wd))
        if share <= 0.5:
            ks = min(1.0, A_SANS_GLOW[0] + A_SANS_GLOW[1] * share)
        else:
            kr = min(1.0, A_SANS_GLOW[0] + A_SANS_GLOW[1] * (1.0 - share))
    if not dark and glow and VEIL_A < 0xFF:                    # fix-v4 10-14: a soft dark veil under the white glow — white
        A.add(layer0 - 1, a, b, pos + " ".join(         # on gold CPU pins / a busy board read as one grey (v3)
            face(j) + "{\\1a&HFF&\\3c&H000000&\\shad0\\bord%.1f\\blur%.1f\\3a&H%02X&}%s"
            % (VEIL[0] * k * scale ** 0.5, VEIL[1] * k * scale ** 0.5, VEIL_A if j < shown else 0xFF, _esc(w))
            for j, w in enumerate(words)))
    if not dark:
        for li, (bd, bl, al) in enumerate(glow):
            sans_al, serif_al = (255 - int(round((255 - al) * q)) for q in (ks, kr))
            parts = [face(j) + "{\\1a&HFF&\\3c&HFFFFFF&\\shad0\\bord%.1f\\blur%.1f\\3a&H%02X&}%s"
                     % (bd * k * scale ** 0.5, bl * k * scale ** 0.5,
                        (sans_al if j == stress else serif_al) if j < shown else 0xFF, _esc(w))
                     for j, w in enumerate(words)]
            A.add(layer0 + li, a, b, pos + " ".join(parts))
    fill = A_DARK if dark else A_FILL
    parts = []
    for j, w in enumerate(words):
        thick = fc["serif"]["thick"] * k * scale if j != stress else 0.0
        parts.append(face(j) + "{\\1c%s\\3c%s\\3a&H%s&\\bord%.2f\\shad0\\blur0\\1a&H%s&}%s"
                     % (_c(fill), _c(fill), fill_alpha if j < shown else "FF", thick, fill_alpha if j < shown else "FF",
                        _esc(w)))
    A.add(layer0 + 9, a, b, pos + " ".join(parts))


def _shadow_state(A: _Ass, a: float, b: float, words: list, fc: dict, x: float, base: float, layer0: int = 10,
                  alphas=None, scale: float = 1.0):
    """One CAP-B page: white heavy italic + a hard black shadow copy (+4.5,+4.5) blur 1.5."""
    k, f = A.k, fc["shadow"]
    y = base + f["desc"] * B_EM * scale * k
    dx, dy, bl = (v * k for v in B_SHADOW)
    tag = _face_tag(f, B_EM * scale, k)
    al = alphas or ["00"] * len(words)
    txt = " ".join("{\\1a&H%s&}%s" % (al[j], _esc(w)) for j, w in enumerate(words))
    A.add(layer0, a, b, "{\\an2\\pos(%.1f,%.1f)\\1c&H000000&\\bord0\\shad0\\blur%.2f}" % (x + dx, y + dy, bl) + tag + txt)
    A.add(layer0 + 1, a, b, "{\\an2\\pos(%.1f,%.1f)\\1c&HFFFFFF&\\bord0\\shad0\\blur0}" % (x, y) + tag + txt)


def _circle(cx: float, cy: float, r: float, rev: bool = False) -> str:
    c = 0.5523 * r
    if not rev:
        return (f"m {cx + r:.1f} {cy:.1f} b {cx + r:.1f} {cy + c:.1f} {cx + c:.1f} {cy + r:.1f} {cx:.1f} {cy + r:.1f} "
                f"b {cx - c:.1f} {cy + r:.1f} {cx - r:.1f} {cy + c:.1f} {cx - r:.1f} {cy:.1f} "
                f"b {cx - r:.1f} {cy - c:.1f} {cx - c:.1f} {cy - r:.1f} {cx:.1f} {cy - r:.1f} "
                f"b {cx + c:.1f} {cy - r:.1f} {cx + r:.1f} {cy - c:.1f} {cx + r:.1f} {cy:.1f}")
    return (f"m {cx + r:.1f} {cy:.1f} b {cx + r:.1f} {cy - c:.1f} {cx + c:.1f} {cy - r:.1f} {cx:.1f} {cy - r:.1f} "
            f"b {cx - c:.1f} {cy - r:.1f} {cx - r:.1f} {cy - c:.1f} {cx - r:.1f} {cy:.1f} "
            f"b {cx - r:.1f} {cy + c:.1f} {cx - c:.1f} {cy + r:.1f} {cx:.1f} {cy + r:.1f} "
            f"b {cx + c:.1f} {cy + r:.1f} {cx + r:.1f} {cy + c:.1f} {cx + r:.1f} {cy:.1f}")


def _canvas(A: _Ass, a: float, b: float, kind: str):
    """The paper page painted in the ASS (layers 0-2, under every caption): flat #FEFEFE, or #FDFDFD with a centred
    soft disc of 4-px scanlines (rows 218/255 = #EDEDED on average), r 480 px, edge feather ~60 px @1080."""
    if kind in ("none", "", None):
        return
    w, h, k = A.w, A.h, A.k
    rect = f"m 0 0 l {w} 0 l {w} {h} l 0 {h}"
    A.add(0, a, b, "{\\an7\\pos(0,0)\\bord0\\shad0\\1c%s\\p1}%s{\\p0}" % (_c(PAPER_BG if kind != "disc" else DISC_BG), rect))
    if kind != "disc":
        return
    cx, cy, r = w / 2, h / 2, 480 * k
    period, line = 4 * k, 2 * k
    rows, y = [], cy - r - period
    while y < cy + r + period:
        rows.append(f"m 0 {y:.1f} l {w} {y:.1f} l {w} {y + line:.1f} l 0 {y + line:.1f}")
        y += period
    A.add(1, a, b, "{\\an7\\pos(0,0)\\bord0\\shad0\\blur%.2f\\1c&HDDDDDD&\\clip(%s)\\p1}%s{\\p0}"
          % (0.8 * k, _circle(cx, cy, r + 45 * k), " ".join(rows)))
    ring = _circle(cx, cy, r + 300 * k) + " " + _circle(cx, cy, r + 5 * k, rev=True)
    A.add(2, a, b, "{\\an7\\pos(0,0)\\bord0\\shad0\\blur%.1f\\1c%s\\p1}%s{\\p0}" % (32 * k, _c(DISC_BG), ring))


def _speckle(A: _Ass, a: float, b: float, x0: float, y0: float, x1: float, y1: float, seed: str, cover: float = 0.012):
    """1-2 px white dust over a box (layer 26): seen only inside black glyphs — the printed look of the punch words."""
    import random
    rnd = random.Random(seed)
    n = int((x1 - x0) * (y1 - y0) * cover / (2.2 * A.k * A.k))
    dots = []
    for _ in range(min(n, 3000)):
        x, y, s = rnd.uniform(x0, x1), rnd.uniform(y0, y1), rnd.choice((1.0, 1.5, 2.0)) * A.k
        dots.append(f"m {x:.1f} {y:.1f} l {x + s:.1f} {y:.1f} l {x + s:.1f} {y + s:.1f} l {x:.1f} {y + s:.1f}")
    A.add(26, a, b, "{\\an7\\pos(0,0)\\bord0\\shad0\\1c&HFFFFFF&\\1a&H50&\\p1}%s{\\p0}" % " ".join(dots))


_PIL_FONTS: dict = {}


def _measure(f: dict, em: float, text: str, sp: float) -> float:
    try:
        from PIL import ImageFont
        key = (str(f["file"]), max(4, int(round(em))))
        if key not in _PIL_FONTS:
            _PIL_FONTS[key] = ImageFont.truetype(*key)
        return _PIL_FONTS[key].getlength(text) + sp * max(0, len(text) - 1)
    except Exception:                                   # noqa: BLE001
        return len(text) * em * 0.55


def _paper(A: _Ass, spec: dict, W: list, fc: dict, lang: str):
    """One paper page: the words said inside [t0, t1) as one black line (K1 grey blurred preview -> black on the
    syllable, K2 build, K3 one word per beat, punch = the line alone at 2.0x/3.2x), then optionally carried over
    the next shot in white (spoken white, unspoken dim) until spec["carry"]."""
    k, w = A.k, A.w
    t0, t1 = spec["t0"], spec["t1"]
    kind = str(spec.get("kind") or "K1").upper()
    canvas = str(spec.get("canvas") or "flat").lower()
    _canvas(A, t0, t1, canvas)
    if kind == "CAPTION":                               # the page is only a canvas; the subtitle runs on top
        return
    tail = 0.3 if kind == "PUNCH" else 0.15             # a word starting in the page's last moment is the next page's
    ws = [x for x in W if t0 - 0.12 <= x[1] < t1 - tail] or [x for x in W if t0 - 0.12 <= x[1] < t1][:1]
    if spec.get("text"):
        ws = [(tok, t0, t1) for tok in str(spec["text"]).split()]
    if not ws:
        return
    if kind == "PUNCH":
        text = " ".join(x[0] for x in ws)
        f = fc["punch"]
        scale = float(spec.get("scale") or (3.2 if len(text) <= 10 else 2.0))
        em = 34.0 * scale / f["capr"]                   # 34 px = the subtitle's cap height
        sp = -0.07 * em                                 # fitted on "It isn't." 59.50 s (bible: -5 %; ref narrower)
        width = _measure(f, em, text, sp)
        if width > 0.8 * A.w / k:
            em *= 0.8 * A.w / k / width
        y = PUNCH_CAP_CENTRE * A.ky + (f["capr"] * em / 2 + f["desc"] * em) * k
        A.add(25, t0, t1, "{\\an2\\pos(%.1f,%.1f)\\1c&H000000&\\bord0\\shad0}" % (w / 2, y)
              + _face_tag(f, em, k, sp) + ("{\\fsp0} {\\fsp%.2f}" % (sp * k)).join(_esc(x) for x in text.split()))
        if spec.get("speckle", True):                   # white grain inside the black letters (invisible on the page)
            hw = min(width, 0.8 * A.w / k) / 2
            cy = PUNCH_CAP_CENTRE * A.ky
            _speckle(A, t0, t1, w / 2 - hw * k, cy - f["capr"] * em * 0.6 * k, w / 2 + hw * k, cy + f["capr"] * em * 0.6 * k,
                     text)
        return
    f = fc["paper"]
    em = P_EM_DISC if canvas == "disc" else P_EM
    sp = P_SP * em / P_EM
    text = " ".join(x[0] for x in ws)
    width = _measure(f, em, text, sp)
    if width > 0.82 * A.w / k:
        s = 0.82 * A.w / k / width
        em, sp = em * s, sp * s
    y = P_BASE * A.ky + f["desc"] * em * k
    tag = _face_tag(f, em, k, sp)
    gap = "{\\fsp0} {\\fsp%.2f}" % (sp * k)             # tight letters, a normal word space
    pos = "{\\an2\\pos(%.1f,%.1f)\\bord0\\shad0}" % (w / 2, y)
    if kind == "K3":
        for j, x in enumerate(ws):
            b = ws[j + 1][1] - F if j + 1 < len(ws) else t1
            A.add(25, max(t0, x[1] - 2 * F), b, pos + tag + "{\\1c&H000000&}" + _esc(x[0]))
        return
    on = [max(t0, x[1] - F) for x in ws]
    on[0] = t0 if kind == "K2" else max(t0 + 2 * F, on[0])
    marks = sorted(set([t0] + on))
    for i, a in enumerate(marks):
        b = marks[i + 1] if i + 1 < len(marks) else t1
        parts = []
        for j, x in enumerate(ws):
            if on[j] <= a:
                parts.append("{\\1c&H000000&\\1a&H00&\\blur0}" + _esc(x[0]))
            elif kind == "K2":
                parts.append("{\\1a&HFF&}" + _esc(x[0]))
            else:
                parts.append("{\\1c%s\\1a&H00&\\blur%.1f}%s" % (_c(P_GREY), P_GREY_BLUR * k, _esc(x[0])))
        A.add(25, a, b, pos + tag + gap.join(parts))
    carry = float(spec.get("carry") or 0)
    if carry > t1:                                      # the sentence survives the cut: white over the next shot
        marks = sorted(set([t1] + [m for m in on if t1 < m < carry]))
        for i, a in enumerate(marks):
            b = marks[i + 1] if i + 1 < len(marks) else carry
            parts = ["{\\1a&H%s&}%s" % ("00" if on[j] <= a else "A0", _esc(x[0])) for j, x in enumerate(ws)]
            A.add(24, a, b, "{\\an2\\pos(%.1f,%.1f)\\1c&H000000&\\bord0\\shad0\\blur%.1f\\alpha&H60&}" % (
                w / 2 + 2 * k, y + 2 * k, 3 * k) + tag + gap.join(p.replace("\\1a&H00&", "\\1a&H60&") for p in parts))
            A.add(25, a, b, pos + tag + "{\\1c&HFFFFFF&}" + gap.join(parts))


# ── the plate under the caption (fix-captions 10-14) ─────────────────────────────────────────────────────────────
# The finished film is read ONCE (one streaming decode of the caption zone): a luma grid per frame decides CAP-A's
# ink per page x frame under the page's own box (the old per-shot test looked at a fixed box on the shot's middle
# frame at median > 200 and missed cleanrooms / white bills at 181-209), and tesseract (when installed — optional,
# the captions simply stay put without it) reads the zone on 1-3 frames per shot so a page moves off on-screen text
# (t2's 0.57/0.39/0.63/0.715 H) or yields to a picture that spells its own words (law 5).
ZONE = (64, 160, 1856, 1000)       # luma zone @1080 (x0, y0, x1, y1): r3 10-14 grown from (112, 300, 1808, 876) so the
                                   # face moves (split edges 11.5/89 % W, baselines down to 0.88 H) are judged too
OCR_ZONE = (112, 300, 1808, 876)   # tesseract still reads the old caption zone only (every baseline 0.39-0.715 H)
CELL = (32, 24)                    # grid cell (w, h) px @1080 -> 56 x 35 cells per frame
INK_DARK = (168, 135)              # (p75, p50) cell luma under the page box at/above which CAP-A flips to #080300 ink:
                                   # cleanroom/white bills/$10,000 band 170-222 / 145-218; white glow still reads at
                                   # 145-156 / 143-150; a half-dark plate (face + bright screen: p50 65) stays white
INK_KEEP = (150, 120)              # inside a shot, a frame above KEEP keeps the previous frame's dark ink
INK_RUN = 4                        # frames: a shorter ink run inside a page takes its neighbours' ink
Y_CLEAR = (616, 421, 680, 772)     # t2's moved baselines (0.57 / 0.39 / 0.63 / 0.715 H), nearest first
TEXT_MIN = (24, 160, 16)           # on-screen text worth clearing: >= 24 px tall, or a >= 160 px line >= 16 px tall
                                   # (a ticker, a sign, a UI line — not a 19 px shelf price tag)
PLATE_V = 3                        # r3: bigger zone + faces
# r3 10-14 (Robin: "I don't know what is on screen" — captions sat on centred faces): YuNet faces on the finished film
FACE_STEP = 4                      # frames between face reads inside a shot (shots < 3 f — burst images — are not read)
FACE_SHOT = 6                      # frames: faces on shorter shots (hook-burst images) never move a page
FACE_MIN = 80                      # px @1080: a smaller face (a crowd, a group photo) may sit under a caption
FACE_PAD = (0.10, 0.35, 0.12)      # the detector's box (brows-chin) grown: sides, forehead+hair, below the chin
FACE_COVER = 0.10                  # a page box hiding >= 10 % of a grown face box (and >= 16 px of its height) hits it
FACE_ON = 0.34                     # render-v3 10-14: ... or lying >= 34 % of its own area on a face — a close-up's face
                                   # is so big that a caption across the eyes hid < 10 % of it (v3: 'and one', 'the man')
Y_FACE = (868, 948, 772, 421)      # baselines a page may move to off a face (0.80 / 0.88 / 0.715 / 0.39 H)
Y_LOW = 868                        # fix-v4 10-14: the baseline under a picture that carries a sign / wordmark
X_FACE = (0.27, 0.73)              # or slide sideways into negative space (page centre, x W) when it fits there


def _ocr_keep(txt: str, conf: float, w: int, h: int) -> bool:
    al = re.sub(r"[^0-9A-Za-zÀ-ž]", "", txt)
    if not (14 <= h <= 240) or w < 0.5 * h or len(al) < 2:
        return False
    digits = sum(ch.isdigit() for ch in al)
    return (digits >= 2 and conf >= 60) or (len(al) >= 5 and conf >= 58) or (len(al) >= 3 and conf >= 80)


def _ocr(arr, x0: int, y0: int) -> list:
    """[[text, conf, x, y, w, h]] @1080 — tesseract sparse-text words on one zone crop (gray uint8)."""
    import io
    import subprocess
    try:
        from PIL import Image
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, "PNG")
        import os
        r = subprocess.run(["tesseract", "-", "-", "--psm", "11", "tsv"], input=buf.getvalue(), capture_output=True,
                           timeout=60, env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    except Exception:                                   # noqa: BLE001 - no OCR = nothing to clear
        return []
    out = []
    for line in r.stdout.decode("utf-8", "replace").splitlines()[1:]:
        c = line.split("\t")
        if len(c) < 12 or not c[11].strip():
            continue
        try:
            conf, x, y, w, h = float(c[10]), int(c[6]), int(c[7]), int(c[8]), int(c[9])
        except ValueError:
            continue
        if _ocr_keep(c[11].strip(), conf, w, h):
            out.append([c[11].strip(), round(conf), x + x0, y + y0, w, h])
    return out


def plate_scan(film, items: list, cache=None, ocr: bool = True, log=print, faces_on: bool = True) -> dict:
    """{"grid": uint8 [frames, 35, 56] mean luma per CELL of ZONE (@1080), "text": {frame: [[txt, conf, x, y, w, h]]},
    "samples": {item id: [frames]}, "faces": {frame: [[x0, y0, x1, y1, score]]} (face_scan)} — the film decoded once
    (twice with faces: 640x360); tesseract on 1 frame per shot (2 on shots >= 1.5 s), in OCR_ZONE.
    cache: a path stem (job/fast/plate) -> <stem>.npz + <stem>.json, reused while the film and items are the same."""
    import hashlib
    import shutil
    import subprocess
    import numpy as np
    film = Path(film)
    key = hashlib.sha1(json.dumps([film.name, film.stat().st_size, [[i.get("id"), i.get("f0"), i.get("f1")]
                                                                     for i in items], ocr, PLATE_V, bool(faces_on)]
                                 ).encode()).hexdigest()[:12]
    if cache:
        cz, cj = Path(str(cache) + ".npz"), Path(str(cache) + ".json")
        try:
            meta = json.loads(cj.read_text(encoding="utf-8"))
            if meta.get("key") == key and cz.exists():
                return {"grid": np.load(cz)["grid"], "text": {int(k): v for k, v in meta["text"].items()},
                        "samples": meta["samples"], "faces": {int(k): v for k, v in (meta.get("faces") or {}).items()}}
        except (OSError, ValueError, KeyError):
            pass
    zx0, zy0, zx1, zy1 = ZONE
    zw, zh = zx1 - zx0, zy1 - zy0
    want, samples = {}, {}
    for it in items:                                   # 1 frame per shot (2 from 1.5 s); a 1-2 f hook image is not read
        f0, f1 = int(it["f0"]), int(it["f1"])
        n = f1 - f0
        fs = [] if n < 3 else [f0 + n // 2] if n < 45 else [f0 + n // 3, f0 + 2 * n // 3]
        samples[str(it.get("id"))] = fs
        for f in fs:
            want[f] = True
    tess = ocr and shutil.which("tesseract")
    vf = (f"scale=1920:1080:flags=area,crop={zw}:{zh}:{zx0}:{zy0},format=gray")
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "4", "-i", str(film), "-an", "-vf", vf, "-f", "rawvideo",
                          "-"], stdout=subprocess.PIPE)
    grid, keep, f = [], {}, 0
    gy, gx = zh // CELL[1], zw // CELL[0]
    try:
        while True:
            b = p.stdout.read(zw * zh)
            if len(b) < zw * zh:
                break
            a = np.frombuffer(b, np.uint8).reshape(zh, zw)
            grid.append(a[:gy * CELL[1], :gx * CELL[0]].reshape(gy, CELL[1], gx, CELL[0]).mean(axis=(1, 3))
                        .astype(np.uint8))
            if tess and f in want:                   # tesseract reads the old caption zone only
                keep[f] = a[OCR_ZONE[1] - zy0:OCR_ZONE[3] - zy0, OCR_ZONE[0] - zx0:OCR_ZONE[2] - zx0].copy()
            f += 1
    finally:
        p.stdout.close()
        p.wait()
    grid = np.stack(grid) if grid else np.zeros((0, gy, gx), np.uint8)
    text = {}
    if keep:
        import os
        from concurrent.futures import ThreadPoolExecutor
        fs = sorted(keep)
        with ThreadPoolExecutor(max(2, min(6, (os.cpu_count() or 4) - 4))) as ex:   # 1-thread tesseracts
            for fr, r in zip(fs, ex.map(lambda q: _ocr(keep[q], OCR_ZONE[0], OCR_ZONE[1]), fs)):
                if r:
                    text[fr] = r
    elif ocr and not tess:
        log("captions: no tesseract on this machine — pages stay mid-frame over on-screen text")
    fz = face_scan(film, items, log) if faces_on else {}
    if cache:
        try:
            np.savez_compressed(cz, grid=grid)
            cj.write_text(json.dumps({"key": key, "text": {str(k): v for k, v in text.items()}, "samples": samples,
                                      "faces": {str(k): v for k, v in fz.items()}}), encoding="utf-8")
        except OSError:
            pass
    return {"grid": grid, "text": text, "samples": samples, "faces": fz}


def face_scan(film, items: list, log=print) -> dict:
    """{frame: [[x0, y0, x1, y1, score]] @1080} for every frame READ ([] = read, no face) — YuNet (faceid.py's
    detector, ~/.frontier/models) on every FACE_STEP-th frame (+ the last) of every shot >= 3 f, the film decoded at
    640x360 every 2nd frame. {} when OpenCV or the model is missing (pages then stay where the text test put them)."""
    import os
    import subprocess
    try:
        import cv2
        import numpy as np
        model = Path(os.environ.get("FRONTIER_MODELS") or (Path.home() / ".frontier" / "models")) / \
            "face_detection_yunet_2023mar.onnx"
        if not model.exists():
            import importlib.util
            spec = importlib.util.spec_from_file_location("faceid", FRONTIER / "faceid.py")
            fid = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fid)
            if not fid.available():
                raise RuntimeError("no face model")
            model = fid.DETECTOR
        det = cv2.FaceDetectorYN.create(str(model), "", (640, 360), 0.7, 0.3, 50)
    except Exception as e:                              # noqa: BLE001 - no detector = no face moves
        log(f"captions: no face detector ({type(e).__name__}: {str(e)[:80]}) — pages are not moved off faces")
        return {}
    want = set()
    for it in items:
        f0, f1 = int(it["f0"]), int(it["f1"])
        ev = [f for f in range(f0, f1) if f % 2 == 0]
        if f1 - f0 >= 3 and ev:
            want.update(ev[::max(1, FACE_STEP // 2)] + [ev[-1]])
    if not want:
        return {}
    W_, H_, k = 640, 360, 1080 / 360.0
    vf = f"select='not(mod(n\\,2))',scale={W_}:{H_}:flags=area,format=bgr24"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "4", "-i", str(film), "-an", "-vf", vf,
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    out, n, sz = {}, 0, W_ * H_ * 3
    try:
        while True:
            b = p.stdout.read(sz)
            if len(b) < sz:
                break
            f = 2 * n
            n += 1
            if f not in want:
                continue
            _, found = det.detect(np.frombuffer(b, np.uint8).reshape(H_, W_, 3))
            out[f] = [] if found is None else [[int(r[0] * k), int(r[1] * k), int((r[0] + r[2]) * k),
                                                int((r[1] + r[3]) * k), round(float(r[14]), 2)] for r in found]
    finally:
        p.stdout.close()
        p.wait()
    log(f"captions: faces read on {len(out)} frames, {sum(1 for v in out.values() if v)} with a face")
    return out


def _norm_tok(w: str) -> str:
    w = str(w).lower()
    return re.sub(r"[^0-9]", "", w) if re.search(r"\d", w) else re.sub(r"[^\wà-ž]", "", w)


class _Plate:
    """per-frame answers for build_captions: luma under a box, text boxes and words of the shot on screen."""

    def __init__(self, scan: dict, items: list, fps: float = 30.0):
        import numpy as np
        self.np, self.fps = np, float(fps)
        self.grid = scan["grid"]
        self.n = len(self.grid)
        self.owner = np.full(max(self.n, max([int(i["f1"]) for i in items] or [0])), -1, int)
        self.boxes, self.words = [], []
        for k, it in enumerate(items):
            self.owner[int(it["f0"]):int(it["f1"])] = k
            bx = [b for fr in scan["samples"].get(str(it.get("id")), []) for b in scan["text"].get(int(fr), [])]
            rows = []                                   # text lines (y centres) the shot shows in the zone
            for b in sorted(bx, key=lambda q: q[3] + q[5] / 2):
                if not rows or b[3] + b[5] / 2 - rows[-1] > 0.6 * b[5]:
                    rows.append(b[3] + b[5] / 2)
            wall = len(rows) >= 4                       # a terminal / document / ticker wall: nowhere to move to,
            self.boxes.append([] if wall else          # the caption reads on top of it (t1's terminal device)
                              [(b[2], b[3], b[2] + b[4], b[3] + b[5]) for b in bx
                               if b[5] >= TEXT_MIN[0] or (b[4] >= TEXT_MIN[1] and b[5] >= TEXT_MIN[2])])
            self.words.append({_norm_tok(b[0]) for b in bx})
        self.face = {}                                  # r3: frame -> grown face boxes (>= FACE_MIN) of its nearest read
        fz = {int(k): v for k, v in (scan.get("faces") or {}).items()}
        self.faced = bool(fz)
        if fz:
            import bisect
            keys = sorted(fz)
            for it in items:
                f0, f1 = int(it["f0"]), int(it["f1"])
                if f1 - f0 < FACE_SHOT:                 # a burst image: the hook's caption stays put over it
                    continue
                rd = keys[bisect.bisect_left(keys, f0):bisect.bisect_left(keys, f1)]
                for f in (range(f0, f1) if rd else ()):
                    j = bisect.bisect_left(rd, f)
                    r = min((rd[q] for q in (j - 1, j) if 0 <= q < len(rd)), key=lambda q: abs(q - f))
                    bx = [_grow(b) for b in fz[r] if b[3] - b[1] >= FACE_MIN]
                    if bx:
                        self.face[f] = bx

    def face_hit(self, f: int, box) -> bool:
        """box (@1080) hides >= FACE_COVER of a grown face on frame f"""
        for fx0, fy0, fx1, fy1 in self.face.get(f, ()):
            ox = min(box[2], fx1) - max(box[0], fx0)
            oy = min(box[3], fy1) - max(box[1], fy0)
            if ox > 0 and oy >= 16 and (ox * oy >= FACE_COVER * (fx1 - fx0) * (fy1 - fy0) or
                                        ox * oy >= FACE_ON * max(1.0, (box[2] - box[0]) * (box[3] - box[1]))):
                return True
        return False

    def item(self, f: int) -> int:
        return int(self.owner[f]) if 0 <= f < len(self.owner) else -1

    def luma(self, f: int, box) -> tuple:
        """(p75, p50) of the grid cells under box (x0, y0, x1, y1 @1080) on frame f"""
        if self.n == 0:
            return 0.0, 0.0
        g = self.grid[min(max(0, f), self.n - 1)]
        c0 = max(0, int((box[0] - ZONE[0]) // CELL[0]))
        c1 = min(g.shape[1], int(-(-(box[2] - ZONE[0]) // CELL[0])))
        r0 = max(0, int((box[1] - ZONE[1]) // CELL[1]))
        r1 = min(g.shape[0], int(-(-(box[3] - ZONE[1]) // CELL[1])))
        if c1 <= c0 or r1 <= r0:
            return 0.0, 0.0
        q75, q50 = self.np.percentile(g[r0:r1, c0:c1], (75, 50))
        return float(q75), float(q50)

    def hits(self, f: int, box) -> bool:
        k = self.item(f)
        if k < 0:
            return False
        for tx0, ty0, tx1, ty1 in self.boxes[k]:
            ox = min(box[2], tx1) - max(box[0], tx0)
            oy = min(box[3], ty1) - max(box[1], ty0)
            if ox >= 12 and oy >= 0.35 * min(ty1 - ty0, box[3] - box[1]):
                return True
        return False

    def spells(self, f: int, toks: set) -> bool:
        k = self.item(f)
        return k >= 0 and bool(toks & self.words[k])


def _page_box(fc: dict, words: list, stress: int, mode: str, base: float, scale: float, x: float = 960.0) -> tuple:
    """the page's glyph box @1080 (+ a small margin): what must not sit on text, and where the ink is judged"""
    if mode == "glow":
        width = sum(_measure(fc["sans" if j == stress else "serif"], A_EM, w + " ", 0 if j == stress else A_SERIF_SP)
                    for j, w in enumerate(words)) * scale
        up, down = 56 * scale, 18 * scale
    else:
        width = _measure(fc["shadow"], B_EM, " ".join(words), 0) * 1.03 * scale
        up, down = 38 * scale, 12 * scale
    return (x - width / 2 - 14, base - up - 8, x + width / 2 + 14, base + down + 8)


def _grow(b) -> tuple:
    """a face box (brows-chin) grown to the head: FACE_PAD sides / forehead+hair / below the chin"""
    w, h = b[2] - b[0], b[3] - b[1]
    return (b[0] - FACE_PAD[0] * w, b[1] - FACE_PAD[1] * h, b[2] + FACE_PAD[0] * w, b[3] + FACE_PAD[2] * h)


def _face_move(pl: "_Plate", frs: range, fc: dict, words: list, stress: int, mode: str, fit: float,
               base: float) -> dict | None:
    """r3 10-14: a page whose box hides a face on >= 20 % of its frames (>= 2) moves — t1's split to the edges
    (word groups centred at 11.5 % / 89 % W), the line slid into the negative space beside an off-centre face, or a
    baseline off the face (Y_FACE) — whichever hides the fewest face + on-screen-text frames (split first on a tie).
    {"how", "base", "runs": [(x @1080, j0, j1)], "hits": (before, after)} or None (it stays)."""
    n = len(frs)
    if not n or not pl.faced:
        return None
    score = lambda boxes: sum(1 for f in frs if any(pl.face_hit(f, b) or pl.hits(f, b) for b in boxes))  # noqa: E731
    h0 = sum(1 for f in frs if pl.face_hit(f, _page_box(fc, words, stress, mode, base, fit)))
    if h0 < max(2, 0.2 * n):
        return None
    M, cands = 72.0, []
    rel = lambda j0, j1: stress - j0 if j0 <= stress < j1 else -1  # noqa: E731
    wd = lambda j0, j1: (lambda b: b[2] - b[0] - 28)(_page_box(fc, words[j0:j1], rel(j0, j1), mode, base, fit))  # noqa: E731
    if len(words) >= 2:                                 # SPLIT: 2 words one each; 3 words at the most even cut
        cut = 1 if len(words) == 2 else min((1, 2), key=lambda c: abs(wd(0, c) - wd(c, len(words))))
        wl, wr = wd(0, cut), wd(cut, len(words))
        xl, xr = max(0.115 * 1920, M + wl / 2), min(0.892 * 1920, 1920 - M - wr / 2)
        if xl + wl / 2 + 60 < xr - wr / 2:
            runs = [(xl, 0, cut), (xr, cut, len(words))]
            cands.append({"how": "split", "base": base, "runs": runs})
    w_all = wd(0, len(words))
    for xf in X_FACE:                                   # SLIDE into negative space (the whole line fits there)
        x = xf * 1920
        if x - w_all / 2 >= M and x + w_all / 2 <= 1920 - M:
            cands.append({"how": "slide", "base": base, "runs": [(x, 0, len(words))]})
    for y in Y_FACE:                                    # MOVE the baseline off the face
        if abs(y - base) > 30:
            cands.append({"how": "y", "base": float(y), "runs": [(960.0, 0, len(words))]})
    for c in cands:
        c["s"] = score([_page_box(fc, words[j0:j1], rel(j0, j1), mode, c["base"], fit, x) for x, j0, j1 in c["runs"]])
    best = min(cands, key=lambda c: c["s"], default=None)    # min() keeps the first of equals: split > slide > y
    if best is None or best["s"] >= h0 or best["s"] > max(1, 0.34 * h0):
        return None
    best["hits"] = (h0, best.pop("s"))
    best["rel"] = [rel(j0, j1) for _x, j0, j1 in best["runs"]]
    return best


def _frames(a: float, b: float, fps: float) -> range:
    import math
    return range(int(math.ceil(a * fps - 1e-3)), int(math.ceil(b * fps - 1e-3)))


def _clear_y(pl: "_Plate", frs: range, box_at, home: float) -> float:
    """the page's baseline: home, or the nearest of Y_CLEAR that takes it off the on-screen text"""
    n = len(frs)
    if not n:
        return home
    hits = lambda y: sum(1 for f in frs if pl.hits(f, box_at(y)))   # noqa: E731
    h0 = hits(home)
    if h0 < max(3, 0.25 * n):
        return home
    best = min(Y_CLEAR, key=lambda y: (hits(y), abs(y - home)))
    hb = hits(best)
    return best if hb <= 0.5 * h0 and hb < max(3, 0.25 * n) else home


def _ink_runs(pl: "_Plate", frs: range, box, forced=None) -> dict:
    """{frame: dark} for the page's frames: dark at/above INK_DARK, the KEEP band follows the previous frame, runs
    shorter than INK_RUN take the longer neighbour's ink (a 1-7 f hook image does not flicker the caption)"""
    out, lum, prev, shot = {}, {}, False, None
    for f in frs:
        if forced and forced(f):
            out[f] = prev = True
            lum[f] = 255.0
            continue
        if pl.item(f) != shot:                          # a cut decides afresh (the KEEP band never crosses a cut)
            shot, prev = pl.item(f), False
        q75, q50 = pl.luma(f, box)
        lum[f] = q75
        prev = (q75 >= INK_DARK[0] and q50 >= INK_DARK[1]) or (prev and q75 >= INK_KEEP[0] and q50 >= INK_KEEP[1])
        out[f] = prev
    fl = list(frs)
    runs, i = [], 0
    while i < len(fl):
        j = i
        while j + 1 < len(fl) and out[fl[j + 1]] == out[fl[i]]:
            j += 1
        runs.append([i, j, out[fl[i]]])
        i = j + 1
    for r in sorted(range(len(runs)), key=lambda q: runs[q][1] - runs[q][0]):
        a, b, v = runs[r]
        if b - a + 1 >= INK_RUN or len(runs) == 1:
            continue
        nb = [runs[q] for q in (r - 1, r + 1) if 0 <= q < len(runs)]
        if not nb:
            continue
        edge = (r == 0 and pl.item(fl[a]) == pl.item(fl[a] - 1)) or \
            (r == len(runs) - 1 and pl.item(fl[b]) == pl.item(fl[b] + 1))
        if edge and pl.item(fl[a]) >= 0:
            continue                                    # the shot runs on under the next/previous page: its own ink
        v2 = max(nb, key=lambda q: q[1] - q[0])[2]
        vs = [lum[fl[q]] for q in range(a, b + 1)]
        if b - a >= 2 and ((v2 and max(vs) < 130) or (not v2 and min(vs) >= 200)):
            continue                                    # dark ink on a dark plate / white on white: keep the frame's own
        for q in range(a, b + 1):
            out[fl[q]] = v2
        runs[r][2] = v2
    return out


def _hold_breaths(ps: list, breaths: list) -> int:
    """law 7: a breath canvas (1-10 f of black) holds the CURRENT page — no empty black frame between pages"""
    held = 0
    for n, p in enumerate(ps):
        nxt = ps[n + 1]["on"] if n + 1 < len(ps) else 1e9
        for b in breaths:
            if b["t1"] > p["off"] and b["t0"] < nxt and b["t0"] >= p["on"] - 1e-6 and p["off"] < nxt:
                p["off"] = min(nxt, max(p["off"], b["t1"]))
                held += 1
    return held


def _reveal_pages(ps: list, plan: dict, fps: float) -> int:
    """final 10-14: a page that opens on a reveal word (the EDL's reveal cuts) is never loaded into the pause before
    it — the SURGE sample spelled "Nvidia." 0.5 s before the hero word and "$3" before its cut. It comes up with its
    word (start - 2 f) and the page before holds through the pause (t1: "single" rides into the comet)."""
    rv = [float(i["f0"]) / fps for i in plan.get("items") or [] if i.get("reveal")]
    n_ = 0
    for n, p in enumerate(ps):
        s0 = p["words"][0]["s"]
        if not n or not any(-0.05 <= s0 - t <= 0.35 for t in rv) or p["on"] >= s0 - 2 * F - 1e-6:
            continue
        q = ps[n - 1]
        p["on"] = max(s0 - 2 * F, q["on"] + 2 * F)
        for x in p["words"]:
            x["on"] = max(x["on"], p["on"])
        if p["on"] - q["off"] <= 0.8:
            q["off"] = p["on"]
        n_ += 1
    return n_


def _minus_spans(spans: list, cut: list) -> list:
    out = []
    for s in spans:
        out += [dict(s, t0=a, t1=b) for a, b in _minus(s["t0"], s["t1"], cut)]
    return out


LAST_REPORT: dict = {}


_EDGE = 0.3                        # frames: a cut-aligned switch is written 0.3 f early — ffmpeg's ass filter reads the
                                   # frame time as a truncated ms (22199 for f666 @30) and would show the old state


def _runs_to_spans(frames: list, fps: float) -> list:
    out = []
    for f in sorted(frames):
        if out and f == out[-1][1]:
            out[-1][1] = f + 1
        else:
            out.append([f, f + 1])
    return [{"t0": (a - _EDGE) / fps, "t1": (b - _EDGE) / fps} for a, b in out]


def _split_ink(a: float, b: float, ink: dict, fps: float) -> list:
    """[a, b) cut where the per-frame ink changes — boundaries on exact frame times (a cut flips on its own frame)"""
    frs = list(_frames(a, b, fps))
    if not frs:
        return [(a, b, bool(ink.get(int(a * fps), False)))]
    out, cur, t = [], ink.get(frs[0], False), a
    for f in frs[1:]:
        v = ink.get(f, cur)
        if v != cur:
            out.append((t, (f - _EDGE) / fps, cur))
            cur, t = v, (f - _EDGE) / fps
    out.append((t, b, cur))
    return out


def build_captions(words, mode: str, out, w: int = 1920, h: int = 1080, plan: dict | None = None, lang: str = "",
                   cap: dict | None = None, extra_styles=(), extra_events=()) -> Path:
    """The FAST caption ASS for a word clock (see the module doc). Returns the written path."""
    plan, cap = dict(plan or {}), dict(cap or {})
    mode = "shadow" if str(mode).lower() in ("shadow", "b", "cap-b", "page", "paper") else "glow"
    W = load_words(words)
    A = _Ass(int(w), int(h))
    k, ky, fc = A.k, A.ky, faces(cap)
    ps = pages(W, mode, lang, stress=plan.get("stress"), drop_and=cap.get("drop_and", True) is not False)
    papers = _spans(plan, "paper")
    for spec in papers:
        _paper(A, spec, W, fc, _lang(lang))
    fps = float(plan.get("fps") or 1.0 / F)
    breaths = _spans(plan, "breath")
    _reveal_pages(ps, plan, fps)                        # final 10-14: no reveal word spelled before it is said
    end_t = max([int(i.get("f1") or 0) for i in plan.get("items") or []] + [0]) / fps
    if ps and end_t and 0 < end_t - ps[-1]["off"] <= 2.2:   # fix-v4 10-14: the last line stays to the end (v3: the
        ps[-1]["off"] = end_t - F                       # final picture held 1.5 s with no text after "Denny's.")
    held = _hold_breaths(ps, breaths) if breaths else 0  # law 7: the breath canvas carries the current page
    holes = _minus_spans(_spans(plan, "mute"), breaths) + _spans(plan, "wash") + _spans(plan, "hero") + \
        [dict(p, t1=max(p["t1"], float(p.get("carry") or 0))) for p in papers
         if str(p.get("kind") or "K1").upper() != "CAPTION"]
    bright, splits, ys = _spans(plan, "bright"), _spans(plan, "split"), _spans(plan, "y")
    lows = _spans(plan, "low")                          # fix-v4 10-14: shots with a sign / wordmark
    bright = [dict(b, t0=b["t0"] - _EDGE * F, t1=b["t1"] - _EDGE * F) for b in bright]   # shot-exact spans
    white_pages = [p for p in papers if str(p.get("kind") or "").upper() == "CAPTION"]
    bright += white_pages                               # glow on a white page: dark ink
    plate = _Plate(plan["plate"], plan["items"], fps) if plan.get("plate") and plan.get("items") else None
    rep = {"pages": len(ps), "held_breaths": held, "moved": [], "yield_s": 0.0, "dark_s": 0.0,
           "plate": plate is not None, "faces": bool(plate is not None and plate.faced), "face_moves": []}
    x0 = A.w / 2
    kx = A.w / 1920.0                                  # face runs: x @1080 -> the frame
    home = A_BASE if mode == "glow" else B_BASE
    for p in ps:
        words_ = [x["w"] for x in p["words"]]
        marks = sorted({x["on"] for x in p["words"]})
        t_first = p["words"][0]["s"]                   # a span names the words said in it
        yo = _at(t_first, ys)
        base = float(yo["y"]) if yo and yo.get("y") is not None else home
        split = _at(t_first, splits) if len(words_) >= 2 else None
        fit = _fit(fc, words_, p["stress"], mode, A)
        p_holes, ink = holes, None
        runs = [(x0, 0, len(words_), p["stress"], None)]   # (x, j0, j1, stress in the run, ink) — r3: face moves
        if plate is not None:                          # the plate itself decides: text to clear, words it spells, ink
            frs = _frames(p["on"], p["off"], fps)
            if not (yo and yo.get("y") is not None) and not split:
                box_y = lambda y: _page_box(fc, words_, p["stress"], mode, y, fit)            # noqa: E731
                if any(min(p["off"], lo["t1"]) - max(p["on"], lo["t0"]) >= 0.2 for lo in lows) and \
                        sum(plate.hits(f, box_y(Y_LOW)) for f in frs) <= sum(plate.hits(f, box_y(home)) for f in frs):
                    #                                    fix-v4 10-14: a sign / wordmark in the picture -> low (any
                    #                                    0.2 s of the page on it: "dishes at Denny's." sat on the sign)
                    #                                    unless the read text sits low (the NVIDIA sign at the HQ)
                    base = float(Y_LOW)
                else:
                    base = _clear_y(plate, frs, lambda y: _page_box(fc, words_, p["stress"], mode, y, fit), home)
                if base != home:
                    rep["moved"].append([round(p["on"], 2), " ".join(words_), base])
                mv = _face_move(plate, frs, fc, words_, p["stress"], mode, fit, base)
                if not mv and plate.faced:             # fix-v4: a page running 1-4 f into (or out of) a close-up
                    hit = [f for f in frs if plate.face_hit(f, _page_box(fc, words_, p["stress"], mode, base, fit))]
                    if hit and (all(f >= frs[-1] - 3 for f in hit) or all(f <= frs[0] + 2 for f in hit)):
                        p_holes = p_holes + _runs_to_spans(hit, fps)   # is off on those frames ("In 1993," on the
                        rep.setdefault("face_edges", []).append([round(p["on"], 2), " ".join(words_), len(hit)])
                        #                                                glasses of the next shot, v3)
                if mv:                                 # r3 10-14: never on a face — split / slide / move
                    base = mv["base"]
                    runs = [(x * kx, j0, j1, r, None) for (x, j0, j1), r in zip(mv["runs"], mv["rel"])]
                    rep["face_moves"].append([round(p["on"], 2), " ".join(words_), mv["how"], round(base),
                                              list(mv["hits"])])
            toks = {t for t in (_norm_tok(w) for w in words_) if len(t) >= 3 or (t.isdigit() and len(t) >= 2)}
            spell = [f for f in frs if toks and plate.spells(f, toks)]
            if spell:                                  # law 5: the picture spells the page's own words -> it yields
                p_holes = p_holes + _runs_to_spans(spell, fps)
                rep["yield_s"] += len(spell) / fps
            if mode == "glow":                         # every run judges its own ink (a split word on a bright edge)
                forced = (lambda f: _at((f + 0.5) / fps, white_pages) is not None) if white_pages else None
                runs = [(x, j0, j1, st, _ink_runs(plate, frs, _page_box(fc, words_[j0:j1], st, mode, base, fit,
                                                                         x / kx), forced))
                        for x, j0, j1, st, _i in runs]
                ink = runs[0][4]
                rep["dark_s"] += sum(1 for v in ink.values() if v) / fps
        for i, m in enumerate(marks):
            m_end = marks[i + 1] if i + 1 < len(marks) else p["off"]
            shown = sum(1 for x in p["words"] if x["on"] <= m)
            for a, b in _minus(max(m, p["on"]), min(m_end, p["off"]), p_holes):
                if split:
                    for c0, c1, dark in (_split_ink(a, b, ink, fps) if ink is not None
                                         else _split_bright(a, b, bright, mode)):
                        _split_state(A, c0, c1, p, shown, fc, base, mode, dark)
                    continue
                for x, j0, j1, st, ink_r in runs:
                    sh = max(0, min(j1 - j0, shown - j0))
                    if len(runs) > 1 and not sh:
                        continue                       # a split group none of whose words is said yet
                    ws = words_[j0:j1]
                    for c0, c1, dark in (_split_ink(a, b, ink_r, fps) if ink_r is not None
                                         else _split_bright(a, b, bright, mode)):
                        if mode == "glow":
                            _glow_state(A, c0, c1, ws, sh, st, fc, x, base * ky, dark=dark, scale=fit)
                        else:
                            _shadow_state(A, c0, c1, ws, fc, x, base * ky, scale=fit,
                                          alphas=["00" if j < sh else "FF" for j in range(len(ws))])
    for hs in _spans(plan, "hero"):
        _hero(A, hs, W, fc)
    rep["chips"] = []                                   # r3 10-14: entity chips (plan["chips"], see chip_plan)
    chips = [c for c in _spans(plan, "chips") if str(c.get("name") or "").strip()]
    if chips:
        rule = chip_accent(str(plan.get("family") or ("paper" if mode == "shadow" else "glow")),
                           str(plan.get("accent") or ""))
        big = _minus_spans(_spans(plan, "mute"), breaths) + _spans(plan, "hero") + \
            [p for p in papers if str(p.get("kind") or "K1").upper() != "CAPTION"]
        for c in _place_chips(chips, big):
            side = str(c.get("side") or "")
            side = side if side in ("left", "right") else _chip_side(plate, c, fc, fps)
            _chip(A, c, fc, rule, _spans(plan, "wash"), side)
            rep["chips"].append([round(c["t0"], 2), round(c["t1"], 2), c["name"], c.get("fact") or "", side])
    rep["dark_s"], rep["yield_s"] = round(rep["dark_s"], 2), round(rep["yield_s"], 2)
    LAST_REPORT.clear()
    LAST_REPORT.update(rep)
    A.write(Path(out), extra_styles, extra_events)
    return Path(out)


def _fit(fc: dict, words: list, stress: int, mode: str, A: _Ass) -> float:
    """<= 1: a page wider than 86 % of the frame (a long German compound, a 3-word name) shrinks to fit one line."""
    if mode == "glow":
        width = sum(_measure(fc["sans" if j == stress else "serif"], A_EM, w + " ", 0 if j == stress else A_SERIF_SP)
                    for j, w in enumerate(words))
    else:
        width = _measure(fc["shadow"], B_EM, " ".join(words), 0) * 1.03
    room = 0.86 * A.w / A.k
    return min(1.0, room / width) if width > 0 else 1.0


def _split_bright(a: float, b: float, bright: list, mode: str):
    if mode != "glow" or not bright:
        return [(a, b, False)]
    cuts = sorted({a, b} | {x for s in bright for x in (s["t0"], s["t1"]) if a < x < b})
    return [(c0, c1, bool(_at((c0 + c1) / 2, bright))) for c0, c1 in zip(cuts, cuts[1:])]


def _split_state(A: _Ass, a: float, b: float, p: dict, shown: int, fc: dict, base: float, mode: str, dark: bool):
    """SPLIT-TO-EDGES: the page's first word centred at 11.5 % W, its last at 89 % W (a middle one at the centre),
    same baseline — the words frame a centred face instead of covering it."""
    n = len(p["words"])
    xs = [0.115, 0.5, 0.892] if n == 3 else [0.115, 0.892]
    for j, x in enumerate(p["words"][:len(xs)]):
        if mode == "glow":
            _glow_state(A, a, b, [x["w"]], 1 if j < shown else 0, 0 if j == p["stress"] else -1, fc, xs[j] * A.w,
                        base * A.ky, dark=dark)
        else:
            _shadow_state(A, a, b, [x["w"]], fc, xs[j] * A.w, base * A.ky, alphas=["00" if j < shown else "FF"])


def _hero(A: _Ass, hs: dict, W: list, fc: dict):
    """HERO WORD (once, the hook's key noun): serif italic alone at 3.2x, x-height band centred on the frame;
    entry f0 defocused at half opacity, f1 blown-out bloom, f2 on sharp with the halo."""
    ws = [x for x in W if hs["t0"] - 0.12 <= x[1] < hs["t1"]]
    if not ws:
        return
    word = str(hs.get("text") or ws[0][0])              # the word that starts the span (the key noun)
    k, f, sc = A.k, fc["serif"], float(hs.get("scale") or 3.2)
    base = 540 * A.ky + f["xh"] * A_EM * sc / 2 * k
    a, b = hs["t0"], hs["t1"]
    _glow_state(A, a, min(b, a + F), [word], 1, -1, fc, A.w / 2, base, scale=sc, glow=(), fill_alpha="80",
                extra="\\blur%.1f" % (8 * k))
    _glow_state(A, a + F, min(b, a + 2 * F), [word], 1, -1, fc, A.w / 2, base, scale=sc,
                glow=((30, 60, 0x10), (90, 100, 0x60)) + A_GLOW[3:])
    _glow_state(A, a + 2 * F, b, [word], 1, -1, fc, A.w / 2, base, scale=sc)


# ── r3 10-14: the ENTITY CHIP (Robin: "I don't know what is on screen") ─────────────────────────────────────────
# "TSMC · Taiwan" on the first held shot of each key person / company / place / product: a small dark translucent
# pill top-left (SURGE's data-label corner), one accent rule, white Inter Bold name + grey SemiBold fact, landing
# STEPPED (pill + rule on frame 0, the words on frame 1, the words off one frame before the pill).
CHIP_CLASSES = {"person", "company", "place", "product", "org", "organisation", "organization", "brand",
                "institution", "building", "team", "country", "city"}
CHIP_HOLD, CHIP_MAX, CHIP_MIN, CHIP_GAP = 1.6, 2.4, 1.2, 1.9   # s: on screen (min readable 1.2), starts >= GAP apart
CHIP_XY, CHIP_H, CHIP_EM = (88, 84), 52, 26                    # px @1080
CHIP_FILL, CHIP_FILL_A, CHIP_LINE_A = "0E0C12", 0x57, 0xDB      # #0E0C12 at 66 %, a 14 % white hairline
CHIP_NAME, CHIP_FACT, CHIP_DOT = "FCFCFB", "B4B4BA", "8A8A90"
CHIP_RULE = {"glow": "#DA9CA2", "paper": "#A49404"}             # no video accent: SURGE's pink bar / olive


def _chip_key(s: str) -> str:
    return re.sub(r"[^\wà-ž]", "", re.sub(r"['’]s\b", "", str(s).lower()))


_FACT_IN = re.compile(r"\bin\s+((?:the\s+)?[A-ZÀ-Ž][\w’'.-]*(?:\s+[A-ZÀ-Ž][\w’'.-]*){0,2})")


def _spoken_fact(ent: str, noun: str) -> str:
    """the place the narration itself ties to the entity in its noun phrase ("TSMC's factories in Taiwan" -> Taiwan):
    said in the fact-checked script, so true. English "in" only — a Czech/Polish place after v/w is inflected."""
    n = str(noun or "")
    m = _FACT_IN.search(n) if _chip_key(ent) and _chip_key(ent) in _chip_key(n) else None
    x = m.group(1).strip(" .,’'") if m else ""
    x = re.sub(r"^the\s+", "", x)
    return "" if not x or _chip_key(x) in _chip_key(ent) or _chip_key(ent) in _chip_key(x) else x[:30]


def _person_firsts(items: list, view: dict) -> dict:
    """fix-v4 10-14: {person key: (item index, name)} — the first HELD shot (>= 12 f, not hook / burst / breath) whose
    picture IS that person (the supply's verified face, view[id]["who"]). v3 showed Jensen Huang 4 times unnamed (as
    one of "three engineers", under "one bet:") before his chip came on the word "Jensen"."""
    who = lambda it: {_chip_key(x): str(x) for x in (view.get(str(it.get("id"))) or {}).get("who") or []}  # noqa: E731
    runs = {}                                           # key -> [(first index, frames of the run, name)]
    n = 0
    while n < len(items):
        it = items[n]
        if it.get("kind") in ("breath", "hook", "burst") or "f0" not in it or int(it["f1"]) - int(it["f0"]) < 12:
            n += 1
            continue
        for key, nm in who(it).items():
            m, f = n, 0
            while m < len(items) and key in who(items[m]):
                f, m = f + int(items[m]["f1"]) - int(items[m]["f0"]), m + 1
            if not any(r[0] <= n < r[0] + 1 for r in runs.get(key, [])):
                runs.setdefault(key, []).append((n, f, nm))
        n += 1
    first = {}                                          # the first run held long enough to read a chip, else the
    for key, rs in runs.items():                        # longest one
        ok = [r for r in rs if r[1] >= CHIP_MIN * 30 - 2]
        r = ok[0] if ok else max(rs, key=lambda q: q[1])
        first[key] = (r[0], r[2])
    return first


def chip_plan(items: list, fps: float = 30.0, view: dict = None, facts: dict = None) -> list:
    """[{"t0","t1","name","fact","cls"}] — the first HELD shot of each key entity of the EDL items (entity + class in
    CHIP_CLASSES; hook-burst images < 8 f wait for a held shot), held over the run of shots of the same entity
    (CHIP_HOLD..CHIP_MAX s); a chip less than CHIP_GAP after the previous waits (<= 0.8 s) or is left out.
    fact = facts[name] (fix-v4: job/fast/facts.json, surge.facts), else the item's "fact", else the place its spoken
    noun names ("... in Taiwan") — never guessed: no fact, the name alone. view (fix-v4, job_chips): the supply's
    {item id: {"who": [...]}} — a PERSON's chip goes on the first held shot that shows him, whatever its noun."""
    view, facts = view or {}, {_chip_key(k): str(v) for k, v in (facts or {}).items() if v}
    firsts = _person_firsts(items, view)
    at = {n: (k, nm) for k, (n, nm) in firsts.items()}
    seen, out = set(), []
    for n, it in enumerate(items):                      # fix-v4: the people, where their picture first is
        if n not in at:
            continue
        key, ent = at[n]
        t0, t1, m = int(it["f0"]) / fps, int(it["f1"]) / fps, n + 1
        while m < len(items) and (key in {_chip_key(x) for x in (view.get(str(items[m].get("id"))) or {})
                                          .get("who") or []} or _chip_key(items[m].get("entity") or "") == key):
            t1, m = max(t1, int(items[m]["f1"]) / fps), m + 1
        fact = facts.get(key) or str(it.get("fact") or "").strip()
        out.append({"t0": t0, "t1": min(max(t1, t0 + CHIP_MIN), t0 + CHIP_MAX), "name": ent,
                    "fact": fact if len(fact) <= 40 else "", "cls": "person"})
    seen |= set(firsts)
    labelled = any(isinstance(it.get("label"), dict) for it in items)   # render-v3 10-14: the timeline's label spans
    for n, it in enumerate(items):                                      # (r3 clarity: the held shot that SAYS the
        lab = it.get("label") if isinstance(it.get("label"), dict) else None   # name, >= 1.2 s) are the chips; the
        if labelled and lab is None:                                    # first-held-shot pick ran ahead of the
            continue                                                    # name ("the man in the leather jacket?")
        ent, cls = str((lab or {}).get("entity") or it.get("entity") or "").strip(), str(it.get("class") or "").lower()
        key = _chip_key(ent)
        if not key or key in seen or cls not in CHIP_CLASSES or it.get("kind") == "breath" or "f0" not in it:
            continue
        if it.get("kind") == "hook" and int(it["f1"]) - int(it["f0"]) < 8:
            continue
        seen.add(key)
        if len(ent) > 32 or re.search(r"[,;/]|\s(?:and|und|a|i|et|y)\s", ent):
            continue                                    # a group ("Huang, Malachowsky, Priem") is no chip
        t0, t1, m = int(it["f0"]) / fps, int(it["f1"]) / fps, n + 1
        if lab is not None:                             # render-v3: the label span, run on over the same entity only
            t0 = float(lab["t0"]) if lab.get("t0") is not None else int(lab.get("f0", it["f0"])) / fps
            t1 = max(t0, float(lab["t1"]) if lab.get("t1") is not None else int(lab.get("f1", it["f1"])) / fps)
        while m < len(items) and _chip_key(items[m].get("entity") or "") == key:
            t1, m = max(t1, int(items[m]["f1"]) / fps), m + 1
        fact = facts.get(key) or str(it.get("fact") or "").strip() or _spoken_fact(ent, it.get("noun") or "")
        lo = CHIP_MIN if lab is not None else CHIP_HOLD    # render-v3: + 2 f (words >= 1.2 s) was tried: the empty pill
        out.append({"t0": t0, "t1": min(max(t1, t0 + lo), t0 + CHIP_MAX),   # then blinks 1 f on the NEXT picture —
                    "name": ent, "fact": fact if len(fact) <= 40 else "", "cls": cls})   # a chip stays on its shot
    if labelled:                                        # fix-v4 10-14: a company / place first SPELLED by a kit (the
        for n, it in enumerate(items):                  # hero word "Nvidia.") gets its chip on its first held picture
            ent = str(it.get("entity") or "").strip()   # that says its name ("Today Nvidia is worth": its HQ sign)
            key = _chip_key(ent)
            if not key or key in {_chip_key(c["name"]) for c in out} or str(it.get("class") or "").lower() not in \
                    CHIP_CLASSES or it.get("kind") not in ("body", "hold", "reveal") or "f0" not in it or \
                    len(ent) > 32 or re.search(r"[,;/]|\s(?:and|und|a|i|et|y)\s", ent) or \
                    _chip_key(ent) not in _chip_key(it.get("words") or "") or str(it.get("src") or "").startswith("kit:"):
                continue
            t0, t1, m = int(it["f0"]) / fps, int(it["f1"]) / fps, n + 1
            while m < len(items) and _chip_key(items[m].get("entity") or "") == key:
                t1, m = max(t1, int(items[m]["f1"]) / fps), m + 1
            if t1 - t0 >= CHIP_MIN:
                fact = facts.get(key) or str(it.get("fact") or "").strip()
                out.append({"t0": t0, "t1": min(t1, t0 + CHIP_MAX), "name": ent,
                            "fact": fact if len(fact) <= 40 else "", "cls": str(it.get("class")).lower()})
    out.sort(key=lambda c: c["t0"])
    res = []
    for c in out:
        if res and c["t0"] < res[-1]["t0"] + CHIP_GAP:
            t0 = res[-1]["t0"] + CHIP_GAP
            if t0 - c["t0"] > 0.8:
                continue
            c["t1"], c["t0"] = max(c["t1"], t0 + CHIP_HOLD), t0
        if res:
            res[-1]["t1"] = min(res[-1]["t1"], c["t0"])
        res.append(c)
    return [dict(c, t0=round(c["t0"], 3), t1=round(c["t1"], 3)) for c in res]


def supply_view(job) -> dict:
    """fix-v4 10-14: {item id: {"who": [verified people], "names": [readable names / signs]}} of the job's supplied
    pictures (job/fast/sources/supply.json; the eyes' names from pool.json when the media do not carry them)"""
    root = Path(job) / "fast" / "sources"
    try:
        sup = json.loads((root / "supply.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    try:
        pool = {p["id"]: p for p in json.loads((root / "pool.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError, TypeError):
        pool = {}
    out = {}
    for o in sup.get("shots") or []:
        ms = [m for m in o.get("media") or [] if isinstance(m, dict)]
        if ms:
            nm = lambda m: m.get("names") or ((pool.get(m.get("piece")) or {}).get("verdict") or {}).get("names") or []  # noqa: E731
            out[str(o.get("id"))] = {"who": sorted({str(n) for m in ms for n in m.get("who") or []}),
                                     "names": sorted({str(n) for m in ms for n in nm(m)})}
    return out


def _sign_word(n: str) -> bool:
    """a readable name that is lettering a viewer sees (a sign, a stamp, a wordmark) — not a board's part number"""
    n = str(n or "").strip()
    return bool(re.search(r"[A-Za-zÀ-ž]{3,}", n)) and not re.fullmatch(r"[A-Z0-9][A-Z0-9-]*\d[A-Z0-9-]*", n)


def job_chips(job, items=None, fps: float = None) -> list:
    """fix-v4 10-14: THE chip list of a job — the captions draw it and the sound pops on it (v3: pops at a group label
    no chip was drawn for, two drawn chips without a pop). chip_plan on the EDL with the supply's view and the facts
    (job/fast/facts.json); written to job/fast/chips.json for the record."""
    root = Path(job) / "fast"
    if items is None:
        try:
            edl = json.loads((root / "edl.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items, fps = edl.get("items") or [], fps or edl.get("fps")
    try:
        facts = json.loads((root / "facts.json").read_text(encoding="utf-8")).get("facts") or {}
    except (OSError, ValueError, AttributeError):
        facts = {}
    chips = chip_plan(items or [], float(fps or 30.0), supply_view(job), facts)
    try:
        (root / "chips.json").write_text(json.dumps(chips, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return chips


def chip_accent(family: str = "glow", accent: str = "") -> str:
    """the chip's rule: the video's accent (fast/graphics.ACCENTS), lifted toward white when it is too dark to read on
    the dark pill (blue #0F13FC -> #7B7DFE)"""
    acc = {"orange": "#CC510F", "olive": "#A49404", "lime": "#8C9C04", "blue": "#0F13FC", "grey": "#9A9A9A"}.get(
        str(accent or "").lower(), str(accent) if re.match(r"^#[0-9a-fA-F]{6}$", str(accent or "")) else "")
    acc = acc or CHIP_RULE.get(family, CHIP_RULE["glow"])
    r, g, b = (int(acc[i:i + 2], 16) for i in (1, 3, 5))
    if 0.2126 * r + 0.7152 * g + 0.0722 * b < 80:
        r, g, b = (int(v * 0.55 + 255 * 0.45) for v in (r, g, b))
    return "#%02X%02X%02X" % (r, g, b)


def _pill(w: float, h: float) -> str:
    r, q = h / 2, h / 2 * 0.5523                        # a stadium: two half-circles (cubic beziers) + two lines
    return ("m %.1f 0 l %.1f 0 b %.1f 0 %.1f %.1f %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f "
            "b %.1f %.1f 0 %.1f 0 %.1f b 0 %.1f %.1f 0 %.1f 0"
            % (r, w - r, w - r + q, w, r - q, w, r, w, r + q, w - r + q, h, w - r, h, r, h,
               r - q, h, r + q, r, r - q, r - q, r))


def _chip_box(fc: dict, c: dict, side: str) -> tuple:
    """(x0, y0, x1, y1 @1080, name width, dot width) of a chip on its side"""
    nw = _measure(fc["chip"], CHIP_EM, str(c["name"]), 0)
    fw = _measure(fc["chip2"], CHIP_EM, " · " + str(c["fact"]), 0) if c.get("fact") else 0.0
    w = 20 + 3 + 13 + nw + fw + 24
    x = CHIP_XY[0] if side != "right" else 1920 - CHIP_XY[0] - w
    return (x, CHIP_XY[1], x + w, CHIP_XY[1] + CHIP_H, nw, fw)


def _chip(A: _Ass, c: dict, fc: dict, rule: str, holes: list, side: str = "left", layer0: int = 60):
    """one entity chip over [t0, t1) minus the wash holes — see CHIP_*"""
    x0, y0, x1, _y1, _nw, _fw = _chip_box(fc, c, side)
    k, kx, ky = A.k, A.w / 1920.0, A.ky
    X, Y, Wd, Hd = x0 * kx, y0 * ky, (x1 - x0) * k, CHIP_H * k
    pill = ("{\\an7\\pos(%.1f,%.1f)\\p1\\1c%s\\1a&H%02X&\\3c&HFFFFFF&\\3a&H%02X&\\bord%.2f\\shad0\\blur0.6}%s{\\p0}"
            % (X, Y, _c(CHIP_FILL), CHIP_FILL_A, CHIP_LINE_A, 1.2 * k, _pill(Wd, Hd)))
    rh = 22 * k
    bar = ("{\\an7\\pos(%.1f,%.1f)\\p1\\1c%s\\1a&H00&\\bord0\\shad0\\blur0.4}m 0 0 l %.1f 0 %.1f %.1f 0 %.1f{\\p0}"
           % (X + 20 * k, Y + (Hd - rh) / 2, _c(rule), 3 * k, 3 * k, rh, rh))
    txt = ("{\\an4\\pos(%.1f,%.1f)\\bord0\\shad0\\blur0.3}" % (X + 36 * k, Y + Hd / 2 + 1.0 * k)
           + _face_tag(fc["chip"], CHIP_EM, k, 0.2) + "{\\1c%s}%s" % (_c(CHIP_NAME), _esc(c["name"])))
    if c.get("fact"):
        txt += (_face_tag(fc["chip2"], CHIP_EM, k, 0.2) + "{\\1c%s} · {\\1c%s}%s"
                % (_c(CHIP_DOT), _c(CHIP_FACT), _esc(c["fact"])))
    t0, t1 = float(c["t0"]), float(c["t1"])
    spans = _minus(t0, t1, holes)                       # fix-v4 10-14: a wash flash cuts the chip only when >= CHIP_MIN
    if sum(b - a for a, b in spans) < CHIP_MIN - 1e-3:  # is left (v3: Frankfurt 1.10 s, the flash into the portrait)
        spans = [(t0, t1)]
    for a, b in spans:                                  # fix-v4: pill, rule and words on the same frames — the 1-f
        A.add(layer0, a, b, pill)                       # empty pill at each end read as a glitch (v3)
        A.add(layer0 + 1, a, b, bar)
        A.add(layer0 + 2, a, b, txt)


def _place_chips(chips: list, big: list) -> list:
    """a chip never starts inside a full-frame graphic (a title card, the hero word, a paper page): it starts after
    it, or ends before the next one; under CHIP_MIN s left, it is left out"""
    out = []
    for c in sorted(chips, key=lambda q: q["t0"]):
        t0, t1 = c["t0"], c["t1"]
        for h in sorted(big, key=lambda q: q["t0"]):
            if h["t1"] <= t0 or h["t0"] >= t1:
                continue
            if h["t0"] <= t0 + 0.05:
                t0, t1 = h["t1"], max(t1, h["t1"] + CHIP_MIN)
            else:
                t1 = h["t0"]
        if out and t0 < out[-1]["t1"]:
            out[-1]["t1"] = t0
            if out[-1]["t1"] - out[-1]["t0"] < CHIP_MIN - 1e-3:
                out.pop()
        if t1 - t0 >= CHIP_MIN - 1e-3:
            out.append(dict(c, t0=t0, t1=t1))
    return out


def _chip_side(pl, c: dict, fc: dict, fps: float) -> str:
    """left, unless a face sits under the left chip on > 25 % of its frames and the right corner is clearer"""
    if pl is None or not pl.faced:
        return "left"
    frs = _frames(c["t0"], c["t1"], fps)
    hit = lambda s: sum(1 for f in frs if pl.face_hit(f, _chip_box(fc, c, s)[:4]))  # noqa: E731
    hl = hit("left")
    return "right" if hl > 0.25 * max(1, len(frs)) and hit("right") < hl else "left"


def srt_words(eng, srt: Path) -> list:     # render-v3 10-14: this def line was lost in the r3 labels edit (NameError)
    """[(word, start, end)] — every subtitle word (the script's own spelling: digits, punctuation) on the voice's
    clock (make_video._word_clock: words_heard.json matched in order); a cue without a clock spreads its words."""
    srt = Path(srt)
    cues = eng._parse_srt_full(srt.read_text(encoding="utf-8"))
    clock = eng._word_clock(srt.parent, srt) if cues else {}
    words = []
    for ci, (st, en, txt) in enumerate(cues):
        ws = txt.split()
        wt = clock.get(ci) if clock.get(ci) and len(clock[ci]) == len(ws) else None
        span = (en - st) / max(1, len(ws))
        for j, tok in enumerate(ws):
            s, e = (float(wt[j][0]), float(wt[j][1])) if wt else (st + j * span, st + (j + 1) * span)
            words.append((tok, s, max(e, s + 0.02)))
    return words


# ── make_video hook ──────────────────────────────────────────────────────────────────────────────────────────────
def captions(eng, srt: Path, out_ass: Path, mute: list, style: str, cap: dict) -> Path:
    """make_video._build_burn_ass for look.captions.mode "fast": the subtitle words on the voice's own clock
    (_word_clock), the FAST timeline's caption plan (job/fast_captions.json), the director's labels kept.
    cap keys: system "glow"|"shadow" (default glow), lang, drop_and, serif_font, sans_font, engine_mute (true =
    also hide the captions in make_video's scene windows; FAST's own slots never should), plate (false = skip the
    film read, use the render's bright spans), ocr (false = no tesseract: pages never move off text), faces (false =
    no face moves), chips (false = no entity chips)."""
    srt, out_ass = Path(srt), Path(out_ass)
    job = srt.parent
    words = srt_words(eng, srt)
    plan = {}
    pf = job / "fast_captions.json"
    if pf.exists():
        try:
            plan = json.loads(pf.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            plan = {}
    if cap.get("engine_mute") and mute:
        plan["mute"] = list(plan.get("mute") or []) + [[float(a), float(b)] for a, b in mute]
    _plate_plan(job, plan, cap, getattr(eng, "log", print), getattr(eng, "VIDEO_W", 1920), getattr(eng, "VIDEO_H", 1080))
    lang = str(cap.get("lang") or (getattr(eng, "STYLE_LANGUAGE", {}) or {}).get(style) or "")
    try:
        ovl_styles, ovl_events = eng._overlay_ass(job, mute, style)
    except Exception:                                   # noqa: BLE001 - labels are optional
        ovl_styles, ovl_events = [], []
    system = str(cap.get("system") or plan.get("system") or "glow")
    out = build_captions(words, system, out_ass, getattr(eng, "VIDEO_W", 1920), getattr(eng, "VIDEO_H", 1080),
                         plan=plan, lang=lang, cap=cap, extra_styles=ovl_styles, extra_events=ovl_events)
    try:
        eng._build_burn_ass.click_times = []
        r = LAST_REPORT
        eng.log(f"captions (fast/{system}, {faces(cap)['serif']['fn']}): {r.get('pages')} pages, "
                f"{r.get('held_breaths', 0)} breaths held, plate {'read' if r.get('plate') else 'n/a'}: "
                f"{len(r.get('moved') or [])} moved off text, {r.get('dark_s', 0)} s dark ink, "
                f"{r.get('yield_s', 0)} s yielded; faces {'read' if r.get('faces') else 'n/a'}: "
                f"{len(r.get('face_moves') or [])} pages moved off a face; {len(r.get('chips') or [])} entity chips")
    except Exception:                                   # noqa: BLE001
        pass
    return out


def _plate_plan(job: Path, plan: dict, cap: dict, log=print, w: int = 1920, h: int = 1080) -> None:
    """plan += breath spans, the EDL's shots and the plate scan of the FAST film (job/fast/render.json "out").
    The plate is read on a 16:9 frame only (ZONE is @1920x1080); other shapes keep the render's bright spans."""
    root = Path(job) / "fast"
    try:
        edl = json.loads((root / "edl.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    items = [{"id": it.get("id"), "f0": int(it["f0"]), "f1": int(it["f1"]), "kind": it.get("kind"),
              "reveal": bool(it.get("reveal"))}                       # final 10-14: _reveal_pages reads it
             for it in edl.get("items") or [] if "f0" in it and "f1" in it]
    fps = float(edl.get("fps") or 1.0 / F)
    plan.setdefault("fps", fps)
    if not plan.get("breath"):
        plan["breath"] = [[round(i["f0"] / fps, 3), round(i["f1"] / fps, 3)] for i in items if i["kind"] == "breath"]
    plan.setdefault("family", edl.get("family") or "")
    plan.setdefault("accent", edl.get("accent") or "")
    if cap.get("chips") is False:                       # r3 10-14: entity chips — the timeline's plan["chips"] when it
        plan["chips"] = []                              # wrote the key, else the EDL items' first held entity shots
    elif "chips" not in plan:                           # fix-v4 10-14: the job's one chip list (the sound pops on it)
        plan["chips"] = job_chips(job, edl.get("items") or [], fps)
    if cap.get("low", True) is not False:              # fix-v4 10-14: a picture with a readable sign / wordmark /
        view = supply_view(job)                         # stamp (the eyes' names) puts its pages low (0.80 H) — v3's
        plan["low"] = [{"t0": round(int(it["f0"]) / fps, 3), "t1": round(int(it["f1"]) / fps, 3)}   # captions sat on
                       for it in edl.get("items") or [] if "f0" in it and it.get("kind") != "breath"  # the Denny's
                       and any(_sign_word(n) for n in (view.get(str(it.get("id"))) or {}).get("names") or [])]
        #                                                                           sign, PAST DUE, the TecDAX sign
    if cap.get("plate") is False or not items or abs(w / float(h or 1) - 16 / 9.0) > 0.05:
        return
    try:
        film = Path(json.loads((root / "render.json").read_text(encoding="utf-8")).get("out") or "")
    except (OSError, ValueError):
        film = None
    if not film or not film.is_file():
        film = next(iter(sorted(root.glob("threed_fast_*.mp4"), key=lambda q: q.stat().st_mtime, reverse=True)), None)
    if not film:
        return
    try:
        plan["plate"] = plate_scan(film, items, cache=root / "plate", ocr=cap.get("ocr", True) is not False, log=log,
                                   faces_on=cap.get("faces", True) is not False)
        plan["items"] = items
    except Exception as e:                              # noqa: BLE001 - the old per-shot bright spans still apply
        log(f"captions: plate scan failed ({e}) — falling back to the render's bright spans")


if __name__ == "__main__":                              # python3 fast/captions.py words.json glow|shadow out.ass [plan.json]
    import sys
    a = sys.argv[1:]
    print(build_captions(a[0], a[1], a[2], plan=json.loads(Path(a[3]).read_text()) if len(a) > 3 else None))
