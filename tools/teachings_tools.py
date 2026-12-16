"""search_teachings, get_teachings_chapter and the `teachings` field of get_verse.

get_teachings_chapter and get_verse's teachings read teachings.db only (db/teachings.py TeachingsStore: no embedding,
no Weaviate). search_teachings reads the PresidentsTeachings collection (loaders/teachings_loader.py): one object per
embedded paragraph.
"""
import json
import logging
from typing import Optional

from weaviate.classes.query import Filter, MetadataQuery

from config.embedding import get_embedding_function, resolve_embedding_url
from config.pipeline_config import WEAVIATE_TEACHINGS_COLLECTION
from db.teachings import resolve_book_name, talk_key, unknown_book

logger = logging.getLogger(__name__)

NOT_AVAILABLE = (
    "Error: Teachings of Presidents of the Church not available on this server (teachings.db is missing or unusable; "
    "build teachings.db into the directory SCI_DB_DIR names). The other tools are unaffected."
)
SEARCH_NOT_AVAILABLE = (
    "Error: Teachings search not available on this server (the PresidentsTeachings collection is not loaded in "
    "Weaviate; run run_teachings_pipeline.py). get_teachings_chapter and the other tools are unaffected."
)
DEFAULT_ALPHA = 0.4     # quotes and half-remembered wording rank far better than at 0.7, paraphrases barely worse
# section_key values of the searchable paragraphs (extractors/teachings_content.py SECTIONS), for the section filter.
SECTIONS = ("teachings", "life", "study", "chapter-introduction", "invitations", "testimonies", "life-and-ministry",
            "intro-how-to-use", "intro-sources", "intro-teaching", "intro-personal-study")
# the kind filter: page kinds of the searchable paragraphs; "life-and-ministry" also takes the two "ministry" pages
KINDS = {"chapter": ["chapter"], "introduction": ["introduction"], "life-and-ministry": ["life-and-ministry", "ministry"],
         "historical-summary": ["historical-summary"], "appendix": ["appendix"]}
VERSE_CAP = 10      # get_verse lists at most this many passages
FETCH_FACTOR = 2    # search fetches this many times the limit, to fill it after merging repeated paragraphs


# ---------------------------------------------------------------------------
# search_teachings
# ---------------------------------------------------------------------------

def _filters(store, book: Optional[str], section: Optional[str], chapter: Optional[int], kind: Optional[str] = None):
    """A Weaviate filter (or None), or a message string."""
    conditions = []
    if book is not None:
        slug = store.resolve_book(book) if store is not None else resolve_book_name(book)
        if slug is None:
            return unknown_book(book)
        conditions.append(Filter.by_property("book").equal(slug))
    if section is not None:
        key = section.strip().lower()
        if key not in SECTIONS:
            return f"Unknown section '{section}'. Valid: {', '.join(SECTIONS)}."
        conditions.append(Filter.by_property("section_key").equal(key))
    if kind is not None:
        kinds = KINDS.get(kind.strip().lower())
        if kinds is None:
            return f"Unknown kind '{kind}'. Valid: {', '.join(KINDS)}."
        conditions.append(Filter.by_property("kind").contains_any(kinds))
    if chapter is not None:
        conditions.append(Filter.by_property("chapter_number").equal(int(chapter)))
    return Filter.all_of(conditions) if conditions else None


def source_talk(talk_id, title, date, speaker) -> dict:
    """A passage's source talk; talk_id as get_talk takes it ("talk_6801")."""
    return {"talk_id": talk_key(talk_id), "title": title, "date": date, "speaker": speaker}


def format_result(props: dict, relevance=None, score_type=None) -> dict:
    row = {"president": props["president"], "book": props["book"], "book_title": props["book_title"],
           "page": props["page"], "kind": props["kind"]}
    if props.get("chapter_number") is not None:
        row["chapter"] = props["chapter_number"]
    row["title"] = props["title"]
    for key in ("section", "subsection"):
        if props.get(key):
            row[key] = props[key]
    row.update(para=props["para"], text=props["text"], link=props["link"])
    if props.get("source_talk_id") is not None:
        row["source_talk"] = source_talk(props["source_talk_id"], props["source_talk_title"],
                                         props["source_talk_date"], props["source_talk_speaker"])
    if relevance is not None:
        row["relevance"] = relevance
    if score_type is not None:
        row["score_type"] = score_type
    return row


def merge_repeats(objects: list, limit: int) -> list[dict]:
    """Results [(props, relevance)] in rank order → formatted results, one per distinct paragraph text (whitespace
    ignored), at most `limit`. A paragraph found more than once (Invitations and Promises repeats Teachings
    paragraphs) keeps its best rank; the copy shown is the first with a source talk, else the first in a Teachings
    section, else the first; the others are listed in also_in [{section, para, link}]."""
    groups: dict[str, list] = {}
    for props, relevance in objects:
        groups.setdefault(" ".join((props.get("text") or "").split()), []).append((props, relevance))
    out = []
    for copies in list(groups.values())[:limit]:
        shown = next((c for c in copies if c[0].get("source_talk_id") is not None),
                     next((c for c in copies if c[0].get("section_key") == "teachings"), copies[0]))
        row = format_result(shown[0], relevance=copies[0][1][0], score_type=copies[0][1][1])
        others = [c[0] for c in copies if c is not shown]
        if others:
            row["also_in"] = [{"section": o.get("section") or None, "para": o["para"], "link": o["link"]}
                              for o in others]
        out.append(row)
    return out


def search(client, store, query: str, *, book=None, section=None, chapter=None, kind=None, limit=10,
           alpha=None) -> str:
    weaviate_filter = _filters(store, book, section, chapter, kind)
    if isinstance(weaviate_filter, str):
        return weaviate_filter
    if not query.strip():
        return "Give a query (words to find, or a question). get_teachings_chapter reads a chapter in order."
    alpha = max(0.0, min(1.0, DEFAULT_ALPHA if alpha is None else alpha))
    limit = max(1, min(limit, 20))
    fetch = limit * FETCH_FACTOR
    col = client.collections.use(WEAVIATE_TEACHINGS_COLLECTION)
    total = None
    try:
        total = int(col.aggregate.over_all(filters=weaviate_filter, total_count=True).total_count)
    except Exception:  # noqa: BLE001 - best-effort, as for the other collections
        pass
    query_vector, search_mode = None, "keyword"
    if alpha != 0.0:
        try:
            query_vector = get_embedding_function(url=resolve_embedding_url(), task="query")([query])[0]
            search_mode = "vector" if alpha == 1.0 else "hybrid"
        except Exception as e:  # noqa: BLE001
            logger.warning("Embedding server unavailable for teachings search (falling back to bm25): %s", e)
            alpha, search_mode = 0.0, "keyword_only_embedding_unavailable"
    if alpha == 1.0:
        result = col.query.near_vector(near_vector=query_vector, target_vector="default", limit=fetch,
                                       filters=weaviate_filter, return_metadata=MetadataQuery(certainty=True))
        score = ("vector_certainty", lambda m: m.certainty)
    elif alpha == 0.0:
        result = col.query.bm25(query=query, limit=fetch, filters=weaviate_filter,
                                return_metadata=MetadataQuery(score=True))
        score = ("bm25", lambda m: m.score)
    else:
        result = col.query.hybrid(query=query, vector=query_vector, alpha=alpha, target_vector="default",
                                  limit=fetch, filters=weaviate_filter, return_metadata=MetadataQuery(score=True))
        score = ("hybrid_fusion", lambda m: m.score)
    if not result.objects:
        return "No results found."
    results = merge_repeats([(o.properties, (score[1](o.metadata), score[0])) for o in result.objects], limit)
    out = {"search_mode": search_mode, "results": results, "total": total}
    if any("source_talk" in r for r in results):
        out["source_talk_note"] = ("source_talk: the conference talk the passage is excerpted from; "
                                   "get_talk(talk_id) opens the original.")
    if any("also_in" in r for r in results):
        out["also_in_note"] = ("also_in: the same paragraph text elsewhere (Invitations and Promises repeats Teachings "
                               "paragraphs).")
    return json.dumps(out, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# get_teachings_chapter
# ---------------------------------------------------------------------------

def get_chapter(store, book: Optional[str], chapter: Optional[int], page: Optional[str], include_media: bool):
    """No book: the books. A book alone: its contents. Else the page (TeachingsStore.chapter)."""
    if book is None:
        if chapter is not None or page is not None:
            return "Give the book too (a president's name or a book slug)."
        return {"books": store.books()}
    if chapter is None and page is None:
        return store.contents(book)
    return store.chapter(book, chapter=chapter, page=page, include_media=include_media)


# ---------------------------------------------------------------------------
# get_verse
# ---------------------------------------------------------------------------

# get_verse's tiers, by facts on the page: the president's own words (Teachings, Invitations and Promises, Testimonies,
# the opening quote) linking the verse in their text, then only in a footnote; then the rest (life stories,
# introductions, ...); then study questions; then "Related Scriptures" lists (a paragraph starting so, or under that
# heading)
OWN_WORDS = {"teachings", "invitations", "testimonies"}


def verse_tier(p: dict) -> int:
    if p["text"].startswith("Related Scriptures") or (p.get("subsection") or "").startswith("Related Scriptures"):
        return 4
    if p["section_key"] in OWN_WORDS or p["element"] == "p.intro":
        return 1 if p.get("via_note") else 0
    if p["section_key"] == "study":
        return 3
    return 2


def verse_teachings(store, cite: str, chapter: int, lo: int, hi: int) -> Optional[dict]:
    """get_verse's teachings fields for verses lo..hi, or None when no passage links them: {teachings: up to
    VERSE_CAP passages, listed in book order; teachings_total; teachings_by_book [{president, book, count}] when some
    were left out}. The passages are chosen tier by tier (verse_tier), and within a tier one per book, newest book
    first, round after round."""
    passages = store.verse_passages(cite, chapter, lo, hi)
    if not passages:
        return None
    tiers: dict[int, dict[int, list]] = {}
    for i, p in enumerate(passages):
        tiers.setdefault(verse_tier(p), {}).setdefault(p["book_id"], []).append(i)
    chosen = []
    for tier in sorted(tiers):
        books = [tiers[tier][b] for b in sorted(tiers[tier], reverse=True)]     # newest book first
        depth = 0
        while len(chosen) < VERSE_CAP and any(depth < len(ix) for ix in books):
            chosen += [ix[depth] for ix in books if depth < len(ix)][:VERSE_CAP - len(chosen)]
            depth += 1
    out = {"teachings": [_verse_item(passages[i]) for i in sorted(chosen)], "teachings_total": len(passages)}
    if len(passages) > len(chosen):
        by_book: dict[str, list] = {}
        for p in passages:
            by_book.setdefault(p["book"], []).append(p)
        out["teachings_by_book"] = [{"president": ps[0]["president"], "book": book, "count": len(ps)}
                                    for book, ps in by_book.items()]
    return out


def _verse_item(p: dict) -> dict:
    """A passage as get_verse lists it (the fields verse_tier reads left out)."""
    return {k: v for k, v in p.items() if k not in ("book_id", "section_key", "element", "subsection")}
