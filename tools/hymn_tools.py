"""`get_hymn`, the `hymns` field of get_verse, and search(collection="hymns").

get_hymn and get_verse's hymns read hymns.db only (no embedding, no Weaviate). Search reads the Hymns collection
(loaders/hymn_loader.py): one object per hymn record, so each hymn is one result, shown with its best-matching stanza.
"""
import json
import logging
from dataclasses import dataclass
from typing import Optional

from weaviate.classes.query import Filter, MetadataQuery, Sort

from config.embedding import get_embedding_function, resolve_embedding_url
from config.hymn_books import resolve_book, text_key, unknown_book, words
from config.pipeline_config import WEAVIATE_HYMNS_COLLECTION
from db import Database
from tools.scripture_tools import format_reference

logger = logging.getLogger(__name__)

NOT_AVAILABLE = (
    "Error: hymns not available on this server (hymns.db is missing or unusable; build hymns.db into the "
    "directory SCI_DB_DIR names). The other tools are unaffected."
)
SEARCH_NOT_AVAILABLE = (
    "Error: hymn search not available on this server (the Hymns collection is not loaded in Weaviate; run "
    "run_hymns_pipeline.py). get_hymn and the other tools are unaffected."
)
DEFAULT_ALPHA = 0.4
DEFAULT_QUERY_PROPERTIES = ["title", "lyrics", "topics"]
# How far below its arrangement a congregational version may rank and still be moved up to just above it. Search
# reads this many results past the requested page, so every page sees the same order.
REORDER_WINDOW = 20


@dataclass
class HymnStore:
    db: Database

    # -- get_hymn ---------------------------------------------------------------------------------------------
    def get_hymn(self, book: Optional[str], number: Optional[str], title: Optional[str]):
        if book is None and number is None and title is None:
            return "Give a hymn number or title, and optionally the book (e.g. book='hymns', number='1')."
        slug = None
        if book is not None:
            slug = resolve_book(book)
            if slug is None:
                return unknown_book(book)
        if number is None and title is None:
            return f"Give a hymn number or title in {book} (e.g. number='1')."
        hits = [r for r in self.db.select("SELECT hymn_id, book_slug, number, title FROM hymn ORDER BY hymn_id")
                if (slug is None or r["book_slug"] == slug)
                and (number is None or r["number"] == number.strip())
                and (title is None or text_key(r["title"]) == text_key(title))]
        if not hits:
            asked = " ".join(x for x in (f"#{number.strip()}" if number is not None else None,
                                         f"titled '{title}'" if title is not None else None) if x)
            return f"No hymn {asked}" + (f" in {book}." if book is not None else " in any hymnbook.")
        if len(hits) > 1:
            return {"matches": [_ref(r) for r in hits]}
        return self.record(hits[0]["hymn_id"])

    def record(self, hymn_id: int) -> dict:
        r = self.db.select_one("SELECT * FROM hymn WHERE hymn_id = ?", (hymn_id,))
        out = {"book": r["book_slug"], "number": r["number"], "title": r["title"], "slug": r["slug"],
               "lang": r["lang"], "section": r["section"], "topics": json.loads(r["topics_json"]),
               "stanzas": json.loads(r["stanzas_json"])}
        notes = json.loads(r["notes_json"])
        if notes:
            out["notes"] = notes
        out.update(credits=json.loads(r["credits_json"]), tune=r["tune"], scriptures=json.loads(r["scriptures_json"]),
                   media=json.loads(r["media_json"]))
        about = r.get("about_json")     # a hymns.db built before these pages were read has no such column
        if about:
            out["about"] = json.loads(about)
        if r["arrangement_of_book"]:
            of = self.db.select_one("SELECT book_slug, number, title FROM hymn WHERE book_slug = ? AND number = ?",
                                    (r["arrangement_of_book"], r["arrangement_of_number"]))
            if of:
                out["arrangement_of"] = _ref(of)
        arrangements = self.db.select("SELECT book_slug, number, title FROM hymn WHERE arrangement_of_book = ? "
                                      "AND arrangement_of_number = ? ORDER BY hymn_id", (r["book_slug"], r["number"]))
        if arrangements:
            out["arrangements"] = [_ref(a) for a in arrangements]
        return out

    # -- get_verse --------------------------------------------------------------------------------------------
    def verse_hymns(self, cite: str, chapter: int, lo: int, hi: int) -> list[dict]:
        """The hymns linking any of verses lo..hi of `cite` `chapter`, in book order: [{book, number, title, refs,
        whole_chapter?}]. refs: each linked range's overlap with lo..hi, or the chapter for a whole-chapter link."""
        rows = self.db.select(
            "SELECT h.hymn_id, h.book_slug, h.number, h.title, l.verse_start, l.verse_end FROM hymn_link l "
            "JOIN hymn h USING (hymn_id) WHERE l.book = ? AND l.chapter = ? ORDER BY h.hymn_id, l.seq",
            (cite, chapter))
        by_hymn: dict[int, list] = {}
        for r in rows:
            by_hymn.setdefault(r["hymn_id"], []).append(r)
        out = []
        for links in by_hymn.values():
            item = _ref(links[0])
            if any(x["verse_start"] is None for x in links):
                out.append(dict(item, refs=[format_reference(cite, chapter)], whole_chapter=True))
                continue
            spans = sorted({(x["verse_start"], x["verse_end"]) for x in links})
            # two links that overlap may cover the same of the verses asked for: named once
            refs = list(dict.fromkeys(format_reference(cite, chapter, max(a, lo), min(b, hi))
                                      for a, b in spans if a <= hi and b >= lo))
            if refs:
                out.append(dict(item, refs=refs))
        return out


def _ref(r: dict) -> dict:
    return {"book": r["book_slug"], "number": r["number"], "title": r["title"]}


# ---------------------------------------------------------------------------
# search(collection="hymns")
# ---------------------------------------------------------------------------

def _filters(book: Optional[str], topic: Optional[str], section: Optional[str]):
    """A Weaviate filter (or None), or a message string for an unknown book or a filter without words."""
    conditions = []
    if book is not None:
        slug = resolve_book(book)
        if slug is None:
            return unknown_book(book)
        conditions.append(Filter.by_property("book").equal(slug))
    for name, value, prop in (("topic", topic, "topic_runs"), ("section", section, "section_runs")):
        if value is not None:
            phrase = " ".join(words(value))
            if not phrase:
                return f"{name} needs at least one word."
            conditions.append(Filter.by_property(prop).contains_any([phrase]))
    return Filter.all_of(conditions) if conditions else None


def best_stanza(query: str, stanzas: list[dict]) -> Optional[dict]:
    """The stanza that best matches the query's words: each query word a stanza holds counts 1/(number of the
    hymn's stanzas holding it), so distinctive words weigh most. Ties, and no match at all, go to the first. None
    for a hymn without stanzas."""
    if not stanzas:
        return None
    held = [set(words(s["text"])) for s in stanzas]
    q = set(words(query))
    df = {w: sum(w in h for h in held) for w in q}
    scores = [sum(1 / df[w] for w in q & h) for h in held]
    return stanzas[max(range(len(stanzas)), key=lambda i: (scores[i], -i))]


def congregational_first(objects: list) -> list:
    """The results with each arrangement directly after its congregational version when that ranks at most
    REORDER_WINDOW places below it. The first n places depend only on the first n + REORDER_WINDOW results, so pages
    read with that many extra results agree with each other."""
    rank = {(o.properties["book"], o.properties["number"]): i for i, o in enumerate(objects)}
    out, placed = [], set()
    for i, o in enumerate(objects):
        key = (o.properties["book"], o.properties["number"])
        if key in placed:
            continue
        of = tuple((o.properties.get("arrangement_of") or "").split("/", 1))
        if of not in placed and i < rank.get(of, -1) <= i + REORDER_WINDOW:
            out.append(objects[rank[of]])
            placed.add(of)
        out.append(o)
        placed.add(key)
    return out


def page(objects: list, offset: int, limit: int) -> list:
    """One page of ranked results, read as the first offset + limit + REORDER_WINDOW of them."""
    return congregational_first(objects[:offset + limit + REORDER_WINDOW])[offset:offset + limit]


def _format(props: dict, query: str, relevance=None, score_type=None, show_about=False) -> dict:
    stanza = best_stanza(query, json.loads(props["stanzas_json"]))
    row = {"book": props["book"], "number": props["number"], "title": props["title"], "section": props["section"],
           "topics": list(props.get("topics") or []), "snippet": stanza["text"] if stanza else ""}
    if stanza:      # a hymn without stanzas (a piano piece) has no stanza key
        row["stanza"] = {k: v for k, v in stanza.items() if k != "text"}
    if show_about and props.get("about"):
        row["about"] = best_stanza(query, [{"text": p} for p in props["about"].split("\n")])["text"]
    if relevance is not None:
        row["relevance"] = relevance
    if score_type is not None:
        row["score_type"] = score_type
    return row


def search(client, query: str, *, book=None, topic=None, section=None, alpha=None, limit=5, offset=0,
           query_properties=None, sort_by=None) -> str:
    weaviate_filter = _filters(book, topic, section)
    if isinstance(weaviate_filter, str):
        return weaviate_filter
    alpha = max(0.0, min(1.0, DEFAULT_ALPHA if alpha is None else alpha))
    limit = max(1, min(limit, 20))
    offset = max(0, offset)
    col = client.collections.use(WEAVIATE_HYMNS_COLLECTION)
    total = None
    try:
        total = int(col.aggregate.over_all(filters=weaviate_filter, total_count=True).total_count)
    except Exception:  # noqa: BLE001 - best-effort, as for the other collections
        pass

    if not query.strip():
        if sort_by is not None:
            return "sort_by is not supported for the 'hymns' collection (hymns are listed in book order)."
        if weaviate_filter is None:
            return "Provide a query, or at least one filter (book, topic, section)."
        result = col.query.fetch_objects(filters=weaviate_filter, limit=limit, offset=offset,
                                         sort=Sort.by_property("sort", ascending=True))
        if not result.objects:
            return "No results found."
        results = [_format(o.properties, "") for o in result.objects]
        return _envelope("browse_filtered", results, total, offset)

    query_vector, search_mode = None, "keyword"
    if alpha != 0.0:
        try:
            query_vector = get_embedding_function(url=resolve_embedding_url(), task="query")([query])[0]
            search_mode = "vector" if alpha == 1.0 else "hybrid"
        except Exception as e:  # noqa: BLE001
            logger.warning("Embedding server unavailable for hymn search (falling back to bm25): %s", e)
            alpha, search_mode = 0.0, "keyword_only_embedding_unavailable"
    window = dict(limit=offset + limit + REORDER_WINDOW, filters=weaviate_filter)
    keyword = dict(query_properties=query_properties or DEFAULT_QUERY_PROPERTIES)
    show_about = "about" in (query_properties or [])
    if alpha == 1.0:
        result = col.query.near_vector(near_vector=query_vector, target_vector="default",
                                       return_metadata=MetadataQuery(certainty=True), **window)
        score = ("vector_certainty", lambda m: m.certainty)
    elif alpha == 0.0:
        result = col.query.bm25(query=query, return_metadata=MetadataQuery(score=True), **window, **keyword)
        score = ("bm25", lambda m: m.score)
    else:
        result = col.query.hybrid(query=query, vector=query_vector, alpha=alpha, target_vector="default",
                                  return_metadata=MetadataQuery(score=True), **window, **keyword)
        score = ("hybrid_fusion", lambda m: m.score)
    objects = page(result.objects, offset, limit)
    if not objects:
        return "No results found."
    results = [_format(o.properties, query, relevance=score[1](o.metadata), score_type=score[0],
                       show_about=show_about) for o in objects]
    return _envelope(search_mode, results, total, offset)


def _envelope(search_mode: str, results: list, total, offset: int) -> str:
    has_more = bool(total is not None and (offset + len(results)) < total)
    return json.dumps({"search_mode": search_mode, "results": results, "total": total, "has_more": has_more},
                      ensure_ascii=False, indent=2)
