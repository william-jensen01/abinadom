"""Scenario checks (docs/SCENARIOS.md): the check types themselves, and one run against a live target.

The run is skipped unless SCI_SCENARIOS_TARGET is set ("prod" or "replica"; SCI_SCENARIOS_ENV_FILE for the replica's
env file, default .env.agent).
"""
import json
import os
import tomllib

import pytest

import scripts.scenarios as scn
import scripts.scenarios_generate as gen


def R(obj) -> scn.Result:
    return scn.Result.from_text(obj if isinstance(obj, str) else json.dumps(obj))


def fails(check_type, result, **params) -> bool:
    try:
        scn.CHECKS[check_type](result, **params)
        return False
    except scn.CheckFailed:
        return True


SEARCH = R({"results": [{"talk_id": "talk_1", "snippet": "Faith is a hope"},
                        {"talk_id": "talk_2", "snippet": "He said, “Come unto Christ.”"}], "total": 2})


def test_in_top_rank_and_text():
    assert not fails("in_top", SEARCH, path="results", key="talk_id", value="talk_2", k=2)
    assert fails("in_top", SEARCH, path="results", key="talk_id", value="talk_2", k=1)
    # contains is case/punctuation-insensitive, and must hold for the matching item itself
    assert not fails("in_top", SEARCH, path="results", key="talk_id", value="talk_2", k=2,
                     contains={"snippet": "come unto christ"})
    assert fails("in_top", SEARCH, path="results", key="talk_id", value="talk_1", k=2,
                 contains={"snippet": "come unto christ"})


def test_set_eq_fields_and_float_values():
    r = R({"groups": [{"value": 1976.0, "count": 99}, {"value": 1942.0, "count": 48}]})
    assert not fails("set_eq", r, path="groups", fields=["value", "count"], values=[[1942, 48], [1976, 99]])
    assert fails("set_eq", r, path="groups", fields=["value", "count"], values=[[1942, 48]])
    assert not fails("within", r, path="groups[].value", values=[1942, 1976, 1980])
    assert fails("within", r, path="groups[].value", values=[1942])


def test_error_message_is_clean_text_only():
    assert not fails("error_message", R("Unknown book 'Hezekiah'. Use a book of ..."), contains="Unknown book")
    assert fails("error_message", R("Unknown book"), contains="Hezekiah")
    assert fails("error_message", R({"results": []}))
    assert fails("error_message", R("Traceback (most recent call last):\n  ..."))
    assert fails("error_message", scn.Result("Error calling tool 'x'", is_error=True))


def test_paths_and_null():
    r = R({"verses": [{"text": "a", "footnotes": [{"marker": "1a"}]}], "next_offset": None})
    assert scn.jpath(r.data, "verses[0].footnotes[].marker") == ["1a"]
    assert not fails("eq_null", r, path="next_offset")
    assert fails("eq", r, path="verses[3].text", value="a")


def test_talk_body():
    text = "Speaker: A\nTitle: B\nConference: April 1981\nSession: S\n\nFirst.\n\nSecond.\n\nLast."
    assert not fails("talk_body", R(text), count=3, first="First.", last="Last.")
    assert fails("talk_body", R(text), count=2)
    assert fails("talk_body", R(text), last="Second.")


def test_known_fail_targets_and_unknown_check():
    s = {"id": "x", "tool": "t", "checks": [{"type": "eq", "path": "a", "value": 1}],
         "known_fail": "bug", "known_fail_targets": ["prod"]}
    bad = (R({"a": 2}), 0.0)
    assert scn.evaluate([s], [bad], "prod")[0]["status"] == "known_fail"
    assert scn.evaluate([s], [bad], "replica")[0]["status"] == "fail"
    assert scn.evaluate([s], [(R({"a": 1}), 0.0)], "prod")[0]["status"] == "xpass"
    assert scn.run_checks({"checks": [{"type": "nope"}]}, R({})) == ["unknown check type 'nope'"]


def test_drift_reports_rank_moves_and_totals_but_not_tied_group_order():
    a = scn.observe(R({"results": [{"talk_id": "talk_1"}, {"talk_id": "talk_2"}], "total": 9}))
    b = scn.observe(R({"results": [{"talk_id": "talk_2"}, {"talk_id": "talk_1"}], "total": 10}))
    d = scn.drift(a, b)
    assert d == ["total 9 -> 10", "order: talk_2 rank 2->1, talk_1 rank 1->2"]
    g1 = scn.observe(R({"groups": [{"value": 1, "count": 5}, {"value": 2, "count": 5}]}))
    g2 = scn.observe(R({"groups": [{"value": 2.0, "count": 5}, {"value": 1.0, "count": 5}]}))
    assert scn.drift(g1, g2) == []


def test_generator_toml_round_trips():
    s = gen.sc("x.1", "search", {"query": "“Quote” \\ and \"q\"", "alpha": 0.0, "group_by_talk": True},
               [{"type": "eq", "path": "next_offset", "value": None},
                {"type": "set_eq", "path": "groups", "fields": ["value", "count"], "values": [[1942, 48]]}], "src")
    doc = tomllib.loads(gen.to_toml([s], "header"))["scenario"][0]
    assert doc["args"] == s["args"]
    assert doc["checks"][0] == {"type": "eq_null", "path": "next_offset"}
    assert doc["checks"][1]["values"] == [[1942, 48]]


def test_committed_scenarios_load_and_use_known_checks():
    scenarios = scn.load_scenarios()
    assert len(scenarios) >= 40
    tools = {s["tool"] for s in scenarios}
    assert tools >= {"search", "get_talk", "find_by_scripture", "corpus_stats", "get_talk_citations", "get_verse",
                     "get_citing_talks", "get_chapter_overview", "find_cross_references"}
    for s in scenarios:
        assert s["checks"] and all(c["type"] in scn.CHECKS for c in s["checks"]), s["id"]
        assert s.get("source"), f"{s['id']} has no source note"


@pytest.mark.skipif(not os.environ.get("SCI_SCENARIOS_TARGET"), reason="SCI_SCENARIOS_TARGET is not set")
def test_scenarios_against_target():
    doc = scn.run(os.environ["SCI_SCENARIOS_TARGET"], env_file=os.environ.get("SCI_SCENARIOS_ENV_FILE"), save=False)
    failed = [r for r in doc["rows"] if r["status"] == "fail"]
    assert not failed, "\n".join(f"{r['id']}: {r['failures']}" for r in failed)
