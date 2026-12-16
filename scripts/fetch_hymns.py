#!/usr/bin/env python3
"""Fetch the three hymnbooks from the Church music API into the raw layer of hymns.db.

Every run reads each book's song list (`songBookData`) and listing (`songsFilteredList`, paged with `offset` until
it holds the API's `total`), then fetches the song records (`song`) it has no stored record for; --refresh fetches
every song again. English only, sequential, through utils.church_api (throttle, User-Agent, uncached session).

A response is checked before it is stored, so a malformed one never becomes the stored latest; one whose content
(ignoring the per-request correlationToken) equals the stored latest is not stored again. Song records are stored
as they arrive; the book lists only once every listed song has a stored record, so the stored lists always build.

  --db PATH    the hymns.db to fetch into (default $SCI_DB_DIR/hymns.db, else db/hymns.db)
  --refresh    re-fetch every listed song, storing the ones that changed

Exits non-zero, naming the endpoint or song and what is wrong, on any failure. After 10 failed songs in a row it
stops.
"""
import argparse
import json
import os
import sys
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config.hymn_books import BOOKS, LANG  # noqa: E402
from db import HYMNS_DB_PATH  # noqa: E402
from utils import church_api, raw_store  # noqa: E402

PAGE_SIZE = 500
MAX_FAILURES_IN_A_ROW = 10
SONG_KEYS = ("title", "verses", "scriptures", "tunes", "fullCreditsText", "assets")
LISTING_KEYS = ("slug", "songNumber", "title", "bookSectionTitle", "tags")


class FetchError(Exception):
    pass


class Fetcher:
    def __init__(self, conn):
        self.session, self.requests = church_api.fresh_session(), 0
        self.raw = raw_store.RawStore(conn, LANG, lambda endpoint, text: _content(json.loads(text)))

    def get(self, typ: str, identifier: str, what: str):
        """(body text, parsed JSON) of one API response; raises FetchError naming `what` on any failure."""
        self.requests += 1
        try:
            resp = church_api.get_music(self.session, typ, identifier, LANG)
        except requests.exceptions.RequestException as e:
            raise FetchError(f"{what}: {type(e).__name__}: {e}")
        if resp.status_code != 200:
            raise FetchError(f"{what}: HTTP {resp.status_code}")
        try:
            return resp.text, resp.json()
        except ValueError:
            raise FetchError(f"{what}: the response is not JSON")

    def book_list(self, book: str):
        what = f"songBookData {book}"
        text, data = self.get("songBookData", book, what)
        try:
            songs = data["data"][0]["songList"]
        except (KeyError, IndexError, TypeError):
            raise FetchError(f"{what}: no data[0].songList in the response")
        if not isinstance(songs, list) or not songs:
            raise FetchError(f"{what}: data[0].songList is empty or not a list")
        for i, s in enumerate(songs):
            for key in ("slug", "songNumber"):
                if not isinstance(s, dict) or not s.get(key):
                    raise FetchError(f"{what}: data[0].songList entry {i} has no {key}")
        return text, data, [(s["slug"], s["songNumber"]) for s in songs]

    def listing(self, book: str):
        """[(identifier, body text, parsed page)] of the book's songsFilteredList, and every entry in order."""
        pages, entries, total = [], [], None
        while total is None or len(entries) < total:
            offset = len(entries)
            what = f"songsFilteredList {book} (offset {offset})"
            query = {"lang": LANG, "limit": PAGE_SIZE, "offset": offset, "orderByKey": ["bookSongPosition"],
                     "bookQueryList": [book]}
            text, page = self.get("songsFilteredList", json.dumps(query, separators=(",", ":")), what)
            if not isinstance(page, dict) or not isinstance(page.get("data"), list) \
                    or not isinstance(page.get("total"), int):
                raise FetchError(f"{what}: the response has no data list or no total")
            if int(page.get("offset") or 0) != offset:
                raise FetchError(f"{what}: the response holds offset {page.get('offset')}")
            if not page["data"] and page["total"] > offset:
                raise FetchError(f"{what}: no entries, though total is {page['total']}")
            for i, e in enumerate(page["data"]):
                for key in LISTING_KEYS:
                    if not isinstance(e, dict) or e.get(key) is None:
                        name = e.get("slug") if isinstance(e, dict) and e.get("slug") else f"entry {offset + i}"
                        raise FetchError(f"{what}: {name} has no {key}")
            total = page["total"] if total is None else total
            pages.append((book if offset == 0 else f"{book}@{offset}", text, page))
            entries += page["data"]
            if not page["data"]:
                break
        return pages, entries

    def song(self, slug: str):
        what = f"song {slug}"
        text, data = self.get("song", slug, what)
        song = data.get("data") if isinstance(data, dict) else None
        if not isinstance(song, dict):
            raise FetchError(f"{what}: no data in the response")
        for key in SONG_KEYS:
            if song.get(key) is None:
                raise FetchError(f"{what}: no data.{key} in the response")
        for v in song["verses"]:
            for key in ("verseType", "verseBody"):
                if not isinstance(v, dict) or v.get(key) is None:
                    raise FetchError(f"{what}: a data.verses entry has no {key}")
        for x in song["scriptures"]:
            for key in ("linkUrl", "linkText"):
                if not isinstance(x, dict) or x.get(key) is None:
                    raise FetchError(f"{what}: a data.scriptures entry has no {key}")
        for a in song["assets"]:
            for key in ("assetType", "distributionUrl"):
                if not isinstance(a, dict) or a.get(key) is None:
                    raise FetchError(f"{what}: a data.assets entry has no {key}")
        return text, data


def _content(data):
    """A response without its per-request correlationToken."""
    return {k: v for k, v in data.items() if k != "correlationToken"} if isinstance(data, dict) else data


def fetch(conn, refresh: bool) -> int:
    f = Fetcher(conn)
    lists, slugs = [], []
    for book in BOOKS:
        text, _, songs = f.book_list(book)
        pages, entries = f.listing(book)
        listed = {(e["slug"], e["songNumber"]) for e in entries}
        missing = [f"{slug} #{number}" for slug, number in songs if (slug, number) not in listed]
        if missing:
            raise FetchError(f"songsFilteredList {book} lacks {len(missing)} song(s) its songBookData lists: "
                             + ", ".join(missing))
        lists.append((book, text, pages))
        slugs += [s for s, _ in songs if s not in slugs]
        print(f"{book}: {len(songs)} songs listed")

    have = set() if refresh else f.raw.stored("song")
    todo = [s for s in slugs if s not in have]
    print(f"songs to fetch: {len(todo)} of {len(slugs)}" + (" (--refresh)" if refresh else ""), flush=True)
    failed, stored, in_a_row = {}, 0, 0
    for i, slug in enumerate(todo, 1):
        try:
            text, _ = f.song(slug)
            stored += f.raw.store("song", slug, text)
            conn.commit()
            in_a_row = 0
        except FetchError as e:
            failed[slug] = str(e)
            in_a_row += 1
            if in_a_row >= MAX_FAILURES_IN_A_ROW:
                break
        if i % 100 == 0:
            print(f"  {i}/{len(todo)} songs, {len(failed)} failed", flush=True)
    not_attempted = todo[i:] if todo and in_a_row >= MAX_FAILURES_IN_A_ROW else []
    if failed or not_attempted:
        print(f"ERROR: {len(failed)} song(s) could not be stored; the book lists were not stored:", file=sys.stderr)
        for why in failed.values():
            print(f"  {why}", file=sys.stderr)
        if not_attempted:
            print(f"ERROR: stopped after {MAX_FAILURES_IN_A_ROW} failures in a row; {len(not_attempted)} songs not "
                  f"attempted, e.g. {', '.join(not_attempted[:10])}", file=sys.stderr)
        return 1

    changed = 0
    for book, text, pages in lists:
        changed += f.raw.store("songBookData", book, text)
        for identifier, page_text, _ in pages:
            changed += f.raw.store("songsFilteredList", identifier, page_text)
    conn.commit()
    print(f"done: {stored} song record(s) stored, {changed} list response(s) changed; {f.requests} requests")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=HYMNS_DB_PATH, help="hymns.db to fetch into (default $SCI_DB_DIR/hymns.db, else db/hymns.db)")
    ap.add_argument("--refresh", action="store_true", help="re-fetch every listed song")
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
