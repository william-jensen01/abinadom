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
    # talk before it ends on page 79 and is the president's too. Rules 1–4 name no talk.
    page = parse_page(json.loads((FIXTURES / "teachings-of-presidents-of-the-church-ezra-taft-benson__chapter-8-the-"
                                              "power-of-the-word.json").read_text(encoding="utf-8")))
    from db.teachings_sources import resolve_page
    notes, blocks = resolve_page(page, index, title_match=False)
    assert all(n.talk_id is None for n in notes.values()) and blocks == {}
    # John Taylor (died 1887) has no talk in core's conference years
    page, notes, blocks = resolved("teachings-john-taylor__chapter-14", index)
    assert blocks == {} and index.president_ids("teachings-john-taylor") == set()


def test_rule_5_title_of_the_issues_last_talk(index):
    # the same footnote: the cited pages reach the issue's last talk (no end page in core): the president's talk of
    # that issue titled “The Power of the Word” is talk 4274; the repeats “…,” 80–81. follow it (rule 4)
    page, notes, blocks = resolved(
        "teachings-of-presidents-of-the-church-ezra-taft-benson__chapter-8-the-power-of-the-word", index)
    assert (notes["note2"].talk_id, notes["note2"].method) == (4274, "title_match")
    assert index.talks[4274]["title"] == "The Power of the Word" and index.talks[4274]["date"] == "1986-04-04"
    assert index.talks[4274]["speaker"] == "Ezra Taft Benson"
    assert [notes[k].method for k in ("note3", "note4", "note5")] == ["repeat_title"] * 3
    assert {b.talk_id for b in blocks.values()} == {4274}


def _note(text, links=(), html=""):
    from extractors.teachings_content import Note
    return Note(key="note1", marker="1.", pid="x", data_aid=None, id=None, text=text, html=html, reference_uris=[],
                scripture_hrefs=[], links=list(links))


MONSON = "teachings-of-presidents-of-the-church-thomas-s-monson"


def test_rule_5_picks_one_of_two_talks_on_the_cited_page_by_title(index):
    from db.teachings_sources import match_note
    # fact (Monson chapter 5, note13): Ensign or Liahona, May 2016, page 86 holds the end of Monson's priesthood
    # session talk (8171) and the start of “Choices” (8172): rule 3 names both, the quoted title one
    note = _note("“Choices,” Ensign or Liahona, May 2016, 86.")
    assert match_note(note, MONSON, index, title_match=False).found == {8171: ["ensign"], 8172: ["ensign"]}
    src = match_note(note, MONSON, index)
    assert (src.talk_id, src.method) == (8172, "title_match") and index.talks[8172]["title"] == "Choices"


def test_rule_5_needs_the_title_and_the_president(index):
    from db.teachings_sources import match_note, title_norm
    # a title no talk of the president in that issue has: still ambiguous
    src = match_note(_note("“Something Else,” Ensign or Liahona, May 2016, 86."), MONSON, index)
    assert (src.talk_id, src.reason) == (None, "ambiguous")
    # the right title in another book: the president of that book gave no such talk
    src = match_note(_note("“Choices,” Ensign or Liahona, May 2016, 86."),
                     "teachings-of-presidents-of-the-church-gordon-b-hinckley", index)
    assert src.talk_id is None
    # rule 3 names one talk: rule 5 does not apply, whatever the quoted title (page 4 is Benson's talk 4250)
    src = match_note(_note("“The Power of the Word,” Ensign, May 1986, 4."),
                     "teachings-of-presidents-of-the-church-ezra-taft-benson", index)
    assert (src.talk_id, src.method) == (4250, "ensign")
    assert title_norm(" “Come unto Christ,  and Be Perfected in Him”. ") == title_norm("come unto christ, and be "
                                                                                     "perfected in him")


HUNTER = "teachings-of-presidents-of-the-church-howard-w-hunter"
BENSON = "teachings-of-presidents-of-the-church-ezra-taft-benson"


def test_the_cited_start_page_finds_the_talk(index):
    from db.teachings_sources import match_note
    # fact (George Albert Smith chapter 6, note2): core holds talk 270 as pages 152–153; the citation runs to 154
    src = match_note(_note("In Conference Report, Oct. 1946, 153–54."), "teachings-george-albert-smith", index)
    assert (src.talk_id, src.method) == (270, "conference_report")
    assert index.talks[270]["title"] == "Closing Address" and index.talks[270]["speaker"] == "George Albert Smith"


def test_the_cited_range_chooses_between_two_talks_on_the_start_page(index):
    from db.teachings_sources import match_note
    # fact: Ensign or Liahona May 2016 page 86 ends Monson's priesthood session talk (8171) and starts “Choices”
    # (8172): the start page alone names both, a range past page 86 only “Choices”
    assert match_note(_note("Ensign or Liahona, May 2016, 86."), MONSON, index, title_match=False).reason == "ambiguous"
    src = match_note(_note("Ensign or Liahona, May 2016, 86–87."), MONSON, index)
    assert (src.talk_id, src.method) == (8172, "ensign")


def test_a_talk_named_only_after_see_also_is_marked(index):
    from db.teachings_sources import match_note
    # facts: Hunter chapter 9 note2 (a compilation, then the talk); Monson's life and ministry note81 (a news
    # article, then the talk by its link)
    src = match_note(_note("The Teachings of Howard W. Hunter, ed. Clyde J. Williams (1997), 105; see also "
                           "Conference Report, Apr. 1964, 35."), HUNTER, index)
    assert (src.talk_id, src.method) == (1322, "conference_report+see_also")
    html = ('<p>In “<a class="cross-ref" href="/ensign/1990/11/news-of-the-church/toronto-temple-dedicated?lang=eng'
            '&amp;id=p9#p9">Toronto Temple Dedicated</a>,” <cite>Ensign,</cite> Nov. 1990, 104–5; see also Thomas'
            '&#xa0;S. Monson, “<a class="cross-ref" href="/general-conference/1990/10/days-never-to-be-forgotten?lang'
            '=eng">Days Never to Be Forgotten</a>,” <cite>Ensign,</cite> Nov. 1990, 67–70.</p>')
    note = _note("In “Toronto Temple Dedicated,” Ensign, Nov. 1990, 104–5; see also Thomas S. Monson, “Days Never "
                 "to Be Forgotten,” Ensign, Nov. 1990, 67–70.",
                 links=["/ensign/1990/11/news-of-the-church/toronto-temple-dedicated?lang=eng&id=p9#p9",
                        "/general-conference/1990/10/days-never-to-be-forgotten?lang=eng"], html=html)
    src = match_note(note, MONSON, index)
    assert src.talk_id == 4949 and src.method.endswith("+see_also") and "gc_link" in src.method


def test_see_also_of_the_same_sermon_is_not_marked(index):
    from db.teachings_sources import match_note
    # a Conference Report before "see also" (Benson chapter 1 note5), or the talk's own title (Hinckley chapter 10
    # note13): the same sermon in another publication
    src = match_note(_note("In Conference Report, Apr. 1988, 3; see also Ensign, May 1988, 4."), BENSON, index)
    assert (src.talk_id, src.method) == (4550, "ensign")
    src = match_note(_note("“The Marriage That Endures,” Ensign, July 2003, 6–7; see also Ensign, May 1974, 24."),
                     "teachings-of-presidents-of-the-church-gordon-b-hinckley", index)
    assert (src.talk_id, src.method) == (2455, "ensign")
