"""scripts/fetch_teachings.py against the fake Church study site, and extractors/rsc.py on recorded responses.

No Weaviate, no other db: only the fetcher and the raw layer of teachings.db (raw_latest)."""
import sqlite3

import pytest

from config.teachings_books import BOOKS, COLLECTION_URI
from extractors import rsc
from tests.scripture_world import q1
from tests.teachings_world import NELSON, TAYLOR, _recorded, fetch_into, latest, load_world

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


def _edit_body(text, old, new):
    """`text` with `old` replaced in the page body (its text row's byte length rewritten to match)."""
    table = rsc.rows(text)
    _, obj = rsc.locate(table, rsc.PAGE_KEYS)
    rid = obj["body"][1:]
    table[rid] = ("T", table[rid][1].replace(old, new, 1))
    return rsc.stream(table)


# ---------------------------------------------------------------------------
# extractors/rsc.py on recorded responses
# ---------------------------------------------------------------------------

def test_rsc_page_reads_a_recorded_chapter():
    p = rsc.page(_recorded(CH14))
    assert p["uri"] == CH14 and p["tableOfContentsUri"] == f"/manual/{TAYLOR}"
    assert p["nextUri"] == f"/manual/{TAYLOR}/chapter-15?lang=eng"
    assert p["previousUri"] == f"/manual/{TAYLOR}/chapter-13?lang=eng"
    assert p["meta"]["seoTitle"] == "Chapter 14: The Responsibilities and Order of the Priesthood"
    body = p["body"]
    # the whole text row (its length counts UTF-8 bytes; the chapter has curly quotes), and nothing after it
    assert body.startswith('<p class="reference"') and body.rstrip().endswith("</div>") and "“" in body, body[-200:]
    notes = p["associatedContent"]["footnotes"]
    assert len(notes) == 15, f"fact: chapter 14 has 15 notes (recorded 2026-12-16); got {len(notes)}"
    assert notes["note1"]["marker"] == "1." and "The Gospel Kingdom" in notes["note1"]["text"]
    missing = [k for k, n in notes.items() if f'data-aid="{n["pid"]}"' not in body]
    assert not missing, f"a note's pid must be the data-aid of a body paragraph: {missing}"


def test_rsc_page_end_of_book_has_no_next():
    last = rsc.page(_recorded(f"/manual/{TAYLOR}/list-of-paintings"))
    assert last["nextUri"] is None, "$undefined must read as no nextUri"


def test_rsc_rejects_malformed_responses():
    text = _recorded(CH14)
    table = rsc.rows(text)
    _, obj = rsc.locate(table, rsc.PAGE_KEYS)
    no_body = {k: v for k, v in table.items() if k != obj["body"][1:]}
    bad_notes = text.replace('"footnotes":{', '"footnotes":"$undefined","x":{', 1)
    for name, broken in [("truncated", text[:len(text) * 2 // 3]), ("no body row", rsc.stream(no_body)),
                         ("footnotes not an object", bad_notes), ("not RSC", "<!DOCTYPE html><html></html>")]:
        with pytest.raises(rsc.RscError):
            rsc.page(broken)
            pytest.fail(f"{name}: rsc.page must raise RscError")


# ---------------------------------------------------------------------------
# The walk, stored unmodified, polite
# ---------------------------------------------------------------------------

def test_first_fetch_walks_every_book_and_stores_each_response(tmp_path, world):
    db = tmp_path / "teachings.db"
    code, out, site = fetch_into(db, world, fast=False)
    assert code == 0, out[-1500:]
    want = [COLLECTION_URI] + _tocs() + world.all_pages()
    assert sorted(site.uris()) == sorted(want), \
        f"requests differ from collection + 17 tables of contents + every page once: {set(site.uris()) ^ set(want)}"
    assert f"/manual/{NELSON}/title-page" in site.uris(), "the walk starts at the title page, linked or not"
    assert all(r["rsc"] and r["lang"] == "eng" and "lds-sci-mcp" in r["ua"] for r in site.requests), \
        "every request: RSC: 1, lang=eng, the project User-Agent (utils.church_api.get_page_data)"
    times = [r["t"] for r in site.requests]
    assert min(b - a for a, b in zip(times, times[1:])) >= 0.2, "requests must be throttled"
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
    world.mangle[title] = lambda text: _edit_body(text, "John Taylor", "John Taylor (corrected)")
    code, out, site = fetch_into(db, world, "--refresh")
    assert code == 0, out[-1500:]
    assert sorted(site.uris()) == sorted([COLLECTION_URI, *_tocs(), *world.all_pages()])
    assert _rows(db) == rows + 1, "--refresh must add a row for the one changed page only"
    assert latest(db, title) == world.respond(title)[1]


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


def test_malformed_page_is_never_stored(tmp_path, world):
    db = tmp_path / "teachings.db"
    code, out, _ = fetch_into(db, world)
    assert code == 0, out[-1500:]
    good = latest(db, CH14)
    world.mangle[CH14] = lambda text: text[:len(text) // 2]
    code, out, _ = fetch_into(db, world, "--refresh")
    assert code != 0 and CH14 in out, f"a malformed page must fail the fetch naming it:\n{out[-800:]}"
    assert latest(db, CH14) == good, "a malformed response must never become the stored latest"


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


def test_stops_after_failures_in_a_row(tmp_path, world):
    for slug in BOOKS[:3]:
        world.fail[f"/manual/{slug}"] = 500
    code, out, site = fetch_into(tmp_path / "teachings.db", world)
    assert code != 0 and "3 failures in a row" in out, out[-800:]
    assert f"/manual/{BOOKS[3]}" not in site.uris(), "after 3 failed books in a row the fetch must stop"
