"""Hymn search paging, hymns without stanzas, run_hymns_pipeline.py --force, search's collection list, and plain
link_text (follow-ups to the hymns acceptance tests)."""
from types import SimpleNamespace

import pytest

from tests.hymns_world import HYMNS_COLLECTION, dbs_at, hymn_key, run_script
from tests.scripture_world import EmbedHandler, blob, call_tools
from tools.hymn_tools import REORDER_WINDOW, congregational_first, page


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


def test_force_reembeds_every_record(hymns_loaded, music_world):
    db, client, env = hymns_loaded
    n = sum(1 for _ in music_world.entries())
    code, out = run_script("run_hymns_pipeline.py", "--db", db, env=env)
    assert code == 0 and "'loaded': 0" in out, out[-500:]
    before = EmbedHandler.calls
    code, out = run_script("run_hymns_pipeline.py", "--db", db, "--force", env=env)
    assert code == 0 and f"'loaded': {n}" in out, out[-500:]
    assert EmbedHandler.calls - before == n, "--force must embed every record again"
    assert client.collections.use(HYMNS_COLLECTION).aggregate.over_all(total_count=True).total_count == n


def test_unknown_collection_lists_hymns(hymns_loaded):
    _, _, env = hymns_loaded
    (r,) = call_tools(env, [("search", {"query": "faith", "collection": "nonexistent"})])
    assert r == ("Unknown collection 'nonexistent'. Valid: talks, paragraphs, citations, footnotes, "
                 "scripture_verses, scripture_chapters, hymns.")


def test_link_text_is_plain(hymn_tools, music_world):
    """link_text is the linkText as plain text: no-break spaces become spaces (the Church writes 'Isaiah\\xa060:1–3')."""
    assert music_world.song["the-morning-breaks"]["data"]["scriptures"][0]["linkText"] == "Isaiah\xa060:1–3"
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    (morning,) = hymn_tools([("get_hymn", {"book": "hymns", "number": "1"})])
    assert [x["link_text"] for x in morning["scriptures"]] == ["Isaiah 60:1–3", "3 Nephi 16:7–20"]
    assert not [x["link_text"] for r in results for x in r["scriptures"] if "\xa0" in x["link_text"]]
