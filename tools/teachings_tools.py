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
from db.teachings import resolve_book_name, unknown_book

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
SECTIONS = ("teachings", "life", "study", "introduction", "invitations", "testimonies", "life-and-ministry",
            "how-to-use", "sources", "teaching", "personal-study")
VERSE_CAP = 10      # get_verse lists at most this many passages, spread over the books


# ---------------------------------------------------------------------------
# search_teachings
# ---------------------------------------------------------------------------

def _filters(store, book: Optional[str], section: Optional[str], chapter: Optional[int]):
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
    if chapter is not None:
        conditions.append(Filter.by_property("chapter_number").equal(int(chapter)))
    return Filter.all_of(conditions) if conditions else None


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
        row["source_talk"] = {"talk_id": f"talk_{props['source_talk_id']}", "title": props["source_talk_title"],
                              "date": props["source_talk_date"], "speaker": props["source_talk_speaker"]}
    if relevance is not None:
        row["relevance"] = relevance
    if score_type is not None:
        row["score_type"] = score_type
    return row


def search(client, store, query: str, *, book=None, section=None, chapter=None, limit=10, alpha=None) -> str:
    weaviate_filter = _filters(store, book, section, chapter)
    if isinstance(weaviate_filter, str):
        return weaviate_filter
    if not query.strip():
        return "Give a query (words to find, or a question). get_teachings_chapter reads a chapter in order."
    alpha = max(0.0, min(1.0, DEFAULT_ALPHA if alpha is None else alpha))
    limit = max(1, min(limit, 20))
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
        result = col.query.near_vector(near_vector=query_vector, target_vector="default", limit=limit,
                                       filters=weaviate_filter, return_metadata=MetadataQuery(certainty=True))
        score = ("vector_certainty", lambda m: m.certainty)
    elif alpha == 0.0:
        result = col.query.bm25(query=query, limit=limit, filters=weaviate_filter,
                                return_metadata=MetadataQuery(score=True))
        score = ("bm25", lambda m: m.score)
    else:
        result = col.query.hybrid(query=query, vector=query_vector, alpha=alpha, target_vector="default",
                                  limit=limit, filters=weaviate_filter, return_metadata=MetadataQuery(score=True))
        score = ("hybrid_fusion", lambda m: m.score)
    if not result.objects:
        return "No results found."
    results = [format_result(o.properties, relevance=score[1](o.metadata), score_type=score[0])
               for o in result.objects]
    out = {"search_mode": search_mode, "results": results, "total": total}
    if any("source_talk" in r for r in results):
        out["source_talk_note"] = ("source_talk: the conference talk the passage is excerpted from; "
                                   "get_talk(talk_id) opens the original.")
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

def verse_teachings(store, cite: str, chapter: int, lo: int, hi: int) -> Optional[dict]:
    """get_verse's teachings fields for verses lo..hi, or None when no passage links them: {teachings: up to
    VERSE_CAP passages, taken from the books in turn (the first passage of each book in president order, then the
    second, ...) and listed in book order; teachings_total; teachings_by_book [{president, book, count}] when some
    were left out}."""
    passages = store.verse_passages(cite, chapter, lo, hi)
    if not passages:
        return None
    by_book: dict[str, list] = {}
    for i, p in enumerate(passages):
        by_book.setdefault(p["book"], []).append(i)
    chosen, depth = [], 0
    while len(chosen) < min(VERSE_CAP, len(passages)):
        for indexes in by_book.values():
            if depth < len(indexes) and len(chosen) < VERSE_CAP:
                chosen.append(indexes[depth])
        depth += 1
    out = {"teachings": [passages[i] for i in sorted(chosen)], "teachings_total": len(passages)}
    if len(passages) > len(chosen):
        out["teachings_by_book"] = [{"president": passages[ix[0]]["president"], "book": book, "count": len(ix)}
                                    for book, ix in by_book.items()]
    return out
