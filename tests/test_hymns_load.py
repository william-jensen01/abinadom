"""run_hymns_pipeline.py: --force re-embeds every record; the load waits until keyword search finds what it stored,
and fails loudly when that takes too long.

Weaviate's unfiltered BM25 search can miss objects still held in memory until the shard writes them out (about a
minute after the last write); a search filtered to the object scores it right at once. HymnLoader.unsearchable
compares the two."""
import uuid as uuidlib
from types import SimpleNamespace

from weaviate.classes.config import Configure, Tokenization

from loaders.hymn_loader import HymnLoader
from tests.hymns_world import HYMNS_COLLECTION, run_script
from tests.scripture_world import EmbedHandler, call_tools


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


def test_a_collection_from_before_the_study_pages_gains_them(hymns_loaded):
    """A collection loaded by older code lacks properties: the next load adds them as they are declared (left to
    Weaviate, a filter field would become a word-searched one), without dropping the collection."""
    from loaders import hymn_loader
    db, client, env = hymns_loaded
    client.collections.delete(HYMNS_COLLECTION)
    client.collections.create(HYMNS_COLLECTION, vector_config=Configure.Vectors.self_provided(),
                              properties=[p for p in hymn_loader.PROPERTIES if p.name not in ("about", "section_runs")])
    code, out = run_script("run_hymns_pipeline.py", "--db", db, env=env)
    assert code == 0, out[-500:]
    props = {p.name: p for p in client.collections.use(HYMNS_COLLECTION).config.get().properties}
    assert props["about"].index_searchable and props["about"].tokenization == Tokenization.WORD
    assert not props["section_runs"].index_searchable and props["section_runs"].tokenization == Tokenization.FIELD
    (r,) = call_tools(env, [("search", {"collection": "hymns", "query": "Fisk Jubilee Singers", "alpha": 0.0,
                                        "query_properties": ["about"]})])
    assert [x["number"] for x in r["results"]] == ["1208"]


def test_load_waits_until_searchable(hymns_loaded):
    db, _, env = hymns_loaded
    code, out = run_script("run_hymns_pipeline.py", "--db", db, "--force", env=env)
    assert code == 0 and "Hymns searchable after" in out, out[-500:]
    code, out = run_script("run_hymns_pipeline.py", "--db", db, env=env)
    assert code == 0 and "'loaded': 0" in out and "waiting" not in out, "nothing stored, nothing to wait for"
    assert "Hymns searchable after 0s" in out, "with nothing stored it still checks the collection"


def test_the_load_fails_exactly_when_ordinary_search_misses_a_hymn(hymns_loaded, monkeypatch):
    """Weaviate can leave a hymn out of the results when one property is among those searched, and rank it rightly
    when it is not (seen live with `about`). Here that is done to #1208 for each searched property in turn: the load
    must fail when a user's search misses the hymn, and only then."""
    db, client, env = hymns_loaded
    col = client.collections.use(HYMNS_COLLECTION)
    searchable = {p.name for p in col.config.get().properties if p.index_searchable}
    victim = next(o for o in col.iterator() if o.properties["number"] == "1208")
    line = victim.properties["lyrics"].split("\n")[0]
    collection = type(col.query)
    bm25 = collection.bm25
    missed, failed = set(), set()
    for prop in sorted(searchable):
        def dropping(self, *args, **kw):
            found = bm25(self, *args, **kw)
            if kw.get("filters") is None and prop in (kw.get("query_properties") or searchable):
                found.objects = [o for o in found.objects if o.uuid != victim.uuid]
            return found

        monkeypatch.setattr(collection, "bm25", dropping)
        (r,) = call_tools(env, [("search", {"collection": "hymns", "query": line, "alpha": 0.0})])
        if "1208" not in [x["number"] for x in r["results"]]:
            missed.add(prop)
        code, out = run_script("run_hymns_pipeline.py", "--db", db, "--wait-timeout", "0", env=env)
        assert code in (0, 3), out[-500:]
        if code == 3:
            assert victim.properties["doc_id_str"] in out, out[-500:]
            failed.add(prop)
    assert missed and missed != searchable, "some properties are searched by default, some are not"
    assert failed == missed


def test_wait_timeout_fails_loudly(hymns_loaded, monkeypatch):
    db, _, env = hymns_loaded
    monkeypatch.setattr(HymnLoader, "unsearchable", lambda self, uuids, **kw: ["hymn_hymns_1"])
    code, out = run_script("run_hymns_pipeline.py", "--db", db, "--force", "--wait-timeout", "0", env=env)
    assert code == 3, out[-500:]
    assert "FAILED" in out and "hymn_hymns_1" in out and "after 0s" in out, out[-500:]
    code, out = run_script("run_hymns_pipeline.py", "--db", db, "--wait-timeout", "0", env=env)
    assert code == 3 and "'loaded': 0" in out, "a re-run with nothing to store checks again: " + out[-500:]


def _uuid(name):
    return str(uuidlib.uuid5(uuidlib.NAMESPACE_URL, name))


def _hit(name, score):
    return SimpleNamespace(uuid=_uuid(name), metadata=SimpleNamespace(score=score))


class _Collection:
    """Fake collection: objects {name: (own score, unfiltered top hits)}; `current` is the name being checked."""

    def __init__(self, objects):
        self.objects = objects
        self.query = self

    def fetch_object_by_id(self, uuid, return_properties):
        if uuid != _uuid(self.current) or self.current not in self.objects:
            return None
        return SimpleNamespace(properties={"title": "T", "lyrics": "\nfirst line\nsecond",
                                           "doc_id_str": f"doc_{self.current}"})

    def bm25(self, query, limit, return_metadata, filters=None, query_properties=None):
        assert query == "first line", "searched by the first line of the lyrics"
        own, top = self.objects[self.current]
        return SimpleNamespace(objects=[_hit(self.current, own)] if filters is not None else top[:limit])


def test_unsearchable_judges_by_own_score():
    others = [_hit(f"o{i}", 9.0 - i * 0.1) for i in range(10)]
    objects = {
        "below": (5.0, others),                          # ten others outscore it: rightly not in the top 10
        "found": (5.0, others[:4] + [_hit("found", 5.0)]),
        "missed": (5.0, [_hit("o1", 3.0), _hit("o2", 2.0)]),   # outscores the top but is not there
        "missed_full": (9.5, others),                     # outscores the tenth but is not there
    }
    loader = HymnLoader.__new__(HymnLoader)
    col = loader._col = _Collection(objects)

    def check(name):
        col.current = name
        return loader.unsearchable([_uuid(name)])

    assert check("below") == [] and check("found") == []
    assert check("missed") == ["doc_missed"] and check("missed_full") == ["doc_missed_full"]
    assert check("gone") == [_uuid("gone")], "an object that is not stored at all is missed"
