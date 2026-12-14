# -*- coding: utf-8 -*-
"""
Fill the embedding cache from vectors already in Weaviate, so the next talk load embeds only what changed.

run_pipeline.py keeps every vector it makes in the embedding cache (config/embedding.py CachedEmbedder),
keyed by the embedding model and the exact text embedded. A Weaviate loaded before the cache existed, or
by another machine, already holds those vectors: this reads the four talk collections (read only), rebuilds
each object's embedded text from its properties (shared_transforms.record_document) and files the stored
vector under it. Afterwards `run_pipeline.py --force` re-embeds only the texts that differ from what is
loaded.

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
from config.pipeline_config import WEAVIATE_COLLECTION_NAMES
from config.weaviate_client import get_weaviate_client
from loaders.shared_transforms import record_document

PROPERTIES = {
    "talks": ["title", "talk_preview", "kicker", "topics", "stories"],
    "paragraphs": ["text"],
    "citations": ["context_window", "citation_text_raw"],
    "footnotes": ["context_window", "footnote_text_raw"],
}


def seed(client, cache: CachedEmbedder, batch: int = 2000) -> dict[str, int]:
    """File every talk-collection object's vector in cache under its embedded text. Returns counts per key."""
    counts: dict[str, int] = {}
    for key, name in WEAVIATE_COLLECTION_NAMES.items():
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
    cache = CachedEmbedder(get_embedding_function(), path, model_id=args.model_id)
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
