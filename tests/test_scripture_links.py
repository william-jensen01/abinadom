"""utils/scripture_links.py on the link forms of the Teachings of Presidents of the Church pages (the hymn forms are
tested in test_hymns_build.py). Every link is a real href from a downloaded page (named in the comment, as of
2026-12-16), HTML entities decoded; every expected reference is the link's own text on that page. Resolved against a
copy of the real scripture.db."""
import pytest

from bs4 import BeautifulSoup

from extractors.teachings_content import text_before
from utils.scripture_links import (LinkError, Scriptures, ScripturesError, names_jst, shorthand_end, span_range,
                                   verse_list)


@pytest.fixture(scope="module")
def scriptures(scripture_copy):
    with Scriptures(str(scripture_copy)) as s:
        yield s


def V(reference, book, chapter, first, last):
    return {"reference": reference, "book": book, "chapter": chapter, "verse_start": first, "verse_end": last}


def C(reference, book, chapter):
    return {"reference": reference, "book": book, "chapter": chapter, "whole_chapter": True}


@pytest.mark.parametrize("url,refs", [
    # teachings-john-taylor/chapter-14: "D&C 107:22–24"
    ("/study/scriptures/dc-testament/dc/107?lang=eng&id=p22-p24#p22", [V("D&C 107:22–24", "D&C", 107, 22, 24)]),
    # teachings-george-albert-smith/chapter-7: "D&C 88:14–17, 28–33" (the comma percent-encoded, the second p left out)
    ("/study/scriptures/dc-testament/dc/88?lang=eng&id=p14-p17%2C28-p33#p14",
     [V("D&C 88:14–17", "D&C", 88, 14, 17), V("D&C 88:28–33", "D&C", 88, 28, 33)]),
    # teachings-harold-b-lee/chapter-21: "Matthew 5:3–4, 6, 8"
    ("/study/scriptures/nt/matt/5?lang=eng&id=p3-p4%2C6%2C8#p3",
     [V("Matt. 5:3–4", "Matt.", 5, 3, 4), V("Matt. 5:6", "Matt.", 5, 6, 6), V("Matt. 5:8", "Matt.", 5, 8, 8)]),
    # a chapter link: "D&C 58"; teachings-joseph-f-smith/chapter-46: id=title (the section heading) reads "D&C 2"
    ("/study/scriptures/dc-testament/dc/58?lang=eng", [C("D&C 58", "D&C", 58)]),
    ("/study/scriptures/dc-testament/dc/2?lang=eng&id=title#ptitle", [C("D&C 2", "D&C", 2)]),
    # teachings-joseph-smith chapter-8: "84:33–44, 109–10" (the second range's end abbreviated)
    ("/study/scriptures/dc-testament/dc/84?lang=eng&id=p33-p44%2C109-p10#p33",
     [V("D&C 84:33–44", "D&C", 84, 33, 44), V("D&C 84:109–110", "D&C", 84, 109, 110)]),
    # teachings-george-albert-smith chapter-7: "D&C 59:9–10, 13, 15–16" (no p after the first)
    ("/study/scriptures/dc-testament/dc/59?lang=eng&id=p9-10%2C13%2C15-16#p9",
     [V("D&C 59:9–10", "D&C", 59, 9, 10), V("D&C 59:13", "D&C", 59, 13, 13), V("D&C 59:15–16", "D&C", 59, 15, 16)]),
    # "Abraham 3:18", "Ephesians 4:13–14": no p at all
    ("/study/scriptures/pgp/abr/3?lang=eng&id=18#p18", [V("Abr. 3:18", "Abr.", 3, 18, 18)]),
    ("/study/scriptures/nt/eph/4?lang=eng&id=13-14#p13", [V("Eph. 4:13–14", "Eph.", 4, 13, 14)]),
    # span= crossing chapters, one item per chapter, every chapter between whole: "Moses 6:26–7:69" (Moses 6 has 68
    # verses), "Genesis 6:1–8:21" (both in Spencer W. Kimball's and Joseph Fielding Smith's books)
    ("/study/scriptures/pgp/moses/6?lang=eng&span=6%3A26-7%3A69#p26",
     [V("Moses 6:26–68", "Moses", 6, 26, 68), V("Moses 7:1–69", "Moses", 7, 1, 69)]),
    ("/study/scriptures/ot/gen/6?lang=eng&span=6%3A1-8%3A21#p1",
     [V("Gen. 6:1–22", "Gen.", 6, 1, 22), C("Gen. 7", "Gen.", 7), V("Gen. 8:1–21", "Gen.", 8, 1, 21)]),
    # made up: the same link absolute, its span not percent-encoded; a span inside one chapter, a span without
    # chapters (the link's chapter), a span shorthand end; a trailing slash
    ("https://www.churchofjesuschrist.org/study/scriptures/ot/gen/6?lang=eng&span=6:1-8:21",
     [V("Gen. 6:1–22", "Gen.", 6, 1, 22), C("Gen. 7", "Gen.", 7), V("Gen. 8:1–21", "Gen.", 8, 1, 21)]),
    ("/study/scriptures/ot/gen/6?span=6:3-6:5", [V("Gen. 6:3–5", "Gen.", 6, 3, 5)]),
    ("/study/scriptures/ot/gen/6?span=3-5", [V("Gen. 6:3–5", "Gen.", 6, 3, 5)]),
    ("/study/scriptures/dc-testament/dc/84?span=84:109-10", [V("D&C 84:109–110", "D&C", 84, 109, 110)]),
    ("/study/scriptures/dc-testament/dc/58/?lang=eng", [C("D&C 58", "D&C", 58)]),
])
def test_teachings_link_resolves(scriptures, url, refs):
    assert scriptures.resolve(url) == refs


@pytest.mark.parametrize("url,reason", [
    # nelson 03-the-ministry-of-jesus-christ "Jesus Christ", 09-the-gathering-of-israel "Israel", joseph-smith
    # chapter-26 "Elijah", a "Topical Guide" and "Bible Dictionary" link: study helps, each named
    ("/study/scriptures/tg/jesus-christ?lang=eng", "a Topical Guide entry (jesus-christ): a study help, not verses"),
    ("/study/scriptures/gs/israel?lang=eng", "a Guide to the Scriptures entry (israel): a study help, not verses"),
    ("/study/scriptures/bd/elijah?lang=eng", "a Bible Dictionary entry (elijah): a study help, not verses"),
    ("/study/scriptures/tg?lang=eng", "the Topical Guide: a study help, not verses"),
    ("/study/scriptures/bd?lang=eng", "the Bible Dictionary: a study help, not verses"),
    # hinckley chapter-8 "title page of the Book of Mormon": a page of scripture.db, without verses
    ("/study/scriptures/bofm/bofm-title?lang=eng",
     "'Title Page of the Book of Mormon' (/scriptures/bofm/bofm-title) is a scripture page without verses"),
    # made up: a whole book, a volume
    ("/study/scriptures/ot/gen?lang=eng", "Gen. (/scriptures/ot/gen) names a whole book, not a chapter"),
    ("/study/scriptures/ot?lang=eng", "'Old Testament' (/scriptures/ot) is a scripture page without verses"),
    # joseph-smith chapter-8: "Joseph Smith Translation, Hebrews 7:3" (the JST books are not in scripture.db yet)
    ("/study/scriptures/jst/jst-heb/7?lang=eng&id=p3#p3",
     "book /scriptures/jst/jst-heb is not in scripture.db: the Joseph Smith Translation's books are not loaded yet"),
    # joseph-fielding-smith chapter-25: "[Joseph Smith Translation, Matthew 3:24–26]" linked to Matthew 3 (17 verses);
    # read without the text before it (test_jst_named_by_the_text_before_the_link reads it with)
    ("/study/scriptures/nt/matt/3?lang=eng&id=p24-p26#p24", "verses 24–26 are not all in Matt. 3"),
    # made up: a query part other than id and lang; a range that ends before it starts even read as shorthand;
    # a span that does; a span past its last chapter's end; a chapter that is not there
    ("/study/scriptures/dc-testament/dc/84?lang=eng&id=p33&x=1", "cannot read the link's query 'lang=eng&id=p33&x=1'"),
    ("/study/scriptures/dc-testament/dc/84?id=p45-p40", "cannot read the verse range 'p45-p40' in 'p45-p40'"),
    ("/study/scriptures/ot/gen/6?span=7:3-6:9", "cannot read the span '7:3-6:9': it ends before it starts"),
    ("/study/scriptures/ot/gen/6?span=6:20-7:30", "verses 1–30 are not all in Gen. 7 (24 verses in scripture.db)"),
    ("/study/scriptures/ot/gen/51?lang=eng", "Gen. 51 is not in scripture.db"),
])
def test_teachings_link_unresolved(scriptures, url, reason):
    got = scriptures.resolve(url)
    assert [x["unresolved"][:len(reason)] for x in got if "unresolved" in x] == [reason], got


def test_verse_list():
    assert verse_list(None) is None and verse_list("lang=eng") is None
    assert verse_list("lang=eng&id=p2%2Cp6-p7") == verse_list("id=p2,p6-p7&lang=eng") == "p2,p6-p7"
    assert verse_list("lang=eng&span=6%3A26-7%3A69") is None
    with pytest.raises(ValueError):
        verse_list("id=p1&id=p2")


def test_shorthand_end():
    assert shorthand_end(109, 10) == 110 and shorthand_end(1009, 12) == 1012 and shorthand_end(28, 9) == 29
    assert shorthand_end(33, 44) == 44 and shorthand_end(5, 5) == 5
    assert shorthand_end(45, 40) is None and shorthand_end(109, 5) is None


def test_span_range():
    assert span_range("6:26-7:69", 6) == ((6, 26), (7, 69))
    assert span_range("26-69", 6) == ((6, 26), (6, 69)) and span_range("7:4", 6) == ((7, 4), (7, 4))
    assert span_range("6:20-6:3", 6) == ((6, 20), (6, 23))     # shorthand, as in an id range
    for bad in ("6:26-", "a:1-2", "7:3-6:9", "6:29-6:3"):
        with pytest.raises(LinkError):
            span_range(bad, 6)


# The text right before a plain Bible link, as text_before reads it on the downloaded pages
FIELDING_SMITH_25 = ('<p data-aid="1">“And it came to pass that Jesus grew up with his brethren, and waxed strong.” '
                     '[Joseph Smith Translation, <a class="scripture-ref" '
                     'href="/study/scriptures/nt/matt/3?lang=eng&amp;id=p24-p26#p24">Matthew 3:24–26</a>.]</p>')


@pytest.mark.parametrize("before,link_text,jst", [
    # joseph-fielding-smith chapter-25 (Matthew 3:24–26), chapter-12 (Hebrews 7:3); lorenzo-snow chapter-8
    ("waxed strong.” [Joseph Smith Translation,", "Matthew 3:24–26", True),
    ("without descent, having neither beginning of days, nor end of life [Joseph Smith Translation,", "Hebrews 7:3",
     True),
    ("[Joseph Smith Translation,", "Exodus 32:12", True),
    # a footnote of the Bible chapter, not the JST book: "see Joseph Smith Translation in Matthew 19:26, footnote a";
    # "(see Joseph Smith Translation in the footnotes); James 4:7"
    ("see Joseph Smith Translation in", "Matthew 19:26", False),
    ("(see Joseph Smith Translation in the footnotes);", "James 4:7", False),
    # the link's own text: joseph-smith chapter-7 "Joseph Smith Translation, Matthew 3:43" (a jst link already)
    ("", "Joseph Smith Translation, Matthew 3:43", True),
    ("", "Matthew 3:43", False),
])
def test_names_jst(before, link_text, jst):
    assert names_jst(before, link_text) is jst


def test_jst_named_by_the_text_before_the_link(scriptures):
    p = BeautifulSoup(FIELDING_SMITH_25, "html.parser").p
    a = p.select_one("a.scripture-ref")
    before = text_before(a, p)
    assert before.endswith("waxed strong.” [Joseph Smith Translation,"), before
    assert names_jst(before, "Matthew 3:24–26")
    got = scriptures.resolve(a["href"], jst=True)
    assert got == [{"unresolved": "book /scriptures/jst/jst-matt is not in scripture.db: the Joseph Smith "
                                  "Translation's books are not loaded yet (the link is to Matt. 3; the text before "
                                  "it names the Joseph Smith Translation)"}]
    # jst on a link that is not a Bible book's changes nothing
    assert scriptures.resolve("/study/scriptures/dc-testament/dc/58?lang=eng", jst=True) == [C("D&C 58", "D&C", 58)]


def test_jst_book_resolves_once_scripture_db_lists_it(scriptures, monkeypatch):
    """When scripture.db lists a JST book (uri /scriptures/jst/jst-matt), its links resolve like any other book's."""
    matt_id, _ = scriptures.books["/scriptures/nt/matt"]
    monkeypatch.setitem(scriptures.books, "/scriptures/jst/jst-matt", (matt_id, "JST Matt."))
    assert scriptures.resolve("/study/scriptures/jst/jst-matt/3?lang=eng&id=p4-p6#p4") == [
        V("JST Matt. 3:4–6", "JST Matt.", 3, 4, 6)]
    assert scriptures.resolve("/study/scriptures/nt/matt/3?lang=eng&id=p4-p6#p4", jst=True) == [
        V("JST Matt. 3:4–6", "JST Matt.", 3, 4, 6)]


def test_missing_scripture_db(tmp_path):
    with pytest.raises(ScripturesError, match="scripture.db not found"):
        Scriptures(str(tmp_path / "scripture.db"))
