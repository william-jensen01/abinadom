"""Scripture links on Church pages, resolved to references in get_verse's form against a built scripture.db.

A link is `[/study]/scriptures/<volume>/<book>/<chapter>[-<chapter>][?<query>][#<anchor>]` (an href's value, HTML
entities already decoded). The query may hold `lang=<code>` (ignored) and `id=<verse list>`. A verse list is
comma-separated (`,` or `%2C`) `pN` or `pN-pM`, the `p` sometimes left out (`p3-p4,6`), a parenthesised part being
context only (`p21(p14-p30)` is verse 21). No verse list, or `id=title` (the chapter's heading), is the whole
chapter; a chapter range (`gen/6-8`) is each of its chapters. A link that is not a chapter link (study helps such as
/scriptures/tg/..., a title page such as /scriptures/bofm/bofm-title), or whose book, chapter or verses are not in
scripture.db, resolves to {unresolved: reason}.
"""
import os
import re
import sqlite3
from urllib.parse import unquote

LINK = re.compile(r"^(?:/study)?/scriptures/(?P<book>[a-z0-9-]+/[a-z0-9/-]+?)/(?P<ch>\d+)(?:-(?P<ch_end>\d+))?"
                  r"(?:\?(?P<query>[^#]*))?(?:#.*)?$")
ID_RANGE = re.compile(r"^p?(\d+)(?:-p?(\d+))?$")
NOT_A_CHAPTER = "not a scripture chapter link (/scriptures/<volume>/<book>/<chapter>)"


class ScripturesError(Exception):
    """scripture.db is missing or not a built scripture.db."""


def format_reference(cite: str, chapter: int, first=None, last=None) -> str:
    """get_verse's reference form: "Isa. 60", "Isa. 60:1", "Isa. 60:1–3"."""
    if first is None:
        return f"{cite} {chapter}"
    return f"{cite} {chapter}:{first}" if last in (None, first) else f"{cite} {chapter}:{first}–{last}"


def verse_list(query):
    """The `id` value of a link's query, percent-decoded (`p2%2Cp6` is `p2,p6`), None when it has none; raises
    ValueError when the query holds anything but one `id=` and `lang=` parts."""
    if query is None:
        return None
    parts = [p.partition("=") for p in query.split("&")]
    keys = [k for k, _, _ in parts]
    if any(k not in ("id", "lang") for k in keys) or keys.count("id") > 1:
        raise ValueError(f"cannot read the link's query {query!r}")
    return next((unquote(v) for k, _, v in parts if k == "id"), None)


class Scriptures:
    """Book, chapter and verse lookups in a built scripture.db (read-only)."""

    def __init__(self, path: str):
        if not os.path.isfile(path):
            raise ScripturesError(f"scripture.db not found at {path} (--scripture-db); "
                                  "scripture links are resolved against it")
        self.conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            self.books = {uri: (book_id, cite) for book_id, uri, cite in
                          self.conn.execute("SELECT book_id, uri, cite_abbr FROM book")}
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

    def last_verse(self, book_id: int, chapter: int):
        """The chapter's last verse number, 0 for a chapter without verses, None when there is no such chapter."""
        key = (book_id, chapter)
        if key not in self._verses:
            row = self.conn.execute("SELECT c.chapter_id, MAX(v.verse) FROM chapter c LEFT JOIN verse v USING "
                                    "(chapter_id) WHERE c.book_id = ? AND c.number = ? GROUP BY c.chapter_id",
                                    key).fetchone()
            self._verses[key] = None if row is None else (row[1] or 0)
        return self._verses[key]

    def resolve(self, url: str) -> list[dict]:
        """The references a link names: [{reference, book, chapter, verse_start, verse_end}] or, for a whole
        chapter, [{reference, book, chapter, whole_chapter: True}]; an item that cannot be resolved is
        {unresolved: reason}."""
        m = LINK.match(url or "")
        if not m:
            return [{"unresolved": NOT_A_CHAPTER}]
        book = self.books.get(f"/scriptures/{m.group('book')}")
        if book is None:
            return [{"unresolved": f"book /scriptures/{m.group('book')} is not in scripture.db"}]
        book_id, cite = book
        try:
            ids = verse_list(m.group("query"))
        except ValueError as e:
            return [{"unresolved": str(e)}]
        if ids == "title":    # the chapter's heading: every such link names the whole chapter ("D&C 120")
            ids = None
        first = int(m.group("ch"))
        last = int(m.group("ch_end")) if m.group("ch_end") else first
        if last < first or (last != first and ids is not None):
            return [{"unresolved": f"cannot read the chapter range {first}-{last}"
                                   + (" with verses" if ids is not None else "")}]
        if ids is None:
            return [self._chapter(book_id, cite, c) for c in range(first, last + 1)]
        top = self.last_verse(book_id, first)
        if top is None:
            return [{"unresolved": f"{format_reference(cite, first)} is not in scripture.db"}]
        out = []
        for part in re.sub(r"\([^)]*\)", "", ids).split(","):
            r = ID_RANGE.match(part.strip())
            if not r:
                out.append({"unresolved": f"cannot read the verse list {ids!r}"})
                continue
            a, b = int(r.group(1)), int(r.group(2) or r.group(1))
            if not 1 <= a <= b <= top:
                out.append({"unresolved": f"verses {a}–{b} are not all in {format_reference(cite, first)} "
                                          f"({top} verses in scripture.db)"})
                continue
            out.append({"reference": format_reference(cite, first, a, b), "book": cite, "chapter": first,
                        "verse_start": a, "verse_end": b})
        return out

    def _chapter(self, book_id: int, cite: str, chapter: int) -> dict:
        if self.last_verse(book_id, chapter) is None:
            return {"unresolved": f"{format_reference(cite, chapter)} is not in scripture.db"}
        return {"reference": format_reference(cite, chapter), "book": cite, "chapter": chapter, "whole_chapter": True}
