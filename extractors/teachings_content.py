"""Teachings of Presidents of the Church: one page object (as the RSC stream carries it) → ordered text blocks.

Pure functions: no database, no network. The page object is the dict the page's RSC flight stream holds:
`{"uri": "/manual/<book>/<page>", "meta": {...}, "body": "<body HTML>", "previousUri", "nextUri",
"tableOfContentsUri", "footnotes": {"note1": {"marker", "pid", "text", "referenceUris"?}}}` (the footnotes may also
sit under `associatedContent.footnotes`).

A block is one element with a `data-aid` (a paragraph, a poetry line, a heading, a table cell, an index entry): every
text of the body sits in one, so the blocks of a page hold all of its text. Each block gets a decision:

- `embed`: searchable prose (stored and embedded);
- `store`: kept in teachings.db, not embedded (headings, citation lines, title page, index, list of visuals, ...);
- `skip`: graphical/media items, not stored: images with their captions, videos, maps, and the Videos / Related
  Talks sections.

The decision comes only from explicit tables: page kinds (PAGE_KINDS), the page's own h2 headings per page kind
(SECTIONS, with the president's name normalized), containers (CONTAINERS) and elements (ELEMENTS). Anything not in them
raises TeachingsContentError naming the book, page and element: nothing is silently included or dropped.
"""
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from config.teachings_books import PRESIDENTS

# ---------------------------------------------------------------------------
# Books
# ---------------------------------------------------------------------------

# book slug → the president as the book names him (in "Teachings of <P>", "From the Life of <P>")
BOOKS: Dict[str, str] = PRESIDENTS

EMBED, STORE, SKIP = "embed", "store", "skip"

# ---------------------------------------------------------------------------
# Page kinds: what the prose of a page kind is (embed or store), and how a page is recognised
# ---------------------------------------------------------------------------

PAGE_KINDS: Dict[str, str] = {
    "chapter": EMBED,
    "introduction": EMBED,
    "life-and-ministry": EMBED,
    "ministry": EMBED,
    "historical-summary": EMBED,
    "appendix": EMBED,
    "title-page": STORE,
    "index": STORE,
    "list-of-visuals": STORE,
    "works-cited": STORE,
    "notes": STORE,
}

# page slug (the last URI segment) → kind, for every page that is not a chapter
PAGE_SLUGS: List[Tuple[str, str]] = [
    (r"title-page", "title-page"),
    (r"introduction", "introduction"),
    (r"historical-summary", "historical-summary"),
    (r"(the-)?life-and-ministry(-of-[a-z0-9-]+)?", "life-and-ministry"),
    (r"the-ministry-of-[a-z0-9-]+", "ministry"),
    (r"index", "index"),
    (r"list-of-(visuals|paintings)", "list-of-visuals"),
    (r"works-cited-and-abbreviations-used", "works-cited"),
    (r"notes", "notes"),
    (r"appendix", "appendix"),
]
# a chapter page: its slug looks like one AND its header's title number reads "Chapter N"
CHAPTER_SLUG = re.compile(r"chapter-\d+(-[a-z0-9-]+)?|\d\d-[a-z0-9-]+")
CHAPTER_NUMBER = re.compile(r"Chapter\s+(\d+)")

# ---------------------------------------------------------------------------
# Sections: the page's own h2 headings, per page kind; "<P>" is the book's president
# ---------------------------------------------------------------------------

# (normalized heading, section key, decision). A page kind missing here has no h2 headings at all. The book
# introduction's keys start with "intro-", so none reads like a chapter's ("teachings", "chapter-introduction").
SECTIONS: Dict[str, List[Tuple[str, str, str]]] = {
    "chapter": [
        ("Teachings of <P>", "teachings", EMBED),
        ("From the Life of <P>", "life", EMBED),
        ("Experiences from the Life of <P>", "life", EMBED),
        ("Introduction", "chapter-introduction", EMBED),                  # McKay, Lee
        ("Suggestions for Study and Teaching", "study", EMBED),
        ("Suggestions for Study and Discussion", "study", EMBED),
        ("Suggestions for Study", "study", EMBED),
        ("Invitations and Promises", "invitations", EMBED),               # Nelson
        ("Testimonies of <P>", "testimonies", EMBED),                     # Joseph Smith, chapters 43, 47
        ("Testimonies of Latter-day Prophets", "testimonies", EMBED),
        ("Videos", "media", SKIP),                                        # Nelson: video lists
        ("Video", "media", SKIP),
        ("Related Talks", "media", SKIP),
        ("Related Talks and Article", "media", SKIP),
        ("Related Talks and Articles", "media", SKIP),
    ],
    "introduction": [
        ("How to Use This Book", "intro-how-to-use", EMBED),
        ("Information about Source Materials", "intro-sources", EMBED),
        ("Information about the Sources Quoted in This Book", "intro-sources", EMBED),
        ("Instructions to Teachers", "intro-teaching", EMBED),
        ("Personal Study", "intro-personal-study", EMBED),
        ("Teaching from This Book", "intro-teaching", EMBED),
    ],
    "title-page": [
        ("Books in the Teachings of Presidents of the Church Series", "series", STORE),
    ],
}
# Page kinds whose h2 headings are the page's own narrative titles ("Mission in England", "President of the Church",
# ...): any heading is accepted, with this section key, and the page kind's decision.
FREE_SECTIONS: Dict[str, str] = {"life-and-ministry": "life-and-ministry", "ministry": "life-and-ministry"}

# ---------------------------------------------------------------------------
# Containers: every element between a block and the top of the body, by tag and class
# ---------------------------------------------------------------------------

# (tag, class or None) → (container name or None for plain structure, decision: SKIP or None to inherit)
CONTAINERS: Dict[Tuple[str, Optional[str]], Tuple[Optional[str], Optional[str]]] = {
    ("figure", "image"): ("fig:image", SKIP),           # images with their captions (and div.credit lines)
    ("figure", "video"): ("fig:video", SKIP),
    ("figure", "map"): ("fig:map", SKIP),               # maps with their labels (div.image-text)
    ("figure", "for-teacher"): ("fig:for-teacher", None),  # study question / teaching help boxes
    ("figure", "table"): ("fig:table", None),           # chronologies, works cited
    ("table", None): ("table", None),
    ("table", "horizontal-axis"): ("table", None),
    ("ul", None): ("list", None),
    ("ul", "bullet"): ("list", None),
    ("ul", "no-marker"): ("list", None),
    ("ul", "reference"): ("list", None),
    ("ol", "decimal"): ("list", None),
    ("div", "poetry"): ("poetry", None),
    ("div", "citation-info"): ("citation-info", None),  # "[Hymns, no. 27]" under a poem
    ("div", "publish-info"): ("publish-info", None),
    ("div", "copyright-info"): ("copyright-info", None),
    ("div", "opening-block"): ("address", None),
    ("nav", "index"): ("index", None),
    # plain structure
    ("div", "body-block"): (None, None),
    ("div", "stanza"): (None, None),
    ("div", "resources"): (None, None),                 # holds only figures
    ("div", "image-text"): (None, None),                # map labels (inside figure.map)
    ("div", "credit"): (None, None),                    # image credit line (inside figure.image)
    ("section", None): (None, None),
    ("header", None): (None, None),
    ("figcaption", None): (None, None),
    ("li", None): (None, None),
    ("tbody", None): (None, None),
    ("tr", None): (None, None),
    ("td", None): (None, None),
    ("th", None): (None, None),
}

# ---------------------------------------------------------------------------
# Elements: the tags and classes a block can have, and what each is
# ---------------------------------------------------------------------------

PROSE, HEADING, CITATION = "prose", "heading", "citation"
ELEMENTS: Dict[str, str] = {
    "p": PROSE,
    "p.line": PROSE,             # a poetry line
    "p.intro": PROSE,            # the chapter's opening quote
    "p.address": PROSE,          # title page
    "p.entry": PROSE,            # index entry
    "p.locator": PROSE,          # index page numbers
    "h1": HEADING,
    "h2": HEADING,
    "h3": HEADING,
    "h4": HEADING,
    "p.title-number": HEADING,   # "Chapter 14", a subsection's "1", "Appendix:"
    "p.title": HEADING,          # "Study Question", an index letter, a video title; a date cell in a table: PROSE
    "p.subtitle": HEADING,
    "p.series-title": HEADING,
    "p.reference": CITATION,     # the page's citation lines
    "p.short-reference": CITATION,
}
# Inline markup inside a block: tags whose text is part of the block's text, and tags without text.
INLINE = {"a", "em", "i", "strong", "cite", "span", "small", "sup", "br"}
NO_TEXT = {"img", "video", "source", "track", "link", "noscript"}


class TeachingsContentError(ValueError):
    """A page holds something the tables do not name."""


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------

@dataclass
class Block:
    seq: int                         # order on the page, from 1
    data_aid: str
    id: str
    element: str                     # "p", "p.line", "h3", ...
    role: str                        # prose | heading | citation
    region: str                      # citation (the page's citation lines) | header (the page header) | body
    section: Optional[str]           # the page's own h2 heading, verbatim
    section_key: Optional[str]       # its normalized key: teachings, life, study, ...
    subsection: Optional[str]        # the h3 heading of the block's section
    subsection_number: Optional[str] # its title number ("1", "2", ...), when there is one
    minor_heading: Optional[str]     # the h4 heading, when there is one
    container: str                   # "" or the innermost named container: list, poetry, fig:for-teacher, ...
    text: str                        # plain text, verbatim (brackets, ellipses kept; <br> → "\n")
    notes: List[str]                 # footnote keys of its note markers, in order ("note3", "note_asterisk")
    scripture_hrefs: List[str]       # a.scripture-ref hrefs, raw
    cross_ref_hrefs: List[str]       # a.cross-ref hrefs, raw (e.g. a general conference talk)
    decision: str                    # embed | store | skip
    unit: str                        # data-aid of the paragraph-level unit: its own, or a poem's / table row's first;
                                     # "<data-aid>#<id>" for a block whose own data-aid another block of the page
                                     # repeats (Nelson chapter 27 has two paragraphs with one data-aid)
    stanza: Optional[str]            # a poetry line's stanza, as the data-aid of the stanza's first line
    category: Tuple[str, ...]        # (page kind, region, section key, container, element): the decision's key
    plain: str = ""                  # text without the footnote markers' numbers: what is embedded
    scripture_texts: List[str] = field(default_factory=list)  # each a.scripture-ref's text, as scripture_hrefs
    scripture_before: List[str] = field(default_factory=list)  # the block's text right before each a.scripture-ref

    @property
    def words(self) -> int:
        return len(self.text.split())


@dataclass
class Note:
    key: str                         # "note1", "note_asterisk"
    marker: str                      # "1.", "*"
    pid: str                         # data-aid of the block it hangs on
    data_aid: Optional[str]          # the note paragraph's own data-aid
    id: Optional[str]
    text: str                        # plain text
    html: str                        # the note's HTML as served
    reference_uris: List[dict]       # referenceUris as served ([{type, href, text}])
    scripture_hrefs: List[str]
    links: List[str]                 # every href in the note (cross-refs, scripture refs, plain links)
    scripture_texts: List[str] = field(default_factory=list)  # each a.scripture-ref's text, as scripture_hrefs
    scripture_before: List[str] = field(default_factory=list)  # the note's text right before each a.scripture-ref


@dataclass
class Page:
    book: str
    president: str
    uri: str                         # /manual/<book>/<page>
    slug: str                        # <page>
    kind: str
    title: str                       # the h1 text
    title_number: Optional[str]      # the header's title number ("Chapter 14", "Appendix:")
    chapter_number: Optional[int]
    seo_title: Optional[str]
    previous_uri: Optional[str]
    next_uri: Optional[str]
    toc_uri: Optional[str]
    blocks: List[Block] = field(default_factory=list)
    notes: List[Note] = field(default_factory=list)

    def where(self) -> str:
        return f"{self.book}/{self.slug}"


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

def collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def block_text(el: Tag, markers: bool = True) -> str:
    """The rendered text of a block: its strings as served (no separators added), whitespace collapsed as a browser
    does, <br> kept as a line break; comments are not text. Footnote markers (a.note-ref) are an empty <sup> on most
    pages, but carry their number on some (Joseph Smith, Lorenzo Snow: "dishonesty!6"): markers=False leaves that
    text out."""
    parts: List[str] = []

    def walk(node):
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                parts.append(str(child))
            elif isinstance(child, Tag):
                if child.name == "br":
                    parts.append("\n")
                elif not markers and child.name == "a" and "note-ref" in (child.get("class") or []):
                    continue
                elif child.name not in NO_TEXT:
                    walk(child)
    walk(el)
    return "\n".join(collapse(line) for line in "".join(parts).split("\n")).strip()


def text_before(a: Tag, root: Tag, chars: int = 80) -> str:
    """Up to `chars` of root's text right before a (whitespace collapsed): what a link's sentence says of it
    ("[Joseph Smith Translation, " before a plain Bible link)."""
    parts: List[str] = []
    for node in a.previous_elements:
        if node is root:
            break
        if isinstance(node, NavigableString) and not isinstance(node, Comment):
            parts.append(str(node))
            if sum(map(len, parts)) >= chars:
                break
    return collapse("".join(reversed(parts)))[-chars:]


def _element(el: Tag) -> str:
    classes = [c for c in (el.get("class") or []) if not c.startswith("eden-")]  # the rendered page adds eden-*
    return el.name + ("." + ".".join(classes) if classes else "")


def _uri(value) -> Optional[str]:
    if not value or value == "$undefined":
        return None
    return value.split("?")[0]


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def page_kind(book: str, slug: str, title_number: Optional[str]) -> Tuple[str, Optional[int]]:
    """(kind, chapter number) of a page, from its slug and its header's title number."""
    m = CHAPTER_NUMBER.fullmatch(collapse(title_number or ""))
    if CHAPTER_SLUG.fullmatch(slug):
        if not m:
            raise TeachingsContentError(f"{book}/{slug}: chapter-like page without a 'Chapter N' title number "
                                        f"({title_number!r})")
        return "chapter", int(m.group(1))
    if m:
        raise TeachingsContentError(f"{book}/{slug}: title number {title_number!r} on a page whose slug is not a "
                                    f"chapter's")
    for pattern, kind in PAGE_SLUGS:
        if re.fullmatch(pattern, slug):
            return kind, None
    raise TeachingsContentError(f"{book}/{slug}: unknown page kind")


def normalize_heading(text: str, president: str) -> str:
    """An h2 heading with the book's president's name replaced by "<P>"."""
    t = collapse(text)
    return re.sub(r"(?<=\bof )" + re.escape(president) + r"$", "<P>", t)


def section_of(kind: str, heading: str, president: str, where: str) -> Tuple[str, str]:
    """(section key, decision) of an h2 heading on a page of this kind."""
    if kind in FREE_SECTIONS:
        return FREE_SECTIONS[kind], PAGE_KINDS[kind]
    norm = normalize_heading(heading, president)
    for known, key, decision in SECTIONS.get(kind, []):
        if norm == known:
            return key, decision
    raise TeachingsContentError(f"{where}: unknown h2 heading {collapse(heading)!r} on a {kind} page")


def _footnotes(page: dict) -> dict:
    notes = page.get("footnotes")
    if notes is None:
        notes = (page.get("associatedContent") or {}).get("footnotes")
    return notes or {}


def parse_note(key: str, fn: dict) -> Note:
    s = BeautifulSoup(fn.get("text") or "", "html.parser")
    p = s.find(attrs={"data-aid": True})
    return Note(key=key, marker=fn.get("marker") or "", pid=str(fn.get("pid") or ""),
                data_aid=p.get("data-aid") if p else None, id=p.get("id") if p else None,
                text=block_text(s), html=fn.get("text") or "", reference_uris=list(fn.get("referenceUris") or []),
                scripture_hrefs=[a.get("href", "") for a in s.select("a.scripture-ref")],
                links=[a.get("href", "") for a in s.find_all("a") if a.get("href")],
                scripture_texts=[block_text(a) for a in s.select("a.scripture-ref")],
                scripture_before=[text_before(a, s) for a in s.select("a.scripture-ref")])


def _section_headings(el: Tag) -> Dict[str, Tag]:
    """The h2/h3/h4 (and the h3's title number) of the sections around el, innermost first wins per level."""
    found: Dict[str, Tag] = {}
    for anc in el.parents:
        if anc.name != "section":
            continue
        head = anc.find("header", recursive=False)
        if head is None:
            head = _orphan_header(anc)
        if head is None:
            continue
        for tag in ("h2", "h3", "h4"):
            h = head.find(tag, recursive=False)
            if h is not None and tag not in found:
                found[tag] = h
                if tag == "h3":
                    tn = head.find("p", class_="title-number", recursive=False)
                    if tn is not None:
                        found["h3-number"] = tn
    return found


def _orphan_header(section: Tag) -> Optional[Tag]:
    """The header of the section just before a section without one, when that section holds only its header: the
    page split one subsection in two (Monson chapter 6 §5: the heading in one section, its paragraphs in the next)."""
    prev = section.find_previous_sibling(True)
    if prev is None or prev.name != "section":
        return None
    children = prev.find_all(True, recursive=False)
    return children[0] if len(children) == 1 and children[0].name == "header" else None


def parse_page(page: dict) -> Page:
    """A page object → Page with its blocks (document order, every data-aid element) and footnotes."""
    uri = _uri(page.get("uri")) or ""
    m = re.fullmatch(r"/manual/([a-z0-9-]+)/([a-z0-9-]+)", uri)
    if not m:
        raise TeachingsContentError(f"{uri!r}: not a Teachings page URI")
    book, slug = m.groups()
    if book not in BOOKS:
        raise TeachingsContentError(f"{book}/{slug}: unknown book")
    president = BOOKS[book]
    where = f"{book}/{slug}"
    root = BeautifulSoup(page.get("body") or "", "html.parser")
    top_header = root.find("header", recursive=False)
    tn = top_header.find("p", class_="title-number", recursive=False) if top_header else None
    h1 = root.find("h1")
    kind, chapter = page_kind(book, slug, block_text(tn) if tn else None)
    meta = page.get("meta") or {}
    out = Page(book=book, president=president, uri=uri, slug=slug, kind=kind,
               title=block_text(h1) if h1 else "", title_number=block_text(tn) if tn else None,
               chapter_number=chapter, seo_title=meta.get("seoTitle"), previous_uri=_uri(page.get("previousUri")),
               next_uri=_uri(page.get("nextUri")), toc_uri=_uri(page.get("tableOfContentsUri")))

    seq = 0
    for el in root.find_all(attrs={"data-aid": True}):
        if el.find(attrs={"data-aid": True}) is not None:
            raise TeachingsContentError(f"{where}: {_element(el)} data-aid={el['data-aid']} holds other blocks")
        seq += 1
        out.blocks.append(_block(el, seq, out, top_header, where))
    repeated = {a for a, n in Counter(b.data_aid for b in out.blocks).items() if n > 1}
    for b in out.blocks:
        if b.data_aid in repeated and b.unit == b.data_aid:
            b.unit = f"{b.data_aid}#{b.id}"
    _check_no_loose_text(root, where)
    out.notes = [parse_note(k, v) for k, v in _footnotes(page).items()]
    return out


def _block(el: Tag, seq: int, page: Page, top_header: Optional[Tag], where: str) -> Block:
    element = _element(el)
    if element not in ELEMENTS:
        raise TeachingsContentError(f"{where}: unknown element {element} (data-aid={el['data-aid']})")
    role = ELEMENTS[element]
    if el.parent is not None and el.parent.name == "th":
        role = PROSE                                  # a date cell of a chronology
    aid = el["data-aid"]
    if role == CITATION:
        if el.parent is None or el.parent.name != "[document]":
            raise TeachingsContentError(f"{where}: citation line {element} data-aid={aid} not at the top")
        region = "citation"
    elif top_header is not None and top_header in el.parents:
        region = "header"
    else:
        region = "body"

    # containers, innermost first
    container, skip = "", False
    for anc in el.parents:
        if anc.name == "[document]":
            break
        if anc.name in INLINE:
            raise TeachingsContentError(f"{where}: block data-aid={aid} inside inline <{anc.name}>")
        classes = [c for c in (anc.get("class") or []) if not c.startswith("eden-")]
        key = (anc.name, classes[0] if classes else None)
        if len(classes) > 1 or key not in CONTAINERS:
            raise TeachingsContentError(f"{where}: unknown container {_element(anc)} around data-aid={aid}")
        name, decision = CONTAINERS[key]
        if name and not container:
            container = name
        if decision == SKIP:
            skip = True
            container = name                           # the media figure names the block's container

    heads = _section_headings(el)
    section = section_key = None
    section_decision = None
    if "h2" in heads:
        section = block_text(heads["h2"])
        section_key, section_decision = section_of(page.kind, section, page.president, where)
    subsection = block_text(heads["h3"]) if "h3" in heads else None
    sub_number = block_text(heads["h3-number"]) if "h3-number" in heads else None
    minor = block_text(heads["h4"]) if "h4" in heads else None

    if skip or section_decision == SKIP:
        decision = SKIP
    elif role in (HEADING, CITATION) or container == "citation-info":
        decision = STORE
    else:
        decision = STORE if STORE in (PAGE_KINDS[page.kind], section_decision) else EMBED

    return Block(seq=seq, data_aid=aid, id=el.get("id", ""), element=element, role=role, region=region,
                 section=section, section_key=section_key, subsection=subsection, subsection_number=sub_number,
                 minor_heading=minor, container=container, text=block_text(el),
                 notes=[a["href"].lstrip("#") for a in el.select("a.note-ref") if a.get("href")],
                 scripture_hrefs=[a.get("href", "") for a in el.select("a.scripture-ref")],
                 cross_ref_hrefs=[a.get("href", "") for a in el.select("a.cross-ref")],
                 decision=decision, unit=_unit(el, element, container), stanza=_stanza(el, element),
                 category=(page.kind, region, section_key or "-", container, element),
                 plain=block_text(el, markers=False),
                 scripture_texts=[block_text(a) for a in el.select("a.scripture-ref")],
                 scripture_before=[text_before(a, el) for a in el.select("a.scripture-ref")])


def _check_no_loose_text(root: BeautifulSoup, where: str) -> None:
    """Every text of the body sits in a block (comments aside)."""
    for s in root.find_all(string=True):
        if isinstance(s, Comment) or not s.strip():
            continue
        if s.find_parent(attrs={"data-aid": True}) is None:
            raise TeachingsContentError(f"{where}: text outside any data-aid element: {collapse(s)[:60]!r}")


def _unit(el: Tag, element: str, container: str) -> str:
    """The paragraph-level unit a block belongs to, as the data-aid of its first block: the lines of one poem
    (div.poetry) are one unit, the cells of one table row are one unit; every other block is its own."""
    if element == "p.line" and container == "poetry":
        poem = el.find_parent("div", class_="poetry")
        return poem.find("p", class_="line")["data-aid"]
    if container in ("table", "fig:table"):
        row = el.find_parent("tr")
        if row is not None:
            return row.find(attrs={"data-aid": True})["data-aid"]
    return el["data-aid"]


def _stanza(el: Tag, element: str) -> Optional[str]:
    stanza = el.find_parent("div", class_="stanza") if element == "p.line" else None
    return stanza.find("p", class_="line")["data-aid"] if stanza is not None else None


def embed_units(blocks: Iterable[Block]) -> List[Tuple[str, List[Block], str]]:
    """The embedded paragraphs of a page: [(unit data-aid, its blocks, text)], in order. The text is the blocks'
    text without footnote marker numbers (Block.plain); a poem's lines are joined by line breaks (a blank line
    between stanzas), a table row's cells by a line break."""
    units: Dict[str, List[Block]] = {}
    for b in blocks:
        if b.decision == EMBED:
            units.setdefault(b.unit, []).append(b)
    out = []
    for aid, bs in units.items():
        text = bs[0].plain
        for prev, b in zip(bs, bs[1:]):
            text += ("\n\n" if b.stanza != prev.stanza else "\n") + b.plain
        out.append((aid, bs, text))
    return out



# ---------------------------------------------------------------------------
# Checks a build runs on every page (each returns a list of problems; [] = pass)
# ---------------------------------------------------------------------------

# The check below must notice what the parser wrongly leaves out, so it uses none of the parser's tables or functions.
# The media it leaves out is written down here a second time: new media must be named in both places.
MEDIA_FIGURES = {"image", "video", "map"}                                         # parser: CONTAINERS
MEDIA_HEADING = re.compile(r"\s*(Videos?|Related Talks( and Articles?)?)\s*")      # parser: SECTIONS
# Elements that break words in rendered text (a browser never joins text across them).
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "td", "th", "tr", "div", "section", "header", "figure",
              "figcaption", "table", "tbody", "ul", "ol", "nav", "footer"}


def body_words_without_media(page: dict) -> List[str]:
    """The words of the whole body, read from its HTML alone: every text in it, whatever element holds it, except
    comments, the media figures and the sections under a media heading."""
    root = BeautifulSoup(page.get("body") or "", "html.parser")
    for fig in root.find_all("figure"):
        if MEDIA_FIGURES & set(fig.get("class") or []):
            fig.decompose()
    for sec in root.find_all("section"):
        h2 = sec.select_one(":scope > header > h2")
        if h2 is not None and MEDIA_HEADING.fullmatch(h2.get_text()):
            sec.decompose()
    text, last = [], None
    for node in root.descendants:
        if isinstance(node, Tag):
            if node.name == "br":
                text.append(" ")
            continue
        if isinstance(node, Comment):
            continue
        owner = next((a for a in node.parents if a.name in BLOCK_TAGS), None)
        if owner is not last:
            text.append(" ")
            last = owner
        text.append(str(node))
    return "".join(text).split()


def check_text_complete(page: dict, parsed: Page) -> List[str]:
    """(a) The words of the stored blocks, in order, are exactly the words of the body minus the skipped media."""
    stored = [w for b in parsed.blocks if b.decision != SKIP for w in b.text.split()]
    body = body_words_without_media(page)
    if stored == body:
        return []
    i = next((n for n, (x, y) in enumerate(zip(stored, body)) if x != y), min(len(stored), len(body)))
    return [f"{parsed.where()}: stored text differs from the body at word {i}: stored {stored[i:i + 8]} / body "
            f"{body[i:i + 8]} ({len(stored)} vs {len(body)} words)"]


def check_notes_attached(parsed: Page) -> List[str]:
    """(b) Every footnote hangs on a stored block: its pid is the data-aid of one block, not skipped, that
    carries the note's marker; every marker in a stored block names a footnote of the page."""
    by_aid = {b.data_aid: b for b in parsed.blocks}
    count = Counter(b.data_aid for b in parsed.blocks)
    keys = {n.key for n in parsed.notes}
    problems = []
    for n in parsed.notes:
        b = by_aid.get(n.pid)
        if count[n.pid] > 1:
            problems.append(f"{parsed.where()}: {n.key} pid {n.pid} names {count[n.pid]} blocks")
        elif b is None:
            problems.append(f"{parsed.where()}: {n.key} pid {n.pid} is no block of the page")
        elif b.decision == SKIP:
            problems.append(f"{parsed.where()}: {n.key} hangs on skipped {b.category} data-aid {n.pid}")
        elif n.key not in b.notes:
            problems.append(f"{parsed.where()}: {n.key} pid {n.pid} ({b.element}) has no marker for it")
    for b in parsed.blocks:
        for k in b.notes:
            if k not in keys and b.decision != SKIP:
                problems.append(f"{parsed.where()}: data-aid {b.data_aid} marks {k}, which the page does not have")
    return problems


def check_ids(parsed: Page) -> List[str]:
    """Every block has an id of its own: its link on the site (#p12) and its row in teachings.db are named by it."""
    by_id: Dict[str, List[str]] = {}
    for b in parsed.blocks:
        by_id.setdefault(b.id, []).append(b.data_aid)
    return [f"{parsed.where()}: {len(aids)} elements have the id {i!r} (data-aid {', '.join(aids)})"
            for i, aids in by_id.items() if len(aids) > 1]


def check_page(page: dict) -> Tuple[Optional[Page], List[str]]:
    """All checks on one page: (c) no unknown page kind / heading / container / element (parse_page raises), (a)
    nothing dropped, (b) every footnote attached, (d) no id given twice. Returns (parsed page or None, problems)."""
    try:
        parsed = parse_page(page)
    except TeachingsContentError as e:
        return None, [str(e)]
    return parsed, check_text_complete(page, parsed) + check_notes_attached(parsed) + check_ids(parsed)
