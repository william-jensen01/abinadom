"""
Weaviate loader — production collection names, client injection.

Creates 4 Weaviate collections with fully typed property schemas and batch-loads
talk bundles using pre-computed embedding vectors.

Key implementation notes:
- Collection names come from WEAVIATE_COLLECTION_NAMES in config/pipeline_config.py
- Vectorizer is disabled (pre-computed vectors passed explicitly)
- UUIDs are derived deterministically from doc_id strings via generate_uuid5()
- Client must be closed via close() to release gRPC connections
"""
import logging
import sys
import threading
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Callable

sys.path.append(str(Path(__file__).parent.parent))

import weaviate
import weaviate.classes as wvc
from weaviate.classes.config import DataType, Property, Tokenization
from weaviate.classes.data import DataObject
from weaviate.classes.query import Filter
from weaviate.util import generate_uuid5
from loaders import BaseLoader
from typing import Any

from config.embedding import vector_from_blob
from loaders.shared_transforms import PreparedTalk, TalkBundle, prepare_talk
from config.pipeline_config import WEAVIATE_COLLECTION_NAMES

logger = logging.getLogger(__name__)


class WeaviateLoader(BaseLoader):
    """
    Weaviate loader.

    Creates 4 Weaviate collections with fully typed schemas and batch-inserts records
    using pre-computed embedding vectors. Schema creation is idempotent.

    Usage:
        client = get_weaviate_client()
        with WeaviateLoader(client=client, embed_fn=my_embed) as loader:
            loader.load(talk_bundle)
    """

    def __init__(
        self,
        client: weaviate.WeaviateClient,
        embed_fn: Callable[[list[str]], list[list[float]]],
        batch_size: int = 1000,
        buffered: bool = False,
        query_embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
        writers: int = 2,
    ) -> None:
        super().__init__(embed_fn, batch_size, query_embed_fn)
        self._client = client
        self._buffered = buffered
        self._buffers: dict[str, list[DataObject]] = {
            key: [] for key in WEAVIATE_COLLECTION_NAMES
        }
        self._buffer_talk_count: int = 0
        self._insert_failures: dict[int, str] = {}
        self.pointer_stats: Counter = Counter()
        # load() may be called from many threads; the lock guards the buffers, the
        # failure map and pointer_stats. Buffered flushes run on `writers` background
        # threads so inserts overlap embedding; at most `writers` more are queued
        # (back-pressure on load()) and flush() waits for all of them.
        self._lock = threading.RLock()
        self._writers = max(1, writers)
        self._writer: ThreadPoolExecutor | None = None
        self._pending: set[Future] = set()
        self._queue_slots = threading.BoundedSemaphore(self._writers * 2)
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        """Create Weaviate collections if they don't exist (idempotent).

        An existing collection gets any property it is missing, with that property's
        index settings, so a collection made by an older version takes the new
        properties without being dropped. Its objects only get values for them when
        they are written again: run_pipeline.py --force.
        """
        props_map = {
            "talks": self._talk_properties(),
            "paragraphs": self._paragraph_properties(),
            "citations": self._citation_properties(),
            "footnotes": self._footnote_properties(),
        }
        for key, name in WEAVIATE_COLLECTION_NAMES.items():
            if not self._client.collections.exists(name):
                self._client.collections.create(
                    name=name,
                    vector_config=wvc.config.Configure.Vectors.self_provided(),
                    properties=props_map[key],
                )
                continue
            col = self._client.collections.use(name)
            existing = {p.name for p in col.config.get().properties}
            for prop in props_map[key]:
                if prop.name not in existing:
                    col.config.add_property(prop)
                    logger.warning("Weaviate: added property %s.%s; reload with --force to fill it", name, prop.name)

    def _talk_properties(self) -> list:
        """Property schema for talks collection — covers all TalkMetadata fields."""
        return [
            Property(name="talk_id", data_type=DataType.INT),
            Property(name="speaker_id", data_type=DataType.INT),
            Property(name="conference_id", data_type=DataType.INT),
            Property(name="title", data_type=DataType.TEXT),
            Property(name="speaker_name", data_type=DataType.TEXT),
            Property(name="conference_year", data_type=DataType.INT),
            Property(name="conference_month", data_type=DataType.TEXT),
            Property(name="conference_description", data_type=DataType.TEXT),
            Property(name="talk_date", data_type=DataType.TEXT),
            Property(name="session_id", data_type=DataType.INT),
            Property(name="session_description", data_type=DataType.TEXT),
            Property(name="session_abbr", data_type=DataType.TEXT),
            Property(name="session_date", data_type=DataType.TEXT),
            Property(name="session_sequence", data_type=DataType.INT),
            Property(name="talk_sequence", data_type=DataType.INT),
            Property(name="url", data_type=DataType.TEXT),
            Property(name="uri_l", data_type=DataType.TEXT),
            Property(name="uri_gc", data_type=DataType.TEXT),
            Property(name="data_aid", data_type=DataType.TEXT),
            Property(name="audio_url", data_type=DataType.TEXT),
            Property(name="video_low_url", data_type=DataType.TEXT),
            Property(name="video_med_url", data_type=DataType.TEXT),
            Property(name="video_high_url", data_type=DataType.TEXT),
            Property(name="corpus", data_type=DataType.TEXT),
            Property(name="speaker_role_id", data_type=DataType.INT),
            Property(name="kicker", data_type=DataType.TEXT),
            Property(name="talk_preview", data_type=DataType.TEXT),
            Property(name="topics", data_type=DataType.TEXT_ARRAY),
            Property(name="title_generated", data_type=DataType.BOOL),
            Property(name="preview_generated", data_type=DataType.BOOL),
            Property(name="kicker_generated", data_type=DataType.BOOL),
            Property(name="topics_generated", data_type=DataType.BOOL),
            Property(
                name="content_type",
                data_type=DataType.TEXT,
                tokenization=Tokenization.FIELD,
                index_filterable=True,
                index_searchable=False,
            ),
            Property(name="likely_questions", data_type=DataType.TEXT_ARRAY),
            Property(name="stories", data_type=DataType.TEXT_ARRAY),
            Property(name="search_terms", data_type=DataType.TEXT_ARRAY),
            Property(name="story_paragraphs", data_type=DataType.INT_ARRAY, index_filterable=False),
            *[
                Property(name=name, data_type=DataType.TEXT, index_filterable=False, index_searchable=False)
                for name in ("church_title", "church_preview", "church_kicker",
                             "generated_title", "generated_preview", "generated_kicker")
            ],
            *[
                Property(name=name, data_type=DataType.TEXT_ARRAY, index_filterable=False, index_searchable=False)
                for name in ("church_topics", "generated_topics")
            ],
            Property(name="start_page_num", data_type=DataType.INT),
            Property(name="end_page_num", data_type=DataType.INT),
            Property(name="extraction_timestamp", data_type=DataType.TEXT),
            Property(name="extraction_version", data_type=DataType.TEXT),
            Property(name="annotations", data_type=DataType.TEXT),
            Property(name="doc_id_str", data_type=DataType.TEXT),
        ]

    def _paragraph_properties(self) -> list:
        """Property schema for paragraphs collection — covers all ParagraphData fields."""
        return [
            Property(name="paragraph_id", data_type=DataType.INT),
            Property(name="talk_id", data_type=DataType.INT),
            Property(name="paragraph_number", data_type=DataType.INT),
            Property(name="text", data_type=DataType.TEXT),
            Property(name="text_raw", data_type=DataType.TEXT),
            Property(name="word_count", data_type=DataType.INT),
            Property(name="source_type", data_type=DataType.TEXT),
            Property(name="list_header", data_type=DataType.TEXT),
            Property(name="list_item_index", data_type=DataType.INT),
            Property(name="position_in_item", data_type=DataType.INT),
            Property(name="has_scripture_citation", data_type=DataType.BOOL),
            Property(name="has_footnote", data_type=DataType.BOOL),
            Property(name="citation_count", data_type=DataType.INT),
            Property(name="footnote_count", data_type=DataType.INT),
            Property(name="speaker_name", data_type=DataType.TEXT),
            Property(name="title", data_type=DataType.TEXT),
            Property(name="conference_year", data_type=DataType.INT),
            Property(name="conference_month", data_type=DataType.TEXT),
            Property(name="title_generated", data_type=DataType.BOOL),
            Property(name="stories", data_type=DataType.TEXT_ARRAY),
            Property(name="likely_questions", data_type=DataType.TEXT_ARRAY),
            Property(name="doc_id_str", data_type=DataType.TEXT),
        ]

    def _citation_properties(self) -> list:
        """Property schema for citations collection — covers all CitationData fields."""
        return [
            Property(name="citation_id", data_type=DataType.INT),
            Property(name="talk_id", data_type=DataType.INT),
            Property(name="paragraph_id", data_type=DataType.INT),
            Property(name="paragraph_number", data_type=DataType.INT),
            Property(name="citation_text_raw", data_type=DataType.TEXT),
            Property(name="char_position", data_type=DataType.INT),
            Property(name="char_end_position", data_type=DataType.INT),
            Property(name="scripture_ref", data_type=DataType.TEXT),
            Property(name="book", data_type=DataType.TEXT),
            Property(name="book_abbr", data_type=DataType.TEXT),
            Property(name="book_id", data_type=DataType.INT),
            Property(name="chapter", data_type=DataType.INT),
            Property(name="verses", data_type=DataType.TEXT),
            Property(name="verse_start", data_type=DataType.INT),
            Property(name="verse_end", data_type=DataType.INT),
            Property(name="verse_list", data_type=DataType.INT_ARRAY),
            Property(name="is_jst", data_type=DataType.BOOL),
            Property(name="citation_location", data_type=DataType.TEXT),
            Property(name="parse_success", data_type=DataType.BOOL),
            Property(name="parse_source", data_type=DataType.TEXT),
            Property(name="parse_pattern", data_type=DataType.TEXT),
            Property(name="parse_confidence", data_type=DataType.NUMBER),
            Property(name="context_before", data_type=DataType.TEXT),
            Property(name="context_after", data_type=DataType.TEXT),
            Property(name="context_window", data_type=DataType.TEXT),
            Property(name="doc_id_str", data_type=DataType.TEXT),
        ]

    def _footnote_properties(self) -> list:
        """Property schema for footnotes collection — covers all FootnoteData fields."""
        return [
            Property(name="footnote_id", data_type=DataType.INT),
            Property(name="talk_id", data_type=DataType.INT),
            Property(name="paragraph_id", data_type=DataType.INT),
            Property(name="paragraph_number", data_type=DataType.INT),
            Property(name="footnote_number", data_type=DataType.INT),
            Property(name="footnote_text_raw", data_type=DataType.TEXT),
            Property(name="char_position", data_type=DataType.INT),
            Property(name="context_before", data_type=DataType.TEXT),
            Property(name="context_after", data_type=DataType.TEXT),
            Property(name="context_window", data_type=DataType.TEXT),
            Property(name="parse_success", data_type=DataType.BOOL),
            Property(name="doc_id_str", data_type=DataType.TEXT),
        ]

    def load(self, bundle: TalkBundle) -> None:
        """
        Load a single talk bundle into Weaviate across all 4 collections.

        Builds (doc, meta, id, vector) tuples via prepare_talk() and appends
        DataObjects to per-collection buffers (load_prepared). In buffered mode,
        buffers go to a background writer when any reaches batch_size; in
        unbuffered mode (default) each call writes immediately, matching
        per-talk inserts. Thread-safe.
        """
        self.load_prepared(prepare_talk(bundle))

    def load_prepared(self, prepared: PreparedTalk) -> None:
        """
        Load a talk prepared by prepare_talk() (possibly in another process): embed the records that
        have no vector yet, in one embed_fn call, and buffer them like load(). Thread-safe.

        Raises ValueError if embed_fn returns a different number of vectors than records it was given.
        """
        records = prepared.records
        stats = prepared.pointer_stats
        todo = [(key, i) for key, rows in records.items() for i, row in enumerate(rows) if row[3] is None]
        fresh: dict = {}
        if todo and self.embed_fn is not None:
            vectors = self.embed_fn([records[key][i][0] for key, i in todo])
            if len(vectors) != len(todo):
                raise ValueError(
                    f"embed_fn returned {len(vectors)} vectors for {len(todo)} records (talk_id={prepared.talk_id})"
                )
            fresh = dict(zip(todo, vectors))
        cached = sum(len(rows) for rows in records.values()) - len(todo)
        if cached and hasattr(self.embed_fn, "count_hits"):
            self.embed_fn.count_hits(cached)

        def vector(key: str, i: int, value: Any) -> Any:
            if isinstance(value, (bytes, bytearray)):
                return vector_from_blob(value)
            return fresh.get((key, i), value)

        objects_by_key = {
            key: [
                DataObject(
                    properties={**meta, "doc_id_str": doc_id},
                    uuid=generate_uuid5(doc_id),
                    vector={"default": vector(key, i, vec)},
                )
                for i, (doc, meta, doc_id, vec) in enumerate(records.get(key, []))
            ]
            for key in WEAVIATE_COLLECTION_NAMES
        }

        with self._lock:
            self.pointer_stats.update(stats)
            any_buffered = False
            for key, objects in objects_by_key.items():
                if objects:
                    self._buffers[key].extend(objects)
                    any_buffered = True
            if any_buffered:
                self._buffer_talk_count += 1
            if not self._buffered:
                self._write(self._take_buffers())
                return
            full = any(len(buf) >= self.batch_size for buf in self._buffers.values())
            batch = self._take_buffers() if full else None
        if batch is not None:
            self._submit(batch)

    def _flush_if_needed(self) -> None:
        """Flush buffers if any collection buffer has reached batch_size."""
        with self._lock:
            full = any(len(buf) >= self.batch_size for buf in self._buffers.values())
            batch = self._take_buffers() if full else None
        if batch is not None:
            self._submit(batch)

    def _take_buffers(self) -> dict[str, list[DataObject]] | None:
        """Swap out the buffers (caller holds the lock). None when they are empty."""
        if not any(self._buffers.values()):
            return None
        batch = self._buffers
        logger.info(
            "Flushing %d buffered objects (%d talks) to Weaviate",
            sum(len(buf) for buf in batch.values()),
            self._buffer_talk_count,
        )
        self._buffers = {key: [] for key in WEAVIATE_COLLECTION_NAMES}
        self._buffer_talk_count = 0
        return batch

    def _submit(self, batch: dict[str, list[DataObject]] | None) -> None:
        """Write batch on a background writer; blocks while the writers are saturated."""
        if batch is None:
            return
        self._queue_slots.acquire()
        with self._lock:
            if self._writer is None:
                self._writer = ThreadPoolExecutor(self._writers, thread_name_prefix="weaviate-write")
            future = self._writer.submit(self._write, batch)
            self._pending.add(future)

        def done(f: Future) -> None:
            with self._lock:
                self._pending.discard(f)
            self._queue_slots.release()

        future.add_done_callback(done)

    def flush(self) -> None:
        """Flush all buffered objects to Weaviate and wait for every write in progress.

        Write order (paragraphs, citations, footnotes, talks) is a crash-safety
        measure: talk_exists() checks only the talks collection, so writing talks
        last guarantees a mid-flush crash leaves the talk looking un-processed,
        triggering safe reprocessing on resume (inserts are idempotent via
        deterministic UUIDs). A talk's objects always go out in the same write.

        The same rule covers insert errors: if any of a talk's paragraph,
        citation or footnote objects fail, that talk's talk object is withheld
        so the talk still looks un-processed. Failed talks are collected for
        pop_insert_failures(). Buffers are always cleared, even on error, to
        avoid infinite retry loops.
        """
        with self._lock:
            batch = self._take_buffers()
        self._submit(batch)
        while True:
            with self._lock:
                pending = list(self._pending)
            if not pending:
                break
            for future in pending:
                future.result()

    def _write(self, batch: dict[str, list[DataObject]] | None) -> None:
        """Insert one swapped-out set of buffers: dependents first, talks last."""
        if batch is None:
            return
        failed: dict[int, str] = {}
        for key in ["paragraphs", "citations", "footnotes", "talks"]:
            objects = batch[key]
            if key == "talks":
                objects = [o for o in objects if o.properties.get("talk_id") not in failed]
            if not objects:
                continue
            self._insert(key, objects, failed)
        if failed:
            with self._lock:
                for talk_id, error in failed.items():
                    self._insert_failures.setdefault(talk_id, error)

    def _insert(self, key: str, objects: list[DataObject], failed: dict[int, str]) -> None:
        """insert_many one collection; record the talk_id of every object that failed."""
        class_name = WEAVIATE_COLLECTION_NAMES[key]
        col = self._client.collections.use(class_name)
        try:
            result = col.data.insert_many(objects)
        except Exception as e:
            logger.warning(
                "Weaviate insert_many error in %s (%d objects): %s",
                class_name,
                len(objects),
                e,
            )
            for obj in objects:
                failed.setdefault(obj.properties.get("talk_id"), f"weaviate {class_name}: {e}")
            return
        if result.has_errors:
            for obj_idx, err in result.errors.items():
                message = getattr(err, "message", err)
                logger.warning(
                    "Weaviate insert error in %s idx=%s: %s", class_name, obj_idx, message
                )
                talk_id = objects[obj_idx].properties.get("talk_id")
                failed.setdefault(talk_id, f"weaviate {class_name}: {message}")

    def pop_insert_failures(self) -> dict[int, str]:
        """Return {talk_id: error} for talks whose inserts failed since the last call."""
        with self._lock:
            failures, self._insert_failures = self._insert_failures, {}
        return failures

    def talk_exists(self, talk_id: int) -> bool:
        col = self._client.collections.use(WEAVIATE_COLLECTION_NAMES["talks"])
        obj = col.query.fetch_object_by_id(generate_uuid5(f"talk_{talk_id}"))
        return obj is not None

    def existing_talk_ids(self) -> set[int]:
        """Return the talk_id of every loaded talk, in one paged scan.

        Lets a resumed run skip loaded talks without one talk_exists() round
        trip per talk.
        """
        col = self._client.collections.use(WEAVIATE_COLLECTION_NAMES["talks"])
        return {
            obj.properties["talk_id"]
            for obj in col.iterator(return_properties=["talk_id"])
            if obj.properties.get("talk_id") is not None
        }

    def delete_talk(self, talk_id: int) -> None:
        """Delete every object for talk_id across all 4 collections.

        Used before a targeted reload so objects the new extraction no longer
        produces don't linger as orphans. The talk object goes first, so a crash
        mid-delete leaves the talk looking un-processed (see flush()).
        """
        delete_order = ["talks", "paragraphs", "citations", "footnotes"]
        for key in delete_order:
            col = self._client.collections.use(WEAVIATE_COLLECTION_NAMES[key])
            col.data.delete_many(where=Filter.by_property("talk_id").equal(talk_id))

    def query(
        self,
        collection: str,
        query_text: str,
        k: int,
        filter: dict | None = None,
    ) -> list[str]:
        """
        Query a Weaviate collection and return the top-k document IDs.

        Args:
            collection: snake_case key ("talks", "paragraphs", etc.) or the actual
                        collection name ("ConferenceTalks", etc.).
            query_text: Query string to embed and search.
            k:          Number of results to return.
            filter:     Optional filter dict (e.g. {"book": "John"}).
        """
        name_map = {
            **WEAVIATE_COLLECTION_NAMES,
            **{v: v for v in WEAVIATE_COLLECTION_NAMES.values()},
        }
        class_name = name_map.get(collection, collection)
        if class_name not in WEAVIATE_COLLECTION_NAMES.values():
            raise ValueError(
                f"Unknown collection: {collection!r}. "
                f"Must be one of: {list(WEAVIATE_COLLECTION_NAMES.keys())} or "
                f"{list(WEAVIATE_COLLECTION_NAMES.values())}"
            )
        col = self._client.collections.use(class_name)
        query_embedding = self.query_embed_fn([query_text])[0]

        from weaviate.classes.query import Filter

        kwargs: dict = {"near_vector": query_embedding, "limit": k, "target_vector": "default"}
        if filter is not None:
            conditions = [Filter.by_property(prop).equal(v) for prop, v in filter.items()]
            if len(conditions) == 1:
                kwargs["filters"] = conditions[0]
            else:
                combined = conditions[0]
                for cond in conditions[1:]:
                    combined = combined & cond
                kwargs["filters"] = combined

        result = col.query.near_vector(**kwargs)
        return [obj.properties.get("doc_id_str", str(obj.uuid)) for obj in result.objects]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def close(self) -> None:
        """Flush remaining buffers and close the Weaviate gRPC connection."""
        try:
            self.flush()
        finally:
            if self._writer is not None:
                self._writer.shutdown(wait=True)
            self._client.close()

    @staticmethod
    def reset(host: str, port: int, grpc_port: int = 50051) -> None:
        """Delete all Weaviate collections defined in WEAVIATE_COLLECTION_NAMES.

        Swallows NotFound — safe to call on a fresh stack.
        Caller must instantiate a new WeaviateLoader after this returns.
        """
        client = weaviate.connect_to_local(host=host, port=port, grpc_port=grpc_port)
        try:
            for name in WEAVIATE_COLLECTION_NAMES.values():
                try:
                    client.collections.delete(name)
                    logger.info("Weaviate: deleted collection %r", name)
                except Exception as e:
                    logger.debug("Weaviate: delete(%r) skipped: %s", name, e)
        finally:
            try:
                client.close()
            except Exception:
                pass
