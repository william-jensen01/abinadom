"""Updates follow the lists (docs/hymns/ACCEPTANCE.md AC7, AC16, decision 8): a newly released song is fetched,
built and loaded; a song a list drops leaves hymns.db and Weaviate."""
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


def test_dropped_song_leaves_hymns_db_and_weaviate(tmp_path, music_world, scripture_copy, weaviate_env):
    """A song a list no longer names is gone after the next fetch, build and load: not in hymns.db, not found by
    get_hymn, not an object in Hymns, no search hit (AC7, AC16)."""
    from tests.scripture_world import q
    client, env = weaviate_env
    if client.collections.exists(HYMNS_COLLECTION):
        client.collections.delete(HYMNS_COLLECTION)
    book, slug = NEW_SONG
    number = next(n for n, s in music_world.songs[book] if s == slug)
    n = sum(1 for _ in music_world.entries())
    db = tmp_path / "hymns.db"
    try:
        for world, expected in ((music_world, n), (music_world.without(book, slug), n - 1)):
            code, out, _ = fetch_into(db, world)
            assert code == 0, out[-1500:]
            code, out = build(db, scripture_copy)
            assert code == 0, out[-1500:]
            code, out = run_script("run_hymns_pipeline.py", "--db", db, env=env)
            assert code == 0, out[-1500:]
            assert _count(client) == expected, f"Hymns holds {_count(client)} objects, the lists name {expected} songs"
        assert (book, number) not in set(q(db, "SELECT book_slug, number FROM hymn")), \
            f"{book} #{number} was dropped from its list but is still a record in hymns.db"
        with dbs_at(db, scripture_copy):
            hymn, r = call_tools(env, [
                ("get_hymn", {"book": book, "number": number}),
                ("search", {"query": "A Quiet Night", "collection": "hymns", "alpha": 0.0, "book": book, "limit": 50}),
            ])
        assert isinstance(hymn, str), f"get_hymn must not find the dropped {book} #{number}: {blob(hymn)[:300]}"
        hits = [hymn_key(x) for x in r.get("results", [])] if isinstance(r, dict) else []
        assert isinstance(r, dict) or (isinstance(r, str) and "no results" in r.lower()), \
            f"search after the update must return results or the usual no-results message: {blob(r)[:300]}"
        assert (book, number) not in hits, f"the dropped {book} #{number} must not be a search hit: {blob(r)[:300]}"
    finally:
        if client.collections.exists(HYMNS_COLLECTION):
            client.collections.delete(HYMNS_COLLECTION)
