"""An update that finds a newly released song fetches, builds and loads it (docs/hymns/ACCEPTANCE.md AC16, decision 8)."""
from tests.hymns_world import HYMNS_COLLECTION, NEW_SONG, build, dbs_at, fetch_into, hymn_key, run_script
from tests.scripture_world import blob, call_tools


def _count(client):
    return client.collections.use(HYMNS_COLLECTION).aggregate.over_all(total_count=True).total_count


def test_new_song_is_fetched_built_and_loaded(tmp_path, music_world, scripture_copy, weaviate_env):
    client, env = weaviate_env
    if client.collections.exists(HYMNS_COLLECTION):
        client.collections.delete(HYMNS_COLLECTION)
    book, slug = NEW_SONG
    number = next(n for n, s in music_world.songs[book] if s == slug)
    n = sum(1 for _ in music_world.entries())
    db = tmp_path / "hymns.db"
    try:
        for world, expected in ((music_world.without(book, slug), n - 1), (music_world, n)):
            code, out, _ = fetch_into(db, world)
            assert code == 0, out[-1500:]
            code, out = build(db, scripture_copy)
            assert code == 0, out[-1500:]
            code, out = run_script("run_hymns_pipeline.py", "--db", db, env=env)
            assert code == 0, out[-1500:]
            assert _count(client) == expected, f"Hymns holds {_count(client)} objects, the lists name {expected} songs"
        with dbs_at(db, scripture_copy):
            (r,) = call_tools(env, [("search", {"query": "A Quiet Night", "collection": "hymns", "alpha": 0.0,
                                                "book": book, "limit": 5})])
        assert isinstance(r, dict) and (book, number) in [hymn_key(x) for x in r.get("results", [])], \
            f"the newly released {book} #{number} must be searchable after the update: {blob(r)[:300]}"
    finally:
        if client.collections.exists(HYMNS_COLLECTION):
            client.collections.delete(HYMNS_COLLECTION)
