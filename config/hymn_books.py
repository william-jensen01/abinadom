"""The three hymnbooks, and the text rules hymn lookups and filters share.

Book slugs are the Church music API's (`songBookData`); the plain titles are what get_hymn and search accept besides
the slug. Choir arrangements: in Hymns (1985) a song whose slug ends in one of ARRANGEMENT_SUFFIXES is an arrangement
of the song with the same title whose slug has none.
"""
import re
from typing import Optional

BOOKS = {
    "hymns-for-home-and-church": "Hymns for Home and Church",
    "hymns": "Hymns",
    "childrens-songbook": "Children’s Songbook",
}
LANG = "eng"
ARRANGEMENT_BOOK = "hymns"
ARRANGEMENT_SUFFIXES = ("-mens-choir", "-women", "-men")
# The properties a keyword or hybrid search of the Hymns collection matches unless the caller names others. The load's
# check that search finds every hymn (loaders/hymn_loader.py) searches the same ones.
SEARCH_PROPERTIES = ["title", "lyrics", "topics"]


def text_key(text: str) -> str:
    """Lowercase, ’ as ', whitespace runs as one space, trimmed: how titles and book names are compared."""
    return " ".join((text or "").replace("’", "'").lower().split())


_BOOK_KEYS = {text_key(k): slug for slug, title in BOOKS.items() for k in (slug, title)}


def resolve_book(text: str) -> Optional[str]:
    """The book slug for a slug or plain title ("Children's Songbook"), or None."""
    return _BOOK_KEYS.get(text_key(text))


def unknown_book(book: str) -> str:
    names = ", ".join(f"{slug} ({title})" for slug, title in BOOKS.items())
    return f"Unknown hymn book '{book}'. Use one of: {names}."


def words(text: str) -> list[str]:
    """Lowercase words, as topic and section filters match them."""
    return re.findall(r"\w+", (text or "").lower())


def word_runs(text: str) -> list[str]:
    """Every run of consecutive words of `text`, each joined by one space ("articles of faith" gives "articles",
    "of", "faith", "articles of", "of faith", "articles of faith"): a filter value matches when its words are one."""
    w = words(text)
    return [" ".join(w[i:j]) for i in range(len(w)) for j in range(i + 1, len(w) + 1)]
