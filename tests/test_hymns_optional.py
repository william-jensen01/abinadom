"""Hymns are optional (docs/hymns/ACCEPTANCE.md AC15): without hymns.db or the Hymns collection the server starts,
the existing tools work, and the hymn tools say plainly that hymns are not available."""
from tests.hymns_world import HYMNS_COLLECTION, dbs_at
from tests.scripture_world import blob, call_tools


def _not_available(r):
    t = blob(r).lower()
    return isinstance(r, str) and "hymn" in t and "not available" in t and "traceback" not in t


def test_no_hymns_db_and_no_collection(weaviate_env, scripture_copy, tmp_path):
    client, env = weaviate_env
    if client.collections.exists(HYMNS_COLLECTION):
        client.collections.delete(HYMNS_COLLECTION)
    with dbs_at(tmp_path / "absent" / "hymns.db", scripture_copy):
        stats, verse, hymn, srch = call_tools(env, [
            ("corpus_stats", {"collection": "talks"}),
            ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1}),
            ("get_hymn", {"book": "hymns", "number": "1"}),
            ("search", {"query": "morning breaks", "collection": "hymns", "alpha": 0.0}),
        ])
    assert "total" in blob(stats), f"the server must start and the talk tools work without hymns: {blob(stats)[:200]}"
    assert isinstance(verse, dict) and "hymns" not in verse, f"get_verse without hymns.db: {blob(verse)[:200]}"
    assert _not_available(hymn), f"get_hymn without hymns.db must say hymns are not available: {blob(hymn)[:200]}"
    assert _not_available(srch), f"search hymns without the collection must say hymns are not available: {blob(srch)[:200]}"


def test_hymns_db_without_collection(weaviate_env, scripture_copy, hymns_built):
    client, env = weaviate_env
    if client.collections.exists(HYMNS_COLLECTION):
        client.collections.delete(HYMNS_COLLECTION)
    with dbs_at(hymns_built, scripture_copy):
        hymn, srch = call_tools(env, [
            ("get_hymn", {"book": "hymns", "number": "1"}),
            ("search", {"query": "morning breaks", "collection": "hymns", "alpha": 0.0}),
        ])
    assert isinstance(hymn, dict) and hymn.get("title") == "The Morning Breaks", \
        f"get_hymn reads hymns.db and must work without the Hymns collection: {blob(hymn)[:200]}"
    assert _not_available(srch), f"search hymns without the collection must say hymns are not available: {blob(srch)[:200]}"
