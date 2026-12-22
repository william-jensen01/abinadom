"""Finding the paragraphs that hold the words of a query, for search(collection="paragraphs").

Hybrid search weighs meaning over wording, so a sentence quoted from a long paragraph can rank below paragraphs about
the same thing (the paragraph's vector covers all its sentences). This finds it by its words.
"""
import re
from difflib import SequenceMatcher

# Shorter queries are often topics, which many paragraphs hold word for word without being what was asked for.
MIN_WORDS = 6
# The share of the query's words a paragraph must hold in order: a quote remembered with one word in five wrong still
# matches; a question in the user's own words rarely does.
MIN_SHARE = 0.75
CANDIDATES = 20


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", (text or "").lower())


def share_in_order(query: list[str], text: list[str]) -> float:
    """The share of the query's words that `text` holds in the query's order. Words spread over more than twice the
    query's length are not a quote of it: then only the longest unbroken run counts."""
    runs = [m for m in SequenceMatcher(None, query, text, autojunk=False).get_matching_blocks() if m.size]
    if not runs:
        return 0.0
    if runs[-1].b + runs[-1].size - runs[0].b <= 2 * len(query):
        return sum(m.size for m in runs) / len(query)
    return max(m.size for m in runs) / len(query)


def find_quotes(col, query: str, filters=None) -> list[tuple]:
    """[(object, share of the query's words it holds)] of the paragraphs in `col` that quote the query, best first."""
    asked = _words(query)
    if len(asked) < MIN_WORDS:
        return []
    found = col.query.bm25(query=query, query_properties=["text"], limit=CANDIDATES, filters=filters).objects
    shares = [(obj, share_in_order(asked, _words(obj.properties.get("text")))) for obj in found]
    return sorted((s for s in shares if s[1] >= MIN_SHARE), key=lambda s: -s[1])   # stable: ties keep keyword order
