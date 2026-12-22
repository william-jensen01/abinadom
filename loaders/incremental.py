"""
Incremental loading of a Weaviate collection that holds one object per record of a built database.

Vectors are computed here (embed_fn, the document-task embedder) and passed explicitly. UUIDs are deterministic, so a
reload replaces an object instead of adding one. Each object carries a content_hash of what it holds: a reload embeds
only records whose hash changed, and deletes the objects of records the database no longer has. What could not be
stored or deleted is listed in `failures`: the pipeline scripts fail the run on any. After a load,
wait_until_searchable waits until keyword search, over the properties an ordinary search of the collection matches,
ranks the stored objects where their own score puts them.

A collection subclasses IncrementalLoader and sets NAME, PROPERTIES, LABEL, PROBE_PROPERTIES and SEARCH_PROPERTIES, and
defines uuid(row), prepare(row) and probe_query(props). prepare's properties include content_hash (content_hash() of
the text and the other properties) and doc_id_str (a readable id, named in failures).
"""
import hashlib
import json
import time
from typing import Callable

import weaviate
from weaviate.classes.config import Configure, Property
from weaviate.classes.data import DataObject
from weaviate.classes.query import Filter, MetadataQuery


def content_hash(text: str, props: dict) -> str:
    """sha256 of the embedded text and the object's other properties."""
    return hashlib.sha256(json.dumps([text, props], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


class IncrementalLoader:
    NAME: str                         # the collection
    PROPERTIES: list[Property]        # its schema; one an existing collection lacks is added
    LABEL: str                        # what the objects are, plural, in messages ("hymns")
    PROBE_PROPERTIES: list[str]       # the properties probe_query reads
    SEARCH_PROPERTIES: list[str] | None   # what the collection's search tool matches by default; None: all searchable

    def __init__(self, client: weaviate.WeaviateClient, embed_fn: Callable[[list[str]], list[list[float]]],
                 batch_size: int = 100) -> None:
        self._client, self.embed_fn, self.batch_size = client, embed_fn, batch_size
        self.failures: list[str] = []     # "<doc_id_str>: <why>" per object not stored, or stale and not deleted
        self.written: list[str] = []      # uuids the last load() stored
        self.kept: list[str] = []         # uuids the collection holds after the last load()
        if not client.collections.exists(self.NAME):
            client.collections.create(name=self.NAME, vector_config=Configure.Vectors.self_provided(),
                                      properties=self.PROPERTIES)
        self._col = client.collections.use(self.NAME)
        existing = {p.name for p in self._col.config.get().properties}
        for prop in self.PROPERTIES:
            if prop.name not in existing:       # the collection was created before this property was added
                self._col.config.add_property(prop)

    def uuid(self, row: dict) -> str:
        """The record's object uuid (deterministic)."""
        raise NotImplementedError

    def prepare(self, row: dict) -> tuple[str, dict]:
        """(text to embed, object properties with content_hash and doc_id_str) for one record."""
        raise NotImplementedError

    def probe_query(self, props: dict) -> str:
        """The keyword query unsearchable() looks an object up by, from its PROBE_PROPERTIES."""
        raise NotImplementedError

    def load(self, rows: list[dict], force: bool = False, scope: tuple[str, set] | None = None) -> dict:
        """Make the collection hold exactly `rows`: embed and upsert the new or changed ones (every one with
        `force`), delete the others. With scope (property, values), `rows` are only the records whose property is
        one of values (a partial load): stored objects with another value are left alone, never deleted. Returns
        counts {loaded, unchanged, deleted}; see `failures` for what went wrong."""
        prop = scope[0] if scope else None
        stored = {str(o.uuid): o.properties.get("content_hash")
                  for o in self._col.iterator(return_properties=["content_hash", *([prop] if prop else [])])
                  if prop is None or o.properties.get(prop) in scope[1]}
        wanted, pending = set(), []
        for row in rows:
            text, props = self.prepare(row)
            uuid = self.uuid(row)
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
        left = self._delete(stale)
        self.failures += left
        return {"loaded": len(pending), "unchanged": len(rows) - len(pending), "deleted": len(stale) - len(left)}

    def _delete(self, uuids: list[str]) -> list[str]:
        """Delete these objects; returns those still there afterwards, as failures. A delete_many request deletes at
        most QUERY_MAXIMUM_RESULTS objects (10,000 by default) and does not say that more matched: small requests, and
        a look at what is left."""
        left = []
        for start in range(0, len(uuids), self.batch_size):
            chunk = Filter.by_id().contains_any(uuids[start:start + self.batch_size])
            why = "still stored"
            try:
                self._col.data.delete_many(where=chunk)
            except Exception as e:  # noqa: BLE001 - recorded, if it left anything; the pipeline fails the run
                why = str(e)
            left += [f"{o.properties['doc_id_str']}: not in the database any more, but not deleted: {why}" for o in
                     self._col.query.fetch_objects(filters=chunk, limit=self.batch_size,
                                                   return_properties=["doc_id_str"]).objects]
        return left

    def unsearchable(self, uuids: list[str], limit: int = 10, stop_after: int = 3) -> list[str]:
        """doc_id_str of objects among `uuids` (up to stop_after of them) that keyword search does not yet rank where
        their own score puts them, searching SEARCH_PROPERTIES: a property ordinary searches leave out must not decide
        whether the load succeeded. Each object is searched for by its probe_query: its score with the search filtered
        to it alone is right at once, but Weaviate's unfiltered top-k search can miss an object until the shard writes
        it out from memory, about a minute after the last write. The object passes when the unfiltered top `limit`
        hold it, or hold `limit` others scoring at least as much. An object not stored at all is named by its uuid."""
        missing = []
        for uuid in uuids:
            obj = self._col.query.fetch_object_by_id(uuid, return_properties=[*self.PROBE_PROPERTIES, "doc_id_str"])
            if obj is None:
                missing.append(uuid)
            else:
                p = obj.properties
                query = self.probe_query(p)
                own = self._col.query.bm25(query=query, query_properties=self.SEARCH_PROPERTIES,
                                           filters=Filter.by_id().equal(uuid), limit=1,
                                           return_metadata=MetadataQuery(score=True)).objects
                top = self._col.query.bm25(query=query, query_properties=self.SEARCH_PROPERTIES, limit=limit,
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
                raise TimeoutError(f"keyword search still misses stored {self.LABEL} after {timeout:.0f}s "
                                   f"(e.g. {', '.join(missing)})")
            time.sleep(interval)

    def close(self) -> None:
        self._client.close()
