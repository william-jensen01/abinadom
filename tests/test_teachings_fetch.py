"""scripts/fetch_teachings.py against the fake Church study site (tests/teachings_world.py): which pages it asks for, that
it stores them as sent, and that nothing wrong or partial is ever stored as the latest."""
import sqlite3

import pytest

from config.teachings_books import BOOKS, COLLECTION_URI
from extractors import rsc
from tests.scripture_world import q1
from tests.teachings_world import NELSON, TAYLOR, edited, fetch_into, latest, load_world

CH14 = f"/manual/{TAYLOR}/chapter-14"


@pytest.fixture(scope="module")
def _world():
    return load_world()


@pytest.fixture
def world(_world):
    return _world.copy()


def _rows(db):
    return q1(db, "SELECT COUNT(*) FROM raw_response")


def _tocs():
    return [f"/manual/{slug}" for slug in BOOKS]


# ---------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------

def test_first_fetch_walks_every_book_and_stores_each_response(tmp_path, world):
    db = tmp_path / "teachings.db"
    code, out, site = fetch_into(db, world)
    assert code == 0, out[-1500:]
    want = [COLLECTION_URI] + _tocs() + world.all_pages()
    assert sorted(site.uris()) == sorted(want), \
        f"requests differ from collection + 17 tables of contents + every page once: {set(site.uris()) ^ set(want)}"
    assert f"/manual/{NELSON}/title-page" in site.uris(), "the walk starts at the title page, linked or not"
    assert all(r["rsc"] and r["lang"] == "eng" and "lds-sci-mcp" in r["ua"] for r in site.requests), \
        "every request: RSC: 1, lang=eng, the project User-Agent (utils.church_api.get_page_data)"
    for uri in world.all_pages() + _tocs():
        assert latest(db, uri) == world.respond(uri)[1], f"{uri}: raw_latest must hold the response unmodified"
    assert latest(db, COLLECTION_URI, "collection") == world.recorded[COLLECTION_URI]
    assert _rows(db) == len(want)


def test_rerun_fetches_only_the_lists_and_finds_an_added_page(tmp_path, world):
    db = tmp_path / "teachings.db"
    code, out, _ = fetch_into(db, world.without(TAYLOR, CH14))
    assert code == 0, out[-1500:]
    assert latest(db, CH14) is None

    code, out, site = fetch_into(db, world)      # the Church has added chapter 14: Taylor's contents link it
    assert code == 0, out[-1500:]
    pages = [u for u in site.uris() if u not in [COLLECTION_URI, *_tocs()]]
    assert sorted(pages) == sorted(world.pages[TAYLOR]), \
        f"only the book whose contents link a page off the stored walk is walked again; fetched {pages}"
    assert latest(db, CH14) == world.respond(CH14)[1]

    rows = _rows(db)
    code, out, site = fetch_into(db, world)      # nothing new
    assert code == 0, out[-1500:]
    assert sorted(site.uris()) == sorted([COLLECTION_URI, *_tocs()]), f"nothing new, yet fetched {site.uris()}"
    assert _rows(db) == rows, "unchanged responses must not be stored again"


def test_refresh_refetches_every_page_and_stores_only_changes(tmp_path, world):
    db = tmp_path / "teachings.db"
    code, out, _ = fetch_into(db, world)
    assert code == 0, out[-1500:]
    rows = _rows(db)
    title = f"/manual/{TAYLOR}/title-page"
    world.mangle[title] = lambda text: edited(text, "John Taylor", "John Taylor (corrected)")
    code, out, site = fetch_into(db, world, "--refresh")
    assert code == 0, out[-1500:]
    assert sorted(site.uris()) == sorted([COLLECTION_URI, *_tocs(), *world.all_pages()])
    assert _rows(db) == rows + 1, "--refresh must add a row for the one changed page only"
    assert latest(db, title) == world.respond(title)[1]

    del world.mangle[title]                       # the Church takes its change back: the first version is the latest again
    code, out, _ = fetch_into(db, world, "--refresh")
    assert code == 0 and "corrected" not in latest(db, title), out[-1500:]


# ---------------------------------------------------------------------------
# Loud failures, nothing malformed or partial stored
# ---------------------------------------------------------------------------

def test_contents_page_off_the_walk_fails(tmp_path, world):
    db = tmp_path / "teachings.db"
    world.extra_links[TAYLOR] = [f"/manual/{TAYLOR}/chapter-99"]
    code, out, _ = fetch_into(db, world)
    assert code != 0, f"a contents page the walk does not reach must fail the fetch:\n{out[-800:]}"
    assert f"/manual/{TAYLOR}/chapter-99" in out, out[-800:]
    assert latest(db, f"/manual/{TAYLOR}") is None and latest(db, COLLECTION_URI, "collection") is None, \
        "neither the failed book's contents nor the collection may be stored"


def test_a_wrong_response_is_never_stored(tmp_path, world):
    """The stored latest page is what a build reads: a bad answer must leave the good one in place."""
    def without_body(text):
        table = rsc.rows(text)
        _, page = rsc.locate(table, rsc.PAGE_KEYS)
        return rsc.stream({k: v for k, v in table.items() if k != page["body"][1:]})
    broken = {       # in books apart from each other: three failures in a row stop the fetch
        "/manual/teachings-joseph-smith/chapter-8": lambda text: text[:len(text) // 2],
        CH14: without_body,
        "/manual/teachings-david-o-mckay/chapter-10":
            lambda text: text.replace('"footnotes":{', '"footnotes":"$undefined","x":{', 1),
        "/manual/teachings-harold-b-lee/the-ministry-of-harold-b-lee": lambda text: "<!DOCTYPE html><html></html>",
        f"/manual/{NELSON}/15-prayer": lambda text: world.recorded[f"/manual/{NELSON}/28-becoming-peacemakers"]}
    db = tmp_path / "teachings.db"
    assert fetch_into(db, world)[0] == 0
    good = {uri: latest(db, uri) for uri in broken}
    world.mangle.update(broken)
    code, out, _ = fetch_into(db, world, "--refresh")
    assert code != 0
    for uri in broken:
        assert f"{uri}: " in out, f"the failure must name the page:\n{out[-1500:]}"
        assert latest(db, uri) == good[uri]
    assert f"the response is the page /manual/{NELSON}/28-becoming-peacemakers" in out


def test_refresh_names_a_stored_page_that_no_longer_parses(tmp_path, world):
    db = tmp_path / "teachings.db"
    code, out, _ = fetch_into(db, world)
    assert code == 0, out[-1500:]
    conn = sqlite3.connect(db)
    conn.execute("UPDATE raw_response SET json = substr(json, 1, length(json) / 2) WHERE identifier = ?", (CH14,))
    conn.commit()
    conn.close()
    code, out, _ = fetch_into(db, world, "--refresh")
    assert code != 0 and CH14 in out and "no longer parses" in out, \
        f"a stored response the parser rejects must fail the fetch naming the page:\n{out[-800:]}"
    assert "Traceback" not in out, out[-1500:]


def test_collection_must_list_the_configured_books(tmp_path, world):
    world.recorded[COLLECTION_URI] = world.recorded[COLLECTION_URI].replace(
        f"/manual/{TAYLOR}?", f"/manual/{TAYLOR}-2?")
    code, out, site = fetch_into(tmp_path / "teachings.db", world)
    assert code != 0, out[-800:]
    assert f"{TAYLOR}-2" in out and "no longer listed" in out, f"the error must name both differences:\n{out[-800:]}"
    assert site.uris() == [COLLECTION_URI], "nothing is walked when the book list differs"


def test_stops_after_failures_in_a_row_and_never_hurries(tmp_path, world):
    """The one test at the real pace: polite to the Church's site, above all when it answers with errors."""
    for slug in BOOKS[:3]:
        world.fail[f"/manual/{slug}"] = 404
    code, out, site = fetch_into(tmp_path / "teachings.db", world, fast=False)
    assert code != 0 and "3 failures in a row" in out, out[-800:]
    assert site.uris() == [COLLECTION_URI, *(f"/manual/{slug}" for slug in BOOKS[:3])], "then it must stop"
    times = [r["t"] for r in site.requests]
    assert min(b - a for a, b in zip(times, times[1:])) >= 0.2, "requests must be throttled"
