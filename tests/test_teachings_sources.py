"""Footnote → conference talk (db/teachings_sources.py) on real pages against the real core.55.db (read-only).

Fixtures: tests/fixtures/teachings (see test_teachings_content.py). The talk ids are core.55.db's.
"""
import json
from pathlib import Path

import pytest

from extractors.teachings_content import parse_page
from tests.scripture_world import need_core_db

FIXTURES = Path(__file__).parent / "fixtures" / "teachings"


@pytest.fixture(scope="module")
def index():
    from db.teachings_sources import TalkIndex
    return TalkIndex(str(need_core_db()))


def resolved(name, index):
    from db.teachings_sources import resolve_page
    page = parse_page(json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")))
    return page, *resolve_page(page, index)


def test_conference_report_and_the_next_note(index):
    page, notes, blocks = resolved("teachings-david-o-mckay__chapter-10", index)
    assert (notes["note17"].talk_id, notes["note17"].method) == (1705, "conference_report")   # CR Apr. 1969, 151
    assert index.talks[1705]["speaker"] == "David O. McKay" and index.talks[1705]["date"] == "1969-04-06"
    own, inherited = blocks["128261422"], blocks["128261421"]   # the paragraph with note17, and the one before it
    assert (own.talk_id, own.via, inherited.talk_id, inherited.via) == (1705, "note", 1705, "next_note")
    assert notes["note14"].talk_id is None and notes["note14"].reason == "none"   # "[See Hymns, no. 27]"


def test_ensign_issue_and_a_repeated_title(index):
    page, notes, blocks = resolved(
        "teachings-of-presidents-of-the-church-gordon-b-hinckley__chapter-7-the-whispering-of-the-spirit", index)
    assert (notes["note4"].talk_id, notes["note4"].method) == (4342, "ensign")   # Ensign, Nov. 1986, 51
    assert index.talks[4342]["title"] == "The Father, Son, and Holy Ghost"
    assert (notes["note6"].talk_id, notes["note6"].method) == (4342, "repeat_title")   # “…,” 51.
    assert (notes["note12"].talk_id, notes["note12"].method) == (1323, "conference_report")


def test_general_conference_link(index):
    page, notes, blocks = resolved(
        "teachings-of-presidents-of-the-church-russell-m-nelson__01-heavenly-fathers-plan-of-happiness", index)
    assert (notes["note7"].talk_id, notes["note7"].method) == (7870, "gc_link")   # “Thanks Be to God,” 77. + link
    assert index.talks[7870]["title"] == "Thanks Be to God"
    assert notes["note3"].method == "ensign+gc_link" and index.talks[notes["note3"].talk_id]["title"] == "The Creation"


def test_never_guesses(index):
    # “The Power of the Word,” Ensign, May 1986, 79–80: the issue's last talk, whose end page core does not hold; the
    # talk before it ends on page 79 and is the president's too. No rule names one talk: no source.
    page, notes, blocks = resolved(
        "teachings-of-presidents-of-the-church-ezra-taft-benson__chapter-8-the-power-of-the-word", index)
    assert all(n.talk_id is None for n in notes.values()) and blocks == {}
    # John Taylor (died 1887) has no talk in core's conference years
    page, notes, blocks = resolved("teachings-john-taylor__chapter-14", index)
    assert blocks == {} and index.president_ids("teachings-john-taylor") == set()
