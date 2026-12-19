"""The scripture references a Church page prints beside its links: what the links a build stores are checked against.

A scripture link shows the reader words ("Moses 6:26–7:69", "84:33–44, 109–10") and holds an address
("/scriptures/pgp/moses/6?span=6:26-7:69"). utils/scripture_links.py reads the address; this module reads the words,
from the page's HTML, and shares no code with it or with the page parser: the two agree only when both are right. Of
the address it reads only where it starts (Moses 6:26), for what the words leave out ("verse 18").

    links(html, is_book)   every scripture link of a page body or footnote with what it prints, in page order
    unread_addresses(html) the scripture chapters the HTML names anywhere but in those links
    start(href)            the chapter and verse an address plainly names first
    agrees(link, refs)     whether the references stored for a link are the ones it prints
"""
import html as htmllib
import re
from collections import Counter
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple
from urllib.parse import unquote

Span = Tuple[Optional[int], Optional[int], Optional[int]]      # (chapter, first verse, last verse)

COMMENT = re.compile(r"<!--.*?-->", re.S)
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)
HREF = re.compile(r'\bhref="([^"]*)"')
PARAGRAPH = re.compile(r"</?(?:p|h[1-6]|li|td|th|tr|div|section|header|figure|figcaption|table|ul|ol)\b[^>]*>")
TAG = re.compile(r"<[^>]+>")
CHAPTER_ADDRESS = re.compile(r"/scriptures/([a-z-]+/[a-z0-9-]+)/(\d+)(?![\w/])")     # ("nt/matt", "5")
FIRST_VERSE = re.compile(r"[?&](?:id|verse|span)=(?:\d+:)?p?(\d+)")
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
    marked: bool                        # it has the class scripture-ref, by which the page parser knows it
    words: str                          # what it shows
    book: Optional[str]                 # the book it prints; for bare numbers ("30:5–6") the last one a link before it
                                        # in the paragraph printed; None: none
    jst: bool                           # the clause it stands in names the Joseph Smith Translation, and not as a
                                        # footnote of the Bible's chapter
    spans: Optional[Tuple[Span, ...]]   # what read() makes of the words


def links(html: str, is_book: Callable[[str], bool] = lambda name: False) -> List[Link]:
    """The links that have the class scripture-ref, or whose address names a scripture chapter, or whose words print a
    reference in a book is_book knows: were the Church to change one of the three, the others still find them."""
    found: List[Tuple[str, bool]] = []

    def mark(m):
        href = HREF.search(m.group(1))
        if href is None:
            return m.group(2)
        to, marked = htmllib.unescape(href.group(1)), "scripture-ref" in m.group(1)
        if not marked and not CHAPTER_ADDRESS.search(to):
            book, _ = read(_text(m.group(2)))
            if to.startswith("#") or book is None or not is_book(book):      # "#title4": a place on the page
                return m.group(2)
        found.append((to, marked))
        return OPEN + m.group(2) + CLOSE

    out: List[Link] = []
    for paragraph in PARAGRAPH.split(ANCHOR.sub(mark, COMMENT.sub("", html))):
        text = _text(paragraph)
        last = None
        for m in re.finditer(f"{OPEN}([^{CLOSE}]*){CLOSE}", text):
            words = m.group(1).strip()
            book, spans = read(words)
            last = book or last
            clause = CLAUSE.split(text[:m.start()])[-1] + words + CLAUSE.split(text[m.end():])[0]
            out.append(Link(*found[len(out)], words, last if words[:1].isdigit() else book,
                            bool(JST.search(clause)) and "footnote" not in clause, spans))
    return out


def _text(html: str) -> str:
    return " ".join(htmllib.unescape(TAG.sub("", html)).split())


def unread_addresses(html: str) -> List[str]:
    """The addresses of scripture chapters in the HTML that are not those of its links: links written another way."""
    everywhere = Counter(m[0] for m in CHAPTER_ADDRESS.finditer(htmllib.unescape(COMMENT.sub("", html))))
    return sorted((everywhere - Counter(m[0] for x in links(html) if (m := CHAPTER_ADDRESS.search(x.href)))).elements())


def start(href: str) -> Optional[Tuple[str, int, Optional[int]]]:
    """(book, chapter, first verse or None) as the address spells them: "/scriptures/nt/matt/5?lang=eng&id=p3-p9#p3" is
    ("nt/matt", 5, 3). None for an address of no scripture chapter."""
    m = CHAPTER_ADDRESS.search(href)
    verse = FIRST_VERSE.search(unquote(href))
    return (m[1], int(m[2]), int(verse[1]) if verse else None) if m else None


def read(words: str) -> Tuple[Optional[str], Optional[Tuple[Span, ...]]]:
    """(the book printed or None, the spans printed), or (None, None) for words that print no reference this reads. A
    part of a span that is not printed is None: "D&C 76" is chapter 76 without verses, "verses 4–6" verses of no
    chapter, "Moses 6:26–7:69" chapter 6 from verse 26 to no printed end, then chapter 7 to verse 69. A range's shorter
    end is shorthand: "109–10" is 109–110."""
    t = JST.sub("", words).replace("—", "–").replace("-", "–")
    t = re.sub(r"\([^)]*\)|[\[\]]", "", t).strip(" ;,.)").removesuffix(", section heading")     # "[John] 20:29"
    t = t.removeprefix("see ")
    section = "Doctrine and Covenants" if re.match("sections? ", t) else None
    t = re.sub(r"(?:^|,? )(?:verses?|v\.|V\.) (?=\d)", ":", t)                          # "chapter 10, verse 4"
    t = re.sub(r"(?:^|,? )(?:chapters?|chap\.|sections?) (?=\d)", " ", t)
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


def agrees(link: Link, stored: Sequence[Span], one_chapter: bool = False) -> bool:
    """Whether the references stored for a link (no verses: the whole chapter) are what it prints: the same verses,
    however either splits them into ranges. A part that is not printed is not compared. In a book with one_chapter
    a number alone, but 1, is a verse ("Jude 3")."""
    printed = link.spans
    if one_chapter and all((chapter or 0) > 1 and first is None for chapter, first, _ in printed):
        printed = [(None, n, n) for n, _, _ in printed]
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
