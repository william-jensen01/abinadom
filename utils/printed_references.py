"""The scripture references a Church page prints beside its links: what the links a build stores are checked against.

A scripture link shows the reader words ("Moses 6:26–7:69", "84:33–44, 109–10") and holds an address
("/scriptures/pgp/moses/6?span=6:26-7:69"). utils/scripture_links.py reads the address; this module reads the words,
from the page's HTML, and shares no code with it or with the page parser: the two agree only when both are right.

    links(html)         every a.scripture-ref of a page body or footnote with what it prints, in page order
    agrees(link, refs)  whether the references stored for a link are the ones it prints
"""
import html as htmllib
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

Span = Tuple[Optional[int], Optional[int], Optional[int]]      # (chapter, first verse, last verse)

COMMENT = re.compile(r"<!--.*?-->", re.S)
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)
HREF = re.compile(r'\bhref="([^"]*)"')
PARAGRAPH = re.compile(r"</?(?:p|h[1-6]|li|td|th|tr|div|section|header|figure|figcaption|table|ul|ol)\b[^>]*>")
TAG = re.compile(r"<[^>]+>")
OPEN, CLOSE = "\x01", "\x02"                    # put around each link's words

JST = re.compile(r"\bJoseph Smith Translation\b(?: of the Bible\b)?,?|\bJST\b,?")
CLAUSE = re.compile(r"[;.?!\[\]()“”]")          # where the words about one link end

LIST = r"\d+(?:–\d+)?(?:, \d+(?:–\d+)?)*"       # "19, 26–30"
BOOK = r"(?:(?P<book>(?:[1-4] )?[^\d:]+?) )?"
ACROSS = re.compile(BOOK + r"(?P<c1>\d+):(?P<v1>\d+)–(?P<c2>\d+):(?P<v2>\d+)")
VERSES = re.compile(BOOK + rf"(?P<chapter>\d+)?:(?P<list>{LIST})")
ARTICLE = re.compile(r"(?P<book>Article of Faith) (?P<n>\d+)")       # the third article is verse 3 of the one chapter
CHAPTERS = re.compile(BOOK + rf"(?P<list>{LIST})")


@dataclass(frozen=True)
class Link:
    href: str                           # its address, entities decoded
    words: str                          # what it shows
    book: Optional[str]                 # the book it prints; for bare numbers ("30:5–6") the last one a link before it
                                        # in the paragraph printed; None: none
    jst: bool                           # the clause it stands in names the Joseph Smith Translation, and not as a
                                        # footnote of the Bible's chapter
    spans: Optional[Tuple[Span, ...]]   # what read() makes of the words


def links(html: str) -> List[Link]:
    hrefs: List[str] = []

    def mark(m):
        href = HREF.search(m.group(1))
        if "scripture-ref" not in m.group(1) or href is None:
            return m.group(2)
        hrefs.append(htmllib.unescape(href.group(1)))
        return OPEN + m.group(2) + CLOSE

    out: List[Link] = []
    for paragraph in PARAGRAPH.split(ANCHOR.sub(mark, COMMENT.sub("", html))):
        text = " ".join(htmllib.unescape(TAG.sub("", paragraph)).split())
        last = None
        for m in re.finditer(f"{OPEN}([^{CLOSE}]*){CLOSE}", text):
            words = m.group(1).strip()
            book, spans = read(words)
            last = book or last
            clause = CLAUSE.split(text[:m.start()])[-1] + words + CLAUSE.split(text[m.end():])[0]
            out.append(Link(hrefs[len(out)], words, last if words[:1].isdigit() else book,
                            bool(JST.search(clause)) and "footnote" not in clause, spans))
    return out


def read(words: str) -> Tuple[Optional[str], Optional[Tuple[Span, ...]]]:
    """(the book printed or None, the spans printed), or (None, None) for words that print no reference this reads. A
    part of a span that is not printed is None: "D&C 76" is chapter 76 without verses, "verses 4–6" verses of no
    chapter, "Moses 6:26–7:69" chapter 6 from verse 26 to no printed end, then chapter 7 to verse 69. A range's shorter
    end is shorthand: "109–10" is 109–110."""
    t = JST.sub("", words).replace("—", "–").replace("-", "–")
    t = re.sub(r"\([^)]*\)|[\[\]]", "", t).strip(" ;,.)").removesuffix(", section heading")     # "[John] 20:29"
    t = t.removeprefix("see ")
    section = "Doctrine and Covenants" if t.startswith("section ") else None
    t = re.sub(r"(?:^|,? )(?:verses?|v\.|V\.) (?=\d)", ":", t)                          # "chapter 10, verse 4"
    t = re.sub(r"(?:^|,? )(?:chapter|chap\.|section) (?=\d)", " ", t)
    t = re.sub(r",? and (?=\d)|,(?=\d)", ", ", t).strip()
    if m := ACROSS.fullmatch(t):
        c1, v1, c2, v2 = (int(m[k]) for k in ("c1", "v1", "c2", "v2"))
        return m["book"], ((c1, v1, None), *((c, None, None) for c in range(c1 + 1, c2)), (c2, 1, v2))
    if m := VERSES.fullmatch(t):
        chapter = int(m["chapter"]) if m["chapter"] else None
        return m["book"] or section, tuple((chapter, a, b) for a, b in _ranges(m["list"]))
    if m := ARTICLE.fullmatch(t):
        return m["book"], ((None, int(m["n"]), int(m["n"])),)
    if m := CHAPTERS.fullmatch(t):
        return m["book"] or section, tuple((c, None, None) for a, b in _ranges(m["list"]) for c in range(a, b + 1))
    return None, None


def _ranges(printed: str):
    for part in printed.split(", "):
        a, _, b = part.partition("–")
        b = b or a
        yield int(a), int(a[:max(0, len(a) - len(b))] + b)


def agrees(link: Link, stored: Sequence[Span]) -> bool:
    """Whether the references stored for a link (no verses: the whole chapter) are what it prints: the same verses,
    however either splits them into ranges. A part that is not printed is not compared."""
    printed = link.spans
    if any(first is not None and last is None for _, first, last in printed):       # across chapters: part by part
        return len(printed) == len(stored) and all(
            p[:2] == s[:2] and p[2] in (s[2], None) for p, s in zip(printed, stored))
    if printed[0][0] is None:
        stored = [(None, first, last) for _, first, last in stored]
    return _verses(printed) == _verses(stored)


def _verses(spans) -> set:
    return {(c, v) for c, first, last in spans for v in ([None] if first is None else range(first, last + 1))}


def opens_first_chapter(link: Link, stored: Sequence[Span]) -> bool:
    """A link that prints several whole chapters ("Moroni 4–5") and whose address, the Church's only one for them, is
    the first chapter's page."""
    chapters = [c for c, first, _ in link.spans if first is None]
    return len(chapters) > 1 and list(stored) == [(chapters[0], None, None)] \
        and link.href.split("?")[0].endswith(f"/{chapters[0]}")
