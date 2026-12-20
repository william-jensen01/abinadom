"""utils/scripture_links.py: the addresses behind the Church's scripture links (the hymns' forms are tested in
test_hymns_build.py). Each link is one from a Teachings page, its expected reference the words the page shows for it,
unless marked made up. That every link of a page is stored as printed is the build's check (test_teachings_build.py);
here are the forms and, for a link without verses, the reason it keeps. Resolved against every book, chapter and verse
number of the real scripture.db (tests/fixtures/teachings/scripture.json)."""
import pytest

from utils.scripture_links import Scriptures, names_jst


@pytest.fixture(scope="module")
def scriptures(sources):
    with Scriptures(str(sources["scripture"])) as s:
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
    ("/study/scriptures/ot/gen/6?span=6:20-6:2", [V("Gen. 6:20–22", "Gen.", 6, 20, 22)]),
    ("/study/scriptures/ot/gen/6?span=7:4", [V("Gen. 7:4", "Gen.", 7, 4, 4)]),
    ("/study/scriptures/bofm/alma/30?id=p28-p9", [V("Alma 30:28–29", "Alma", 30, 28, 29)]),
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
def test_a_link_gives_its_references(scriptures, url, refs):
    assert scriptures.resolve(url) == refs


@pytest.mark.parametrize("url,names", [
    # study helps, each named: nelson 03 and 09, joseph-smith chapter-26, and "Topical Guide" and "Bible Dictionary"
    ("/study/scriptures/tg/jesus-christ?lang=eng", ["Topical Guide", "jesus-christ", "not verses"]),
    ("/study/scriptures/gs/israel?lang=eng", ["Guide to the Scriptures", "israel", "not verses"]),
    ("/study/scriptures/bd/elijah?lang=eng", ["Bible Dictionary", "elijah", "not verses"]),
    ("/study/scriptures/tg?lang=eng", ["Topical Guide", "not verses"]),
    ("/study/scriptures/bd?lang=eng", ["Bible Dictionary", "not verses"]),
    # hinckley chapter-8 "title page of the Book of Mormon"
    ("/study/scriptures/bofm/bofm-title?lang=eng", ["Title Page of the Book of Mormon", "without verses"]),
    # made up from here on: a whole book, a volume, a JST book
    ("/study/scriptures/ot/gen?lang=eng", ["Gen.", "whole book"]),
    ("/study/scriptures/ot?lang=eng", ["Old Testament", "without verses"]),
    ("/study/scriptures/jst/jst-matt?lang=eng", ["JST Matt.", "whole book"]),
    # no such verse, chapter or book, in either numbering
    ("/study/scriptures/ot/gen/51?lang=eng", ["Gen. 51", "not in scripture.db"]),
    ("/study/scriptures/ot/gen/6?span=6:20-7:30", ["verses 1–30", "Gen. 7", "24 verses"]),
    ("/study/scriptures/jst/jst-rom/7?lang=eng&id=p26-p27#p26", ["verses 26–27", "JST Rom. 7", "25 verses"]),
    ("/study/scriptures/jst/jst-gen/50?lang=eng&id=p39", ["verse 39", "JST Gen. 50", "38 verses"]),
    ("/study/scriptures/jst/jst-matt/29?lang=eng", ["JST Matt. 29", "jst_verse"]),
    ("/study/scriptures/jst/jst-alma/32?lang=eng&id=p21", ["jst-alma", "not a Joseph Smith Translation book"]),
    # an address that cannot be read is quoted, never half-read
    ("/study/scriptures/dc-testament/dc/84?lang=eng&id=p33&x=1", ["'lang=eng&id=p33&x=1'", "'x'"]),
    ("/study/scriptures/ot/ps/23?id=p1&id=p2", ["'id=p1&id=p2'", "more than once"]),
    ("../../scriptures/ot/ps/23.html?id=p1&verse=2", ["'id=p1&verse=2'", "both"]),
    ("/study/scriptures/dc-testament/dc/84?id=p45-p40", ["'p45-p40'", "ends before it starts"]),
    ("/study/scriptures/ot/gen/6?span=7:3-6:9", ["'7:3-6:9'", "ends before it starts"]),
    ("/study/scriptures/ot/gen/6?span=a:1-2", ["'a:1-2'"]),
    # the hymns' oldest form puts the verse in the path (press-forward-saints' credits)
    ("../../../../../../../scriptures/bofm/2-ne/31.20", ["not a scripture chapter link"]),
    ("../../../manual/teachings-joseph-smith/chapter-6", ["not a scripture chapter link"]),
])
def test_a_link_without_verses_keeps_the_reason(scriptures, url, names):
    [reason] = [x["unresolved"] for x in scriptures.resolve(url) if "unresolved" in x]
    assert all(n in reason for n in names), reason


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


def test_one_address_two_numberings(scriptures):
    """joseph-fielding-smith chapter-25 "[Joseph Smith Translation, Matthew 3:24–26]" links the Bible's Matthew 3, which
    ends at verse 17; the JST's has 46."""
    url = "/study/scriptures/nt/matt/3?lang=eng&id=p24-p26#p24"
    assert "17 verses" in scriptures.resolve(url)[0]["unresolved"]
    assert scriptures.resolve(url, jst=True) == [V("JST Matt. 3:24–26", "JST Matt.", 3, 24, 26)]
    assert "17 verses" in scriptures.resolve(url)[0]["unresolved"], "read again in the Bible's numbering"


def test_a_link_to_another_volume_is_never_jst(scriptures):
    """“Joseph Smith Translation, …; D&C 58”: only a Bible book has one."""
    assert scriptures.resolve("/study/scriptures/dc-testament/dc/58?lang=eng", jst=True) == [C("D&C 58", "D&C", 58)]
