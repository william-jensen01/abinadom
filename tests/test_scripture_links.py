"""utils/scripture_links.py on the link forms of the Teachings of Presidents of the Church pages (the hymn forms are
tested in test_hymns_build.py). Every link is a real href from a downloaded page (named in the comment, as of
2026-12-16), HTML entities decoded; every expected reference is the link's own text on that page. Resolved against a
copy of the real scripture.db."""
import pytest

from bs4 import BeautifulSoup

from extractors.teachings_content import text_before
from utils.scripture_links import (NOT_A_CHAPTER, LinkError, Scriptures, ScripturesError, names_jst, shorthand_end,
                                   span_range, verse_list)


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
    # the older relative form (lorenzo-snow figure captions, stored pages): leading ../ steps, the chapter as
    # <n>.html, `verse` for `id`: chapter-18 "John 21:16–17", chapter-1 "D&C 88:118"; made up in it: `id`
    ("../../scriptures/nt/john/21.html?verse=16-17#p16", [V("John 21:16–17", "John", 21, 16, 17)]),
    ("../../scriptures/dc-testament/dc/88.html?verse=118#p118", [V("D&C 88:118", "D&C", 88, 118, 118)]),
    ("../../scriptures/ot/ps/23.html?id=p4", [V("Ps. 23:4", "Ps.", 23, 4, 4)]),
    # the Joseph Smith Translation appendix's links, its id the JST verses: teachings-joseph-smith chapter-6
    # "Joseph Smith Translation, Matthew 3:43–46", chapter-7 "... Matthew 3:43", chapter-8 "... Hebrews 7:3",
    # chapter-47 "Joseph Smith Translation of the Bible, Genesis 50:24–36" (in a footnote); howard-w-hunter chapter-5
    # "Joseph Smith Translation, Genesis 50:25–33"; joseph-fielding-smith chapter-7 "... Genesis 50:30–31";
    # russell-m-nelson 07-agency-and-accountability "Joseph Smith Translation, Matthew 6:38 (in the Bible appendix)";
    # thomas-s-monson chapter-21 "Ephesians, chapter 4, verse 26"
    ("/study/scriptures/jst/jst-matt/3?lang=eng&id=p43-p46#p43", [V("JST Matt. 3:43–46", "JST Matt.", 3, 43, 46)]),
    ("/study/scriptures/jst/jst-matt/3?lang=eng&id=p43#p43", [V("JST Matt. 3:43", "JST Matt.", 3, 43, 43)]),
    ("/study/scriptures/jst/jst-heb/7?lang=eng&id=p3#p3", [V("JST Heb. 7:3", "JST Heb.", 7, 3, 3)]),
    ("/study/scriptures/jst/jst-gen/50?lang=eng&id=p24-p36#p24", [V("JST Gen. 50:24–36", "JST Gen.", 50, 24, 36)]),
    ("/study/scriptures/jst/jst-gen/50?lang=eng&id=p25-p33#p25", [V("JST Gen. 50:25–33", "JST Gen.", 50, 25, 33)]),
    ("/study/scriptures/jst/jst-gen/50?lang=eng&id=p30-p31#p30", [V("JST Gen. 50:30–31", "JST Gen.", 50, 30, 31)]),
    ("/study/scriptures/jst/jst-matt/6?lang=eng&id=p38#p38", [V("JST Matt. 6:38", "JST Matt.", 6, 38, 38)]),
    ("/study/scriptures/jst/jst-eph/4?lang=eng&id=p26#p26", [V("JST Eph. 4:26", "JST Eph.", 4, 26, 26)]),
    # made up (JST forms the appendix has): a whole JST chapter; the appendix page that is JST Gen. 1–8 (the Book of
    # Moses), each chapter whole; JST Gen. 50 has 38 verses (KJV Gen. 50 has 26), so its JST verses are checked
    ("/study/scriptures/jst/jst-matt/3?lang=eng", [C("JST Matt. 3", "JST Matt.", 3)]),
    ("/study/scriptures/jst/jst-gen/1-8?lang=eng", [C(f"JST Gen. {c}", "JST Gen.", c) for c in range(1, 9)]),
    ("/study/scriptures/jst/jst-gen/50?span=50:36-38", [V("JST Gen. 50:36–38", "JST Gen.", 50, 36, 38)]),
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
    # the JST appendix page of Romans 7 prints verses 26–27, which scripture.db's jst_verse (the SCI release's JST)
    # does not have; a JST chapter jst_verse has no verses for; a JST book that is no Bible book's; a whole JST book
    ("/study/scriptures/jst/jst-rom/7?lang=eng&id=p26-p27#p26",
     "verses 26–27 are not all in JST Rom. 7 (25 verses in scripture.db's jst_verse)"),
    ("/study/scriptures/jst/jst-matt/29?lang=eng", "JST Matt. 29 is not in scripture.db's jst_verse"),
    ("/study/scriptures/jst/jst-gen/50?lang=eng&id=p39", "verse 39 is not in JST Gen. 50 (38 verses in"),
    ("/study/scriptures/jst/jst-alma/32?lang=eng&id=p21",
     "/scriptures/jst/jst-alma is not a Joseph Smith Translation book: the JST's books are the Bible's"),
    ("/study/scriptures/jst/jst-matt?lang=eng", "JST Matt. (/scriptures/jst/jst-matt) names a whole book, not a chapter"),
    ("/study/scriptures/jst/introduction?lang=eng",
     "'Introduction' (/scriptures/jst/introduction) is a scripture page without verses"),
    # joseph-fielding-smith chapter-25: "[Joseph Smith Translation, Matthew 3:24–26]" linked to Matthew 3 (17 verses);
    # read without the text before it (test_jst_named_by_the_text_before_the_link reads it with)
    ("/study/scriptures/nt/matt/3?lang=eng&id=p24-p26#p24", "verses 24–26 are not all in Matt. 3"),
    # made up: a query part other than id and lang; a range that ends before it starts even read as shorthand;
    # a span that does; a span past its last chapter's end; a chapter that is not there
    ("/study/scriptures/dc-testament/dc/84?lang=eng&id=p33&x=1", "cannot read the link's query 'lang=eng&id=p33&x=1'"),
    ("../../scriptures/ot/ps/23.html?id=p1&verse=2", "cannot read the link's query 'id=p1&verse=2': both 'id' and"),
    ("../../../manual/teachings-joseph-smith/chapter-6", NOT_A_CHAPTER),
    ("scriptures/ot/ps/23", NOT_A_CHAPTER),
    # the hymns' oldest form puts the verse in the path ("../../../../../../../scriptures/bofm/2-ne/31.20" in
    # press-forward-saints' credits): not read
    ("../../../../../../../scriptures/bofm/2-ne/31.20", NOT_A_CHAPTER),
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
    assert scriptures.resolve(a["href"], jst=True) == [V("JST Matt. 3:24–26", "JST Matt.", 3, 24, 26)]
    # jst on a link that is not a Bible book's changes nothing
    assert scriptures.resolve("/study/scriptures/dc-testament/dc/58?lang=eng", jst=True) == [C("D&C 58", "D&C", 58)]


@pytest.mark.parametrize("url,bible,jst", [
    # The Bible links the text before calls the Joseph Smith Translation: joseph-fielding-smith chapter-25
    # "[Joseph Smith Translation, Matthew 3:24–26]" (Matt. 3 has 17 verses, JST Matt. 3 has 46), lorenzo-snow
    # chapter-8 "[Joseph Smith Translation, Exodus 32:12]", joseph-fielding-smith chapter-12 "[Joseph Smith
    # Translation, Hebrews 7:3]". Each JST verse is in jst_verse; read without jst, the link is the Bible's verse.
    ("/study/scriptures/nt/matt/3?lang=eng&id=p24-p26#p24", "verses 24–26 are not all in Matt. 3",
     V("JST Matt. 3:24–26", "JST Matt.", 3, 24, 26)),
    ("/study/scriptures/ot/ex/32?lang=eng&id=p12#p12", V("Ex. 32:12", "Ex.", 32, 12, 12),
     V("JST Ex. 32:12", "JST Ex.", 32, 12, 12)),
    ("/study/scriptures/nt/heb/7?lang=eng&id=p3#p3", V("Heb. 7:3", "Heb.", 7, 3, 3),
     V("JST Heb. 7:3", "JST Heb.", 7, 3, 3)),
])
def test_a_bible_link_the_text_calls_the_jst_reads_its_jst_book(scriptures, url, bible, jst):
    plain = scriptures.resolve(url)
    assert (plain[0]["unresolved"].startswith(bible) if isinstance(bible, str) else plain == [bible]), plain
    assert scriptures.resolve(url, jst=True) == [jst]


def test_jst_books_are_their_bible_books_in_jst_numbering(scriptures):
    """A JST book is no book row of scripture.db: it is the Bible book's row, read in jst_verse."""
    assert not any(uri.startswith("/scriptures/jst/") for uri in scriptures.books)
    matt = scriptures.book("/scriptures/jst/jst-matt")
    assert matt.jst and matt.cite == "JST Matt." and matt.book_id == scriptures.books["/scriptures/nt/matt"].book_id
    assert scriptures.book("/scriptures/jst/jst-matt/3") is None, "a book URI, not a chapter's"
    assert scriptures.book("/scriptures/jst/jst-alma") is None and scriptures.book("/scriptures/jst/introduction") is None
    assert scriptures.last_verse(matt, 3) == 46 and scriptures.last_verse(scriptures.books["/scriptures/nt/matt"], 3) == 17


def test_jst_verse_chapters_are_numbered_without_gaps(scriptures):
    """A JST chapter's verses are checked against its last verse (Scriptures.last_verse): that holds because every
    chapter of jst_verse is numbered 1..last, once each."""
    bad = scriptures.conn.execute("SELECT book_id, chapter FROM jst_verse GROUP BY book_id, chapter "
                                  "HAVING MIN(verse) != 1 OR MAX(verse) != COUNT(*) OR COUNT(DISTINCT verse) != COUNT(*)"
                                  ).fetchall()
    assert bad == []


def test_jst_bible_book():
    from config.scripture_books import JST_BOOKS, jst_bible_book
    assert len(JST_BOOKS) == 66
    assert jst_bible_book("/scriptures/jst/jst-matt/3") == jst_bible_book("/scriptures/jst/jst-matt") == ("nt", "matt")
    assert jst_bible_book("/scriptures/jst/jst-1-cor/7") == ("nt", "1-cor")
    for uri in ("/scriptures/jst/introduction", "/scriptures/jst/jst-alma/32", "/scriptures/nt/matt/3",
                "/scriptures/jst", "", None):
        assert jst_bible_book(uri) is None, uri


def test_missing_scripture_db(tmp_path):
    with pytest.raises(ScripturesError, match="scripture.db not found"):
        Scriptures(str(tmp_path / "scripture.db"))
