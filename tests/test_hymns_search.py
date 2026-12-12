"""search(collection="hymns") on the embedded Weaviate with the fake embedder.

The fixture hymns are loaded by run_hymns_pipeline.py (fixture hymns_loaded). Keyword queries (alpha 0) make ranks
exact; the fake embedder (hashed bag of words) gives the congregational version and its arrangement the same vector,
so their order can only come from the implementation's own rule."""
from types import SimpleNamespace

import pytest

from tests.hymns_world import (BOOKS, HYMNS_COLLECTION, PLAIN_TITLES, expected_notes, expected_stanzas, hymn_key,
                               lines_of, paragraphs, plain, run_script, stanza_key, topic_matches)
from tests.scripture_world import blob, call_tools
from tools.hymn_tools import REORDER_WINDOW, congregational_first, page


def _search(env, **args):
    (r,) = call_tools(env, [("search", dict(collection="hymns", **args))])
    return r


def _results(r):
    assert isinstance(r, dict) and isinstance(r.get("results"), list), f"search must return JSON results: {blob(r)[:300]}"
    return r["results"]


def _keys(r):
    return [hymn_key(x) for x in _results(r)]


def _world_keys(world, pred=lambda b, entry: True):
    return {(b, n) for b, n, s, entry, song in world.entries() if pred(b, entry)}


# ---------------------------------------------------------------------------
# One Weaviate object per hymn record
# ---------------------------------------------------------------------------

def test_one_object_per_record(hymns_loaded, music_world):
    db, client, env = hymns_loaded
    n = sum(1 for _ in music_world.entries())
    assert client.collections.use(HYMNS_COLLECTION).aggregate.over_all(total_count=True).total_count == n, \
        f"the Hymns collection must hold one object per (book, number): {n}"
    code, out = run_script("run_hymns_pipeline.py", "--db", db, env=env)
    assert code == 0, out[-1500:]
    assert client.collections.use(HYMNS_COLLECTION).aggregate.over_all(total_count=True).total_count == n, \
        "loading again must not duplicate objects"


# ---------------------------------------------------------------------------
# One result per hymn, showing its best stanza
# ---------------------------------------------------------------------------

def test_lyric_line_finds_its_hymn_and_stanza(hymns_loaded, music_world):
    _, _, env = hymns_loaded
    line = "The clouds of error disappear Before the rays of truth divine"   # fact: hymns #1, verse 2
    r = _search(env, query=line, alpha=0.0, limit=5)
    top = _results(r)[0]
    assert hymn_key(top) == ("hymns", "1") and top.get("title") == "The Morning Breaks", f"top result: {blob(top)[:300]}"
    verse2 = expected_stanzas(music_world.song["the-morning-breaks"]["data"])[1]
    assert lines_of(top.get("snippet")) == [" ".join(x.split()) for x in verse2["lines"]], \
        f"the snippet must be the best-matching stanza (verse 2): {top.get('snippet')!r}"
    stanza = top.get("stanza") or {}
    assert stanza_key(stanza) == ("Verse", 2), f"stanza needs type and (on a Verse) number; extra keys allowed: {stanza}"


def test_one_result_per_hymn(hymns_loaded):
    _, _, env = hymns_loaded
    keys = _keys(_search(env, query="Zion", alpha=0.0, limit=20))   # "Zion" is in several stanzas of #1 and #13
    assert keys and len(keys) == len(set(keys)), f"each hymn at most once: {keys}"
    keys = _keys(_search(env, query="Zion light truth glory", limit=20))
    assert keys and len(keys) == len(set(keys)), f"each hymn at most once (hybrid): {keys}"


def test_tags_are_searched(hymns_loaded):
    _, _, env = hymns_loaded
    # fact: "happiness" is a tag of hymns #227 only, and is in no fixture hymn's title or stanzas
    assert _keys(_search(env, query="happiness", alpha=0.0, limit=5))[:1] == [("hymns", "227")]


def test_notes_are_not_searched(hymns_loaded, music_world):
    """A query matching only a hymn's Instructions note does not find that hymn (notes are shown by get_hymn, not
    searched)."""
    _, _, env = hymns_loaded
    fount = music_world.song["come-thou-fount-of-every-blessing"]["data"]
    entry = music_world.listing[("hymns-for-home-and-church", "come-thou-fount-of-every-blessing")]
    words = ["memorial", "battle", "remind", "stone"]       # fact: words of HFHC #1001's Instructions note
    note = " ".join(expected_notes(fount)).lower()
    assert all(w in note for w in words)
    elsewhere = " ".join([plain(song["title"]) for *_, song in music_world.entries()]
                         + [p for *_, song in music_world.entries() for v in song["verses"]
                            if v["verseType"] != "Instructions" for p in paragraphs(v["verseBody"])]
                         + [x for *_, e, song in music_world.entries() for x in e["tags"] + [e["bookSectionTitle"]]
                            + paragraphs(song["fullCreditsText"]) + [t["name"] for t in song["tunes"]]]).lower()
    assert not [w for w in words if w in elsewhere], "the words must occur only in the note, so only a note can match"
    assert entry["songNumber"] == "1001"
    r = _search(env, query=" ".join(words), alpha=0.0, limit=20)
    keys = [hymn_key(x) for x in r.get("results", [])] if isinstance(r, dict) else []
    assert isinstance(r, dict) or (isinstance(r, str) and "no results" in r.lower()), blob(r)[:300]
    assert ("hymns-for-home-and-church", "1001") not in keys, f"found through its note: {keys}"


def _ranked(r):
    return [(hymn_key(x), x.get("relevance")) for x in _results(r)]


def test_default_alpha_is_0_4(hymns_loaded):
    """search(collection="hymns") without alpha is the same search as alpha=0.4; the talk default
    0.7 and 0.5 give different scores for this query (else the test could not tell them apart)."""
    _, _, env = hymns_loaded
    q = dict(query="the Lord is my shepherd in the midst of affliction", limit=20)
    default, a04, a05, a07 = (_search(env, **q), _search(env, alpha=0.4, **q), _search(env, alpha=0.5, **q),
                              _search(env, alpha=0.7, **q))
    assert all(x.get("relevance") is not None for x in _results(default)), "query results carry relevance"
    assert _ranked(default) == _ranked(a04), f"default {_ranked(default)[:4]} != alpha 0.4 {_ranked(a04)[:4]}"
    assert _ranked(a04) != _ranked(a05) and _ranked(a04) != _ranked(a07), \
        "control: alpha 0.4, 0.5 and 0.7 must differ on this query for the test to mean anything"


def test_hybrid_search_runs(hymns_loaded):
    _, _, env = hymns_loaded
    r = _search(env, query="the Lord is my shepherd", limit=5)
    assert r.get("search_mode") == "hybrid" and _results(r), blob(r)[:300]


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------

def _browse(env, **filters):
    r = _search(env, query="", limit=20, **filters)
    return set(_keys(r)), r.get("total")


@pytest.mark.parametrize("book", ["childrens-songbook", "Children’s Songbook", "Children's Songbook"])
def test_book_filter(hymns_loaded, music_world, book):
    _, _, env = hymns_loaded
    want = _world_keys(music_world, lambda b, e: b == "childrens-songbook")
    got, total = _browse(env, book=book)
    assert got == want and total == len(want), f"book={book!r}: {sorted(got)} (total {total})"


def test_book_filter_with_a_query(hymns_loaded):
    _, _, env = hymns_loaded
    keys = _keys(_search(env, query="I am a child of God", alpha=0.0, book="hymns", limit=10))
    assert keys and all(b == "hymns" for b, _ in keys), keys
    assert ("hymns", "301") in keys


@pytest.mark.parametrize("topic", ["faith", "FAITH", "Faith"])
def test_topic_filter_ignores_capitals(hymns_loaded, music_world, topic):
    _, _, env = hymns_loaded
    want = _world_keys(music_world, lambda b, e: any(topic_matches("faith", t) for t in e["tags"]))
    assert ("childrens-songbook", "122a") in want      # fact: its only faith tag is "Articles of Faith"
    got, total = _browse(env, topic=topic)
    assert got == want and total == len(want), f"topic={topic!r}: missing {sorted(want - got)}, extra {sorted(got - want)}"


def test_topic_filter_matches_whole_words(hymns_loaded, music_world):
    _, _, env = hymns_loaded
    want = _world_keys(music_world, lambda b, e: any(topic_matches("christ", t) for t in e["tags"]))
    assert ("hymns", "209") not in want and ("hymns", "1") in want   # fact: #209's tags have "Christmas", no "Christ"
    got, total = _browse(env, topic="christ")
    assert ("hymns", "209") not in got, "topic 'christ' must not match the tag 'Christmas' (whole words)"
    assert got == want and total == len(want), f"topic='christ': missing {sorted(want - got)}, extra {sorted(got - want)}"


def test_topic_filter_multi_word(hymns_loaded, music_world):
    _, _, env = hymns_loaded
    want = _world_keys(music_world, lambda b, e: any(topic_matches("plan of salvation", t) for t in e["tags"]))
    assert want
    got, _ = _browse(env, topic="plan of salvation")
    assert got == want, f"missing {sorted(want - got)}, extra {sorted(got - want)}"


def test_section_filter(hymns_loaded, music_world):
    _, _, env = hymns_loaded
    want = _world_keys(music_world, lambda b, e: e["bookSectionTitle"] == "Restoration")
    assert want == {("hymns", "1"), ("hymns", "2"), ("hymns", "13")}   # fact: listing bookSectionTitle
    got, total = _browse(env, section="Restoration")
    assert got == want and total == len(want), sorted(got)


@pytest.mark.parametrize("section", ["Christmas", "CHRISTMAS", "easter", "Easter and Christmas", "Christ"])
def test_section_filter_matches_whole_words(hymns_loaded, music_world, section):
    """section ignores capitals and matches whole words, like topic: "Easter" matches "Easter" and "Easter and
    Christmas"; "Christ" matches neither."""
    _, _, env = hymns_loaded
    want = _world_keys(music_world, lambda b, e: topic_matches(section, e["bookSectionTitle"]))
    # fact: hymns #209 is in "Christmas", HFHC #1212 in "Easter and Christmas" (listing bookSectionTitle)
    if section.lower() == "christmas":
        assert {("hymns", "209"), ("hymns-for-home-and-church", "1212")} <= want
    r = _search(env, query="", limit=20, section=section)
    if not want:
        got = set(_keys(r)) if isinstance(r, dict) else set()
        assert isinstance(r, dict) or (isinstance(r, str) and "no results" in r.lower()), blob(r)[:300]
        assert not got, f"section={section!r} must match whole words only: {sorted(got)}"
        return
    got, total = set(_keys(r)), r.get("total")
    assert got == want and total == len(want), f"section={section!r}: missing {sorted(want - got)}, extra {sorted(got - want)}"


def test_filters_combine(hymns_loaded, music_world):
    _, _, env = hymns_loaded
    want = _world_keys(music_world, lambda b, e: b == "hymns" and any(topic_matches("faith", t) for t in e["tags"]))
    got, _ = _browse(env, book="hymns", topic="faith")
    assert got == want, sorted(got)
    keys = _keys(_search(env, query="Zion", alpha=0.0, topic="faith", limit=20))
    assert keys and set(keys) <= _world_keys(music_world, lambda b, e: any(topic_matches("faith", t) for t in e["tags"]))


def test_unknown_book_is_a_message(hymns_loaded):
    _, _, env = hymns_loaded
    r = _search(env, query="faith", book="Psalter")
    assert isinstance(r, str) and "Traceback" not in r and all(b in r or PLAIN_TITLES[b] in r for b in BOOKS), \
        f"an unknown hymn book must be refused, naming the valid ones: {blob(r)[:300]}"


# ---------------------------------------------------------------------------
# Talk-only and scripture-only parameters
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("arg,value", [("speaker", "Holland"), ("year", 2020), ("season", "April"),
                                       ("session", "Sun AM"), ("cites_scripture", True), ("year_from", 2000),
                                       ("year_to", 2010), ("volume", "Book of Mormon"), ("chapter", 1),
                                       ("variant", "jst"), ("group_by_talk", True),
                                       ("content_type", "sermon")])
def test_other_collections_parameters_are_refused(hymns_loaded, arg, value):
    _, _, env = hymns_loaded
    r = _search(env, query="faith", **{arg: value})
    named = arg in r if isinstance(r, str) else False
    if arg in ("year_from", "year_to") and isinstance(r, str):
        named = named or "year_from/to" in r          # the wording the existing scripture refusal uses
    assert isinstance(r, str) and named and "Traceback" not in r, \
        f"search(collection='hymns', {arg}=...) must be refused with a message naming {arg!r}: {blob(r)[:300]}"


@pytest.mark.parametrize("collection,arg", [("paragraphs", "topic"), ("talks", "section"), ("citations", "topic")])
def test_hymn_filters_are_refused_elsewhere(hymns_loaded, collection, arg):
    _, _, env = hymns_loaded
    (r,) = call_tools(env, [("search", {"query": "faith", "collection": collection, arg: "faith"})])
    assert isinstance(r, str) and arg in r and "Traceback" not in r, \
        f"{arg} applies only to collection='hymns'; on {collection} it must be refused by name: {blob(r)[:300]}"


# ---------------------------------------------------------------------------
# The congregational version ranks above its arrangement
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("query,cong,arr", [
    ("It speaks of Joseph’s seed And makes the remnant known", "13", "328"),        # fact: verse 3 of both
    ("In the midst of affliction my table is spread", "108", "316"),               # fact: verse 3 of both
])
@pytest.mark.parametrize("alpha", [0.0, 0.5])
def test_congregational_ranks_above_its_arrangement(hymns_loaded, query, cong, arr, alpha):
    _, _, env = hymns_loaded
    keys = _keys(_search(env, query=query, alpha=alpha, limit=20))
    assert ("hymns", cong) in keys and ("hymns", arr) in keys, f"both versions must be found: {keys}"
    assert keys.index(("hymns", cong)) < keys.index(("hymns", arr)), \
        f"#{cong} (congregational) must rank above #{arr} (its arrangement): {keys}"


def test_hymn_without_stanzas_has_no_stanza_key(hymns_loaded, music_world):
    """Children's #296 (Air from Orpheus) has only an Instructions note: snippet "" and no stanza key."""
    _, _, env = hymns_loaded
    assert [v["verseType"] for v in music_world.song["air-from-orpheus"]["data"]["verses"]] == ["Instructions"]
    browse, query = call_tools(env, [
        ("search", {"collection": "hymns", "query": "", "book": "childrens-songbook", "limit": 20}),
        ("search", {"collection": "hymns", "query": "Air from Orpheus", "alpha": 0.0, "limit": 3}),
    ])
    for r in (browse, query):
        hit = next(x for x in r["results"] if hymn_key(x) == ("childrens-songbook", "296"))
        assert hit["snippet"] == "" and "stanza" not in hit, blob(hit)
        others = [x for x in r["results"] if hymn_key(x) != ("childrens-songbook", "296")]
        assert all(x.get("stanza", {}).get("type") for x in others), "hymns with stanzas keep their stanza"


def test_unknown_collection_lists_hymns(hymns_loaded):
    _, _, env = hymns_loaded
    (r,) = call_tools(env, [("search", {"query": "faith", "collection": "nonexistent"})])
    assert r == ("Unknown collection 'nonexistent'. Valid: talks, paragraphs, citations, footnotes, "
                 "scripture_verses, scripture_chapters, hymns.")


# Paging: pages agree with one long read

def _hits(n, arrangement_at, congregational_at):
    """n ranked fake results; the one at `arrangement_at` is an arrangement of the one at `congregational_at`."""
    objs = [SimpleNamespace(properties={"book": "hymns", "number": str(i), "arrangement_of": ""}) for i in range(n)]
    objs[arrangement_at].properties["arrangement_of"] = f"hymns/{congregational_at}"
    return objs


def _numbers(objs):
    return [o.properties["number"] for o in objs]


@pytest.mark.parametrize("below", [1, 15, REORDER_WINDOW, REORDER_WINDOW + 1, 24])
@pytest.mark.parametrize("limit", [1, 3, 5, 7, 20])
def test_pages_agree(below, limit):
    """Reading page after page gives every result exactly once, in the same order as one long read."""
    full = _hits(60, 3, 3 + below)
    whole = _numbers(congregational_first(full))
    seen, offset = [], 0
    while offset < len(full):
        seen += _numbers(page(full, offset, limit))
        offset += limit
    assert seen == whole, f"pages {seen} differ from the whole ranking {whole}"
    assert sorted(seen, key=int) == [str(i) for i in range(60)], "a result is repeated or skipped across pages"
    if below <= REORDER_WINDOW:
        assert whole.index(str(3 + below)) == whole.index("3") - 1, "the congregational version goes right above"
    else:
        assert whole == [str(i) for i in range(60)], "a congregational version too far below is not moved"


def test_congregational_already_above_stays():
    full = _hits(10, 6, 2)
    assert _numbers(congregational_first(full)) == [str(i) for i in range(10)]
