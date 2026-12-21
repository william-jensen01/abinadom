"""scripts/fetch_hymns.py against the fake Church music API.

No scripture.db, no Weaviate: only the fetcher and the raw layer of hymns.db (raw_latest)."""
import json

from tests.hymns_world import BOOKS, NEW_SONG, build, fetch_into, run_script, stored_listing
from tests.scripture_world import q, q1


def _latest(db, endpoint, identifier):
    row = q(db, "SELECT json FROM raw_latest WHERE endpoint=? AND identifier=? AND lang='eng'", (endpoint, identifier))
    return json.loads(row[0][0]) if row else None


def _world_slugs(world):
    return {s for b in BOOKS for _, s in world.songs[b]}


# ---------------------------------------------------------------------------
# The three book lists, English, URL-encoded, polite
# ---------------------------------------------------------------------------

def test_first_fetch_reads_the_three_lists_and_every_song(tmp_path, music_world):
    db = tmp_path / "hymns.db"
    code, out, api = fetch_into(db, music_world, fast=False)
    assert code == 0, out[-1500:]
    assert api.requests, "no request reached the (fake) Church music API at /media/music/api"
    # Every book's list, from both list endpoints
    assert set(api.of_type("songBookData")) >= set(BOOKS), f"songBookData requested for {api.of_type('songBookData')}"
    listed = set()
    for ident in api.of_type("songsFilteredList"):
        listed |= set(json.loads(ident).get("bookQueryList") or [])
    assert listed >= set(BOOKS), f"songsFilteredList must cover all three books; covered {sorted(listed)}"
    # One song record per listed slug (when-i-am-baptized is listed twice but is one slug)
    assert set(api.of_type("song")) == _world_slugs(music_world), \
        f"song records requested {sorted(set(api.of_type('song')) ^ _world_slugs(music_world))} differ from the lists"
    # English only, the project User-Agent, sequential and >= 0.2 s apart
    assert all(r["lang"] == "eng" for r in api.requests), f"requests without lang=eng: {[r['url'] for r in api.requests if r['lang'] != 'eng'][:3]}"
    assert all("lds-sci-mcp" in r["ua"] for r in api.requests), "requests must send the project User-Agent (utils.church_api)"
    times = [r["t"] for r in api.requests]
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert min(gaps) >= 0.2, f"requests closer than 0.2 s apart (min gap {min(gaps):.3f} s)"


def test_raw_layer_holds_the_responses_unmodified(hymns_fetched, music_world):
    """raw_latest(endpoint, identifier, lang, json): the responses as served."""
    for b in BOOKS:
        sbd = _latest(hymns_fetched, "songBookData", b)
        assert sbd is not None, f"songBookData for {b} not stored in raw_latest"
        assert [x["slug"] for x in sbd["data"][0]["songList"]] == [s for _, s in music_world.songs[b]]
        fl = stored_listing(hymns_fetched, b)
        assert fl is not None, f"songsFilteredList for {b} not stored under identifier={b!r}"
        assert {e["slug"] for e in fl["data"]} == {s for _, s in music_world.songs[b]}
        assert fl["total"] == len(fl["data"]), f"{b}: stored listing holds {len(fl['data'])} of {fl['total']} entries"
    for s in _world_slugs(music_world):
        assert _latest(hymns_fetched, "song", s) == music_world.song[s], f"raw song {s} is not the response, unmodified"
    assert q1(hymns_fetched, "SELECT COUNT(*) FROM raw_latest WHERE length(content_hash) != 64") == 0, \
        "content_hash must be a sha256 hex digest"


def test_listing_is_paged_until_total(tmp_path, music_world, scripture_copy):
    """A book whose listing is longer than one response holds: the fetcher pages with offset until it has the API's
    total, stores every page, and the build has every listed song."""
    world = music_world.copy()
    world.page_cap = 5            # the fixture Hymns list has 14 songs: at least three pages, whatever limit is asked
    n_hymns = len(world.songs["hymns"])
    assert n_hymns > 2 * world.page_cap, "the fixture world must need three pages for hymns"
    db = tmp_path / "hymns.db"
    code, out, api = fetch_into(db, world)
    assert code == 0, f"fetch_hymns.py must page through a long listing:\n{out[-1500:]}"
    offsets = sorted({int(json.loads(i).get("offset") or 0) for i in api.of_type("songsFilteredList")
                      if "hymns" in (json.loads(i).get("bookQueryList") or [])})
    assert offsets[:1] == [0] and len(offsets) >= 3, \
        f"songsFilteredList for hymns requested at offsets {offsets}: a {n_hymns}-entry list at 5 per page needs paging"
    fl = stored_listing(db, "hymns")
    assert fl is not None and [e["slug"] for e in fl["data"]] == [s for _, s in world.songs["hymns"]], \
        "the stored hymns listing must hold every page's entries, in order"
    code, out = build(db, scripture_copy)
    assert code == 0, out[-1500:]
    rows = set(q(db, "SELECT book_slug, number FROM hymn"))
    assert rows == {(b, n) for b, n, *_ in world.entries()}, \
        f"records differ from the lists after a paged fetch: {sorted(rows ^ {(b, n) for b, n, *_ in world.entries()})}"


def test_listing_requests_carry_limit_and_order(tmp_path, music_world):
    """The live API answers 500 to a listing filter without limit or orderByKey (live 2026-12-12)."""
    _, _, api = fetch_into(tmp_path / "hymns.db", music_world)
    assert api.of_type("songsFilteredList"), "no songsFilteredList request was made"
    for ident in api.of_type("songsFilteredList"):
        f = json.loads(ident)
        assert "limit" in f and "orderByKey" in f, f"songsFilteredList filter without limit or orderByKey: {ident}"


# ---------------------------------------------------------------------------
# Incremental updates and --refresh
# ---------------------------------------------------------------------------

def test_second_run_fetches_only_new_songs(tmp_path, music_world):
    db = tmp_path / "hymns.db"
    book, new = NEW_SONG
    before = music_world.without(book, new)
    code, out, api = fetch_into(db, before)
    assert code == 0, out[-1500:]
    assert new not in api.of_type("song")

    code, out, api = fetch_into(db, music_world)          # the Church has released one more song
    assert code == 0, out[-1500:]
    assert set(api.of_type("songBookData")) >= set(BOOKS), "every run must re-read the three book lists"
    assert api.of_type("song") == [new], f"a re-run must fetch only the new song; fetched {api.of_type('song')}"
    assert _latest(db, "song", new) == music_world.song[new]

    code, out, api = fetch_into(db, music_world)          # nothing new
    assert code == 0, out[-1500:]
    assert api.of_type("song") == [], f"nothing new, yet songs were fetched again: {api.of_type('song')}"


def test_a_db_from_before_the_study_pages_gets_only_them(tmp_path, music_world):
    """An installed hymns.db (or an older release) has every song but no "About the Hymns" page."""
    from utils import raw_store
    db = tmp_path / "hymns.db"
    code, out, _ = fetch_into(db, music_world)
    assert code == 0, out[-1500:]
    conn = raw_store.connect(str(db))
    conn.execute("DELETE FROM raw_response WHERE endpoint = 'about'")
    conn.commit()
    conn.close()
    code, out, api = fetch_into(db, music_world)
    assert code == 0, out[-1500:]
    assert api.of_type("song") == [] and sorted(api.of_type("about")) == sorted(music_world.about)
    code, out, api = fetch_into(db, music_world)
    assert code == 0 and api.of_type("about") == [], "a stored page is not fetched again"


def test_refresh_refetches_every_song(tmp_path, music_world):
    db = tmp_path / "hymns.db"
    code, out, _ = fetch_into(db, music_world)
    assert code == 0, out[-1500:]
    changed = music_world.copy()
    slug = "the-morning-breaks"
    changed.song[slug]["data"]["title"] = "The Morning Breaks (corrected)"
    page = next(u for u in changed.about if "1208" in u)
    changed.about[page] = changed.about[page].replace("Fisk Jubilee Singers", "Fisk Jubilee Choir!!")
    code, out, api = fetch_into(db, changed, "--refresh")
    assert code == 0, out[-1500:]
    assert set(api.of_type("song")) == _world_slugs(music_world), "--refresh must re-fetch every listed song"
    assert _latest(db, "song", slug)["data"]["title"] == "The Morning Breaks (corrected)", \
        "--refresh must store a changed song record as the latest"
    assert "1 \"About the Hymns\" page(s) stored" in out, \
        f"--refresh stores the one page that changed: {out[-300:]}"


# ---------------------------------------------------------------------------
# Loud failures, nothing partial
# ---------------------------------------------------------------------------

def _good_then(tmp_path, world, broken):
    """Fetch `world` into a fresh db, then fetch `broken`; returns (db, code, output) of the second run."""
    db = tmp_path / "hymns.db"
    code, out, _ = fetch_into(db, world)
    assert code == 0, out[-1500:]
    code, out, _ = fetch_into(db, broken)
    return db, code, out


def test_song_book_list_shape_change_fails_loudly(tmp_path, music_world):
    broken = music_world.copy()
    lst = broken.book_list["hymns"]["data"][0]
    lst["songs"] = lst.pop("songList")
    db, code, out = _good_then(tmp_path, music_world, broken)
    assert code != 0, f"a songBookData without data[0].songList must fail the fetch:\n{out[-800:]}"
    assert "songBookData" in out and "songList" in out, f"the error must name the endpoint and the missing key:\n{out[-800:]}"
    old = _latest(db, "songBookData", "hymns")
    assert old is not None and "songList" in old["data"][0], "a malformed response must never become the stored latest"


def test_listing_shape_change_fails_loudly(tmp_path, music_world):
    broken = music_world.copy()
    del broken.listing[("hymns", "the-spirit-of-god")]["songNumber"]
    db, code, out = _good_then(tmp_path, music_world, broken)
    assert code != 0, f"a listing entry without songNumber must fail the fetch:\n{out[-800:]}"
    assert "songsFilteredList" in out and "songNumber" in out, f"the error must name the endpoint and the key:\n{out[-800:]}"
    old = stored_listing(db, "hymns")
    assert old is not None and all("songNumber" in e for e in old["data"]), "a malformed listing must never become the stored latest"


def test_song_shape_change_fails_loudly_and_build_refuses_partial_data(tmp_path, music_world, scripture_copy):
    book, new = NEW_SONG
    broken = music_world.copy()
    del broken.song[new]["data"]["verses"]
    db, code, out = _good_then(tmp_path, music_world.without(book, new), broken)
    assert code != 0, f"a song record without verses must fail the fetch:\n{out[-800:]}"
    assert new in out and "verses" in out, f"the error must name the song and the missing key:\n{out[-800:]}"
    assert _latest(db, "song", new) is None, "a malformed song record must not be stored"
    lists_new = any(x["slug"] == new for x in _latest(db, "songBookData", book)["data"][0]["songList"])
    code, out = run_script("build_hymns.py", "--db", db, "--scripture-db", scripture_copy)
    if lists_new:   # the stored book list names a song with no stored record: building would leave it out
        assert code != 0, "a build with a listed song that has no stored record must fail, not build a partial hymns db"
        assert new in out, f"the build error must name the song: {out[-800:]}"
    else:           # the failed run kept the previous lists as they were: the previous, complete data builds
        assert code == 0, out[-800:]


def test_listing_missing_a_listed_song_fails_loudly(tmp_path, music_world):
    broken = music_world.copy()
    broken.unlisted.add(("childrens-songbook", "a-song-of-thanks"))
    _, code, out = _good_then(tmp_path, music_world, broken)
    assert code != 0, "songsFilteredList lacking a song songBookData lists must fail (no number/section/tags for it)"
    assert "a-song-of-thanks" in out, f"the error must name the song: {out[-800:]}"


def test_http_error_fails_loudly(tmp_path, music_world):
    from tests.hymns_world import FakeMusicAPI
    db = tmp_path / "hymns.db"
    with FakeMusicAPI(music_world) as api:
        api.fail[("song", "the-morning-breaks")] = 500
        code, out = run_script("fetch_hymns.py", "--db", db)
    assert code != 0, "a song that cannot be fetched must fail the run"
    assert "the-morning-breaks" in out, f"the error must name the song: {out[-800:]}"


def test_study_page_that_cannot_be_fetched_fails_loudly(tmp_path, music_world, scripture_copy):
    """Neither a refused page nor an answer that is another page is stored, and the hymn is not built without it."""
    from tests.hymns_world import FakeMusicAPI
    page = next(u for u in music_world.about if "1208" in u)
    moved = music_world.copy()
    moved.about[page] = next(t for u, t in music_world.about.items() if "1212" in u)
    for world, fail in ((music_world, {("about", page): 404}), (moved, {})):
        db = tmp_path / f"{len(fail)}.db"
        with FakeMusicAPI(world) as api:
            api.fail.update(fail)
            code, out = run_script("fetch_hymns.py", "--db", db)
        assert code != 0 and page in out, f"the error must name the page: {out[-800:]}"
        assert q(db, "SELECT 1 FROM raw_latest WHERE identifier = ?", (page,)) == []
        code, _ = build(db, scripture_copy)
        assert code != 0, "a hymn whose page is missing must not be built"
