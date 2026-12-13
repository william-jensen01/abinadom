"""The hymns scenarios (scenarios/hymns.toml) and the two check types they added.

The checks are proved on hand-made results (each must pass the right result and fail the wrong one). The scenarios
are then run on the fixture world, which holds every song they name except for ps_23_1 (it needs HFHC #1014, #1038 and
Hymns #109, outside the fixture world)."""
import json
import re

import pytest

import scripts.scenarios as scn
from tests.hymns_world import FIXTURE_DIR, call_tools_raw

HYMNS_TOML = scn.SCENARIO_DIR / "hymns.toml"
NOT_IN_FIXTURE_WORLD = {"hymns.get_verse.ps_23_1"}


def _r(data):
    return scn.Result.from_text(json.dumps(data))


def _fails(check, r, **params):
    with pytest.raises(scn.CheckFailed):
        scn.CHECKS[check](r, **params)


def test_in_top_where():
    r = _r({"results": [{"book": "childrens-songbook", "number": "2", "snippet": "x"},
                        {"book": "hymns", "number": "1", "snippet": "The clouds of error disappear"},
                        {"book": "hymns", "number": "2", "snippet": "y"}]})
    scn.CHECKS["in_top_where"](r, path="results", where={"book": "hymns", "number": "1"}, k=2)
    scn.CHECKS["in_top_where"](r, path="results", where={"book": "hymns", "number": "1"}, k=2,
                               contains={"snippet": "clouds of ERROR disappear"})
    _fails("in_top_where", r, path="results", where={"book": "hymns", "number": "1"}, k=1)
    _fails("in_top_where", r, path="results", where={"book": "hymns", "number": "2"}, k=2)        # rank 3
    _fails("in_top_where", r, path="results", where={"book": "hymns", "number": "1"}, k=3, contains={"snippet": "zion"})
    _fails("in_top_where", r, path="results", where={"book": "childrens-songbook", "number": "1"}, k=3)


def test_ranks_above():
    r = _r({"results": [{"book": "hymns", "number": "13"}, {"book": "x", "number": "1"},
                        {"book": "hymns", "number": "328"}]})
    scn.CHECKS["ranks_above"](r, path="results", above={"book": "hymns", "number": "13"},
                              below={"book": "hymns", "number": "328"})
    _fails("ranks_above", r, path="results", above={"book": "hymns", "number": "328"},
           below={"book": "hymns", "number": "13"})
    _fails("ranks_above", r, path="results", above={"book": "hymns", "number": "13"},
           below={"book": "hymns", "number": "999"})                                           # one is missing
    _fails("ranks_above", _r("no results"), path="results", above={"number": "1"}, below={"number": "2"})


def test_hymns_scenarios_load():
    assert HYMNS_TOML in scn.scenario_files(), "scripts/scenarios.py must read scenarios/hymns.toml"
    hymns = [s for s in scn.load_scenarios() if s["file"] == "hymns.toml"]
    tools = {s["tool"] for s in hymns}
    assert {"get_hymn", "get_verse", "search"} <= tools
    for s in hymns:
        assert s["id"].startswith("hymns.") and s.get("source"), s["id"]
        assert all(c["type"] in scn.CHECKS for c in s["checks"]), s["id"]
        # known_fail only while hymns are not deployed, and on prod only (never hiding a replica failure)
        if s.get("known_fail"):
            assert s.get("known_fail_targets") == ["prod"], f"{s['id']}: known_fail must be limited to prod"
        else:
            assert s.get("known_fail_targets") in (None, ["prod"]), f"{s['id']}: known_fail_targets without known_fail"


def test_get_verse_scenarios_check_hymns_by_subset():
    """A later batch may link the same verses: get_verse scenarios check that their hymns are included, never that
    they are the only ones."""
    hymns = [s for s in scn.load_scenarios([HYMNS_TOML]) if s["tool"] == "get_verse"]
    assert hymns
    for s in hymns:
        on_hymns = [c for c in s["checks"] if c.get("path", "").startswith("hymns")]
        assert on_hymns and all(c["type"] == "subset" for c in on_hymns), f"{s['id']}: {on_hymns}"


def test_scenario_values_agree_with_the_recorded_church_data():
    """Spot-check scenario expectations against the fixture copies of the Church responses."""
    song = json.loads((FIXTURE_DIR / "song.the-morning-breaks.json").read_text())["data"]
    assert song["title"] == "The Morning Breaks" and song["tunes"][0]["name"] == "Hudson"
    assert [x["linkUrl"] for x in song["scriptures"]] == ["/scriptures/ot/isa/60?id=p1-p3#p1",
                                                          "/scriptures/bofm/3-ne/16?id=p7-p20#p7"]
    lists = {b: json.loads((FIXTURE_DIR / f"songBookData.{b}.json").read_text())["data"][0]["songList"]
             for b in ("hymns", "childrens-songbook", "hymns-for-home-and-church")}
    assert {"songNumber": "2", "slug": "the-spirit-of-god"} in lists["hymns"]
    assert {"songNumber": "2", "slug": "i-am-a-child-of-god-wolford"} in lists["childrens-songbook"]
    assert {"songNumber": "1212", "slug": "a-quiet-night"} in lists["hymns-for-home-and-church"]
    assert {"songNumber": "328", "slug": "an-angel-from-on-high-mens-choir"} in lists["hymns"]


@pytest.mark.parametrize("line,congregational,arrangement", [
    ("It speaks of Joseph’s seed", "an-angel-from-on-high", "an-angel-from-on-high-mens-choir"),   # fact: verse 3 of both
    ("In the midst of affliction my table is spread", "the-lord-is-my-shepherd",
     "the-lord-is-my-shepherd-women"),                                                            # fact: verse 3 of both
])
def test_ranks_above_scenarios_query_a_verse_both_versions_share(line, congregational, arrangement):
    """The ranks_above scenarios query a verse the congregational version and its arrangement share word for word, so
    only the congregational-first rule can order them."""
    def verse3(slug):
        verses = json.loads((FIXTURE_DIR / f"song.{slug}.json").read_text())["data"]["verses"]
        return next(v["verseBody"] for v in verses if v["verseType"] == "Verse" and v["verseNumber"] == 3)
    a, b = verse3(congregational), verse3(arrangement)
    assert line in a and line in b
    assert re.sub(r'data-aid="[^"]*"', "", a) == re.sub(r'data-aid="[^"]*"', "", b)


def test_hymns_scenarios_pass_on_the_fixture_world(hymns_loaded):
    _, _, env = hymns_loaded
    scenarios = [s for s in scn.load_scenarios([HYMNS_TOML]) if s["id"] not in NOT_IN_FIXTURE_WORLD]
    outs = call_tools_raw(env, [(s["tool"], s["args"]) for s in scenarios])
    failed = {s["id"]: scn.run_checks(s, scn.Result.from_text(o)) for s, o in zip(scenarios, outs)}
    failed = {k: v for k, v in failed.items() if v}
    assert not failed, json.dumps(failed, indent=1, ensure_ascii=False)[:3000]
