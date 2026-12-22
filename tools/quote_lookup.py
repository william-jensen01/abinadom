"""Finding the paragraphs that hold the words of a query, for search(collection="paragraphs").

Hybrid search weighs meaning over wording, so a sentence quoted from a long paragraph can rank below paragraphs about
the same thing (the paragraph's vector covers all its sentences). This finds it by its words.
"""
import re
from difflib import SequenceMatcher

# Shorter queries are often topics, which many paragraphs hold word for word without being what was asked for. Longer
# ones than MAX_WORDS are not looked up: matching them holds up the server's other requests.
MIN_WORDS, MAX_WORDS = 6, 200
# A paragraph quotes the query when it holds all its words in order, or this share of them (a quote remembered with one
# word in five wrong) and at least this many: "what does it mean to" is 5 of the 6 words of many questions. A few
# questions still match (a story holds 7 of the 9 words of "what are the blessings of paying an honest tithing"); asking
# for 8 words would stop that, but miss most short quotes remembered with a word wrong.
MIN_SHARE, MIN_HELD = 0.75, 6
CANDIDATES = 20
# When this many of the candidates match, the query is a stock phrase, and holding it says little about a paragraph.
STOCK_PHRASE = 6


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", (text or "").lower())


def words_in_order(query: list[str], text: list[str]) -> int:
    """How many of the query's words a stretch of `text` twice the query's length holds in the query's order, at best.
    Stretch by stretch, because over a whole paragraph a wrongly remembered word pairs with a distant copy of itself."""
    step = max(1, len(query) // 2)
    return max(sum(m.size for m in SequenceMatcher(None, query, text[i:i + 2 * len(query)], autojunk=False)
                   .get_matching_blocks())
               for i in range(0, max(1, len(text) - 2 * len(query) + step), step))


def find_quotes(col, query: str, filters=None) -> list[tuple]:
    """[(object, share of the query's words it holds)] of the paragraphs in `col` that quote the query, best first."""
    asked = _words(query)
    if not MIN_WORDS <= len(asked) <= MAX_WORDS:
        return []
    found = col.query.bm25(query=query, query_properties=["text"], limit=CANDIDATES, filters=filters).objects
    quotes = []
    for obj in found:
        held = words_in_order(asked, _words(obj.properties.get("text")))
        if held == len(asked) or (held >= MIN_HELD and held / len(asked) >= MIN_SHARE):
            quotes.append((obj, held / len(asked)))
    if len(quotes) >= STOCK_PHRASE:
        return []
    return sorted(quotes, key=lambda q: -q[1])   # stable: ties keep keyword order
