# -*- coding: utf-8 -*-
"""
Fill the embedding cache from vectors already in Weaviate, so the next load embeds only what changed.

Every loader (run_pipeline.py, run_scripture_pipeline.py, run_hymns_pipeline.py,
run_teachings_pipeline.py) keeps the vectors it makes in
the embedding cache (config/embedding.py CachedEmbedder), keyed by the embedding model and the exact text
embedded. A Weaviate loaded before the cache existed, or by another machine, already holds those vectors: this
reads the talk, scripture, hymn and teachings collections (read only; a collection that isn't there is skipped), rebuilds
each object's embedded text from its properties (shared_transforms.record_document) and files the stored vector
under it. Afterwards a --force reload re-embeds only the texts that differ from what is loaded.

The vectors must come from the model the embedding server runs now; the cache key uses the server's model
id (EMBEDDING_URL /v1/models), or --model-id.

Usage:
    pipenv run python scripts/seed_embedding_cache.py               # Weaviate from WEAVIATE_HOST/PORT/GRPC_PORT
    pipenv run python scripts/seed_embedding_cache.py --cache PATH  # default: EMBEDDING_CACHE or <db dir>/embedding_cache.db
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.embedding import CachedEmbedder, get_embedding_function, resolve_embedding_cache_path
from config.pipeline_config import (
    WEAVIATE_COLLECTION_NAMES,
    WEAVIATE_HYMNS_COLLECTION,
    WEAVIATE_SCRIPTURE_COLLECTION_NAMES,
    WEAVIATE_TEACHINGS_COLLECTION,
)
from config.weaviate_client import get_weaviate_client
from loaders.shared_transforms import record_document

# record_document key -> the properties it rebuilds the embedded text from
PROPERTIES = {
    "talks": ["title", "talk_preview", "kicker", "topics", "stories"],
    "paragraphs": ["text"],
    "citations": ["context_window", "citation_text_raw"],
    "footnotes": ["context_window", "footnote_text_raw"],
    "verses": ["context_window"],
    "chapters": ["reference", "title", "intro", "summary"],
    "hymns": ["title", "lyrics", "topics"],
    "teachings": ["president", "title", "subsection", "text"],
}

# record_document key -> collection name
COLLECTIONS = {**WEAVIATE_COLLECTION_NAMES, **WEAVIATE_SCRIPTURE_COLLECTION_NAMES, "hymns": WEAVIATE_HYMNS_COLLECTION,
               "teachings": WEAVIATE_TEACHINGS_COLLECTION}


def seed(client, cache: CachedEmbedder, batch: int = 2000) -> dict[str, int]:
    """File every collection's vectors in cache under their embedded text. Returns counts per collection key."""
    counts: dict[str, int] = {}
    for key, name in COLLECTIONS.items():
        if not client.collections.exists(name):
            print(f"  {name}: not in this Weaviate, skipped")
            continue
        collection = client.collections.use(name)
        pending: list = []
        n = 0
        for obj in collection.iterator(include_vector=True, return_properties=PROPERTIES[key]):
            vector = (obj.vector or {}).get("default")
            text = record_document(key, obj.properties)
            if vector is None or text is None:
                continue
            pending.append((cache.key(text), vector))
            if len(pending) >= batch:
                cache.put_many(pending)
                n += len(pending)
                pending = []
        cache.put_many(pending)
        counts[key] = n + len(pending)
        print(f"  {name}: {counts[key]} vectors")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache", help="Cache file (default: EMBEDDING_CACHE or <db dir>/embedding_cache.db)")
    parser.add_argument("--model-id", help="Model id the vectors were made with (default: ask the embedding server)")
    args = parser.parse_args()

    path = args.cache or resolve_embedding_cache_path()
    if not path:
        sys.exit("The embedding cache is off (EMBEDDING_CACHE); pass --cache PATH.")
    cache = CachedEmbedder(get_embedding_function(cache=False), path, model_id=args.model_id)
    print(f"Seeding {path} for model {cache.model_id}")
    start = time.time()
    client = get_weaviate_client()
    try:
        counts = seed(client, cache)
    finally:
        client.close()
        cache.close()
    print(f"Done: {sum(counts.values())} vectors in {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
