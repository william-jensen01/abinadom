"""The saved Church responses (tests/fixtures/hymns/) against the live Church music API.

One fetch through scripts/fetch_hymns.py's Fetcher (its shape checks included): each book's song list and listing,
and the song record of every song manifest.json names (about 30 throttled requests)."""
import json
import os

import pytest

from scripts.fetch_hymns import Fetcher, FetchError
from tests.hymns_world import BOOKS, FIXTURE_DIR

pytestmark = pytest.mark.skipif(
    os.environ.get("SCI_TEST_LIVE") != "1",
    reason="fetches from the live Church music API; set SCI_TEST_LIVE=1 to run",
)

MANIFEST = json.loads((FIXTURE_DIR / "manifest.json").read_text())
RERECORD = ("re-record with `pipenv run python scripts/record_hymn_fixtures.py`, run the hymns tests "
            "(pipenv run python -m pytest tests/test_hymns_*.py) and review the diff")


def _saved(name):
    return json.loads((FIXTURE_DIR / name).read_text())


def _content(x):
    if isinstance(x, dict):
        return {k: _content(v) for k, v in x.items() if k != "correlationToken"}
    if isinstance(x, list):
        return [_content(v) for v in x]
    return x


@pytest.fixture(scope="module")
def live():
    """{("songBookData" | "listing", book) or ("song", slug): the parsed response, or the FetchError}, plus the
    listed (slug, number) pairs per book."""
    fetcher = Fetcher(None)
    out, listed = {}, {}
    for book in BOOKS:
        try:
            _, data, listed[book] = fetcher.book_list(book)
            out[("songBookData", book)] = data
        except FetchError as e:
            out[("songBookData", book)] = e
        try:
            _, entries = fetcher.listing(book)
            out[("listing", book)] = entries
        except FetchError as e:
            out[("listing", book)] = e
        for s in MANIFEST["books"][book]:
            if ("song", s["slug"]) not in out:
                try:
                    out[("song", s["slug"])] = fetcher.song(s["slug"])[1]
                except FetchError as e:
                    out[("song", s["slug"])] = e
    return out, listed


def test_live_responses_pass_the_fetcher_checks(live):
    out, listed = live
    failed = [f"{k}: {v}" for k, v in out.items() if isinstance(v, FetchError)]
    assert not failed, f"the live API no longer passes fetch_hymns.py's checks: {failed}"
    gone = [f"{b} #{s['number']} {s['slug']}" for b in BOOKS for s in MANIFEST["books"][b]
            if (s["slug"], s["number"]) not in listed[b]]
    assert not gone, f"manifest songs no longer listed: {gone}; update tests/fixtures/hymns/manifest.json and {RERECORD}"


def test_saved_responses_equal_the_live_ones(live):
    out, _ = live
    differ = []
    for book in BOOKS:
        entries = out[("listing", book)]
        saved_entries = {e["slug"]: e for e in _saved(f"listing.{book}.json")["data"]}
        for s in MANIFEST["books"][book]:
            song = out[("song", s["slug"])]
            if isinstance(song, FetchError) or _content(song) != _content(_saved(f"song.{s['slug']}.json")):
                differ.append(f"song.{s['slug']}.json")
            if isinstance(entries, FetchError):
                differ.append(f"listing.{book}.json (not fetched: {entries})")
                continue
            mine = [e for e in entries if e.get("slug") == s["slug"]]
            if mine != [saved_entries.get(s["slug"])]:
                differ.append(f"listing.{book}.json entry {s['slug']}")
    assert not differ, f"the saved responses differ from the live API: {sorted(set(differ))}; {RERECORD}"
