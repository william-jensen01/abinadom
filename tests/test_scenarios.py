"""Run every scenario (docs/SCENARIOS.md) against SCI_SCENARIOS_TARGET ("prod" or "replica"); skipped when unset.
The replica target reads its env file from SCI_REPLICA_ENV."""
import json
import os

import pytest

import scripts.scenarios as scn


@pytest.mark.skipif(not os.environ.get("SCI_SCENARIOS_TARGET"), reason="SCI_SCENARIOS_TARGET is not set")
def test_scenarios_against_target():
    doc = scn.run(os.environ["SCI_SCENARIOS_TARGET"], save=False)
    failed = [r for r in doc["rows"] if r["status"] == "fail"]
    assert not failed, "\n".join(f"{r['id']}: {r['failures']}" for r in failed)


# --- check types (no server) ----------------------------------------------------------------------------------------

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
    # an absent field never matches; a present false one does
    assert _fails("where", text, path="results", key="talk_id", field="kicker_generated", values=[]) is None
    assert "talk_3" in _fails("where", text, path="results", key="talk_id", field="kicker_generated", value=False,
                              values=[])
