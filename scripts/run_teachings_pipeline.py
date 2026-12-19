#!/usr/bin/env python3
"""Load a built teachings.db into the Weaviate collection PresidentsTeachings, one object per embedded paragraph.

  --db PATH   the built teachings.db (default $SCI_DB_DIR/teachings.db, else db/teachings.db)
  --books SLUG,...
              load only these books (slugs, or any name get_teachings_chapter accepts: "John Taylor", "nelson").
              Only their objects are compared and deleted: the other books' objects stay as they are.
  --force     rewrite every paragraph, changed or not; vectors come from the embedding cache unless the
              embedding model changed (a different model never reuses them) or --no-embed-cache is given
  --no-embed-cache
              embed every text again instead of reusing the embedding cache's vectors
  --wait-timeout SECONDS
              how long to wait for keyword search to find the stored objects (default 600)

Re-running updates in place: a paragraph's object is re-embedded only when its content changed, and the objects of
paragraphs teachings.db no longer has are deleted (within --books when given). Needs the embedder (EMBEDDING_URL;
EMBEDDING_CONCURRENCY requests at a time) and Weaviate (WEAVIATE_HOST/PORT/GRPC_PORT). Exits 1 when any object
could not be stored or deleted. After storing, it waits until keyword search finds what it stored (see
run_hymns_pipeline.py); it exits 3 if that has not happened within --wait-timeout.
"""
import argparse
import logging
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config.embedding import add_cache_flag, cache_summary, get_embedding_function  # noqa: E402
from config.weaviate_client import get_weaviate_client  # noqa: E402
from db import TEACHINGS_DB_PATH  # noqa: E402
from db.teachings import TeachingsStore, open_teachings_db  # noqa: E402
from loaders.teachings_loader import TeachingsLoader, read_units  # noqa: E402


def resolve_books(path: str, names: str) -> list[str] | str:
    """The slugs of the books `names` names (comma-separated), or a message."""
    database = open_teachings_db(path)
    if database is None:
        return f"{path} is not a built teachings.db; run scripts/build_teachings.py first"
    try:
        store = TeachingsStore(database)
        slugs = []
        for name in (n.strip() for n in names.split(",") if n.strip()):
            slug = store.resolve_book(name)
            if slug is None:
                return store.unknown_book(name)
            slugs.append(slug)
        return slugs or "--books names no book"
    finally:
        database.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=TEACHINGS_DB_PATH,
                    help="the built teachings.db (default $SCI_DB_DIR/teachings.db, else db/teachings.db)")
    ap.add_argument("--books", help="load only these books (comma-separated slugs or names); other books stay")
    ap.add_argument("--force", action="store_true", help="rewrite every paragraph, changed or not")
    add_cache_flag(ap)
    ap.add_argument("--wait-timeout", type=float, default=600, metavar="SECONDS",
                    help="how long to wait for keyword search to find the stored objects (default 600)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    if not os.path.exists(args.db):
        print(f"{args.db} does not exist", file=sys.stderr)
        return 2
    books = resolve_books(args.db, args.books) if args.books else None
    if isinstance(books, str):
        print(books, file=sys.stderr)
        return 2
    rows = read_units(args.db, books)
    embed_fn = get_embedding_function(cache=not args.no_embed_cache)
    loader = TeachingsLoader(client=get_weaviate_client(), embed_fn=embed_fn)
    try:
        start = time.monotonic()
        counts = loader.load(rows, force=args.force, scope=("book", set(books)) if books else None)
        print(f"PresidentsTeachings: {len(rows)} paragraphs"
              + (f" of {', '.join(books)}" if books else "") + f"; {counts} in {time.monotonic() - start:.0f}s")
        if cache_summary(embed_fn):
            print(f"embedding cache: {cache_summary(embed_fn)}")
        if loader.failures:
            print(f"{len(loader.failures)} objects not stored or not deleted (first: {loader.failures[0]})",
                  file=sys.stderr)
            return 1
        if loader.written:
            print("waiting until keyword search finds the stored paragraphs (about a minute) ...", flush=True)
        try:
            waited = loader.wait_until_searchable(timeout=args.wait_timeout)
        except TimeoutError as e:
            print(f"FAILED: {e}; the collection is stored but searches may rank paragraphs wrongly", file=sys.stderr)
            return 3
        print(f"PresidentsTeachings searchable after {waited:.0f}s")
        return 0
    finally:
        loader.close()


if __name__ == "__main__":
    sys.exit(main())
