"""utils/scripture_links.py on the link forms of the Teachings of Presidents of the Church pages (the hymn forms are
tested in test_hymns_build.py). Every link is a real href from a downloaded page (named in the comment, as of
2026-12-16), HTML entities decoded; every expected reference is the link's own text on that page. Resolved against a
copy of the real scripture.db."""
import pytest

from utils.scripture_links import Scriptures, ScripturesError, verse_list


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
])
def test_teachings_link_resolves(scriptures, url, refs):
    assert scriptures.resolve(url) == refs


@pytest.mark.parametrize("url,reason", [
    # nelson 03-the-ministry-of-jesus-christ "Jesus Christ", 09-the-gathering-of-israel "Israel",
    # joseph-smith chapter-26 "Elijah", hinckley chapter-8 "title page of the Book of Mormon": no chapter
    ("/study/scriptures/tg/jesus-christ?lang=eng", "not a scripture chapter link"),
    ("/study/scriptures/gs/israel?lang=eng", "not a scripture chapter link"),
    ("/study/scriptures/bd/elijah?lang=eng", "not a scripture chapter link"),
    ("/study/scriptures/bofm/bofm-title?lang=eng", "not a scripture chapter link"),
    # joseph-smith chapter-8: "Joseph Smith Translation, Hebrews 7:3" (scripture.db's books are the standard works)
    ("/study/scriptures/jst/jst-heb/7?lang=eng&id=p3#p3", "book /scriptures/jst/jst-heb is not in scripture.db"),
    # joseph-fielding-smith chapter-25: "Matthew 3:24–26" (Matthew 3 has 17 verses)
    ("/study/scriptures/nt/matt/3?lang=eng&id=p24-p26#p24", "verses 24–26 are not all in Matt. 3"),
    # joseph-smith chapter-8: "84:33–44, 109–10" (the second range abbreviated): the first range resolves
    ("/study/scriptures/dc-testament/dc/84?lang=eng&id=p33-p44%2C109-p10#p33", "verses 109–10 are not all in D&C 84"),
    # made up: a query part other than id and lang
    ("/study/scriptures/dc-testament/dc/84?lang=eng&id=p33&x=1", "cannot read the link's query 'lang=eng&id=p33&x=1'"),
])
def test_teachings_link_unresolved(scriptures, url, reason):
    got = scriptures.resolve(url)
    assert [x["unresolved"][:len(reason)] for x in got if "unresolved" in x] == [reason], got


def test_verse_list():
    assert verse_list(None) is None and verse_list("lang=eng") is None
    assert verse_list("lang=eng&id=p2%2Cp6-p7") == verse_list("id=p2,p6-p7&lang=eng") == "p2,p6-p7"
    with pytest.raises(ValueError):
        verse_list("id=p1&id=p2")


def test_missing_scripture_db(tmp_path):
    with pytest.raises(ScripturesError, match="scripture.db not found"):
        Scriptures(str(tmp_path / "scripture.db"))
