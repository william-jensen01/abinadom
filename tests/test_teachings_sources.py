"""Which conference talk a footnote cites (db/teachings_sources.py): a wrong talk is worse than none.

The first tests read the built test world; the rest give match_note one footnote each, because its rules turn on page
ranges and wording that would be hidden behind a whole build. All against the recorded rows of core.55.db
(tests/fixtures/teachings/core.json), whose ids the expected talks have; each expected talk is the one the footnote names.
"""
import pytest

from tests.scripture_world import q
from tests.teachings_world import FIELDING_SMITH, NELSON, TAYLOR, build, fetch_into, load_world

MONSON = "teachings-of-presidents-of-the-church-thomas-s-monson"
BENSON = "teachings-of-presidents-of-the-church-ezra-taft-benson"
HUNTER = "teachings-of-presidents-of-the-church-howard-w-hunter"
HINCKLEY = "teachings-of-presidents-of-the-church-gordon-b-hinckley"


@pytest.fixture(scope="module")
def index(sources):
    from db.teachings_sources import TalkIndex
    return TalkIndex(str(sources["core"]))


@pytest.mark.parametrize("page,marker,title,date,method", [
    # “In Conference Report, Apr. 1969, 151.”
    ("teachings-david-o-mckay/chapter-10", "17.", "The Times Call for Courageous Youth and True Manhood", "1969-04-06",
     "conference_report"),
    # “The Father, Son, and Holy Ghost,” Ensign, Nov. 1986, 51. — and then only “The Father, Son, and Holy Ghost,” 51.
    ("teachings-of-presidents-of-the-church-gordon-b-hinckley/chapter-7-the-whispering-of-the-spirit", "4.",
     "The Father, Son, and Holy Ghost", "1986-10-05", "ensign"),
    ("teachings-of-presidents-of-the-church-gordon-b-hinckley/chapter-7-the-whispering-of-the-spirit", "6.",
     "The Father, Son, and Holy Ghost", "1986-10-05", "repeat_title"),
    # “The Power of the Word,” Ensign, May 1986, 79–80: the issue's last talk, whose end page core does not hold
    (f"{BENSON}/chapter-8-the-power-of-the-word", "2.", "The Power of the Word", "1986-04-04", "title_match"),
    (f"{BENSON}/chapter-8-the-power-of-the-word", "5.", "The Power of the Word", "1986-04-04", "repeat_title"),
    # “The Canker of Contention,” 70–71. with a link to the talk
    (f"{NELSON}/28-becoming-peacemakers", "7.", "The Canker of Contention", "1989-04-02", "gc_link"),
    # “[See Hymns, no. 27]”; a book; John Taylor, whose talks core does not have
    ("teachings-david-o-mckay/chapter-10", "14.", None, None, None),
    (f"{FIELDING_SMITH}/chapter-12-the-oath-and-covenant-of-the-priesthood", "1.", None, None, None),
    (f"{TAYLOR}/chapter-14", "1.", None, None, None),
])
def test_footnotes_of_each_kind(teachings_built, page, marker, title, date, method):
    assert q(teachings_built, "SELECT t.title, t.date, n.source_method FROM note n JOIN page p USING (page_id) LEFT JOIN "
                              "talk t ON t.talk_id = n.source_talk_id WHERE p.uri = ? AND n.marker = ?",
             (f"/manual/{page}", marker)) == [(title, date, method)]


def test_a_footnote_is_the_source_of_the_paragraphs_before_it_too(teachings_built):
    """An excerpt of several paragraphs has its footnote on the last: David O. McKay chapter 10, note 17 on “Joseph Smith
    was true to his testimony to the last”, after “All men who have moved the world”."""
    rows = q(teachings_built, "SELECT k.data_aid, t.title, s.via FROM block_source s JOIN block k USING (block_id) JOIN "
                              "talk t USING (talk_id) WHERE k.data_aid IN ('128261421', '128261422') ORDER BY 1")
    title = "The Times Call for Courageous Youth and True Manhood"
    assert rows == [("128261421", title, "next_note"), ("128261422", title, "note")]


def test_a_footnote_is_the_source_of_its_own_excerpt_only(tmp_path, sources):
    """Russell M. Nelson chapter 28 §1 with its two footnotes on one paragraph (3: “Preaching the Gospel of Peace,” 4:
    “Blessed Are the Peacemakers”): the excerpt that ends with the paragraph is the last one's, the paragraphs before it
    are the first one's. And a paragraph put after them, without a footnote: §2's first, “The Canker of Contention,” is
    beyond a heading, so it has no source."""
    def marker(n):
        return (f'<a class="note-ref" href="#note{n}"><sup class="marker" data-value="{n}" aria-label="{n}"></sup></a>')
    world = load_world().edit(
        f"/manual/{NELSON}/28-becoming-peacemakers", (marker(3), ""), (marker(4), marker(3) + marker(4)),
        ('"pid":"173726666"', '"pid":"173726688"'),
        (marker(4) + "</p>", marker(4) + '</p><p data-aid="1" id="p_more">And love one another.</p>'))
    db = tmp_path / "teachings.db"
    assert fetch_into(db, world)[0] == 0
    code, out = build(db, sources)
    assert code == 0, out[-2000:]
    rows = q(db, "SELECT k.para, trim(t.title, '“”'), s.via FROM block k JOIN page p USING (page_id) LEFT JOIN block_source s USING "
                 "(block_id) LEFT JOIN talk t USING (talk_id) WHERE p.slug = '28-becoming-peacemakers' AND k.para IN "
                 "(10, 16, 17, 18) ORDER BY k.para")
    assert rows == [(10, "Preaching the Gospel of Peace", "next_note"), (16, "Preaching the Gospel of Peace", "next_note"),
                    (17, "Blessed Are the Peacemakers", "note"), (18, None, None)]


TORONTO = "/ensign/1990/11/news-of-the-church/toronto-temple-dedicated?lang=eng&id=p9#p9"
NEVER_FORGOTTEN = "/general-conference/1990/10/days-never-to-be-forgotten?lang=eng"


@pytest.mark.parametrize("book,text,title,method", [
    # Core ends the talk on page 153; the citation runs past it, the cited start page finds it.
    ("teachings-george-albert-smith", "In Conference Report, Oct. 1946, 153–54.", "Closing Address", "conference_report"),
    # Page 86 of the May 2016 issue ends one talk of Thomas S. Monson's and starts “Choices”: the page alone names
    # both, the range or the quoted title one. Never a guess.
    (MONSON, "Ensign or Liahona, May 2016, 86.", None, "ambiguous"),
    (MONSON, "Ensign or Liahona, May 2016, 86–87.", "Choices", "ensign"),
    (MONSON, "“Choices,” Ensign or Liahona, May 2016, 86.", "Choices", "title_match"),
    (MONSON, " “choices”, Ensign or Liahona, May 2016, 86.", "Choices", "title_match"),
    (MONSON, "“Something Else,” Ensign or Liahona, May 2016, 86.", None, "ambiguous"),
    # A talk is the book's president's, or none: Gordon B. Hinckley gave no “Choices”.
    (HINCKLEY, "“Choices,” Ensign or Liahona, May 2016, 86.", None, "none"),
    # One talk holds the page: that talk, whatever title is quoted.
    (BENSON, "“The Power of the Word,” Ensign, May 1986, 4.", "Cleansing the Inner Vessel", "ensign"),
    # Excerpted from another work, the talk only a further place to read it: marked.
    (HUNTER, "The Teachings of Howard W. Hunter, ed. Clyde J. Williams (1997), 105; see also Conference Report, Apr. "
             "1964, 35.", "The Windows of Heaven", "conference_report+see_also"),
    (MONSON, f"In “<a href='{TORONTO}'>Toronto Temple Dedicated</a>,” Ensign, Nov. 1990, 104–5; see also Thomas S. "
             f"Monson, “<a href='{NEVER_FORGOTTEN}'>Days Never to Be Forgotten</a>,” Ensign, Nov. 1990, 67–70.",
     "Days Never to Be Forgotten", "ensign+gc_link+title_match+see_also"),
    # The same sermon in two publications: not marked.
    (BENSON, "In Conference Report, Apr. 1988, 3; see also Ensign, May 1988, 4.", "The Great Commandment—Love the Lord",
     "ensign"),
    (HINCKLEY, "“The Marriage That Endures,” Ensign, July 2003, 6–7; see also Ensign, May 1974, 24.",
     "The Marriage That Endures", "ensign"),
])
def test_the_rules(index, book, text, title, method):
    from bs4 import BeautifulSoup

    from db.teachings_sources import match_note
    from extractors.teachings_content import Note
    html = BeautifulSoup(text, "html.parser")
    note = Note(key="note1", marker="1.", pid="x", data_aid=None, id=None, text=html.get_text(), html=text,
                reference_uris=[], scripture_hrefs=[], links=[a["href"] for a in html.find_all("a")])
    found = match_note(note, book, index)
    assert (found.talk_id and index.talks[found.talk_id]["title"], found.method or found.reason) == (title, method)
