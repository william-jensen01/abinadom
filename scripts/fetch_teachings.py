#!/usr/bin/env python3
"""Fetch the 17 Teachings of Presidents of the Church manuals from the Church study site into the raw layer of
teachings.db.

Every run reads the collection page (/books-and-lessons/teachings-of-presidents), whose books must be the 17 of
config/teachings_books.py, and each book's table of contents (/manual/<slug>). It then walks each book from its title
page (/manual/<slug>/title-page) along nextUri to the end, fetching the pages it has no stored response for (a stored
page gives the next one); --refresh fetches every page again. Every page the table of contents links must be on the
walk: when one is not and stored pages were used, the book is walked again, fetching every page. Each request is utils.church_api.get_page_data (the page's RSC data, as the site's own browser code requests
it; sequential, throttled, project User-Agent), each response stored unmodified.

A response is checked (extractors/rsc.py: a page object with its body text and footnotes) before it is stored, so a
malformed one never becomes the stored latest; one whose page object equals the stored latest's is not stored again.
Pages are stored as they arrive; a book's table of contents only once its walk is complete and covers it, the
collection page only once every book's is, so the stored collection always leads to complete books.

  --db PATH    the teachings.db to fetch into (default $SCI_DB_DIR/teachings.db, else db/teachings.db)
  --refresh    re-fetch every page, storing the ones that changed

Exits non-zero, naming the page and what is wrong, on any failure. A failed page ends its book's walk; after 3
failures in a row it stops.
"""
import argparse
import html
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.teachings_books import BOOKS, COLLECTION_URI, LANG  # noqa: E402
from db import TEACHINGS_DB_PATH  # noqa: E402
from extractors import rsc  # noqa: E402
from utils import church_api, raw_store  # noqa: E402

MAX_FAILURES_IN_A_ROW = 3
RSC_TYPE = "text/x-component"
HREF = re.compile(r'href="([^"]+)"')


class FetchError(Exception):
    pass


def bare(uri: str) -> str:
    """A study URI without query or fragment: how pages are stored and compared."""
    return uri.split("#")[0].split("?")[0]


def content_of(endpoint: str, text: str):
    """What two responses are compared by: the collection's entries, a page's page object."""
    return rsc.collection(text) if endpoint == "collection" else rsc.page(text)


class Fetcher:
    def __init__(self, conn):
        self.conn, self.session = conn, church_api.fresh_session()
        self.raw = raw_store.RawStore(conn, LANG, content_of)
        self.requests = self.fetched_bytes = 0

    def get(self, uri: str) -> str:
        """The body of one page-data response, as served; raises FetchError naming `uri` on any failure."""
        self.requests += 1
        try:
            resp = church_api.get_page_data(self.session, uri, LANG)
        except requests.exceptions.RequestException as e:
            raise FetchError(f"{uri}: {type(e).__name__}: {e}")
        if resp.status_code != 200:
            raise FetchError(f"{uri}: HTTP {resp.status_code}")
        if not resp.headers.get("Content-Type", "").startswith(RSC_TYPE):
            raise FetchError(f"{uri}: Content-Type {resp.headers.get('Content-Type')!r}, not {RSC_TYPE}")
        self.fetched_bytes += len(resp.content)
        try:
            return resp.content.decode("utf-8")   # the flight stream is UTF-8; its text rows count UTF-8 bytes
        except UnicodeDecodeError:
            raise FetchError(f"{uri}: the response is not UTF-8")

    def page(self, uri: str, text: str = None):
        """(text, page object) of `uri`, fetched unless `text` is given; raises FetchError when it is no page of
        `uri`."""
        text = self.get(uri) if text is None else text
        try:
            page = rsc.page(text)
        except rsc.RscError as e:
            raise FetchError(f"{uri}: {e}")
        if page["uri"] != uri:
            raise FetchError(f"{uri}: the response is the page {page['uri']}")
        return text, page

    def store(self, endpoint: str, uri: str, text: str) -> bool:
        """raw.store, which compares `text` with the stored latest response; FetchError naming `uri` when that stored
        response no longer parses (it was stored by an earlier parser)."""
        try:
            return self.raw.store(endpoint, uri, text)
        except rsc.RscError as e:
            raise FetchError(f"{uri}: the stored latest response no longer parses ({e}); delete its raw_response rows "
                             f"to fetch it afresh")

    def books(self):
        """(text, book slugs) of the collection page; FetchError unless they are config/teachings_books.py's."""
        text = self.get(COLLECTION_URI)
        try:
            entries = rsc.collection(text)
        except rsc.RscError as e:
            raise FetchError(f"{COLLECTION_URI}: {e}")
        slugs = [m.group(1) for e in entries if (m := re.fullmatch(r"/manual/([^/]+)", bare(e["uri"])))]
        others = [e["uri"] for e in entries if not re.fullmatch(r"/manual/[^/]+", bare(e["uri"]))]
        new, gone = [s for s in slugs if s not in BOOKS], [s for s in BOOKS if s not in slugs]
        if new or gone or others or len(slugs) != len(BOOKS):
            raise FetchError(
                f"{COLLECTION_URI} lists {len(slugs)} books, config/teachings_books.py {len(BOOKS)}"
                + (f"; new: {', '.join(new)}" if new else "") + (f"; no longer listed: {', '.join(gone)}" if gone else "")
                + (f"; entries that are no book: {', '.join(others)}" if others else ""))
        return text, slugs

    def book(self, slug: str, refresh: bool):
        """Walk one book; returns (table of contents text, [uri of each page in order], pages fetched)."""
        toc_uri, prefix = f"/manual/{slug}", f"/manual/{slug}/"
        toc_text, toc = self.page(toc_uri)
        linked = []
        for href in HREF.findall(toc["body"]):
            uri = bare(html.unescape(href))
            if uri.startswith(prefix) and uri not in linked:
                linked.append(uri)
        if not linked:
            raise FetchError(f"{toc_uri}: the table of contents links no page of the book")

        chain, fetched, uri = [], 0, prefix + "title-page"
        while uri:
            if uri in chain:
                raise FetchError(f"{chain[-1]}: nextUri leads back to {uri}")
            stored = None if refresh else self.raw.latest("page", uri)
            text, page = self.page(uri, stored)
            if stored is None:
                fetched += 1
                self.store("page", uri, text)
                self.conn.commit()
            chain.append(uri)
            uri = bare(page["nextUri"]) if page["nextUri"] else None
            if uri and not uri.startswith(prefix):
                raise FetchError(f"{chain[-1]}: nextUri {uri} leaves the book")

        missing = [u for u in linked if u not in chain]
        if missing and fetched < len(chain):     # a stored page may lead past a page added since: walk it afresh
            return self.book(slug, True)
        if missing:
            raise FetchError(f"{toc_uri}: the table of contents links {len(missing)} page(s) the walk from the title "
                             f"page does not reach: {', '.join(missing)}")
        return toc_text, chain, fetched


def fetch(conn, refresh: bool) -> int:
    f = Fetcher(conn)
    collection_text, slugs = f.books()
    print(f"{COLLECTION_URI}: {len(slugs)} books", flush=True)
    failed, in_a_row, total = {}, 0, 0
    slugs = list(BOOKS)             # the collection's, in the order of the presidents
    for i, slug in enumerate(slugs):
        try:
            toc_text, chain, fetched = f.book(slug, refresh)
            f.store("page", f"/manual/{slug}", toc_text)
            conn.commit()
        except FetchError as e:
            failed[slug] = str(e)
            in_a_row += 1
            print(f"  {slug}: FAILED", flush=True)
            if in_a_row >= MAX_FAILURES_IN_A_ROW:
                break
            continue
        in_a_row = 0
        total += len(chain)
        print(f"  {slug}: {len(chain)} pages ({fetched} fetched)", flush=True)
    not_attempted = slugs[i + 1:] if in_a_row >= MAX_FAILURES_IN_A_ROW else []
    if failed or not_attempted:
        print(f"ERROR: {len(failed)} book(s) could not be walked; the collection page was not stored:", file=sys.stderr)
        for why in failed.values():
            print(f"  {why}", file=sys.stderr)
        if not_attempted:
            print(f"ERROR: stopped after {MAX_FAILURES_IN_A_ROW} failures in a row; not attempted: "
                  f"{', '.join(not_attempted)}", file=sys.stderr)
        return 1
    f.store("collection", COLLECTION_URI, collection_text)
    conn.commit()
    print(f"done: {len(slugs)} books, {total} pages; {f.requests} requests, {f.fetched_bytes} bytes")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=TEACHINGS_DB_PATH,
                    help="teachings.db to fetch into (default $SCI_DB_DIR/teachings.db, else db/teachings.db)")
    ap.add_argument("--refresh", action="store_true", help="re-fetch every page")
    args = ap.parse_args(argv)

    conn = raw_store.connect(args.db)
    started = time.monotonic()
    try:
        return fetch(conn, args.refresh)
    except FetchError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
        print(f"elapsed {time.monotonic() - started:.0f}s")


if __name__ == "__main__":
    sys.exit(main())
