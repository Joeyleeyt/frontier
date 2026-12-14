"""gdoc.py — a script from a Google Docs link (2026-11-22: VAs keep their scripts in Google Docs, the dish headings in
bold). Frontier reads the document's own HTML export — no Google sign-in, no key — so the doc must be shared as
"Anyone with the link can view". Every paragraph that is bold all the way through becomes a "## " heading line (bold
is how the VAs mark a heading); the rest is the narration, one paragraph per paragraph.

    read(url) -> {"title": "...", "text": "...", "headings": n}       raises GdocError with a plain-English reason
    python gdoc.py <link>
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

import requests

DOC_ID = re.compile(r"docs\.google\.com/document/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,})")
LINK = re.compile(r"https?://docs\.google\.com/document/[^\s]+")


class GdocError(Exception):
    pass


def doc_id(text: str) -> str:
    m = DOC_ID.search(str(text or ""))
    return m.group(1) if m else ""


def is_link(text: str) -> bool:
    """True when the whole text is one Google Docs link (what a VA pastes instead of the script)."""
    t = str(text or "").strip()
    return bool(t) and len(t.split()) == 1 and bool(doc_id(t))


class _Doc(HTMLParser):
    """Paragraphs of a Google Docs HTML export, each as (text, bold_all_through, is_heading_tag)."""

    BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li"}

    def __init__(self, bold_classes: set):
        super().__init__(convert_charrefs=True)
        self.bold_classes = bold_classes
        self.paras, self.title = [], ""
        self._in_block, self._tag = False, ""
        self._runs = []                      # [(text, bold)]
        self._bold_stack = []                # bold-ness of each open element inside the block
        self._in_title = False
        # a doc's open comments come with the export: "[a]" markers in the text, the comments in boxes of their own at
        # the end (2026-11-23: both would have been read out loud)
        self._divs, self._skip_a, self._is_comment = [], False, False

    def _is_bold(self, tag, attrs):
        a = dict(attrs)
        style = (a.get("style") or "").replace(" ", "").lower()
        if "font-weight:normal" in style or "font-weight:400" in style:
            return False
        if tag in ("b", "strong") or re.search(r"font-weight:(bold|[6-9]00)", style):
            return True
        return any(c in self.bold_classes for c in (a.get("class") or "").split())

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag == "div":
            self._divs.append(False)
        if tag == "a":
            a = dict(attrs)
            if re.match(r"#cmnt_ref\d", a.get("href") or "") or re.match(r"cmnt\d", a.get("id") or ""):
                self._skip_a = self._is_comment = True    # the comment itself: its whole box goes
                if self._divs:
                    self._divs[-1] = True
            elif re.match(r"#cmnt\d", a.get("href") or ""):
                self._skip_a = True                       # its marker in the text
        if tag in self.BLOCK:
            self._is_comment = any(self._divs)
            self._in_block, self._tag, self._runs, self._bold_stack = True, tag, [], [self._is_bold(tag, attrs)]
        elif self._in_block:
            if tag == "br":
                self._runs.append(("\n", None))
                return
            self._bold_stack.append(self._is_bold(tag, attrs) or (self._bold_stack[-1] if self._bold_stack else False))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "a":
            self._skip_a = False
        if tag == "div" and self._divs:
            self._divs.pop()
        if tag in self.BLOCK and self._in_block and (self._is_comment or any(self._divs)):
            self._in_block = False
        elif tag in self.BLOCK and self._in_block:
            # line by line: a title and its narration often share one paragraph (Shift+Enter)
            lines = [[]]
            for t, b in self._runs:
                if b is None:
                    lines.append([])
                else:
                    lines[-1].append((t, b))
            for line in lines:
                text = re.sub(r"\s+", " ", "".join(t for t, _ in line)).strip()
                if text:
                    real = [b for t, b in line if re.search(r"\w", t)]
                    self.paras.append((text, bool(real) and all(real), tag in ("h1", "h2", "h3")))
            self._in_block = False
        elif self._in_block and tag != "br" and len(self._bold_stack) > 1:
            self._bold_stack.pop()

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._in_block and not self._skip_a:
            self._runs.append((data, self._bold_stack[-1] if self._bold_stack else False))


def _bold_classes(page: str) -> set:
    """The CSS classes Google's export gives bold text (".c2{…font-weight:700…}")."""
    out = set()
    for m in re.finditer(r"\.([A-Za-z0-9_-]+)\{([^}]*)\}", page):
        if re.search(r"font-weight:\s*(bold|[6-9]00)", m.group(2)):
            out.add(m.group(1))
    return out


def to_script(page: str) -> tuple:
    """(title, script text with "## " lines, headings count) from a Google Docs HTML export."""
    p = _Doc(_bold_classes(page))
    p.feed(page)
    out, n = [], 0
    import scriptfmt
    doc_title = scriptfmt._norm(re.sub(r"\s*-\s*Google Docs\s*$", "", html.unescape(p.title)))
    # narration in bold too (a doc bold all the way through): bold marks nothing there, only its heading styles do
    long_ = [b for t, b, _h in p.paras if len(t.split()) > 15]
    if long_ and sum(1 for b in long_ if b) * 2 > len(long_):
        p.paras = [(t, False, h) for t, _b, h in p.paras]
    for text, bold, htag in p.paras:
        short = len(text.split()) <= 15
        if (bold or htag) and short and (scriptfmt.is_label(text) or (not out and scriptfmt._norm(text) == doc_title)):
            continue                                  # "Introduction" / the doc's own title: no card, not spoken
        if (bold or htag) and short and not text.startswith("#"):
            out.append("## " + re.sub(r"\s*:$", "", text))
            n += 1
        else:
            out.append(text)
    return html.unescape(p.title).strip(), "\n\n".join(out).strip() + "\n", n


def read(url: str, timeout: float = 30.0) -> dict:
    did = doc_id(url)
    if not did:
        raise GdocError("That isn't a Google Docs link (it should look like docs.google.com/document/d/…).")
    try:
        r = requests.get(f"https://docs.google.com/document/d/{did}/export", params={"format": "html"},
                         timeout=timeout, allow_redirects=True,
                         headers={"User-Agent": "Mozilla/5.0 (Frontier script reader)"})
    except requests.RequestException as e:
        raise GdocError(f"Google Docs didn't answer ({e.__class__.__name__}). Try again in a minute.")
    page = r.text if r.ok else ""
    # a private doc sends Google's sign-in page (or a 401/403/404) instead of the document
    if not r.ok or "accounts.google.com" in r.url or "ServiceLogin" in page[:5000] or "<style" not in page[:20000]:
        raise GdocError("Frontier can't open that doc. In Google Docs press Share → General access → "
                        "\"Anyone with the link\" (Viewer), then paste the link again.")
    title, text, n = to_script(page)
    if len(text.split()) < 20:
        raise GdocError("That doc is empty, or holds almost no text.")
    return {"title": title, "text": text, "headings": n}


if __name__ == "__main__":
    import sys
    d = read(sys.argv[1])
    print(f"{d['title']!r}: {len(d['text'].split())} words, {d['headings']} headings")
    print(d["text"][:1500])
