import hashlib
import os
import sqlite3
import threading
from array import array
from concurrent.futures import ThreadPoolExecutor

import requests
from requests.adapters import HTTPAdapter

# nomic-embed-text was trained with task prefixes; documents and queries must
# carry the matching prefix or retrieval quality degrades.
TASK_PREFIXES = {
    "document": "search_document: ",
    "query": "search_query: ",
}

# Requests in flight at once, across every thread using one embedder. llama-server already spreads one
# request's inputs over its slots; a second request in flight only covers the gap between replies (round
# trip, reply transfer, the request's underfilled tail). Measured on the production server: 1 -> 138 texts/s,
# 2 -> 197, 16 -> 196. More only queues texts ahead of live search queries on the same server.
DEFAULT_CONCURRENCY = int(os.environ.get("EMBEDDING_CONCURRENCY", "2"))


class LlamaCppEmbedder:
    """
    HTTP-based embedder that calls llama-server's OpenAI-compatible /v1/embeddings endpoint.

    Accepts a list of strings and returns a list of float vectors, one per input,
    in input order. Texts are sent in sub-batches of `batch_size` per request, up to
    `concurrency` requests at once; the cap holds across all threads calling the
    same embedder, so callers can embed from many threads without overrunning the
    server. The task prefix is applied only to the text sent for embedding — callers
    keep (and store) the original text.
    """

    def __init__(
        self,
        base_url: str,
        task: str = "document",
        model: str = "nomic-embed-text",
        batch_size: int = 64,
        timeout: float = 60.0,
        concurrency: int = DEFAULT_CONCURRENCY,
    ) -> None:
        if task not in TASK_PREFIXES:
            raise ValueError(f"Unknown task: {task!r}. Must be one of: {list(TASK_PREFIXES)}")
        self.base_url = base_url.rstrip("/")
        self.task = task
        self.prefix = TASK_PREFIXES[task]
        self.model = model
        self.batch_size = batch_size
        self.timeout = timeout
        self.concurrency = max(1, concurrency)
        self._session = requests.Session()
        adapter = HTTPAdapter(pool_connections=1, pool_maxsize=self.concurrency)
        self._session.mount("http://", adapter)
        self._session.mount("https://", adapter)
        self._slots = threading.BoundedSemaphore(self.concurrency)
        self._pool: ThreadPoolExecutor | None = None
        self._pool_lock = threading.Lock()

    def _post(self, chunk: list[str]) -> list[list[float]]:
        with self._slots:
            response = self._session.post(
                f"{self.base_url}/v1/embeddings",
                json={"model": self.model, "input": [self.prefix + t for t in chunk]},
                timeout=self.timeout,
            )
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda item: item["index"])
        if len(data) != len(chunk):
            raise ValueError(
                f"Embedding server returned {len(data)} vectors for {len(chunk)} inputs"
            )
        return [item["embedding"] for item in data]

    def __call__(self, texts: list[str]) -> list[list[float]]:
        """
        Embed texts via llama-server /v1/embeddings.

        Args:
            texts: List of strings to embed.

        Returns:
            List of float vectors, one per input text, same order.

        Raises:
            requests.HTTPError: On a non-2xx response (llama-server returns 400/500
                when an input exceeds its physical batch size, -ub).
            ValueError: If the server returns a different number of vectors than inputs.
        """
        chunks = [texts[i : i + self.batch_size] for i in range(0, len(texts), self.batch_size)]
        if len(chunks) <= 1 or self.concurrency == 1:
            results = [self._post(chunk) for chunk in chunks]
        else:
            with self._pool_lock:
                if self._pool is None:
                    self._pool = ThreadPoolExecutor(self.concurrency, thread_name_prefix="embed")
            results = list(self._pool.map(self._post, chunks))
        return [vec for chunk_vectors in results for vec in chunk_vectors]

    def model_id(self) -> str:
        """The model the server actually runs (its GGUF path), falling back to `model` when it doesn't say."""
        try:
            response = self._session.get(f"{self.base_url}/v1/models", timeout=self.timeout)
            response.raise_for_status()
            body = response.json()
            entries = body.get("data") or body.get("models") or []
            return entries[0].get("id") or entries[0].get("model") or self.model
        except (requests.RequestException, ValueError, LookupError, AttributeError):
            return self.model


def cache_key(model_id: str, prefix: str, text: str) -> bytes:
    """Embedding cache key: sha256 of the model id, the task prefix and the text."""
    return hashlib.sha256(f"{model_id}\0{prefix}{text}".encode("utf-8")).digest()


def vector_from_blob(blob: bytes) -> list[float]:
    """A cached float32 vector as the list of floats Weaviate takes."""
    return array("f", blob).tolist()


class EmbeddingCache:
    """
    The embedding cache file: key (cache_key) -> float32 vector bytes, in SQLite (WAL).

    One writer (the loading process) and any number of readers (readonly=True, e.g. extraction
    worker processes looking vectors up before a talk reaches the loader). Thread-safe.
    """

    def __init__(self, path: str, readonly: bool = False) -> None:
        self.path = path
        self._lock = threading.Lock()
        if readonly:
            self._conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
            return
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("CREATE TABLE IF NOT EXISTS vectors (key BLOB PRIMARY KEY, vector BLOB NOT NULL) WITHOUT ROWID")

    def get_many(self, keys: list[bytes]) -> dict[bytes, bytes]:
        found: dict[bytes, bytes] = {}
        with self._lock:
            for start in range(0, len(keys), 500):
                part = keys[start : start + 500]
                found.update(self._conn.execute(
                    f"SELECT key, vector FROM vectors WHERE key IN ({','.join('?' * len(part))})", part
                ).fetchall())
        return found

    def put_many(self, items: list[tuple[bytes, bytes]]) -> None:
        if not items:
            return
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.executemany("INSERT OR REPLACE INTO vectors (key, vector) VALUES (?, ?)", items)
            self._conn.execute("COMMIT")

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class CacheLookup:
    """Read-only lookups in an embedding cache for one model and task, with no embedder: for worker processes."""

    def __init__(self, path: str, model_id: str, prefix: str) -> None:
        self.cache = EmbeddingCache(path, readonly=True)
        self.model_id = model_id
        self.prefix = prefix

    def __call__(self, texts: list[str]) -> list[bytes | None]:
        """The cached float32 vector bytes of each text, or None where there is none."""
        keys = [cache_key(self.model_id, self.prefix, t) for t in texts]
        found = self.cache.get_many(list(dict.fromkeys(keys)))
        return [found.get(k) for k in keys]


class CachedEmbedder:
    """
    Embedder wrapper that remembers every vector it has seen, keyed by content.

    The key is sha256(model id, task prefix, text), so a text embeds once per model, ever: a reload
    (run_pipeline.py --force, a new SCI release where most paragraphs are unchanged) only sends the
    server what is new. The model id comes from the server (its GGUF path), so a different model or
    quantization never reuses old vectors. Vectors are stored as float32, which is what the server
    computed and what Weaviate keeps, so a cached vector is the same vector.

    Thread-safe: callers may embed from many threads at once; misses go to the wrapped embedder
    concurrently, and texts repeated within one call are embedded once.
    """

    def __init__(self, inner: LlamaCppEmbedder, path: str, model_id: str | None = None) -> None:
        self.inner = inner
        self.path = path
        self.prefix = inner.prefix
        self._model_id = model_id
        self.cache = EmbeddingCache(path)
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @property
    def model_id(self) -> str:
        if self._model_id is None:
            self._model_id = self.inner.model_id()
        return self._model_id

    def key(self, text: str) -> bytes:
        return cache_key(self.model_id, self.prefix, text)

    def lookup(self) -> CacheLookup:
        """A read-only lookup on the same cache, model and task, to open in another process."""
        return CacheLookup(self.path, self.model_id, self.prefix)

    def count_hits(self, n: int) -> None:
        """Count n vectors a CacheLookup found for this embedder elsewhere (a worker process)."""
        with self._lock:
            self.hits += n

    def put_many(self, items: list[tuple[bytes, list[float]]]) -> None:
        self.cache.put_many([(key, array("f", vec).tobytes()) for key, vec in items])

    def __call__(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        keys = [self.key(t) for t in texts]
        found = {k: vector_from_blob(b) for k, b in self.cache.get_many(list(dict.fromkeys(keys))).items()}
        missing: dict[bytes, str] = {}
        for key, text in zip(keys, texts):
            if key not in found and key not in missing:
                missing[key] = text
        if missing:
            # float32 round trip, so a fresh vector is exactly what a later cache hit returns
            vectors = [array("f", v).tolist() for v in self.inner(list(missing.values()))]
            if len(vectors) != len(missing):
                raise ValueError(f"Embedding server returned {len(vectors)} vectors for {len(missing)} inputs")
            fresh = list(zip(missing.keys(), vectors))
            self.put_many(fresh)
            found.update(fresh)
        with self._lock:
            self.misses += len(missing)
            self.hits += len(texts) - len(missing)
        return [found[key] for key in keys]

    def close(self) -> None:
        self.cache.close()


def resolve_embedding_url() -> str:
    """
    Return the embedding server (llama-server) base URL.
    Override: Set EMBEDDING_URL env var (e.g. http://remote-host:8080).
    Default: http://localhost:8080
    """
    return os.environ.get("EMBEDDING_URL", "http://localhost:8080")


def resolve_embedding_cache_path() -> str | None:
    """
    Where loads keep their embedding cache: EMBEDDING_CACHE, else embedding_cache.db in the
    SQLite db directory (SCI_DB_DIR). EMBEDDING_CACHE=off (or 0, none, empty) turns it off.
    """
    value = os.environ.get("EMBEDDING_CACHE")
    if value is not None:
        return None if value.strip().lower() in ("", "0", "off", "none", "false") else value
    from db import DB_DIR
    return os.path.join(DB_DIR, "embedding_cache.db")


def cache_summary(embed_fn) -> str | None:
    """'N reused, M embedded (path)' for a CachedEmbedder, for a load's summary; None for any other embedder."""
    if not isinstance(embed_fn, CachedEmbedder):
        return None
    return f"{embed_fn.hits} reused, {embed_fn.misses} embedded ({embed_fn.path})"


def add_cache_flag(parser) -> None:
    """The loaders' --no-embed-cache flag (argparse)."""
    parser.add_argument(
        "--no-embed-cache", action="store_true",
        help="embed every text again instead of reusing vectors from the embedding cache "
             "(EMBEDDING_CACHE, default <db dir>/embedding_cache.db)",
    )


def document_embedder(args) -> "LlamaCppEmbedder | CachedEmbedder":
    """The document embedder a loader script uses, honouring --no-embed-cache."""
    return get_embedding_function(task="document", cache_path=None if args.no_embed_cache else DEFAULT_CACHE)


# get_embedding_function's cache_path default: the embedding cache for document embedders, none for queries.
DEFAULT_CACHE = "default"


def get_embedding_function(
    url: str | None = None, task: str = "document", cache_path: str | None = DEFAULT_CACHE
) -> LlamaCppEmbedder | CachedEmbedder:
    """
    Return an embedder for nomic-embed-text.

    Document embedders (loading) go through the embedding cache, so no loader embeds a text twice; query
    embedders (search) never do, since a query is embedded once and its vector is not kept.

    url:        Optional base URL override. Defaults to resolve_embedding_url().
    task:       "document" for indexing, "query" for search queries.
    cache_path: The cache a document embedder uses. Default: resolve_embedding_cache_path() (EMBEDDING_CACHE,
                else <db dir>/embedding_cache.db; EMBEDDING_CACHE=off turns it off). None: no cache.
    """
    base_url = url or resolve_embedding_url()
    embedder = LlamaCppEmbedder(base_url=base_url, task=task)
    if cache_path == DEFAULT_CACHE:
        cache_path = resolve_embedding_cache_path() if task == "document" else None
    return CachedEmbedder(embedder, cache_path) if cache_path else embedder
