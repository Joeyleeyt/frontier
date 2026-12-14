"""Film posters for a movie countdown (MOVIE COUNTDOWN, 2026-11-20).

poster(mv, job, title, year, n) -> Path | None
    The film's own key art (a landscape banner or wallpaper first, the one-sheet poster after), found by image search
    and checked by eye: Claude is shown up to six candidates and names the one that is the official artwork of THIS
    film (its title, its year) — never a fan edit, a DVD shelf, a toy, a still with a channel's logo, another film of
    the same name. Cached in motion/poster_NN.jpg (+ .json with the query and the pick).

split_title("Species (1995)") -> ("Species", "1995")
"""
import json
import re
from pathlib import Path

NOT_ART = re.compile(r"\b(fan ?made|fanart|fan art|concept|redesign|remake|reboot|lego|funko|toy|figure|dvd|blu-?ray|"
                     r"steelbook|vhs|box set|t-?shirt|mug|merch|tattoo|cosplay|reaction|review|ranking|ranked|tier list|"
                     r"meme|youtube|thumbnail)\b", re.I)


# the entry's number or place typed before the film ("5. Predator", "#5 Predator", "Number five: Predator", "Fifth Place —
# Predator"): never part of its title (2026-11-24: the film's own clips and poster were searched as "5. Predator"). A bare
# number is a place only with its own mark after it ("12 Monkeys", "8 Mile", "3:10 to Yuma" and "300: Rise of an Empire"
# are titles), and only up to 100.
_ONES = "one|two|three|four|five|six|seven|eight|nine"
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_NUM = (rf"(?:(?:{_TENS})(?:[\s-](?:{_ONES}))?|{_ONES}|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
        r"eighteen|nineteen|(?:one\s)?hundred)")
_ORD1 = "first|second|third|fourth|fifth|sixth|seventh|eighth|ninth"
_ORD = (rf"(?:(?:{_TENS})[\s-](?:{_ORD1})|{_ORD1}|tenth|eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|"
        r"seventeenth|eighteenth|nineteenth|twentieth|thirtieth|fortieth|fiftieth|sixtieth|seventieth|eightieth|"
        r"ninetieth|(?:one\s)?hundredth|\d{1,3}(?:st|nd|rd|th))")
_D = r"(?:100|[1-9]\d|0?\d)"
_PLACE = re.compile(rf"^(?:(?:{_ORD}\s+place|place\s+{_D})\b(?:\s*[.:,)\]–—-]+)?\s*"     # Fifth Place — / 5th place:
                    rf"|\#\s*{_D}\b(?!\s*$)(?:\s*[.:)\]–—-]+)?\s+"                       # #5 Predator
                    rf"|(?:number|no\.?|nr\.?)\s*(?:{_D}|{_NUM})\s*[.:)\]–—-]+\s*"          # Number five: Predator
                    rf"|[(\[]?{_D}\s*[.)\]]+\s+"                                            # 5. / 5) / (5) Predator
                    rf"|{_D}\s*(?::|[–—-])\s+)", re.I)                                       # 5 - / 5: Predator


def split_title(name: str) -> tuple:
    """("Species", "1995") from "Species (1995)", "Species, 1995" or "Species 1995"; the year is "" when none. A number
    or place typed before the film is left out."""
    s = str(name or "").strip()
    m = _PLACE.match(s)
    if m and re.search(r"[^\W_]", re.sub(r"\(?(?:18|19|20)\d\d\)?\s*$", "", s[m.end():])):
        s = s[m.end():]
    s = s.strip().strip("#").strip()
    m = re.match(r"^(.*?)[\s,.\-–—(]*((?:18|19|20)\d\d)\)?\s*$", s)
    if m and m.group(1).strip():
        return m.group(1).lstrip(" ,.-–—").rstrip(" ,.-–—("), m.group(2)      # "(500) Days of Summer" keeps its "("
    return s, ""


def _log(mv, msg: str) -> None:
    try:
        mv.log(msg)
    except Exception:                                     # noqa: BLE001
        print(msg)


def _shape(p: Path) -> tuple:
    from PIL import Image
    try:
        with Image.open(p) as im:
            return im.size
    except OSError:
        return (0, 0)


def poster(mv, job: Path, title: str, year: str, n: int) -> Path:
    import photofx
    out = Path(job) / "motion" / f"poster_{int(n):02d}.jpg"
    meta = out.with_suffix(".json")
    want = f"{title} ({year})" if year else title
    if out.exists() and meta.exists():
        try:
            if json.loads(meta.read_text(encoding="utf-8")).get("film") == want:
                return out
        except (OSError, ValueError):
            pass
    folder = Path(job) / "motion" / f"poster_{int(n):02d}"
    folder.mkdir(parents=True, exist_ok=True)
    film = f"{title} {year}".strip()
    cands, seen = [], set()
    for q in (f"{film} movie wallpaper", f"{film} film poster", f"{film} movie banner key art"):
        try:
            for c in photofx.image_search(q, n=12, log=lambda m: _log(mv, m)):
                text = f"{c.get('title') or ''} {c.get('url') or ''}"
                if c["url"] in seen or NOT_ART.search(text):
                    continue
                seen.add(c["url"])
                cands.append(c)
        except Exception as e:                            # noqa: BLE001 - the next query may still answer
            _log(mv, f"    posters: search failed for {q!r} — {str(e)[:100]}")
        if len(cands) >= 14:
            break
    got = []
    for i, c in enumerate(cands[:14]):
        try:
            p = photofx.fetch_image(c, folder / f"c{i:02d}.jpg", min_side=420)
        except Exception:                                 # noqa: BLE001
            p = None
        if p and Path(p).exists():
            w, h = _shape(Path(p))
            if min(w, h) >= 420:
                got.append((c, Path(p), w, h))
        if len(got) >= 8:
            break
    if len(got) < 3:
        # Bing Images through Chromium (the server has no paid image search): the same search a person would do
        try:
            for c, p in photofx.bing_photos([f"{film} movie wallpaper", f"{film} movie poster"], folder / "bing", n=10,
                                            log=lambda m: _log(mv, m), people=False, min_side=420):
                text = f"{c.get('title') or ''} {c.get('url') or ''}"
                if NOT_ART.search(text) or not Path(p).exists():
                    continue
                w, h = _shape(Path(p))
                if min(w, h) >= 420:
                    got.append((c, Path(p), w, h))
        except Exception as e:                            # noqa: BLE001
            _log(mv, f"    posters: Bing search failed for {want} — {str(e)[:100]}")
    if not got:
        _log(mv, f"    posters: no artwork found for {want}")
        return None
    # landscape key art first (the card is a wide frame), then the biggest
    got.sort(key=lambda g: (-(g[2] / max(1, g[3]) >= 1.3), -(g[2] * g[3])))
    show = got[:6]
    prompt = (f"These are {len(show)} pictures found for the film \"{want}\". Which ONE is the film's own official "
              f"artwork — its theatrical poster, a landscape banner or key art, or a clean wallpaper made from it — "
              f"for THIS film of THIS year (not a remake, a sequel or another film of the same name)? Prefer a wide "
              f"landscape picture when one is right; then the cleanest, sharpest. Never a fan edit, a DVD or Blu-ray "
              f"box, a shelf, a toy, a collage of several films, a YouTube thumbnail or a picture with a website's "
              f"logo across it. Answer with JSON only: {{\"pick\": <1-{len(show)} or 0 when none is right>}}")
    pick = 1
    try:
        raw = mv.claude_vision(prompt, [str(g[1]) for g in show], max_tokens=60)
        m = re.search(r"\"pick\"\s*:\s*(\d+)", raw or "")
        pick = int(m.group(1)) if m else 1
    except Exception as e:                                # noqa: BLE001 - the first landscape picture stands
        _log(mv, f"    posters: no check for {want} — {str(e)[:100]}")
    if not 1 <= pick <= len(show):
        _log(mv, f"    posters: none of {len(show)} pictures is {want}'s artwork")
        return None
    c, p, w, h = show[pick - 1]
    from PIL import Image
    im = Image.open(p).convert("RGB")
    s = min(1.0, 1600 / max(im.width, im.height))
    if s < 1:
        im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    im.save(out, "JPEG", quality=90)
    meta.write_text(json.dumps({"film": want, "url": c.get("url"), "source": c.get("source"), "size": [w, h]},
                               ensure_ascii=False), encoding="utf-8")
    _log(mv, f"    posters: {want} — {c.get('source') or ''} {w}x{h}")
    return out
