"""Scripture links on Church pages, resolved to references in get_verse's form against a built scripture.db.

A link is `[https://<host>][/study]/scriptures/<volume>/<book>/<chapter>[-<chapter>][?<query>][#<anchor>]` (an href's
value, HTML entities already decoded). The Church's older relative form, `../../scriptures/<volume>/<book>/<chapter>
[.html]` (leading `../` steps, the chapter sometimes with `.html`), is read the same way when what follows the steps
is a scriptures path. The query is percent-decoded and may hold:

- `lang=<code>`: ignored.
- `id=<verse list>`: comma-separated `pN` or `pN-pM`, the `p` sometimes left out (`p3-p4,6`), a parenthesised part
  being context only (`p21(p14-p30)` is verse 21). An end smaller than its start is shorthand that replaces the
  start's last digits (`109-p10` is 109–110). An id of the chapter's heading (`title`, `intro1`, ...) or no id is
  the whole chapter.
- `verse=<verse list>`: the older form of `id` (`21.html?verse=16-17`), read as `id`.
- `span=<c>:<v>-<c>:<v>`: a range that may cross chapters (`6:26-7:69`); one item per chapter, the first and last
  chapters as verse ranges and every chapter between them whole.

A chapter range in the path (`gen/6-8`) is each of its chapters. Each item is {reference, book, chapter,
verse_start, verse_end}, {reference, book, chapter, whole_chapter: True}, or {unresolved: reason} when it is not a
chapter link (a study help such as the Bible Dictionary, a page without verses such as the Book of Mormon's title
page), its book, chapter or verses are not in scripture.db, or its query cannot be read.

The Joseph Smith Translation's appendix links its books as `/scriptures/jst/jst-<Bible book>/<chapter>`, its `id`
naming JST verses (`jst-matt/3?id=p43-p46` is JST Matt. 3:43–46). scripture.db has no book row for them: a JST book
is its Bible book read in JST numbering (`Book.jst`), its chapters and verses those of the Bible book's jst_verse
rows, as get_verse(book="JST Matthew") reads them. Its items name it as get_verse does ("JST Matt. 3:43–46", book
"JST Matt."). A plain Bible link that the text right before it calls the Joseph Smith Translation
("[Joseph Smith Translation, <a>Matthew 3:24–26</a>]") is resolved with `jst=True` (see `names_jst`): read in its
JST book.
"""
import os
import re
import sqlite3
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl, urlsplit

from config.scripture_books import BIBLE_VOLUMES, jst_bible_book

PATH = re.compile(r"^/scriptures/(?P<book>[a-z0-9-]+/[a-z0-9/-]+?)/(?P<ch>\d+)(?:-(?P<ch_end>\d+))?(?:\.html)?$")
RELATIVE = re.compile(r"^(?:\.\./)+(?=(?:study/)?scriptures/)")    # the older form's leading ../ steps
ID_RANGE = re.compile(r"^p?(\d+)(?:[-–]p?(\d+))?$")
SPAN = re.compile(r"^(?:(\d+):)?(\d+)(?:[-–](?:(\d+):)?(\d+))?$")
HEADING_ID = re.compile(r"^(?:title|title_number|subtitle|intro|study_summary)\d*$")   # parts of a chapter's heading
QUERY_KEYS = ("id", "verse", "span", "lang")
NOT_A_CHAPTER = "not a scripture chapter link (/scriptures/<volume>/<book>/<chapter>)"
STUDY_HELPS = {"bd": ("the Bible Dictionary", "a Bible Dictionary entry"),
               "tg": ("the Topical Guide", "a Topical Guide entry"),
               "gs": ("the Guide to the Scriptures", "a Guide to the Scriptures entry"),
               "triple-index": ("the Index to the Triple Combination", "an Index to the Triple Combination entry")}
JST_BEFORE = re.compile(r"(?:Joseph Smith Translation|JST)(?: of the Bible)?\s*[,:]\s*[\[(]?\s*$")
JST_TEXT = re.compile(r"^\s*[\[(]?\s*(?:Joseph Smith Translation|JST)\b")


class ScripturesError(Exception):
    """scripture.db is missing or not a built scripture.db."""


class LinkError(ValueError):
    """A link, or one part of its verse list, that cannot be read: the message is the reason."""


def format_reference(cite: str, chapter: int, first=None, last=None) -> str:
    """get_verse's reference form: "Isa. 60", "Isa. 60:1", "Isa. 60:1–3"."""
    if first is None:
        return f"{cite} {chapter}"
    return f"{cite} {chapter}:{first}" if last in (None, first) else f"{cite} {chapter}:{first}–{last}"


def names_jst(text_before: str = "", link_text: str = "") -> bool:
    """Whether a link's surroundings call it the Joseph Smith Translation: the text right before the link ends with
    "Joseph Smith Translation," (or "JST,", "Joseph Smith Translation of the Bible:"), or the link's own text starts
    with it. "Joseph Smith Translation in Matthew 19:26, footnote a" names a footnote of the Bible chapter: no."""
    return bool(JST_BEFORE.search(text_before or "") or JST_TEXT.match(link_text or ""))


def shorthand_end(start: int, end: int):
    """A range's end, reading an end smaller than its start as shorthand for the start's last digits (109–10 is
    109–110, 1009–12 is 1009–1012); None when even that ends before the start (45–40)."""
    if end >= start:
        return end
    s, e = str(start), str(end)
    if len(e) < len(s):
        full = int(s[:-len(e)] + e)
        if full >= start:
            return full
    return None


def query_parts(query) -> dict:
    """The link query's `id` and `span` values, percent-decoded ({} for none), an older form's `verse` as `id`;
    raises LinkError for a query with any other part, a repeated one, or both `id` and `verse`."""
    if not query:
        return {}
    parts = parse_qsl(query, keep_blank_values=True)
    keys = [k for k, _ in parts]
    for k in keys:
        if k not in QUERY_KEYS:
            raise LinkError(f"cannot read the link's query {query!r}: unknown part {k!r}")
        if keys.count(k) > 1:
            raise LinkError(f"cannot read the link's query {query!r}: {k!r} given more than once")
    out = {k: v for k, v in parts if k != "lang" and v != ""}
    if "verse" in out:
        if "id" in out:
            raise LinkError(f"cannot read the link's query {query!r}: both 'id' and 'verse'")
        out["id"] = out.pop("verse")
    return out


def verse_list(query):
    """The `id` value of a link's query, percent-decoded (`p2%2Cp6` is `p2,p6`), None when it has none; raises
    ValueError when the query cannot be read (see query_parts)."""
    return query_parts(query).get("id")


def verse_ranges(ids: str) -> list:
    """The verse ranges of an `id` verse list: (first, last) per part, or a LinkError for a part that cannot be
    read; [] for the chapter's heading (the whole chapter)."""
    if HEADING_ID.match(ids):
        return []
    out = []
    for part in re.sub(r"\([^)]*\)", "", ids).split(","):
        r = ID_RANGE.match(part.strip())
        if not r:
            out.append(LinkError(f"cannot read the verse list {ids!r}"))
            continue
        a = int(r.group(1))
        b = shorthand_end(a, int(r.group(2))) if r.group(2) else a
        out.append((a, b) if b is not None else LinkError(f"cannot read the verse range {part.strip()!r} in "
                                                          f"{ids!r}: it ends before it starts"))
    return out


def span_range(span: str, chapter: int):
    """The ((chapter, verse), (chapter, verse)) a `span` names (`6:26-7:69`; a part without a chapter is in the
    link's chapter, an end without one in the start's); raises LinkError."""
    m = SPAN.match(span.strip())
    if not m:
        raise LinkError(f"cannot read the span {span!r}")
    c1 = int(m.group(1)) if m.group(1) else chapter
    v1 = int(m.group(2))
    c2 = int(m.group(3)) if m.group(3) else c1
    v2 = int(m.group(4)) if m.group(4) else v1
    if c2 == c1 and m.group(4):
        v2 = shorthand_end(v1, v2)
    if v2 is None or (c2, v2) < (c1, v1):
        raise LinkError(f"cannot read the span {span!r}: it ends before it starts")
    return (c1, v1), (c2, v2)


@dataclass(frozen=True)
class Book:
    """A book links resolve in: a book row of scripture.db (`book_id`), read in its own numbering, or with `jst` that
    Bible book read in the Joseph Smith Translation's (its jst_verse rows)."""
    book_id: int
    cite: str               # "Matt.", or "JST Matt." for a JST book
    jst: bool = False


class Scriptures:
    """Book, chapter and verse lookups in a built scripture.db (read-only)."""

    def __init__(self, path: str):
        if not os.path.isfile(path):
            raise ScripturesError(f"scripture.db not found at {path} (--scripture-db); "
                                  "scripture links are resolved against it")
        self.conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            self.books = {uri: Book(book_id, cite) for book_id, uri, cite in
                          self.conn.execute("SELECT book_id, uri, cite_abbr FROM book")}
            self.conn.execute("SELECT 1 FROM jst_verse LIMIT 1").fetchall()
            self.pages = {uri: (kind, title) for uri, kind, title in
                          self.conn.execute("SELECT uri, kind, title FROM page WHERE kind NOT IN ('chapter', 'section')")}
            self.build_id = (self.conn.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
                             or (None,))[0]
        except sqlite3.DatabaseError as e:
            self.conn.close()
            raise ScripturesError(f"{path} is not a built scripture.db: {e}")
        self._verses = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    def book(self, uri: str) -> Optional[Book]:
        """The book a link's book URI names, or None: a book row of scripture.db (`/scriptures/nt/matt`), or a JST
        book (`/scriptures/jst/jst-matt`): its Bible book's row read in JST numbering."""
        if uri in self.books:
            return self.books[uri]
        bible = jst_bible_book(uri)
        b = self.books.get(f"/scriptures/{bible[0]}/{bible[1]}") if bible and uri.count("/") == 3 else None
        return Book(b.book_id, f"JST {b.cite}", jst=True) if b else None

    def last_verse(self, book: Book, chapter: int):
        """The chapter's last verse number, 0 for a chapter without verses, None when there is no such chapter. A JST
        book's chapter is there when jst_verse has verses for it (its verses are numbered from 1 without gaps)."""
        key = (book.book_id, book.jst, chapter)
        if key not in self._verses:
            if book.jst:
                row = self.conn.execute("SELECT MAX(verse) FROM jst_verse WHERE book_id = ? AND chapter = ?",
                                        (book.book_id, chapter)).fetchone()
                self._verses[key] = row[0]
            else:
                row = self.conn.execute("SELECT c.chapter_id, MAX(v.verse) FROM chapter c LEFT JOIN verse v USING "
                                        "(chapter_id) WHERE c.book_id = ? AND c.number = ? GROUP BY c.chapter_id",
                                        (book.book_id, chapter)).fetchone()
                self._verses[key] = None if row is None else (row[1] or 0)
        return self._verses[key]

    def resolve(self, url: str, jst: bool = False) -> list[dict]:
        """The references a link names (see the module docstring), in the link's order. jst: the link's text calls
        it the Joseph Smith Translation (names_jst), so a Bible book's link is read in its JST book."""
        parts = urlsplit((url or "").strip())
        path = re.sub(r"^/study(?=/)", "", RELATIVE.sub("/", parts.path)).rstrip("/").lower()
        if parts.scheme and parts.scheme not in ("http", "https"):
            path = ""
        m = PATH.match(path)
        if not m:
            return [{"unresolved": self._not_a_chapter(path)}]
        book_uri = f"/scriptures/{m.group('book')}"
        volume, _, abbr = m.group("book").partition("/")
        if jst and volume in BIBLE_VOLUMES and "/" not in abbr:
            book_uri = f"/scriptures/jst/jst-{abbr}"
        book = self.book(book_uri)
        if book is None:
            return [{"unresolved": self._missing_book(book_uri)}]
        try:
            query = query_parts(parts.query)
        except LinkError as e:
            return [{"unresolved": str(e)}]
        first = int(m.group("ch"))
        last = first if not m.group("ch_end") else shorthand_end(first, int(m.group("ch_end")))
        if last is None or (last != first and query):
            return [{"unresolved": f"cannot read the chapter range {first}-{m.group('ch_end')}"
                                   + (" with verses" if query else "")}]

        wanted = []            # (chapter, first verse, last verse) or (chapter, None, None) or a LinkError
        if "id" in query:
            wanted += [x if isinstance(x, LinkError) else (first, *x) for x in verse_ranges(query["id"])]
        if "span" in query:
            try:
                (c1, v1), (c2, v2) = span_range(query["span"], first)
            except LinkError as e:
                wanted.append(e)
            else:
                for c in range(c1, c2 + 1):
                    if c1 < c < c2:
                        wanted.append((c, None, None))
                    else:
                        top = self.last_verse(book, c)
                        wanted.append((c, v1 if c == c1 else 1, v2 if c == c2 else (top or v1)))
        if not wanted:
            wanted = [(c, None, None) for c in range(first, last + 1)]
        return [self._item(book, w) for w in wanted]

    def _item(self, book: Book, wanted) -> dict:
        if isinstance(wanted, LinkError):
            return {"unresolved": str(wanted)}
        chapter, a, b = wanted
        cite, store = book.cite, "scripture.db's jst_verse" if book.jst else "scripture.db"
        top = self.last_verse(book, chapter)
        if top is None:
            return {"unresolved": f"{format_reference(cite, chapter)} is not in {store}"}
        if a is None:
            return {"reference": format_reference(cite, chapter), "book": cite, "chapter": chapter,
                    "whole_chapter": True}
        if not 1 <= a <= b <= top:
            verses = f"verse {a} is not" if a == b else f"verses {a}–{b} are not all"
            return {"unresolved": f"{verses} in {format_reference(cite, chapter)} ({top} verses in {store})"}
        return {"reference": format_reference(cite, chapter, a, b), "book": cite, "chapter": chapter,
                "verse_start": a, "verse_end": b}

    def _not_a_chapter(self, path: str) -> str:
        """The reason a link that is not a chapter link names no verses."""
        rest = path[len("/scriptures/"):] if path.startswith("/scriptures/") else None
        if rest is not None:
            helps, _, entry = rest.partition("/")
            if helps in STUDY_HELPS:
                whole, one = STUDY_HELPS[helps]
                return (f"{one} ({entry}): a study help, not verses" if entry
                        else f"{whole}: a study help, not verses")
            if path in self.pages:
                kind, title = self.pages[path]
                return f"{title!r} ({path}) is a scripture page without verses ({kind.replace('_', ' ')})"
            if (book := self.book(path)) is not None:
                return f"{book.cite} ({path}) names a whole book, not a chapter"
            if rest.startswith("jst/jst-") and rest.count("/") == 1:
                return self._missing_book(path)
        elif path == "/scriptures":
            return "the scriptures' contents page, not verses"
        return NOT_A_CHAPTER

    def _missing_book(self, book_uri: str) -> str:
        bible = jst_bible_book(book_uri)
        if bible:
            return (f"book /scriptures/{bible[0]}/{bible[1]} is not in scripture.db (the Joseph Smith Translation's "
                    f"book {book_uri} is read in its jst_verse rows)")
        if book_uri.startswith("/scriptures/jst/"):
            return (f"{book_uri} is not a Joseph Smith Translation book: the JST's books are the Bible's "
                    "(/scriptures/jst/jst-<Bible book>, e.g. /scriptures/jst/jst-matt)")
        return f"book {book_uri} is not in scripture.db"
