"""Run every scenario (docs/SCENARIOS.md) against SCI_SCENARIOS_TARGET ("prod" or "replica"); skipped when unset.
The replica target reads its env file from SCI_REPLICA_ENV."""
import io
import json
import os
import re

import pytest

import scripts.scenarios as scn


@pytest.mark.skipif(not os.environ.get("SCI_SCENARIOS_TARGET"), reason="SCI_SCENARIOS_TARGET is not set")
def test_scenarios_against_target():
    doc = scn.run(os.environ["SCI_SCENARIOS_TARGET"], save=False)
    failed = [r for r in doc["rows"] if r["status"] == "fail"]
    assert not failed, "\n".join(f"{r['id']}: {r['failures']}" for r in failed)


TALK = ("Speaker: A B\nTitle: Untitled talk (descriptive title)\nConference: April 1950\nSession: Sunday\n"
        "Content type: sermon\nPreview: A summary.\n\nStories: a story (¶3)\n\n¶1 First.\n\n¶3 Third.")


def _fails(name, text, **params):
    try:
        scn.CHECKS[name](scn.Result.from_text(text), **params)
    except scn.CheckFailed as e:
        return str(e)
    return None


def test_talk_body_new_format():
    assert _fails("talk_body", TALK, header_lines=6, stories="Stories: a story (¶3)", numbered=True, count=2,
                  first="¶1 First.", last="¶3 Third.") is None


def test_talk_body_stories_line():
    assert "stories line" in _fails("talk_body", TALK, header_lines=6, stories="")
    no_stories = TALK.replace("Stories: a story (¶3)\n\n", "")
    assert _fails("talk_body", no_stories, header_lines=6, stories="", count=2) is None
    assert "stories line" in _fails("talk_body", no_stories, header_lines=6, stories="Stories: a story (¶3)")


def test_talk_body_header_and_numbers():
    assert "header has 6 lines" in _fails("talk_body", TALK, header_lines=4)
    assert "without a '¶n ' number" in _fails("talk_body", TALK.replace("¶3 Third.", "Third."), header_lines=6,
                                              numbered=True)
    assert "do not increase" in _fails("talk_body", TALK.replace("¶3 Third.", "¶1 Third."), header_lines=6,
                                       numbered=True)
    assert "2 paragraphs, expected 3" in _fails("talk_body", TALK, header_lines=6, count=3)


def test_talk_body_old_format_still_checks():
    old = "Speaker: A\nTitle: T\nConference: April 1950\nSession: S\n\nFirst.\n\nLast."
    assert _fails("talk_body", old, count=2, first="First.", last="Last.") is None


def test_where():
    text = json.dumps({"results": [{"talk_id": "talk_1", "preview_generated": True}, {"talk_id": "talk_2"},
                                   {"talk_id": "talk_3", "kicker_generated": False}]})
    assert _fails("where", text, path="results", key="talk_id", field="preview_generated", values=["talk_1"]) is None
    assert "missing" in _fails("where", text, path="results", key="talk_id", field="preview_generated",
                               values=["talk_1", "talk_2"])
    assert "unexpected" in _fails("where", text, path="results", key="talk_id", field="preview_generated", values=[])
    assert _fails("where", text, path="results", key="talk_id", field="kicker_generated", values=[]) is None
    assert "talk_3" in _fails("where", text, path="results", key="talk_id", field="kicker_generated", value=False,
                              values=[])


def _measure(id_, set_name, value="talk_1"):
    return {"id": id_, "tool": "search", "args": {"query": "q", "limit": 5}, "measure": set_name,
            "expect": {"path": "results", "key": "talk_id", "value": value}}


def _results(*ids):
    return (scn.Result.from_text(json.dumps({"results": [{"talk_id": t} for t in ids]})), 0.1)


def test_in_top_equals():
    text = json.dumps({"results": [{"talk_id": "talk_1", "stories_generated": True}, {"talk_id": "talk_2"}]})
    assert _fails("in_top", text, path="results", key="talk_id", value="talk_1", k=1,
                  equals={"stories_generated": True}) is None
    assert "not in top 2" in _fails("in_top", text, path="results", key="talk_id", value="talk_2", k=2,
                                    equals={"stories_generated": True})


def test_measure_is_called_with_limit_20():
    assert scn.call_args(_measure("m", "s"))["limit"] == scn.MEASURE_LIMIT == 20
    assert scn.call_args({"args": {"limit": 5}})["limit"] == 5


def test_measure_aggregation():
    hits = [("talk_1",), ("talk_9",) * 5 + ("talk_1",), ("talk_9",) * 12 + ("talk_1",), ("talk_9",)]
    scenarios = [_measure(f"m{i}", "set") for i in range(len(hits))]
    rows = scn.evaluate(scenarios, [_results(*h) for h in hits])
    assert [r["rank"] for r in rows] == [1, 6, 13, None]
    assert scn.measure_sets(rows) == {"set": {"n": 4, "hit@1": 1, "hit@5": 1, "hit@10": 2, "hit@20": 3,
                                              "quote_match": 0}}


def test_report_counts_the_queries_that_got_a_quote_match():
    def found(*score_types):
        return scn.Result.from_text(json.dumps({"results": [{"talk_id": "talk_9", "score_type": t}
                                                            for t in score_types]})), 0.1
    results = [found("quote_match", "quote_match", "hybrid_fusion"), found("hybrid_fusion"),
               (scn.Result.from_text("No results found."), 0.1),
               (scn.Result.from_text(json.dumps({"groups": [{"talk_id": "talk_9", "paragraphs": [
                   {"score_type": "quote_match"}]}]})), 0.1)]
    rows = scn.evaluate([_measure(f"m{i}", "set") for i in range(4)], results)
    out = io.StringIO()
    scn.report(rows, None, out)
    assert re.search(r"set +n=4 .* quote_match 2\n", out.getvalue()), out.getvalue()


def test_no_change_is_claimed_for_what_an_older_run_did_not_record():
    rows = scn.evaluate([_measure("m", "set")], [_results("talk_1")])
    older = {"started": "x", "rows": [], "measures": {"set": {"n": 1, "hit@5": 0, "hit@10": 1, "hit@20": 1}}}
    out = io.StringIO()
    scn.report(rows, older, out)
    assert "hit@1 1  hit@5 1 (+1)  hit@10 1 (=)  hit@20 1 (=)  quote_match 0\n" in out.getvalue(), out.getvalue()


def test_measure_never_fails_the_run():
    scenarios = [_measure("m", "set"), {"id": "c", "tool": "search", "args": {}, "checks": [
        {"type": "in_top", "path": "results", "key": "talk_id", "value": "talk_2", "k": 1}]}]
    rows = scn.evaluate(scenarios, [_results("talk_9"), _results("talk_2")])
    assert [r["status"] for r in rows] == ["measure", "pass"]
    assert scn.exit_code({"summary": scn.summarize(rows)}) == 0
    error = (scn.Result("TOOL ERROR: boom", None, False, True), 0.1)
    rows = scn.evaluate([_measure("m", "set")], [error])
    assert rows[0]["status"] == "measure" and rows[0]["rank"] is None
    assert scn.exit_code({"summary": scn.summarize(rows)}) == 0


def test_measure_warning_threshold():
    agg = lambda h20: {"n": 40, "hit@5": 0, "hit@10": 0, "hit@20": h20}
    assert scn.measure_warnings({"s": agg(16)}, {"s": agg(18)}) == []          # noise: 2 of 40
    assert scn.measure_warnings({"s": agg(14)}, {"s": agg(18)}) == []          # 4 < 25% of 18
    assert len(scn.measure_warnings({"s": agg(13)}, {"s": agg(18)})) == 1      # 5 >= 4.5
    assert scn.measure_warnings({"s": agg(6)}, {"s": agg(8)}) == []            # 25% but under 3 items
    assert scn.measure_warnings({"s": agg(5)}, {"s": agg(8)})[0].startswith("WARNING measure s: hit@20 dropped 8 -> 5")
    assert scn.measure_warnings({"s": agg(5)}, {"s": {**agg(18), "n": 41}}) == []   # another sample
    assert scn.measure_warnings({"s": agg(5)}, None) == []


def test_report_warns_at_top_and_shows_sets_only():
    rows = scn.evaluate([_measure(f"m{i}", "set") for i in range(4)], [_results("talk_9")] * 4)
    prev = {"started": "x", "rows": [], "measures": {"set": {"n": 4, "hit@5": 4, "hit@10": 4, "hit@20": 4}}}
    out = io.StringIO()
    scn.report(rows, prev, out)
    text = out.getvalue()
    assert text.startswith("WARNING measure set: hit@20 dropped 4 -> 0 of 4")
    assert "hit@20 0 (-4)" in text and "m0" not in text


def test_search_drift_has_no_rank_moves():
    prev = {"hash": "a", "ids": ["1", "2"], "count": 2}
    cur = {"hash": "b", "ids": ["2", "1"], "count": 2}
    assert scn.drift(prev, cur, "search") == []
    assert scn.drift(prev, {**cur, "count": 3}, "search") == ["count 2 -> 3"]
    assert scn.drift(prev, cur, "find_by_scripture")[0].startswith("order:")
    assert scn.drift({"hash": "a"}, {"hash": "b"}, "get_verse") == ["output changed"]


def test_holdout_runs_only_on_request():
    scenarios = [_measure("m", "set"), _measure("h", "set.holdout")]
    assert [s["id"] for s in scn.select(scenarios, None)] == ["m"]
    assert [s["id"] for s in scn.select(scenarios, None, holdout=True)] == ["m", "h"]


def test_measure_files_load(tmp_path):
    f = tmp_path / "x.toml"
    f.write_text('[[scenario]]\nid = "m"\ntool = "search"\nmeasure = "s"\nargs = {}\n'
                 'expect = { path = "results", key = "talk_id", value = "talk_1" }\n')
    assert scn.load_scenarios([f])[0]["measure"] == "s"
    f.write_text(f.read_text() + 'known_fail = "no"\n')
    with pytest.raises(ValueError, match="measure"):
        scn.load_scenarios([f])
