"""search(collection="hymns"): its rules called directly (tools/hymn_tools.py, the filter words of
config/hymn_books.py and loaders/hymn_loader.py), then end to end on the embedded Weaviate with the fake embedder.

The fixture hymns are loaded by run_hymns_pipeline.py (fixture hymns_loaded). Keyword queries (alpha 0) make ranks
exact. How a congregational version ranks against its arrangement on real vectors is checked by the replica scenarios
(scenarios/hymns.toml); here only congregational_first's own rule is."""
import json
from types import SimpleNamespace

import pytest

import tools.hymn_tools as hymn_tools
from loaders.hymn_loader import prepare_hymn
from scripts.build_hymns import hymn_row
from tests.hymns_world import BOOKS, FIXTURE_DIR, HYMNS_COLLECTION, PLAIN_TITLES, hymn_key, run_script
from tests.scripture_world import blob, call_tools
from tools.hymn_tools import REORDER_WINDOW, _filters, best_stanza, congregational_first, page

HFHC, HYMNS, CHILDREN = "hymns-for-home-and-church", "hymns", "childrens-songbook"


# ---------------------------------------------------------------------------
# The best-matching stanza
# ---------------------------------------------------------------------------

def _stanzas(slug):
    data = json.loads((FIXTURE_DIR / f"song.{slug}.json").read_text())
    row, _ = hymn_row("b", "n", slug, {"bookSectionTitle": "", "tags": []}, data["data"],
                      SimpleNamespace(resolve=lambda url: []))
    return json.loads(row["stanzas_json"])


def _key(stanza):
    return None if stanza is None else (stanza["type"], stanza.get("number"))


@pytest.mark.parametrize("slug,query,stanza", [
    # fact: hymns #1, verse 2
    ("the-morning-breaks", "The clouds of error disappear Before the rays of truth divine", ("Verse", 2)),
    ("the-morning-breaks", "Zion's light is bursting forth", ("Verse", 5)),
    # "the" is in verses 1-3, "Gentile" in 3 and 4, "nations" in 2 and 4: each verse holds two of the words, and verse
    # 4's are the rarer ones
    ("the-morning-breaks", "the Gentile nations", ("Verse", 4)),
    # the four choruses are identical: a tie goes to the first
    ("the-spirit-of-god", "Hosanna to God and the Lamb", ("Chorus", None)),
    ("the-morning-breaks", "xyzzy", ("Verse", 1)),
    ("the-morning-breaks", "", ("Verse", 1)),
    ("air-from-orpheus", "Air from Orpheus", None),        # Instructions only: no stanza
])
def test_best_stanza(slug, query, stanza):
    stanzas = _stanzas(slug)
    best = best_stanza(query, stanzas)
    assert _key(best) == stanza
    if slug == "the-spirit-of-god":
        assert best is stanzas[1]


# ---------------------------------------------------------------------------
# Topic and section filters: whole words, any capitals
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value,phrase", [
    ("faith", "faith"), ("FAITH", "faith"), ("Faith", "faith"), ("plan of  Salvation", "plan of salvation"),
    ("God's love", "god s love"),
])
def test_filter_value_is_its_lowercase_words(value, phrase):
    for name, prop in (("topic", "topic_runs"), ("section", "section_runs")):
        f = _filters(None, **{"topic": None, "section": None, name: value})
        assert (f.target, f.value) == (prop, [phrase])


@pytest.mark.parametrize("args,message", [
    (dict(book=None, topic="!!", section=None), "topic needs at least one word."),
    (dict(book=None, topic=None, section=" "), "section needs at least one word."),
    (dict(book="Psalter", topic=None, section=None), "Unknown hymn book 'Psalter'. Use one of: hymns-for-home-and-church "
                                                     "(Hymns for Home and Church), hymns (Hymns), childrens-songbook "
                                                     "(Children’s Songbook)."),
])
def test_filter_messages(args, message):
    assert _filters(**args) == message


def _runs(tags=(), section=""):
    return prepare_hymn({"book_slug": "b", "number": "1", "slug": "s", "title": "T", "section": section,
                         "stanzas_json": "[]", "topics_json": json.dumps(list(tags)), "hymn_id": 1,
                         "arrangement_of_book": None, "arrangement_of_number": None})[1]


@pytest.mark.parametrize("phrase,tag,matches", [
    ("faith", "faith", True),
    ("faith", "Articles of Faith", True),        # fact: #122a's only faith tag is "Articles of Faith"
    ("christ", "Christmas", False),              # fact: #209's tags have "Christmas", no "Christ"
    ("christ", "Jesus Christ", True),
    ("christ", "Atonement of Jesus Christ", True),
    ("jesus christ", "Atonement of Jesus Christ", True),
    ("plan of salvation", "plan of salvation", True),
    ("salvation plan", "plan of salvation", False),
    ("love", "God's love", True),
    ("god s love", "God's love", True),
    ("happiness", "happiness", True),
    ("happy", "happiness", False),
])
def test_topic_runs(phrase, tag, matches):
    assert (phrase in _runs(tags=[tag])["topic_runs"]) is matches


@pytest.mark.parametrize("phrase,section,matches", [
    # fact: hymns #209 is in "Christmas", HFHC #1212 in "Easter and Christmas" (listing bookSectionTitle)
    ("christmas", "Christmas", True),
    ("christmas", "Easter and Christmas", True),
    ("easter", "Easter and Christmas", True),
    ("easter and christmas", "Easter and Christmas", True),
    ("christ", "Easter and Christmas", False),
    ("christ", "Christmas", False),
    ("children s songs", "Children’s Songs", True),
])
def test_section_runs(phrase, section, matches):
    assert (phrase in _runs(section=section)["section_runs"]) is matches


# ---------------------------------------------------------------------------
# The default alpha
# ---------------------------------------------------------------------------

def test_default_alpha_is_0_4(monkeypatch):
    """search(collection="hymns") without alpha runs the hybrid query with alpha 0.4."""
    seen = []
    col = SimpleNamespace(
        aggregate=SimpleNamespace(over_all=lambda **kw: SimpleNamespace(total_count=0)),
        query=SimpleNamespace(hybrid=lambda **kw: seen.append(kw["alpha"]) or SimpleNamespace(objects=[])))
    client = SimpleNamespace(collections=SimpleNamespace(use=lambda name: col))
    monkeypatch.setattr(hymn_tools, "get_embedding_function", lambda **kw: lambda texts: [[0.0] for _ in texts])
    assert hymn_tools.search(client, "the Lord is my shepherd") == "No results found."
    assert hymn_tools.search(client, "the Lord is my shepherd", alpha=0.7) == "No results found."
    assert seen == [0.4, 0.7]


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------

def _search(env, **args):
    (r,) = call_tools(env, [("search", dict(collection="hymns", **args))])
    return r


def _results(r):
    assert isinstance(r, dict) and isinstance(r.get("results"), list), f"search must return JSON results: {blob(r)[:300]}"
    return r["results"]


def _keys(r):
    return [hymn_key(x) for x in _results(r)]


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

def test_lyric_line_finds_its_hymn_and_stanza(hymns_loaded):
    _, _, env = hymns_loaded
    r = _search(env, query="The clouds of error disappear Before the rays of truth divine", alpha=0.0, limit=5)
    top = _results(r)[0]
    assert hymn_key(top) == ("hymns", "1") and top.get("title") == "The Morning Breaks", f"top result: {blob(top)[:300]}"
    assert top["snippet"].split("\n") == ["The clouds of error disappear", "Before the rays of truth divine;",
                                          "The glory bursting from afar,", "The glory bursting from afar",
                                          "Wide o’er the nations soon will shine."], top["snippet"]
    assert top["stanza"] == {"type": "Verse", "number": 2}, top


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


def test_notes_are_not_searched(hymns_loaded):
    """A query matching only a hymn's Instructions note does not find that hymn (notes are shown by get_hymn, not
    searched)."""
    _, _, env = hymns_loaded
    words = ["memorial", "battle", "remind", "stone"]       # fact: words of HFHC #1001's Instructions note
    fount = json.loads((FIXTURE_DIR / "song.come-thou-fount-of-every-blessing.json").read_text())
    (note,) = [v for v in fount["data"]["verses"] if v["verseType"] == "Instructions"]
    assert all(w in note["verseBody"].lower() for w in words)
    note["verseBody"] = ""
    elsewhere = [json.dumps(fount, ensure_ascii=False).lower()] + [
        p.read_text().lower() for p in sorted(FIXTURE_DIR.glob("*.json"))
        if p.name.startswith(("song.", "listing.")) and p.name != "song.come-thou-fount-of-every-blessing.json"]
    assert not [w for w in words if any(w in text for text in elsewhere)], \
        "the words must occur only in the note, so only a note can match"
    r = _search(env, query=" ".join(words), alpha=0.0, limit=20)
    keys = [hymn_key(x) for x in r.get("results", [])] if isinstance(r, dict) else []
    assert isinstance(r, dict) or (isinstance(r, str) and "no results" in r.lower()), blob(r)[:300]
    assert ("hymns-for-home-and-church", "1001") not in keys, f"found through its note: {keys}"


def test_study_page_is_searched_only_when_named(hymns_loaded):
    """"About the Hymns" #1208 tells of the Fisk Jubilee Singers, whom no hymn names. Its prose must not compete with
    lyrics in an ordinary search; asked for, it finds the hymn and shows the paragraph."""
    _, _, env = hymns_loaded
    ask = dict(query="Fisk Jubilee Singers", alpha=0.0, limit=5)
    assert _search(env, **ask) == "No results found."
    r = _results(_search(env, query_properties=["about"], **ask))
    assert [hymn_key(x) for x in r] == [(HFHC, "1208")]
    assert r[0]["about"].startswith("Dedicated educator and musicologist John W. Work II"), r[0]["about"]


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
def test_book_filter(hymns_loaded, book):
    _, _, env = hymns_loaded
    want = {(CHILDREN, n) for n in ("2", "20a", "103", "110", "122a", "296")}
    got, total = _browse(env, book=book)
    assert got == want and total == len(want), f"book={book!r}: {sorted(got)} (total {total})"


def test_book_filter_with_a_query(hymns_loaded):
    _, _, env = hymns_loaded
    keys = _keys(_search(env, query="I am a child of God", alpha=0.0, book="hymns", limit=10))
    assert keys and all(b == "hymns" for b, _ in keys), keys
    assert ("hymns", "301") in keys


# Hand-picked from the fixture listing entries' tags and bookSectionTitle
FAITH = {(HFHC, "1057"), (HFHC, "1212"), (HYMNS, "1"), (HYMNS, "2"), (HYMNS, "217"), (HYMNS, "301"), (CHILDREN, "2"),
         (CHILDREN, "110"), (CHILDREN, "122a")}
CHRIST = {(HFHC, "1208"), (HFHC, "1212"), (HYMNS, "1"), (HYMNS, "2"), (HYMNS, "108"), (HYMNS, "173"), (HYMNS, "174"),
          (HYMNS, "217"), (HYMNS, "227"), (HYMNS, "316"), (CHILDREN, "122a")}


@pytest.mark.parametrize("topic,want", [
    ("faith", FAITH), ("FAITH", FAITH),
    ("christ", CHRIST),
    ("plan of salvation", {(HFHC, "1054"), (HYMNS, "301"), (CHILDREN, "2"), (CHILDREN, "103")}),
])
def test_topic_filter(hymns_loaded, topic, want):
    _, _, env = hymns_loaded
    got, total = _browse(env, topic=topic)
    assert got == want and total == len(want), f"topic={topic!r}: missing {sorted(want - got)}, extra {sorted(got - want)}"


@pytest.mark.parametrize("section,want", [
    ("Restoration", {(HYMNS, "1"), (HYMNS, "2"), (HYMNS, "13")}),      # fact: listing bookSectionTitle
    ("CHRISTMAS", {(HYMNS, "209"), (HFHC, "1208"), (HFHC, "1212")}),
    ("easter", {(HFHC, "1208"), (HFHC, "1212")}),
    ("Christ", set()),
])
def test_section_filter(hymns_loaded, section, want):
    _, _, env = hymns_loaded
    r = _search(env, query="", limit=20, section=section)
    if not want:
        assert isinstance(r, str) and "no results" in r.lower(), blob(r)[:300]
        return
    got, total = set(_keys(r)), r.get("total")
    assert got == want and total == len(want), f"section={section!r}: missing {sorted(want - got)}, extra {sorted(got - want)}"


def test_filters_combine(hymns_loaded):
    _, _, env = hymns_loaded
    got, _ = _browse(env, book="hymns", topic="faith")
    assert got == {k for k in FAITH if k[0] == HYMNS}, sorted(got)
    keys = _keys(_search(env, query="Zion", alpha=0.0, topic="faith", limit=20))
    assert keys and set(keys) <= FAITH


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


def test_hymn_without_stanzas_has_no_stanza_key(hymns_loaded):
    """Children's #296 (Air from Orpheus) has only an Instructions note: snippet "" and no stanza key."""
    _, _, env = hymns_loaded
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


# ---------------------------------------------------------------------------
# Congregational version first; pages agree with one long read
# ---------------------------------------------------------------------------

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
