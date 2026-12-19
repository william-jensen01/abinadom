#!/usr/bin/env python3
"""Load a built hymns.db into the Weaviate collection Hymns, one object per hymn record.

  --db PATH   the built hymns.db (default $SCI_DB_DIR/hymns.db, else db/hymns.db)
  --force     rewrite every record, changed or not; vectors come from the embedding cache unless the
              embedding model changed (a different model never reuses them) or --no-embed-cache is given
  --no-embed-cache
              embed every text again instead of reusing the embedding cache's vectors
  --wait-timeout SECONDS
              how long to wait for keyword search to find the stored objects (default 600)

Re-running updates in place: a record's object is re-embedded only when its content changed, and the objects of
records hymns.db no longer has (a song a list dropped) are deleted. Needs the embedder (EMBEDDING_URL) and Weaviate
(WEAVIATE_HOST/PORT/GRPC_PORT). Exits 1 when any object could not be stored or deleted.

After storing, it waits until keyword search finds what it stored (with nothing stored, it checks the collection): Weaviate's unfiltered keyword (BM25) search can
miss newly written objects until the shard writes them out from memory, about a minute after the last write. It
exits 3 if that has not happened within --wait-timeout.
"""
import argparse
import logging
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config.embedding import add_cache_flag, cache_summary, get_embedding_function  # noqa: E402
from config.weaviate_client import get_weaviate_client  # noqa: E402
from db import HYMNS_DB_PATH  # noqa: E402
from loaders.hymn_loader import HymnLoader  # noqa: E402


def read_hymns(path: str) -> list[dict]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        return [dict(r) for r in conn.execute("SELECT * FROM hymn ORDER BY hymn_id")]
    except sqlite3.OperationalError:
        raise SystemExit(f"{path} is not built; run scripts/build_hymns.py first")
    finally:
        conn.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=HYMNS_DB_PATH, help="the built hymns.db (default $SCI_DB_DIR/hymns.db, else db/hymns.db)")
    ap.add_argument("--force", action="store_true", help="rewrite every record, changed or not")
    add_cache_flag(ap)
    ap.add_argument("--wait-timeout", type=float, default=600, metavar="SECONDS",
                    help="how long to wait for keyword search to find the stored objects (default 600)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    if not os.path.exists(args.db):
        print(f"{args.db} does not exist", file=sys.stderr)
        return 2
    rows = read_hymns(args.db)
    embed_fn = get_embedding_function(cache=not args.no_embed_cache)
    loader = HymnLoader(client=get_weaviate_client(), embed_fn=embed_fn)
    try:
        counts = loader.load(rows, force=args.force)
        print(f"Hymns: {len(rows)} records; {counts}")
        if cache_summary(embed_fn):
            print(f"embedding cache: {cache_summary(embed_fn)}")
        if loader.failures:
            print(f"{len(loader.failures)} objects not stored or not deleted (first: {loader.failures[0]})",
                  file=sys.stderr)
            return 1
        if loader.written:
            print("waiting until keyword search finds the stored hymns (about a minute) ...", flush=True)
        try:
            waited = loader.wait_until_searchable(timeout=args.wait_timeout)
        except TimeoutError as e:
            print(f"FAILED: {e}; the collection is stored but searches may rank hymns wrongly", file=sys.stderr)
            return 3
        print(f"Hymns searchable after {waited:.0f}s")
        return 0
    finally:
        loader.close()


if __name__ == "__main__":
    sys.exit(main())
