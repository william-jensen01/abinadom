"""
Hymn loader: the Hymns collection in Weaviate, one object per hymn record (book, number).

Vectors are computed here (embed_fn, the document-task embedder) and passed explicitly. UUIDs are deterministic
(generate_uuid5 over "hymn_<book>_<number>"), so a reload replaces an object instead of adding one. Each object
carries a content_hash of what it holds: a reload embeds only records whose hash changed, and deletes the objects of
records hymns.db no longer has.

Searched (BM25 and hybrid): title, lyrics (every stanza) and topics (the tags). Notes, credits and the other
properties are not searchable. topic_runs and section_runs hold every run of consecutive lowercase words of each
tag and of the section, so a filter matches whole words in sequence, ignoring case.
"""
import hashlib
import json
import logging
import time
from typing import Callable

import weaviate
from weaviate.classes.config import Configure, DataType, Property, Tokenization
from weaviate.classes.data import DataObject
from weaviate.classes.query import Filter, MetadataQuery
from weaviate.util import generate_uuid5

from config.hymn_books import word_runs
from config.pipeline_config import WEAVIATE_HYMNS_COLLECTION as NAME
from loaders.shared_transforms import hymn_text

logger = logging.getLogger(__name__)


def _field(name: str, data_type=DataType.TEXT) -> Property:
    """Filterable as a whole value, never keyword-searched."""
    return Property(name=name, data_type=data_type, tokenization=Tokenization.FIELD, index_searchable=False)


PROPERTIES = [
    _field("book"), _field("number"), _field("slug"), _field("section"), _field("arrangement_of"),
    _field("topic_runs", DataType.TEXT_ARRAY), _field("section_runs", DataType.TEXT_ARRAY),
    _field("content_hash"), _field("doc_id_str"),
    Property(name="title", data_type=DataType.TEXT, tokenization=Tokenization.WORD),
    Property(name="lyrics", data_type=DataType.TEXT, tokenization=Tokenization.WORD),
    Property(name="topics", data_type=DataType.TEXT_ARRAY, tokenization=Tokenization.WORD),
    Property(name="stanzas_json", data_type=DataType.TEXT, index_searchable=False, index_filterable=False),
    Property(name="sort", data_type=DataType.INT),     # hymns.db order: book, then position in the book
]


def hymn_uuid(book: str, number: str) -> str:
    return str(generate_uuid5(f"hymn_{book}_{number}"))


def prepare_hymn(row: dict) -> tuple[str, dict]:
    """(text to embed, object properties) for one `hymn` row of hymns.db."""
    stanzas = json.loads(row["stanzas_json"])
    topics = json.loads(row["topics_json"])
    lyrics = "\n\n".join(s["text"] for s in stanzas)
    arrangement_of = (f"{row['arrangement_of_book']}/{row['arrangement_of_number']}"
                      if row.get("arrangement_of_book") else "")
    props = {
        "book": row["book_slug"], "number": row["number"], "slug": row["slug"], "title": row["title"],
        "section": row["section"] or "", "topics": topics, "lyrics": lyrics, "stanzas_json": row["stanzas_json"],
        "topic_runs": sorted({r for t in topics for r in word_runs(t)}), "section_runs": word_runs(row["section"]),
        "arrangement_of": arrangement_of, "sort": row["hymn_id"],
        "doc_id_str": f"hymn_{row['book_slug']}_{row['number']}",
    }
    text = hymn_text(row["title"], lyrics, topics)
    props["content_hash"] = hashlib.sha256(json.dumps([text, props], ensure_ascii=False, sort_keys=True)
                                           .encode("utf-8")).hexdigest()
    return text, props


class HymnLoader:
    def __init__(self, client: weaviate.WeaviateClient, embed_fn: Callable[[list[str]], list[list[float]]],
                 batch_size: int = 100) -> None:
        self._client, self.embed_fn, self.batch_size = client, embed_fn, batch_size
        self.failures: list[str] = []
        self.written: list[str] = []      # uuids the last load() stored
        self.kept: list[str] = []         # uuids the collection holds after the last load()
        if not client.collections.exists(NAME):
            client.collections.create(name=NAME, vector_config=Configure.Vectors.self_provided(),
                                      properties=PROPERTIES)
        self._col = client.collections.use(NAME)

    def load(self, rows: list[dict], force: bool = False) -> dict:
        """Make the collection hold exactly `rows`: embed and upsert the new or changed ones (every one with
        `force`), delete the others. Returns counts {loaded, unchanged, deleted}."""
        stored = {str(o.uuid): o.properties.get("content_hash")
                  for o in self._col.iterator(return_properties=["content_hash"])}
        wanted, pending = set(), []
        for row in rows:
            text, props = prepare_hymn(row)
            uuid = hymn_uuid(row["book_slug"], row["number"])
            wanted.add(uuid)
            if force or stored.get(uuid) != props["content_hash"]:
                pending.append((uuid, text, props))
        for start in range(0, len(pending), self.batch_size):
            chunk = pending[start:start + self.batch_size]
            vectors = self.embed_fn([text for _, text, _ in chunk])
            objects = [DataObject(properties=props, uuid=uuid, vector={"default": vec})
                       for (uuid, _, props), vec in zip(chunk, vectors)]
            try:
                errors = self._col.data.insert_many(objects).errors
            except Exception as e:  # noqa: BLE001 - recorded; the pipeline fails the run
                errors = {i: e for i in range(len(objects))}
            self.failures += [f"{objects[i].properties['doc_id_str']}: {getattr(err, 'message', err)}"
                              for i, err in errors.items()]
        failed = {f.split(":", 1)[0] for f in self.failures}
        self.written = [uuid for uuid, _, props in pending if props["doc_id_str"] not in failed]
        self.kept = sorted(wanted)
        stale = sorted(set(stored) - wanted)
        if stale:
            self._col.data.delete_many(where=Filter.by_id().contains_any(stale))
        return {"loaded": len(pending), "unchanged": len(rows) - len(pending), "deleted": len(stale)}

    def unsearchable(self, uuids: list[str], limit: int = 10, stop_after: int = 3) -> list[str]:
        """doc_id_str of objects among `uuids` (up to stop_after of them) that keyword search does not yet rank where
        their own score puts them. Each object is searched for by the first line of its lyrics (its title when it has
        none): its score with the search filtered to it alone is right at once, but Weaviate's unfiltered top-k
        search can miss an object until the shard writes it out from memory, about a minute after the last write.
        The object passes when the unfiltered top `limit` hold it, or hold `limit` others scoring at least as much."""
        missing = []
        for uuid in uuids:
            obj = self._col.query.fetch_object_by_id(uuid, return_properties=["title", "lyrics", "doc_id_str"])
            if obj is None:
                missing.append(uuid)
            else:
                p = obj.properties
                query = next((line for line in (p.get("lyrics") or "").split("\n") if line.strip()), p["title"])
                own = self._col.query.bm25(query=query, filters=Filter.by_id().equal(uuid), limit=1,
                                           return_metadata=MetadataQuery(score=True)).objects
                top = self._col.query.bm25(query=query, limit=limit,
                                           return_metadata=MetadataQuery(score=True)).objects
                if not own:
                    missing.append(p["doc_id_str"])
                elif not any(str(o.uuid) == uuid for o in top):
                    score = own[0].metadata.score
                    if len(top) < limit or top[-1].metadata.score < score - 1e-4 * max(1.0, score):
                        missing.append(p["doc_id_str"])
            if len(missing) >= stop_after:
                break
        return missing

    def wait_until_searchable(self, timeout: float = 600, interval: float = 2, sample: int = 100) -> float:
        """Wait until keyword search finds what the last load() stored, or when it stored nothing, what the
        collection holds (up to `sample` of the objects, spread evenly); returns the seconds waited. Raises
        TimeoutError naming objects still missed after `timeout`."""
        uuids = self.written or self.kept
        uuids = uuids[::max(1, -(-len(uuids) // sample))]
        start = time.monotonic()
        while True:
            missing = self.unsearchable(uuids)
            waited = time.monotonic() - start
            if not missing:
                return waited
            if waited >= timeout:
                raise TimeoutError(f"keyword search still misses stored hymns after {timeout:.0f}s "
                                   f"(e.g. {', '.join(missing)})")
            time.sleep(interval)

    def close(self) -> None:
        self._client.close()
