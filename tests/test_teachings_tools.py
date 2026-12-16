"""The PresidentsTeachings collection (run_teachings_pipeline.py) and the teachings tools of server.py:
search_teachings, get_teachings_chapter and get_verse's teachings.

The loader and search run on a teachings.db fetched from the fake Church study site and built (tests/teachings_world.py:
John Taylor chapter 14 and introduction, Russell M. Nelson chapter 28), loaded into the embedded Weaviate with the fake
embedder; keyword queries (alpha 0) make ranks deterministic. get_verse's cap and the embedded text run on the real
teachings.db (SCI_TEST_TEACHINGS_DB, else the db dir's; skipped when there is none, as in test_teachings_store.py).
"""
import json
import os
import shutil

import pytest

from tests.scripture_world import DIM, blob, call_tools, need_core_db, need_full_db, need_real_db, run_script
from tests.teachings_world import NELSON, TAYLOR, fetch_into, load_world, teachings_db_at
from tests.test_teachings_store import FULL_TEACHINGS_DB

COLLECTION = "PresidentsTeachings"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    db = tmp_path_factory.mktemp("teachings-built") / "teachings.db"
    code, out, _ = fetch_into(db, load_world())
    assert code == 0, out[-1500:]
    code, out = run_script("build_teachings.py", "--db", db, "--core-db", need_core_db(), "--scripture-db",
                           need_full_db())
    assert code == 0, out[-3000:]
    return db


def units(db, books=None):
    from loaders.teachings_loader import read_units
    return read_units(str(db), books)


def load(env, db, *args):
    code, out = run_script("run_teachings_pipeline.py", "--db", db, *args, env=env)
    assert code == 0, f"run_teachings_pipeline.py failed ({code}):\n{out[-2000:]}"
    return out


def stored(client) -> dict:
    """uuid -> book of every stored object."""
    return {str(o.uuid): o.properties["book"]
            for o in client.collections.use(COLLECTION).iterator(return_properties=["book"])}


@pytest.fixture(scope="module")
def loaded(built, weaviate_env):
    client, env = weaviate_env
    if client.collections.exists(COLLECTION):
        client.collections.delete(COLLECTION)
    load(env, built)
    with teachings_db_at(built):
        yield built, client, env
    if client.collections.exists(COLLECTION):
        client.collections.delete(COLLECTION)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def test_one_object_per_unit_and_a_rerun_changes_nothing(loaded):
    db, client, env = loaded
    from loaders.teachings_loader import teachings_uuid
    rows = units(db)
    assert sorted(stored(client)) == sorted(teachings_uuid(r["unit_key"]) for r in rows)
    assert f"{{'loaded': 0, 'unchanged': {len(rows)}, 'deleted': 0}}" in load(env, db)


def test_partial_load_never_touches_other_books(loaded):
    db, client, env = loaded
    from weaviate.util import generate_uuid5
    col = client.collections.use(COLLECTION)
    stale = {book: str(generate_uuid5(f"stale-{book}")) for book in (TAYLOR, NELSON)}
    for book, uuid in stale.items():
        col.data.insert({"book": book, "text": "a paragraph the db no longer has", "doc_id_str": f"stale {book}"},
                        uuid=uuid, vector=[0.1] * DIM)
    out = load(env, db, "--books", "John Taylor")
    assert f"{{'loaded': 0, 'unchanged': {len(units(db, [TAYLOR]))}, 'deleted': 1}}" in out
    now = stored(client)
    assert stale[TAYLOR] not in now and stale[NELSON] in now, "only the named book's stale object is deleted"
    assert sum(b == NELSON for b in now.values()) == len(units(db, [NELSON])) + 1
    load(env, db)
    assert stale[NELSON] not in stored(client), "a full load deletes every stale object"


def test_unknown_book_fails_the_load(loaded):
    db, _, env = loaded
    code, out = run_script("run_teachings_pipeline.py", "--db", db, "--books", "Nobody", env=env)
    assert code != 0 and "Unknown Teachings book 'Nobody'" in out


# ---------------------------------------------------------------------------
# search_teachings
# ---------------------------------------------------------------------------

def test_exact_wording_finds_its_paragraph(loaded):
    _, _, env = loaded
    # fact: John Taylor chapter 14 ¶10 (data-aid 128273948, id p9: the opening quote is ¶1), subsection "There are
    # two priesthoods, ..."
    [r] = call_tools(env, [("search_teachings", {"query": "this priesthood presides over all presidents, all bishops",
                                                 "alpha": 0.0, "limit": 3})])
    top = r["results"][0]
    assert (top["president"], top["book"], top["chapter"], top["para"], top["section"]) == (
        "John Taylor", TAYLOR, 14, 10, "Teachings of John Taylor")
    assert top["title"] == "The Responsibilities and Order of the Priesthood"
    assert top["subsection"] == "There are two priesthoods, namely the Melchizedek and Aaronic."
    assert top["link"] == f"https://www.churchofjesuschrist.org/study/manual/{TAYLOR}/chapter-14?lang=eng#p9"
    assert "source_talk" not in top and "source_talk_note" not in r


def test_a_sourced_paragraph_names_its_talk(loaded):
    _, _, env = loaded
    # fact: Nelson chapter 28 ¶10 takes footnote 4's talk: "Preaching the Gospel of Peace", talk 8568
    [r] = call_tools(env, [("search_teachings", {"query": "Prophets have foreseen our day, when there would be wars",
                                                 "alpha": 0.0, "limit": 1, "book": "Nelson"})])
    top = r["results"][0]
    assert top["para"] == 10 and top["source_talk"]["talk_id"] == "talk_8568"
    assert top["source_talk"]["title"] == "Preaching the Gospel of Peace"
    assert "get_talk" in r["source_talk_note"]


def test_filters(loaded):
    _, _, env = loaded
    by_name, by_section, by_chapter, bad_section, bad_book = call_tools(env, [
        ("search_teachings", {"query": "peace", "book": "Russell M. Nelson", "alpha": 0.0, "limit": 20}),
        ("search_teachings", {"query": "priesthood", "section": "study", "alpha": 0.0, "limit": 20}),
        ("search_teachings", {"query": "peace", "chapter": 28, "alpha": 0.0, "limit": 20}),
        ("search_teachings", {"query": "peace", "section": "Videos"}),
        ("search_teachings", {"query": "peace", "book": "Nobody"}),
    ])
    assert by_name["results"] and {x["book"] for x in by_name["results"]} == {NELSON}
    assert by_name["total"] == len(units(loaded[0], [NELSON]))
    assert by_section["results"] and {x["section"] for x in by_section["results"]} == {
        "Suggestions for Study and Discussion"}
    assert by_chapter["results"] and {x["chapter"] for x in by_chapter["results"]} == {28}
    assert "Unknown section 'Videos'" in bad_section and "teachings, life, study" in bad_section
    assert "Unknown Teachings book 'Nobody'" in bad_book


def test_book_names_resolve_without_teachings_db(loaded, tmp_path):
    """The collection is loaded but teachings.db is missing: book names still resolve (config/teachings_books.py)."""
    _, _, env = loaded
    with teachings_db_at(tmp_path / "absent" / "teachings.db"):
        by_name, by_surname, bad_book = call_tools(env, [
            ("search_teachings", {"query": "peace", "book": "Russell M. Nelson", "alpha": 0.0, "limit": 20}),
            ("search_teachings", {"query": "priesthood", "book": "Taylor", "alpha": 0.0, "limit": 20}),
            ("search_teachings", {"query": "peace", "book": "Nobody"}),
        ])
    assert by_name["results"] and {x["book"] for x in by_name["results"]} == {NELSON}
    assert by_surname["results"] and {x["book"] for x in by_surname["results"]} == {TAYLOR}
    assert "Unknown Teachings book 'Nobody'" in bad_book and "Russell M. Nelson" in bad_book


def test_hybrid_search_runs(loaded):
    _, _, env = loaded
    [r] = call_tools(env, [("search_teachings", {"query": "how should we treat those who disagree with us"})])
    assert r["search_mode"] == "hybrid" and r["results"]


# ---------------------------------------------------------------------------
# get_teachings_chapter
# ---------------------------------------------------------------------------

def test_get_teachings_chapter_books_contents_and_page(loaded):
    db, _, env = loaded
    books, contents, chapter, no_book = call_tools(env, [
        ("get_teachings_chapter", {}),
        ("get_teachings_chapter", {"book": "John Taylor"}),
        ("get_teachings_chapter", {"book": "John Taylor", "chapter": 14}),
        ("get_teachings_chapter", {"chapter": 14}),
    ])
    assert len(books["books"]) == 17 and books["books"][2]["president"] == "John Taylor"
    assert [p["page"] for p in contents["pages"]] == ["title-page", "introduction", "chapter-14", "list-of-paintings"]
    paras = [b["para"] for b in chapter["blocks"] if b["para"] is not None]
    embedded = [r for r in units(db, [TAYLOR]) if r["page"] == "chapter-14"]
    assert paras == list(range(1, len(paras) + 1)) and len(embedded) <= len(paras)
    assert "Give the book too" in no_book


# ---------------------------------------------------------------------------
# Optional, and get_verse
# ---------------------------------------------------------------------------

def test_no_teachings_db_and_no_collection(weaviate_env, scripture_copy, tmp_path):
    client, env = weaviate_env
    if client.collections.exists(COLLECTION):
        client.collections.delete(COLLECTION)
    from tests.scripture_world import scripture_db_at
    with teachings_db_at(tmp_path / "absent" / "teachings.db"), scripture_db_at(scripture_copy):
        stats, verse, chapter, srch = call_tools(env, [
            ("corpus_stats", {"collection": "talks"}),
            ("get_verse", {"book": "D&C", "chapter": 107, "verse_start": 22}),
            ("get_teachings_chapter", {"book": "John Taylor", "chapter": 14}),
            ("search_teachings", {"query": "priesthood"}),
        ])
    assert "total" in blob(stats), f"the server starts without teachings: {blob(stats)[:200]}"
    assert isinstance(verse, dict) and "teachings" not in verse
    assert "Teachings of Presidents of the Church not available" in chapter
    assert "Teachings search not available" in blob(srch)


@pytest.fixture(scope="module")
def full_db(tmp_path_factory):
    if not FULL_TEACHINGS_DB.exists() and not os.environ.get("SCI_TEST_TEACHINGS_DB"):
        pytest.skip(f"no teachings.db at {FULL_TEACHINGS_DB} (SCI_TEST_TEACHINGS_DB=<a built teachings.db>)")
    src = need_real_db(FULL_TEACHINGS_DB, "teachings db (SCI_TEST_TEACHINGS_DB)")
    dst = tmp_path_factory.mktemp("teachings-full") / "teachings.db"
    shutil.copy(src, dst)
    return dst


def test_get_verse_lists_capped_passages_with_a_total(full_db, scripture_copy, weaviate_env):
    _, env = weaviate_env
    from db.teachings import TeachingsStore, open_teachings_db
    from tests.scripture_world import scripture_db_at
    every = TeachingsStore(open_teachings_db(str(full_db))).verse_passages("D&C", 121, 45, 45)
    with teachings_db_at(full_db), scripture_db_at(scripture_copy):
        [v] = call_tools(env, [("get_verse", {"book": "D&C", "chapter": 121, "verse_start": 45})])
    assert v["teachings_total"] == len(every) > 10 and len(v["teachings"]) == 10
    assert sum(b["count"] for b in v["teachings_by_book"]) == len(every)
    assert len({t["book"] for t in v["teachings"]}) == 10, "one passage from each of the first ten books that cite it"
    assert all(t in every for t in v["teachings"]) and all(t["refs"] == (["D&C 121"] if t.get("whole_chapter") else ["D&C 121:45"])
                                                     for t in v["teachings"])
    assert len(json.dumps(v["teachings"], ensure_ascii=False)) < 12_000


def test_embedded_text_rebuilds_from_the_properties(full_db):
    """seed_embedding_cache.py files a stored vector under record_document's text: it must be embed_unit.embed_text."""
    from loaders.shared_transforms import record_document
    from loaders.teachings_loader import prepare_unit
    rows = units(full_db)
    assert len(rows) > 25_000
    assert [r["unit_key"] for r in rows if record_document("teachings", prepare_unit(r)[1]) != r["embed_text"]] == []
