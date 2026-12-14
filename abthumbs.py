"""abthumbs.py — titles and thumbnails for YouTube's A/B test (YouTube Studio → "Test & compare": up to three title +
thumbnail pairs for one video; YouTube shows each to part of the audience and keeps the one watched most).

For one video idea it makes N titles (default 2) and a thumbnail for each. Title A is the title it is handed; B (and C)
are other titles for the same story, written by Claude in title A's language in one call: viral and punchy but true to
the story, at most 100 characters, a different angle or wording (a title that only repeats A or another one is
dropped). Each thumbnail is one GPT Image 2 image-to-image picture on kie, drawn from reference thumbnails the user
picks, with an editable prompt whose {title} becomes the title — Robin's prompt is the default (THUMB_PROMPT). The
references go up to kie once (the first four), the titles are drawn side by side, and each picture comes back as a
1280×720 JPEG under 2 MB, which YouTube takes.

A reference is one line: a YouTube video link (watch?v=, youtu.be/, /shorts/, /live/ — its maxresdefault.jpg, else
hqdefault.jpg without its black bars), an image link, or a picture on this computer. Each is kept as a JPEG in
<root>/refs/ (named by a hash of the link), so the next set never downloads it again. A line that gives nothing is a
short problem message, never an error — unless no line gives a picture.

The set is saved under the video's slug, make_video.slugify(title A) — the name of the job folder "Make the video"
renders it in — so the upload desk (updesk.py) finds it by the slug it is handed:
    <root>/sets/<slug>.json   {"slug", "title": A, "titles": [A, B, …], "thumbnails": [absolute paths, one per title],
                               "refs": [the reference lines used], "prompt": the thumbnail prompt, "language",
                               "problems": [...], "note", "created": unix time}
    <root>/sets/<slug>/       the thumbnails: a-<hash>.jpg, b-<hash>.jpg, c-<hash>.jpg (a new set replaces them)
titles[i] goes with thumbnails[i] and titles[0] is title A: a title whose thumbnail failed is left out, and the set
fails when title A's does. <root> is ~/.frontier/abthumbs, or FRONTIER_ABTHUMBS_DIR (the tests use a temporary one).

Workflows: the block "Titles & thumbnails (A/B)" (BLOCK, block_meta(), run_block(); app.py registers it)
goes after "Pick one title". It hands on everything it was given — so "Make the video" after it still makes title A —
plus ab (the slug), titles and thumbnails.

CLI
    python abthumbs.py make "<title>" --ref <link|file> [--ref ...] [--n 2] [--language Czech] [--about "the story"]
                       [--prompt "...{title}..."] [--tries 3]
    python abthumbs.py show <slug|title>
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from urllib.parse import unquote, urlparse

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("FRONTIER_ABTHUMBS_DIR") or (Path.home() / ".frontier" / "abthumbs")).expanduser()
ROOT = ROOT.resolve()          # the paths in a saved set are absolute and final (/var → /private/var on a Mac)
REFS = ROOT / "refs"
SETS = ROOT / "sets"
BLOCK = "ab.titles_thumbs"
MAX_TITLES = 3                 # YouTube's Test & compare takes up to three
MAX_REFS = 4                   # reference thumbnails sent to the model with every title
TITLE_MAX = 100                # YouTube's limit for a title
THUMB_SIZE = (1280, 720)
THUMB_BYTES = 1_950_000        # YouTube takes a thumbnail up to 2 MB
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/129.0 Safari/537.36"}            # some image hosts refuse python-requests

THUMB_PROMPT = ("Generate thumbnails in this style, 1:1 same, just for this new title: {title}. Make it viral and "
                "punchy and eye catching.")

TITLE_PROMPT = """You write titles for YouTube documentaries. This video already has its title — title A:
{title}
{instructions}
YouTube's "Test & compare" will show the video under several titles and keep the one people click most. Write {n} more titles for the SAME video, best first:
- in {language}, written the way a native YouTube creator in that language writes: flawless grammar and spelling, the language's own capitalisation;
- each one a different angle or different wording from title A and from the others — another hook (a question, a number, "you", the most shocking fact, the mystery, what is at stake), never the same words reshuffled;
- viral and punchy: concrete, emotional, impossible not to click — but TRUE to the story: no fact, number, name or promise the video does not deliver;
- at most 100 characters (best 40–70), no hashtags, no emoji, no quotation marks around the title."""

# not editable: the reply has to parse whatever the prompt above says
_TITLE_TAIL = ('\n\nReply with ONLY a JSON object, nothing before or after it: {"titles": ["…", "…"]} with exactly '
               '{n} titles.')


class ABError(RuntimeError):
    """A set that cannot be made, worded for the page."""


class Stopped(ABError):
    """The user pressed Stop."""


class _Refused(Exception):
    """kie said no in a way another try cannot change (no credits, a bad key, a refused request). Not a RuntimeError
    on purpose: make_video._kie_image_gen retries those, this one goes straight through."""


# ── small things ───────────────────────────────────────────────────────────────────────────────

def _mv():
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import make_video
    return make_video


def _one_line(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _letter(i: int) -> str:
    return "abcdefghij"[i] if 0 <= i < 10 else str(i)


def _short(s: str, n: int = 70) -> str:
    s = _one_line(s)
    return s if len(s) <= n else s[:n - 1] + "…"


def _check(stop) -> None:
    if stop is not None and stop.is_set():
        raise Stopped("stopped")


def _read(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    _atomic_bytes(p, json.dumps(obj, indent=2, ensure_ascii=False).encode("utf-8"))


def _atomic_bytes(dest: Path, data: bytes) -> None:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}-{secrets.token_hex(3)}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def slug_of(title: str) -> str:
    """The video's slug: make_video.slugify of the title as "Make the video" sends it to /api/run (spaces collapsed) —
    its job folder's name, and this set's key."""
    return _mv().slugify(_one_line(title))


# ── the reference thumbnails ───────────────────────────────────────────────────────────────────

_YT = re.compile(r"(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#\s]*&)?v=|shorts/|live/|embed/|v/)|youtu\.be/)"
                 r"([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", re.I)
_PICTURE_SUFFIX = re.compile(r"\.(jpe?g|png|webp|gif|bmp|tiff?|heic|avif)$", re.I)


def video_id(link: str) -> str:
    """The 11-character id of a YouTube video link (watch?v=, youtu.be/, /shorts/, /live/, /embed/), else ""."""
    m = _YT.search(str(link or ""))
    return m.group(1) if m else ""


def _lines(lines) -> list:
    """The reference lines of a block of text (or a list): no empty lines, no # notes, no bullets or <angle brackets>;
    a line holding several links gives each."""
    if isinstance(lines, str):
        lines = lines.splitlines()
    out = []
    for ln in lines or []:
        ln = re.sub(r"^[-*•]\s+", "", str(ln or "").strip()).strip().strip("<>").strip()
        if not ln or ln.startswith("#"):
            continue
        links = re.findall(r"https?://[^\s,<>]+", ln)
        out += links if len(links) > 1 else [ln]
    return out


def _fetch(url: str) -> bytes:
    """The body of one GET; RuntimeError("HTTP 404") or ("no answer (ConnectTimeout)") otherwise."""
    import requests
    try:
        r = requests.get(url, headers=UA, timeout=30)
    except requests.RequestException as e:
        raise RuntimeError(f"no answer ({e.__class__.__name__})") from None
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    return r.content


def _picture(raw: bytes):
    """These bytes as an RGB picture, or None when they are not one PIL can read."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        return im.convert("RGB")
    except Exception:                                    # noqa: BLE001 - a web page, a cut-off file, HEIC …
        return None


def _cached(key: str) -> Path:
    return REFS / f"{hashlib.sha1(key.encode('utf-8')).hexdigest()[:16]}.jpg"


def _ok(p: Path) -> bool:
    return p.is_file() and p.stat().st_size > 0


def _save_ref(im, dest: Path) -> None:
    im = im.convert("RGB")
    im.thumbnail((1600, 1600))                           # plenty for a style reference, and a quick upload
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    _atomic_bytes(dest, buf.getvalue())


def _unletterbox(im):
    """hqdefault.jpg is 4:3 with black bars above and below a 16:9 picture: the bars go (a 4:3 video keeps all) —
    "1:1 same" would otherwise copy them onto the new thumbnail."""
    from PIL import ImageStat
    w, h = im.size
    band = int(round(h - w * 9 / 16)) // 2
    if band < 4:
        return im
    top = ImageStat.Stat(im.crop((0, 0, w, band)).convert("L")).mean[0]
    bottom = ImageStat.Stat(im.crop((0, h - band, w, h)).convert("L")).mean[0]
    return im.crop((0, band, w, h - band)) if top < 14 and bottom < 14 else im


def _youtube(vid: str) -> Path:
    dest = _cached(f"youtube:{vid}")
    if _ok(dest):
        return dest
    why = ""
    for name in ("maxresdefault", "hqdefault"):
        try:
            raw = _fetch(f"https://i.ytimg.com/vi/{vid}/{name}.jpg")
        except RuntimeError as e:
            why = str(e)
            continue
        im = _picture(raw)
        if im is None or im.width <= 120:                # YouTube's grey 120×90 stand-in: no such picture
            why = why or "only YouTube's placeholder"
            continue
        _save_ref(_unletterbox(im) if name == "hqdefault" else im, dest)
        return dest
    gone = why.startswith("HTTP 404") or why.startswith("only")
    raise RuntimeError(f"YouTube gave no thumbnail ({why})" + (" — a private or deleted video?" if gone else ""))


def _image_link(url: str) -> Path:
    dest = _cached(url)
    if _ok(dest):
        return dest
    try:
        raw = _fetch(url)
    except RuntimeError as e:
        raise RuntimeError(f"could not download it ({e})") from None
    im = _picture(raw)
    if im is None:
        raise RuntimeError("that link is not a picture")
    _save_ref(im, dest)
    return dest


def _local(line: str):
    """The file a line names (~, file:// and a Terminal's backslash-escaped spaces understood); None when the line
    does not look like a path; RuntimeError when it does but nothing is there."""
    s = line
    if s.lower().startswith("file://"):
        s = unquote(s[7:])
    s = s.strip("'\"")
    for c in (s, s.replace("\\ ", " ")):
        p = Path(c).expanduser()
        if p.is_file():
            return p
    if s.startswith(("/", "~", "./", "../")) or "\\" in s or _PICTURE_SUFFIX.search(s):
        raise RuntimeError("no such file")
    return None


def _local_picture(p: Path) -> Path:
    raw = p.read_bytes()
    dest = _cached("file:" + hashlib.sha256(raw).hexdigest())
    if _ok(dest):
        return dest
    im = _picture(raw)
    if im is None:
        raise RuntimeError("not a picture this can read")
    _save_ref(im, dest)
    return dest


def _reference(line: str) -> Path:
    vid = video_id(line)
    if vid:
        return _youtube(vid)
    if re.match(r"https?://", line, re.I):
        host = urlparse(line).netloc.lower().split(":")[0]
        if host == "youtu.be" or host.endswith(("youtube.com", "youtube-nocookie.com")):
            raise RuntimeError("a YouTube link, but not to a video")
        return _image_link(line)
    if re.match(r"(?i)^(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}/\S*$", line) and not Path(line).exists():
        return _reference("https://" + line)            # a link copied without its https://
    p = _local(line)
    if p is None:
        raise RuntimeError("not a YouTube video link, an image link or a file on this computer")
    return _local_picture(p)


def _references(lines) -> tuple:
    """([(line, picture)], problems) — see references()."""
    todo = _lines(lines)
    if not todo:
        raise ABError("Add at least one reference thumbnail — a YouTube video link, an image link or a picture on "
                      "this computer, one per line.")
    pairs, problems, seen = [], [], set()
    for ln in todo:
        try:
            p = _reference(ln)
        except Exception as e:                           # noqa: BLE001 - a dead line is a message, never the end
            problems.append(f"{_short(ln)} — {str(e)[:140] or e.__class__.__name__}")
            continue
        if p not in seen:                                # the same video twice, under two kinds of link
            seen.add(p)
            pairs.append((ln, p))
    if not pairs:
        raise ABError("No usable reference thumbnail — " + "; ".join(problems[:3]))
    return pairs, problems


def references(lines) -> tuple:
    """(pictures, problems) for reference lines (a block of text or a list): YouTube video links, image links,
    files. Every picture is a JPEG in <root>/refs/, downloaded once. A line that gives nothing is a short message in
    problems; ABError only when no line gives a picture."""
    pairs, problems = _references(lines)
    return [p for _, p in pairs], problems


# ── titles B and C ─────────────────────────────────────────────────────────────────────────────

_QUOTES = "\"'“”„‘’«»‚"


def _key(s: str) -> str:
    """Two titles that differ only in case, punctuation or spacing are one title."""
    return re.sub(r"[\W_]+", " ", str(s or "").casefold()).strip()


def _clean_title(t) -> str:
    t = _one_line(t)
    if len(t) >= 2 and t[0] in _QUOTES and t[-1] in _QUOTES:
        t = t[1:-1].strip()
    return t.replace("<", "‹").replace(">", "›")        # YouTube refuses < and > in a title


def _cut(t: str) -> str:
    if len(t) <= TITLE_MAX:
        return t
    head = t[:TITLE_MAX + 1]
    head = head.rsplit(" ", 1)[0] if " " in head else head
    return head[:TITLE_MAX].rstrip(" ,;:—–-…")


def pick_titles(title_a: str, candidates: list, n: int) -> list:
    """Up to n of Claude's titles, in its order: none that repeats title A or an earlier one; one over 100
    characters only when the short ones run out (cut at a word)."""
    out, long, seen = [], [], {_key(title_a)}
    for c in candidates or []:
        c = _clean_title(c)
        k = _key(c)
        if not k or k in seen:
            continue
        seen.add(k)
        (out if len(c) <= TITLE_MAX else long).append(c)
    for c in long:
        c = _cut(c)
        if len(out) < n and _key(c) not in {_key(title_a)} | {_key(x) for x in out}:
            out.append(c)
    return out[:max(0, n)]


def title_ask(title: str, n: int, language: str = "", instructions: str = "", prompt: str = None) -> str:
    """What Claude is asked: the (editable) prompt with {title}, {n}, {language} and {instructions} filled — plain
    replacement, so other braces stay as written; a prompt without {title} gets title A at its end — then the reply's
    format, which is not editable."""
    t = str(prompt or "").strip() or TITLE_PROMPT
    about = str(instructions or "").strip()
    if "{title}" not in t:
        t += "\n\nTitle A: {title}"
    if about and "{instructions}" not in t:
        t += "\n\n{instructions}"
    lang = f"{_one_line(language)} (the language of title A)" if _one_line(language) else "the language of title A"
    for k, v in (("{n}", str(n)), ("{language}", lang), ("{instructions}", about)):
        t = t.replace(k, v)
    return t.replace("{title}", title) + _TITLE_TAIL.replace("{n}", str(n))   # the title last: it may hold braces


def _titles_in(raw: str) -> list:
    """The titles in Claude's reply: {"titles": [...]} or a bare list, code fences and chatter around it tolerated."""
    t = re.sub(r"```[a-zA-Z]*", "", str(raw or ""))
    for a, b in (("{", "}"), ("[", "]")):
        i, j = t.find(a), t.rfind(b)
        if not 0 <= i < j:
            continue
        try:
            got = json.loads(t[i:j + 1])
        except ValueError:
            continue
        if isinstance(got, dict):
            got = got.get("titles") or next((v for v in got.values() if isinstance(v, list)), [])
        if isinstance(got, list):
            return [str(x.get("title") or "") if isinstance(x, dict) else str(x) for x in got if x]
    return []


def _claude(prompt: str) -> str:
    """One answer from the engine's Claude — the provider the app uses for short text (at home the signed-in Claude
    Code, free)."""
    mv = _mv()
    cs = getattr(mv, "claude_step", None)
    named = cs("ab.titles") if isinstance(cs, type) else contextlib.nullcontext()     # token diet: names the call
    try:
        with named:
            return str(mv.claude(prompt, getattr(mv, "UTILITY_MODEL", "claude-sonnet-5"), max_tokens=4000) or "")
    except SystemExit as e:                              # make_video ends a job this way when no provider answered
        raise ABError(f"Claude did not answer ({str(e)[:160]})") from None
    except Exception as e:                               # noqa: BLE001 - a provider's error, worded for the page
        raise ABError(f"Claude did not answer ({e.__class__.__name__}: {str(e)[:160]})") from None


def alt_titles(title: str, n_extra: int, language: str = "", instructions: str = "", prompt: str = None) -> list:
    """Up to n_extra other titles for the same video, in title A's language — one Claude call, which writes two spare
    ones so a title that repeats A (or another) can go. ABError when Claude gives nothing usable."""
    title = _one_line(title)
    n_extra = max(0, int(n_extra or 0))
    if not title or not n_extra:
        return []
    raw = _claude(title_ask(title, n_extra + 2, language, instructions, prompt))
    got = pick_titles(title, _titles_in(raw), n_extra)
    if not got:
        raise ABError(f"Claude wrote no usable title ({_short(raw, 120) or 'an empty reply'})")
    return got


# ── the thumbnails ─────────────────────────────────────────────────────────────────────────────

def fill(template: str, title: str) -> str:
    """The thumbnail prompt for one title: every {title} replaced (plain text, so other braces stay as written); a
    prompt without {title} gets the title at its end. Empty = Robin's prompt."""
    t = str(template or "").strip() or THUMB_PROMPT
    return t.replace("{title}", title) if "{title}" in t else f"{t}\nTitle: {title}"


def _cover(im, size):
    """Scaled to cover `size`, centre-cropped to it."""
    from PIL import Image
    w, h = size
    k = max(w / im.width, h / im.height)
    im = im.resize((max(w, round(im.width * k)), max(h, round(im.height * k))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def youtube_jpeg(src, folder, name: str) -> Path:
    """A picture as YouTube takes a thumbnail: cover-cropped to 16:9 at 1280×720, a JPEG under 2 MB (the quality
    steps down until it fits), saved as <name>-<hash of its bytes>.jpg in folder."""
    from PIL import Image
    with Image.open(src) as im:
        im = _cover(im.convert("RGB"), THUMB_SIZE)
    data = b""
    for q in (92, 86, 80, 72, 64, 55, 45):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        data = buf.getvalue()
        if len(data) < THUMB_BYTES:
            break
    dest = Path(folder) / f"{name}-{hashlib.sha1(data).hexdigest()[:10]}.jpg"
    _atomic_bytes(dest, data)
    return dest


def _need_kie() -> None:
    if not str(getattr(_mv(), "KIE_API_KEY", "") or "").strip():
        raise ABError("No kie.ai key — add KIE_API_KEY in Models & Keys: the thumbnails are drawn by GPT Image 2 on "
                      "kie.")


def _upload(path: Path) -> str:
    try:
        return _mv()._kie_upload_image(Path(path))
    except SystemExit as e:                              # make_video's way of saying "no link came back"
        raise RuntimeError(str(e) or "kie file upload failed") from None


def _refusal(msg: str, status: int = 0) -> str:
    """kie's answer in words when another try cannot change it, else ""."""
    m = re.search(r"['\"]code['\"]\s*:\s*(\d+)", msg)
    code = status or (int(m.group(1)) if m else 0)
    low = msg.lower()
    if code == 402 or "insufficient" in low or "credit" in low or "balance" in low:
        return "kie.ai is out of credits — top up at kie.ai, then run it again"
    if code in (401, 403):
        return "kie.ai refused the key — check KIE_API_KEY in Models & Keys"
    if code == 422:
        why = re.search(r"['\"]msg['\"]\s*:\s*['\"]([^'\"]{1,160})", msg)
        return f"kie.ai refused the request ({why.group(1) if why else 'invalid input'})"
    return ""


def _creator(urls: list):
    """createTask for make_video._kie_image_gen, with kie's final answers taken out of its retries (an empty wallet
    answered four times is only slower; kie also says it as HTTP 200 + {"code": 402})."""
    mv = _mv()

    def create(prompt: str) -> str:
        try:
            return mv._kie_thumbnail_create(prompt, urls)
        except RuntimeError as e:
            why = _refusal(str(e))
            if why:
                raise _Refused(why) from None
            raise
        except Exception as e:                           # requests' HTTPError: kie said it with the status
            st = int(getattr(getattr(e, "response", None), "status_code", 0) or 0)
            why = _refusal(str(e), st) if st in (401, 402, 403, 422) else ""
            if why:
                raise _Refused(why) from None
            raise
    return create


def _draw(i: int, title: str, template: str, urls: list, folder: Path, tries: int) -> Path:
    """Title i's thumbnail: one kie task (make_video's retries around it), then the JPEG YouTube takes."""
    mv = _mv()
    raw = Path(folder) / f".raw-{_letter(i)}-{secrets.token_hex(4)}"
    try:
        try:
            mv._kie_image_gen(_creator(urls), fill(template, title), raw, label=f"thumbnail {_letter(i).upper()}",
                              retries=max(1, int(tries)))
        except (AttributeError, KeyError, TypeError, ValueError) as e:   # _kie_poll on {"code": 500, "data": null}
            raise RuntimeError(f"kie answered without a result — an outage? ({e.__class__.__name__})") from None
        return youtube_jpeg(raw, folder, _letter(i))
    finally:
        raw.unlink(missing_ok=True)


def make_thumbnails(titles, refs, prompt_template, dest_dir, say=print, tries: int = 3, problems: list = None,
                    stop=None) -> list:
    """One thumbnail per title with GPT Image 2 image-to-image on kie (make_video.THUMB_MODEL, 16:9, 2K): the first
    MAX_REFS references uploaded once, one task per title, side by side. Returns one entry per title, in order: the
    1280×720 JPEG's Path in dest_dir, or None where kie failed for that title (the reason goes to `problems` as
    "thumbnail B: …" and to say). ABError when kie takes none of the references or draws nothing at all; Stopped
    when `stop` (a threading.Event) is set while it waits."""
    mv = _mv()
    _need_kie()
    problems = problems if problems is not None else []
    titles = [_one_line(t) for t in titles]
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    urls, bad = [], []
    for p in [Path(r) for r in refs][:MAX_REFS]:
        try:
            urls.append(_upload(p))
        except Exception as e:                           # noqa: BLE001 - one reference less, said
            bad.append(f"{p.name}: kie did not take it ({str(e)[:100]})")
    problems += bad
    if not urls:
        raise ABError("kie did not take the reference thumbnails — " + "; ".join(bad[:2]))
    say(f"drawing {len(titles)} thumbnail(s) with {getattr(mv, 'THUMB_MODEL', 'GPT Image 2')} from "
        f"{len(urls)} reference(s)…")
    out, refused = [None] * len(titles), []
    ex = ThreadPoolExecutor(max_workers=max(1, len(titles)), thread_name_prefix="abthumbs")
    futs = {ex.submit(_draw, i, t, prompt_template, urls, folder, tries): i for i, t in enumerate(titles)}
    try:
        pending = set(futs)
        while pending:
            done, pending = wait(pending, timeout=1.0)
            for f in done:
                i, letter = futs[f], _letter(futs[f]).upper()
                try:
                    out[i] = f.result()
                    say(f"thumbnail {letter} ready ({out[i].name})")
                except _Refused as e:
                    refused.append(str(e))
                    problems.append(f"thumbnail {letter}: {e}")
                    say(f"⚠ thumbnail {letter}: {e}")
                except Exception as e:                   # noqa: BLE001 - this title goes without; the others count
                    msg = str(e)[:200] if isinstance(e, RuntimeError) else f"{e.__class__.__name__}: {str(e)[:200]}"
                    problems.append(f"thumbnail {letter}: {msg}")
                    say(f"⚠ thumbnail {letter} failed: {msg}")
            if pending:
                _check(stop)                             # the threads finish on their own; nothing waits for them
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    if not any(out):
        raise ABError("No thumbnail was drawn — " + (refused[0] if refused else problems[-1].split(": ", 1)[-1]))
    return out


# ── the set ────────────────────────────────────────────────────────────────────────────────────

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")


def save(slug: str, data: dict) -> dict:
    """<root>/sets/<slug>.json (written whole, never half)."""
    if not _SLUG.match(str(slug or "")):
        raise ValueError(f"not a slug: {slug!r}")
    d = dict(data)
    d["slug"] = slug
    d.setdefault("created", time.time())
    _write(SETS / f"{slug}.json", d)
    return d


def load(slug: str):
    """The saved set of this slug (make_video.slugify(title A)), or None."""
    if not _SLUG.match(str(slug or "")):
        return None
    d = _read(SETS / f"{slug}.json", None)
    return d if isinstance(d, dict) else None


def _tidy(folder: Path, keep: list) -> None:
    """The thumbnails of this title's older set go (each set names its own files), and a stopped run's leftovers."""
    keep = {Path(k).resolve() for k in keep}
    for f in Path(folder).glob("*.jpg"):
        if f.resolve() not in keep:
            f.unlink(missing_ok=True)
    for f in Path(folder).glob(".raw-*"):
        if time.time() - f.stat().st_mtime > 3600:
            f.unlink(missing_ok=True)


def _note(d: dict, asked: int, ref_skipped: int, other: list) -> str:
    k = len(d["titles"])
    s = (f"{k} titles + {k} thumbnails ready for the A/B test" if k > 1 else
         "1 title + 1 thumbnail" + (" — not enough for an A/B test" if asked > 1 else " ready"))
    if k < asked and other:
        s += f" ({other[-1][:160]})"
    elif ref_skipped:
        s += f" · {ref_skipped} reference line(s) skipped"
    return s


def make_set(title: str, refs_lines, n: int = 2, language: str = "", thumb_prompt: str = THUMB_PROMPT,
             title_prompt: str = None, say=print, instructions: str = "", stop=None, tries: int = 3) -> dict:
    """The whole set for one video — references, titles B (and C), a thumbnail per title — saved (see the top of this
    file) and returned with its "note". ABError, worded for the page, when there is no title, no usable reference, no
    kie key, or title A's thumbnail fails; Claude failing leaves title A alone. Stopped when `stop` is set between
    the steps."""
    title = _one_line(title)
    if not title:
        raise ABError("No title — the set is made for the video's title (title A).")
    try:
        n = max(1, min(MAX_TITLES, int(float(n or 2))))
    except (TypeError, ValueError):
        n = 2
    _check(stop)
    _need_kie()
    pairs, ref_problems = _references(refs_lines)
    slug = slug_of(title)
    say(f"{len(pairs)} reference thumbnail(s)" + (f", {len(ref_problems)} line(s) skipped" if ref_problems else ""))
    for p in ref_problems:
        say(f"  skipped: {p}")
    _check(stop)
    titles, other = [title], []
    if n > 1:
        say(f"Claude: {n - 1} more title(s) for the same video…")
        try:
            more = alt_titles(title, n - 1, language, instructions, title_prompt)
        except ABError as e:
            more = []
            other.append(str(e))
            say(f"⚠ {e} — title A goes on alone")
        if more and len(more) < n - 1:
            other.append(f"Claude gave {len(more)} usable title(s) of {n - 1}")
        for i, t in enumerate(more, 1):
            say(f"title {_letter(i).upper()}: {t}")
        titles += more
    _check(stop)
    folder = SETS / slug
    template = str(thumb_prompt or "").strip() or THUMB_PROMPT
    shots = make_thumbnails(titles, [p for _, p in pairs], template, folder, say=say, tries=tries, problems=other,
                            stop=stop)
    if shots[0] is None:
        why = next((p.split(": ", 1)[1] for p in other if p.startswith("thumbnail A:")), "kie failed")
        raise ABError(f"The thumbnail for title A failed — {why}")
    keep = [(t, s) for t, s in zip(titles, shots) if s is not None]
    data = {"slug": slug, "title": title, "titles": [t for t, _ in keep],
            "thumbnails": [str(Path(s).resolve()) for _, s in keep], "refs": [ln for ln, _ in pairs][:MAX_REFS],
            "prompt": template, "language": _one_line(language), "problems": ref_problems + other,
            "created": time.time()}
    data["note"] = _note(data, n, len(ref_problems), other)
    data = save(slug, data)
    _tidy(folder, [s for _, s in keep])
    say(data["note"])
    return data


# ── the Workflows block ────────────────────────────────────────────────────────────────────────

def block_meta() -> dict:
    """The block, as workflows.register_node(BLOCK, block_meta(), run_block) takes it."""
    return {
        "label": "Titles & thumbnails (A/B)", "group": "Video", "icon": "image", "inputs": 1, "outputs": 1,
        "order": 55,
        "description": "For the title before it: one or two more titles for the same video (Claude, in the title's "
                       "language) and a thumbnail for each, drawn by GPT Image 2 on kie in the style of your reference "
                       "thumbnails — the title + thumbnail pairs for YouTube's A/B test (Test & compare). One kie "
                       "picture per title. Everything it is handed goes on, so “Make the video” still makes title A.",
        "fields": [
            {"key": "references", "label": "Reference thumbnails", "kind": "textarea", "default": "",
             "hint": "One per line: YouTube video links or image links of thumbnails whose style you want"},
            {"key": "variants", "label": "Titles to test", "kind": "number", "default": 2, "min": 1, "max": 3,
             "hint": "Title A (the one before this block) plus one or two more, each with its own thumbnail. "
                     "1 = just a thumbnail for title A."},
            {"key": "thumb_prompt", "label": "Thumbnail prompt", "kind": "textarea", "default": THUMB_PROMPT,
             "hint": "{title} becomes each title. GPT Image 2 gets it with the first four reference thumbnails."},
            {"key": "title_prompt", "label": "How Claude writes the other titles", "kind": "textarea",
             "default": TITLE_PROMPT,
             "hint": "{title} = title A, {n} = how many, {language}, {instructions} = what the video is about. "
                     "Empty = the default."},
            {"key": "instructions", "label": "Extra instructions", "kind": "textarea", "default": "",
             "hint": "For the other titles and every thumbnail — e.g. “a red arrow on the face”, “put the year in "
                     "it”, “no question marks”."},
        ],
    }


def run_block(cfg: dict, inp: dict, ctx) -> dict:
    """Workflows: the set for the title before it. Everything it was handed goes on unchanged, plus ab (the slug),
    titles (title A first), thumbnails (one path per title) and the step's note."""
    from workflows import StepError
    cfg, inp = dict(cfg or {}), dict(inp or {})
    title = _one_line(inp.get("title"))
    if not title:
        raise StepError("No title to test — connect a block that gives one (“Pick one title”) before this one.")
    if not _lines(cfg.get("references")):
        raise StepError("Add reference thumbnails — one per line: YouTube video links or image links of thumbnails "
                        "whose style you want.")
    about = "\n".join(x for x in (
        f"What the video is about: {_one_line(inp.get('story'))}" if _one_line(inp.get("story")) else "",
        f"Why this idea should work: {_one_line(inp.get('why'))}" if _one_line(inp.get("why")) else "") if x)
    extra = str(cfg.get("instructions") or "").strip()[:1500]
    if extra:
        about = "\n".join(x for x in (about, f"The creator's extra instructions (follow them): {extra}") if x)
    thumb_prompt = str(cfg.get("thumb_prompt") or "").strip() or THUMB_PROMPT
    if extra:
        thumb_prompt += f"\n\nExtra instructions: {extra}"
    try:
        d = make_set(title, cfg.get("references") or "", n=cfg.get("variants") or 2,
                     language=str(inp.get("language") or ""), thumb_prompt=thumb_prompt,
                     title_prompt=str(cfg.get("title_prompt") or "").strip() or None,
                     say=getattr(ctx, "say", None) or print, instructions=about, stop=getattr(ctx, "stop", None))
    except Stopped:
        raise StepError("stopped") from None
    except ABError as e:
        raise StepError(str(e)) from None
    out = dict(inp)
    out.update(ab=d["slug"], titles=list(d["titles"]), thumbnails=list(d["thumbnails"]), note=d["note"])
    return out


# ── CLI ────────────────────────────────────────────────────────────────────────────────────────

def _print_set(d: dict) -> None:
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(d.get("created") or 0)))
    print(f"{d.get('slug')}  ·  made {when}")
    for i, (t, p) in enumerate(zip(d.get("titles") or [], d.get("thumbnails") or [])):
        print(f"  {_letter(i).upper()}  {t}\n     {p}{'' if Path(p).is_file() else '  (missing)'}")
    for p in d.get("problems") or []:
        print(f"  ! {p}")
    print(f"  {SETS / (str(d.get('slug') or '') + '.json')}")


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="abthumbs.py", description="Titles and thumbnails for YouTube's A/B test.")
    sub = ap.add_subparsers(dest="cmd")
    mk = sub.add_parser("make", help="make (again) the set of a title")
    mk.add_argument("title", help="title A — the video's title")
    mk.add_argument("--ref", action="append", default=[], help="a YouTube video link, an image link or a file")
    mk.add_argument("--n", type=int, default=2, help="titles to test, 1–3 (default 2)")
    mk.add_argument("--language", default="", help="the language of the titles (default: title A's)")
    mk.add_argument("--about", default="", help="what the video is about — keeps the other titles true to it")
    mk.add_argument("--prompt", default="", help="the thumbnail prompt; {title} becomes each title")
    mk.add_argument("--title-prompt", default="", help="the prompt for the other titles")
    mk.add_argument("--tries", type=int, default=3, help="kie tries per thumbnail (default 3)")
    sh = sub.add_parser("show", help="print a saved set")
    sh.add_argument("slug", help="the slug, or title A")
    a = ap.parse_args(argv)
    if a.cmd == "make":
        if not a.ref:
            print("error: give at least one --ref (a YouTube video link, an image link or a file)", file=sys.stderr)
            return 2
        try:
            d = make_set(a.title, a.ref, n=a.n, language=a.language, thumb_prompt=a.prompt or THUMB_PROMPT,
                         title_prompt=a.title_prompt or None, instructions=a.about, tries=a.tries,
                         say=lambda s: print(s, flush=True))
        except ABError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        _print_set(d)
        return 0
    if a.cmd == "show":
        d = load(a.slug) or load(slug_of(a.slug))
        if not d:
            print(f"no set for “{a.slug}” in {SETS}", file=sys.stderr)
            return 1
        _print_set(d)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
