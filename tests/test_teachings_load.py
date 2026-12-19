"""scripts/run_teachings_pipeline.py into the embedded Weaviate: after a load, search finds what teachings.db holds now,
and only that. Looked at through search_teachings, as a user would. (The loading itself, loaders/incremental.py, is
shared with the hymns: a changed, added or removed record is tested here for both.)
"""
import sqlite3

import pytest
import weaviate
from weaviate.classes.config import Configure, DataType, Property

from tests.scripture_world import EmbedHandler, call_tools, free_port, q, q1, scripture_db_at
from tests.teachings_world import (COLLECTION, NELSON, TAYLOR, build, copy_db, fetch_into, load, load_world,
                                   teachings_db_at)

CH5, CH14 = f"/manual/{TAYLOR}/chapter-5", f"/manual/{TAYLOR}/chapter-14"
CH28 = f"/manual/{NELSON}/28-becoming-peacemakers"
PRESIDES = "It is thus evident that this priesthood presides over all presidents"
WARS = "Prophets have foreseen our day, when there would be wars and rumors of wars"
BRIGHTNESS = "He is the brightness of His Father’s glory and the express image of His person"
RETRACTED = "Zebras graze quietly beside unwritten manuscripts."
TALK_LINK = "/general-conference/2022/04/11nelson"


@pytest.fixture(scope="module")
def earlier(tmp_path_factory, sources):
    """The test world as the Church might have had it earlier: chapter 5 not published yet; in chapter 14 other wording
    and one paragraph more; in Nelson's chapter 28 a paragraph at another address, whose footnote names no talk."""
    world = load_world().without(TAYLOR, CH5)
    world.edit(CH14, (PRESIDES, PRESIDES.replace("presides", "reigneth")),
               ('<p data-aid="128273976"', f'<p data-aid="1" id="p_gone">{RETRACTED}</p><p data-aid="128273976"'))
    world.edit(CH28, ('id="p_hS4mc"', 'id="p_moved"'), (TALK_LINK, "/ensign/x"), (TALK_LINK, "/ensign/x"),
               ("May 2022, 6.", "a book."))
    db = tmp_path_factory.mktemp("teachings-earlier") / "teachings.db"
    assert fetch_into(db, world)[0] == 0
    code, out = build(db, sources)
    assert code == 0, out[-2000:]
    return db


@pytest.fixture
def collection(weaviate_env):
    """(client, env), with no PresidentsTeachings collection, before and after."""
    client, env = weaviate_env
    client.collections.delete(COLLECTION)
    yield client, env
    client.collections.delete(COLLECTION)


def top(env, sources, db, *queries) -> list:
    """The best keyword result of each query, or None."""
    with teachings_db_at(db), scripture_db_at(sources["scripture"]):
        found = call_tools(env, [("search_teachings", {"query": x, "alpha": 0.0, "limit": 1}) for x in queries])
    return [r["results"][0] if isinstance(r, dict) else None for r in found]


def count(client) -> int:
    return client.collections.use(COLLECTION).aggregate.over_all(total_count=True).total_count


def loaded_ok(env, db, *args) -> int:
    """Load, and return how many texts were embedded (the slow part of a real load)."""
    before = EmbedHandler.calls
    code, out = load(env, db, *args)
    assert code == 0, out[-2000:]
    return EmbedHandler.calls - before


def test_a_reload_brings_search_up_to_date(collection, sources, earlier, teachings_built):
    client, env = collection
    units = q1(teachings_built, "SELECT COUNT(*) FROM embed_unit")
    loaded_ok(env, earlier)
    old = top(env, sources, earlier, PRESIDES, WARS, BRIGHTNESS, RETRACTED)
    assert "reigneth" in old[0]["text"] and old[1]["link"].endswith("#p_moved") and "source_talk" not in old[1]
    assert BRIGHTNESS not in old[2]["text"] and old[3]["text"] == RETRACTED

    embedded = loaded_ok(env, teachings_built)
    changed, moved, added, removed = top(env, sources, teachings_built, PRESIDES, WARS, BRIGHTNESS, RETRACTED)
    assert changed["text"].startswith(PRESIDES), "changed words"
    assert moved["link"].endswith("#p_hS4mc"), "a changed link, under the same words"
    assert moved["source_talk"]["title"] == "Preaching the Gospel of Peace", "a changed source talk"
    assert BRIGHTNESS in added["text"] and added["chapter"] == 5, "a new page"
    assert removed is None or removed["text"] != RETRACTED, "a paragraph the Church took out"
    assert count(client) == units
    assert 0 < embedded < units / 4, "only what changed is embedded again"
    assert loaded_ok(env, teachings_built) == 0, "nothing changed: nothing embedded"
    assert loaded_ok(env, teachings_built, "--force") == units


def test_loading_one_book_leaves_the_others(collection, sources, earlier, teachings_built):
    client, env = collection
    loaded_ok(env, earlier)
    loaded_ok(env, teachings_built, "--books", "John Taylor")
    changed, moved, added, removed = top(env, sources, teachings_built, PRESIDES, WARS, BRIGHTNESS, RETRACTED)
    assert changed["text"].startswith(PRESIDES) and BRIGHTNESS in added["text"], "the book named is brought up to date"
    assert removed is None or removed["text"] != RETRACTED
    assert moved["link"].endswith("#p_moved"), "the other book is as it was"


def test_what_is_embedded(collection, teachings_built):
    """Each paragraph's embed_text (its content: test_teachings_build.py), marked as a document for the model."""
    _, env = collection
    EmbedHandler.texts = []
    try:
        loaded_ok(env, teachings_built)
        sent = sorted(EmbedHandler.texts)
    finally:
        EmbedHandler.texts = None
    assert sent == sorted(f"search_document: {t}" for t, in q(teachings_built, "SELECT embed_text FROM embed_unit"))


def test_a_cached_vector_is_filed_under_the_text_that_was_embedded(teachings_built):
    """scripts/seed_embedding_cache.py rebuilds a stored object's text from its properties: another text would give a
    later load the wrong vector, unnoticed."""
    from loaders.shared_transforms import record_document
    from loaders.teachings_loader import prepare_unit, read_units
    rows = read_units(str(teachings_built))
    assert rows and [r["unit_key"] for r in rows
                     if record_document("teachings", prepare_unit(r)[1]) != r["embed_text"]] == []


def unit_count(db) -> int:
    return q1(db, "SELECT COUNT(*) FROM embed_unit")


def without_units(db, where: str):
    """`db` without some of its searchable paragraphs."""
    conn = sqlite3.connect(db)
    conn.executescript(f"DELETE FROM unit_block WHERE unit_id IN (SELECT unit_id FROM embed_unit WHERE {where});"
                       f"DELETE FROM embed_unit WHERE {where};")
    conn.close()
    return db


def test_every_paragraph_that_is_gone_is_deleted(weaviate_env, teachings_built, tmp_path):
    """However many: Weaviate deletes at most so many objects per request (10,000, unless set lower, as here) and does
    not say that there were more."""
    port, grpc_port = free_port(), free_port()
    client = weaviate.connect_to_embedded(
        port=port, grpc_port=grpc_port, persistence_data_path=str(tmp_path / "weaviate"),
        environment_variables={"DISABLE_TELEMETRY": "true", "LOG_LEVEL": "error", "QUERY_MAXIMUM_RESULTS": "200",
                               "PERSISTENCE_FLUSH_IDLE_MEMTABLES_AFTER": "2"})
    try:
        env = {**weaviate_env[1], "WEAVIATE_PORT": str(port), "WEAVIATE_GRPC_PORT": str(grpc_port)}
        loaded_ok(env, teachings_built)
        fewer = without_units(copy_db(teachings_built, tmp_path / "teachings.db"), f"unit_key NOT LIKE '{TAYLOR}/%'")
        assert unit_count(teachings_built) - unit_count(fewer) > 600
        loaded_ok(env, fewer)
        assert count(client) == unit_count(fewer)
    finally:
        client.close()


def test_a_paragraph_that_stays_though_it_is_gone_fails_the_load(collection, earlier, tmp_path):
    """Here Weaviate is read-only, as it makes itself when the disk is full. The next load deletes it."""
    client, env = collection
    loaded_ok(env, earlier)
    fewer = without_units(copy_db(earlier, tmp_path / "teachings.db"), f"text = '{RETRACTED}'")
    shards = client.collections.use(COLLECTION).config
    shards.update_shards("READONLY")
    try:
        code, out = load(env, fewer)
        assert code == 1 and f"(first: {TAYLOR}/chapter-14/1: " in out and "not deleted" in out, out[-1500:]
        assert "'deleted': 0" in out and count(client) == unit_count(earlier)
    finally:
        shards.update_shards("READY")
    loaded_ok(env, fewer)
    assert count(client) == unit_count(fewer)


@pytest.mark.parametrize("as_text,refused,first", [
    ("chapter_number", "some", "chapter-5"),     # the paragraphs of chapters; the others are stored
    ("para", "all", "introduction"),             # all of every request: the client then raises
])
def test_a_load_whose_paragraphs_are_refused_fails_and_names_them(collection, teachings_built, as_text, refused, first):
    """With an integer property as text, Weaviate refuses each paragraph that has one."""
    client, env = collection
    client.collections.create(COLLECTION, vector_config=Configure.Vectors.self_provided(),
                              properties=[Property(name=n, data_type=DataType.TEXT) for n in
                                          ("book", "text", "content_hash", "doc_id_str", as_text)])
    code, out = load(env, teachings_built, "--books", "John Taylor", "--wait-timeout", "5")
    of_taylor = q1(teachings_built, f"SELECT COUNT(*) FROM embed_unit WHERE unit_key LIKE '{TAYLOR}/%'")
    stored = count(client)
    assert code == 1 and f"(first: {TAYLOR}/{first}/" in out, out[-1500:]
    assert f"{of_taylor - stored} objects not stored" in out and (stored == 0) == (refused == "all")


def test_a_load_that_names_no_book_or_no_build_fails(weaviate_env, teachings_built, teachings_fetched, tmp_path):
    _, env = weaviate_env
    for db, args, says in [(teachings_built, ["--books", "Nobody"], "Unknown Teachings book 'Nobody'"),
                           (teachings_built, ["--books", "John Taylor, Nobody"], "Unknown Teachings book 'Nobody'"),
                           (teachings_fetched, [], "scripts/build_teachings.py"),
                           (tmp_path / "none.db", [], "does not exist")]:
        code, out = load(env, db, *args)
        assert code != 0 and says in out, out[-800:]


def test_the_teachings_are_optional(collection, sources, teachings_fetched, tmp_path):
    """Without teachings.db, or with one never built, and without the collection: said in words, the rest unaffected."""
    _, env = collection
    for db in (tmp_path / "absent.db", teachings_fetched):
        with teachings_db_at(db), scripture_db_at(sources["scripture"]):
            found, chapter, searched = call_tools(env, [
                ("get_verse", {"book": "D&C", "chapter": 107, "verse_start": 22}),
                ("get_teachings_chapter", {"book": "John Taylor", "chapter": 14}),
                ("search_teachings", {"query": "priesthood"})])
        assert found["reference"] == "D&C 107:22" and "teachings" not in found
        assert "Teachings of Presidents of the Church not available" in chapter
        assert "Teachings search not available" in searched
