"""scripts/build_teachings.py: what it makes of the Church's pages, and what it refuses to build.

On the test world (tests/teachings_world.py): 34 recorded pages, built by the real script against extracts of core.<N>.db
and scripture.db. Expected values were read off the pages. What the tools show of a build is tested in
test_teachings_tools.py; that all 17 books build, in test_teachings_full.py.
"""
import re
import sqlite3

import pytest

import config.teachings_books
from tests.scripture_world import q, q1
from tests.teachings_world import FIELDING_SMITH, NELSON, TAYLOR, build, copy_db, fetch_into, load_world

CH5, CH14 = f"/manual/{TAYLOR}/chapter-5", f"/manual/{TAYLOR}/chapter-14"
CH28 = f"/manual/{NELSON}/28-becoming-peacemakers"
MCKAY10 = "/manual/teachings-david-o-mckay/chapter-10"
OATH = f"/manual/{FIELDING_SMITH}/chapter-12-the-oath-and-covenant-of-the-priesthood"
BIRTH = f"/manual/{FIELDING_SMITH}/chapter-25-the-birth-of-jesus-christ-good-tidings-of-great-joy"
LINK = '/scriptures/dc-testament/dc/107?lang=eng&amp;id=p22-p24#p22">D&amp;C 107:22–24</a>'      # in Taylor chapter 14


def fetched(tmp_path, world):
    db = tmp_path / "teachings.db"
    code, out, _ = fetch_into(db, world)
    assert code == 0, out[-1500:]
    return db


def dump(db) -> list:
    """Everything built: every table below the raw layer."""
    conn = sqlite3.connect(db)
    try:
        return [line for line in conn.iterdump() if '"raw_response"' not in line]
    finally:
        conn.close()


def blocks(db, uri) -> list:
    cols = ("data_aid", "html_id", "para", "element", "role", "section_key", "subsection", "minor_heading", "container",
            "decision", "text")
    return [dict(zip(cols, r)) for r in q(db, f"SELECT k.{', k.'.join(cols)} FROM block k JOIN page p USING (page_id) "
                                              "WHERE p.uri = ? ORDER BY k.seq", (uri,))]


def units(db, uri) -> dict:
    """{the unit's data-aid: its text}: what is searchable of a page."""
    return {key.rsplit("/", 1)[1]: text for key, text in
            q(db, "SELECT u.unit_key, u.text FROM embed_unit u JOIN page p USING (page_id) WHERE p.uri = ?", (uri,))}


# ---------------------------------------------------------------------------
# What a build holds
# ---------------------------------------------------------------------------

def test_only_the_books_prose_is_searchable(teachings_built):
    """Headings, citation lines, picture captions and video titles are kept, never searched."""
    by_text = {b["text"]: b for b in blocks(teachings_built, CH14) + blocks(teachings_built, CH28)}

    def facts(start):
        b = next(b for text, b in by_text.items() if text.startswith(start))
        return b["element"], b["role"], b["para"] is not None, b["decision"]
    assert facts("The organization of the church is … according to") == ("p.intro", "prose", True, "embed")
    assert facts("“Chapter 14,” Teachings: John Taylor") == ("p.short-reference", "citation", False, "store")
    assert facts("There are two priesthoods, namely") == ("h3", "heading", False, "store")
    assert facts("The First Presidency of the Church from 1880") == ("p", "prose", False, "skip")       # a caption
    assert facts("Why is it important that order exist") == ("p", "prose", True, "embed")               # a study question
    media = [b for b in by_text.values() if b["section_key"] == "media"]
    assert media and all(b["decision"] != "embed" for b in media), "nothing of a Videos or Related Talks section"


def test_a_poem_and_a_table_row_are_one_paragraph(teachings_built):
    assert units(teachings_built, MCKAY10)["128261401"] == (
        "Praise to the man who communed with Jehovah!\nJesus anointed “that Prophet and Seer”—\n"
        "Blessed to open the last dispensation;\nKings shall extol him and nations revere.")
    summary = "/manual/teachings-of-presidents-of-the-church-thomas-s-monson/historical-summary"
    assert units(teachings_built, summary)["143647573"] == (
        "August 21, 1927\nBorn to G. Spencer Monson and Gladys Condie Monson in Salt Lake City, Utah.")


def test_oddities_of_the_pages(tmp_path, sources, teachings_built):
    """Five things pages of other books do, done to John Taylor chapter 14."""
    comment = '<!-- <figure class="image"><figcaption><p data-aid="1" id="x1">A caption</p></figcaption></figure> -->'
    subsection = 'id="title4">There are two priesthoods, namely the Melchizedek and Aaronic.</h3>\n</header>\n'
    db = fetched(tmp_path, load_world().edit(
        CH14,
        # Joseph Smith, Lorenzo Snow: the footnote's number printed inside its marker
        ('<sup class="marker" data-value="1" aria-label="1"></sup>',
         '<sup class="marker" data-value="1" aria-label="1">1</sup>'),
        # Lorenzo Snow: captions commented out
        ('<div class="body-block">', f'<div class="body-block">{comment}'),
        # Thomas S. Monson chapter 6: a subsection's heading alone in one section, its paragraphs in the next
        (subsection, subsection + "</section>\n<section>\n"),
        # Joseph Smith chapters 11, 38: small capitals
        ("It is thus evident", "It is <small>thus</small> evident"),
        # Russell M. Nelson chapter 27: two paragraphs with one data-aid
        ('data-aid="128273948"', 'data-aid="128273947"')))
    code, out = build(db, sources)
    assert code == 0, out[-2000:]
    plain, odd = blocks(teachings_built, CH14), blocks(db, CH14)
    assert [b["subsection"] for b in odd] == [b["subsection"] for b in plain]
    assert len(odd) == len(plain) and not any("A caption" in b["text"] for b in odd)
    opening = next(b["text"] for b in odd if b["data_aid"] == "128273935")
    assert opening.endswith("God has revealed.1") and units(db, CH14)["128273935"].endswith("God has revealed.")
    assert list(units(db, CH14).values()) == list(units(teachings_built, CH14).values()), \
        "the two paragraphs stay two, in order, and the number is not searchable text"


def test_the_embedded_text_names_its_place(teachings_built):
    """What a vector is made from: the president, the page's title, the heading above the paragraph, its words."""
    text = q1(teachings_built, "SELECT embed_text FROM embed_unit WHERE unit_key = ?", (f"{TAYLOR}/chapter-14/128273948",))
    assert text == ("John Taylor: The Responsibilities and Order of the Priesthood\n"
                    "There are two priesthoods, namely the Melchizedek and Aaronic.\n"
                    "It is thus evident that this priesthood presides over all presidents, all bishops, including the "
                    "presiding bishop; over all councils, organizations, and authorities in the whole Church, in all "
                    "the world.")


def test_building_again_gives_the_same_build(tmp_path, sources, teachings_built):
    """build_id names a build's content: releases and the installer compare it."""
    again = copy_db(teachings_built, tmp_path / "again.db")
    assert build(again, sources)[0] == 0
    first, second = (q1(db, "SELECT value FROM build_meta WHERE key = 'build_id'") for db in (teachings_built, again))
    assert first == second


# ---------------------------------------------------------------------------
# What the build refuses
# ---------------------------------------------------------------------------

def test_pages_it_does_not_understand_are_refused_all_named_at_once(tmp_path, sources):
    world = load_world()
    world.edit(CH14, ("From the Life of John Taylor", "From the Years of John Taylor"))
    world.edit(CH5, ('<div class="body-block">', '<div class="sidebar">'))
    world.edit(MCKAY10, ('<p data-aid="128261421"', '<p class="epigraph" data-aid="128261421"'))
    world.edit(CH28, ('<p data-aid="173726666"', 'Loose words.<p data-aid="173726666"'))      # in no paragraph
    world.edit(OATH, ('"pid":"', '"pid":"9'))                                                 # a footnote on nothing
    world.edit(BIRTH, ('data-aid="128298874" id="p2"', 'data-aid="128298874" id="p1"'))       # one id for two
    db = fetched(tmp_path, world)
    code, out = build(db, sources)
    assert code == 1
    for problem in ["chapter-14: unknown h2 heading 'From the Years of John Taylor'",
                    "chapter-5: unknown container div.sidebar", "chapter-10: unknown element p.epigraph",
                    "28-becoming-peacemakers: text outside any data-aid element: 'Loose words.'",
                    "chapter-12-the-oath-and-covenant-of-the-priesthood: note1 pid 9",
                    "of-great-joy: 2 elements have the id 'p1' (data-aid 128298873, 128298874)"]:
        assert problem in out, out[-3000:]


def test_a_page_parsed_with_words_missing_is_refused(tmp_path, sources, teachings_fetched, monkeypatch):
    """Page text is kept word for word: the build counts the page's words itself, whatever the parser returns."""
    from extractors import teachings_content
    parse = teachings_content.parse_page

    def lossy(page):
        parsed = parse(page)
        if page["uri"] == CH14:
            parsed.blocks[20].text = parsed.blocks[20].text[:-20]
        return parsed
    monkeypatch.setattr(teachings_content, "parse_page", lossy)
    code, out = build(copy_db(teachings_fetched, tmp_path / "teachings.db"), sources)
    assert code == 1 and "chapter-14: stored text differs from the body" in out, out[-1500:]


def test_words_in_an_element_the_parser_passes_over_are_refused(tmp_path, sources):
    """The parser takes no text from some elements. Were the Church to put words in one, they must not go missing
    unnoticed: the count of the page's words leaves out only pictures, videos and maps."""
    world = load_world().edit(CH14, ("It is thus evident", "It is <noscript>thus</noscript> evident"))
    world.edit(CH28, ("This concept of treating", "<video>This concept</video> of treating"))
    code, out = build(fetched(tmp_path, world), sources)
    assert code == 1 and "2 problem(s)" in out and "body ['thus', 'evident'" in out, out[-1500:]
    assert "28-becoming-peacemakers: stored text differs from the body" in out and "body ['This', 'concept'" in out


def test_a_footnote_on_one_of_two_equally_named_paragraphs_is_refused(tmp_path, sources):
    """The page's data does not say which of them it belongs to."""
    db = fetched(tmp_path, load_world().edit(CH14, ('data-aid="128273936"', 'data-aid="128273935"')))
    code, out = build(db, sources)
    assert code == 1 and "note1 pid 128273935 names 2 blocks" in out, out[-1500:]


def test_a_missing_database_is_named(tmp_path, sources, teachings_fetched):
    db = copy_db(teachings_fetched, tmp_path / "teachings.db")
    for missing in ("core", "scripture"):
        code, out = build(db, {**sources, missing: tmp_path / f"no-{missing}.db"})
        assert code == 1 and f"not found at {tmp_path / f'no-{missing}.db'}" in out and "Traceback" not in out, out[-800:]


def test_an_incomplete_book_is_refused(tmp_path, sources, teachings_fetched):
    db = copy_db(teachings_fetched, tmp_path / "teachings.db")
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM raw_response WHERE identifier = ?", (CH14,))                 # Taylor: a page is gone
        # McKay: the contents list a chapter that no page leads to
        conn.execute("UPDATE raw_response SET json = replace(json, '/manual/teachings-david-o-mckay/title-page', "
                     "'/manual/teachings-david-o-mckay/chapter-99') WHERE identifier = '/manual/teachings-david-o-mckay'")
    conn.close()
    code, out = build(db, sources)
    assert code == 1 and f"{CH14} is not stored" in out and "run scripts/fetch_teachings.py" in out, out[-1500:]
    assert "does not reach: /manual/teachings-david-o-mckay/chapter-99" in out, out[-1500:]


def test_chapters_out_of_order_are_refused(tmp_path, sources):
    world = load_world()
    chain = world.pages[TAYLOR]
    i, j = chain.index(CH5), chain.index(CH14)
    chain[i], chain[j] = chain[j], chain[i]
    code, out = build(fetched(tmp_path, world), sources)
    assert code == 1 and "chapter numbers in walk order are [14, 5], not increasing" in out, out[-1500:]


def test_a_build_that_fails_or_crashes_leaves_the_last_one(tmp_path, sources, teachings_built, monkeypatch):
    import db.teachings_sources
    db_path = copy_db(teachings_built, tmp_path / "teachings.db")
    before = dump(db_path)
    original = db.teachings_sources.resolve_page

    def crash_on_the_last_book(page, index):
        if page.uri == CH28:
            raise RuntimeError("out of disk, say")
        return original(page, index)
    monkeypatch.setattr(db.teachings_sources, "resolve_page", crash_on_the_last_book)
    code, out = build(db_path, sources)
    assert code != 0 and "out of disk, say" in out
    assert dump(db_path) == before, "16 books were already written again when it crashed"


# ---------------------------------------------------------------------------
# Every scripture link is stored as the page prints it
# ---------------------------------------------------------------------------

def test_a_link_stored_unlike_its_print_is_refused(tmp_path, sources):
    """The check compares what the reader sees with what is stored, whoever is wrong: here the page's own address, in
    three ways. (That a wrong resolver or parser is caught the same way: any of these tests' builds fail then.)"""
    world = load_world()
    world.edit(CH14, (LINK, LINK.replace("p22-p24", "p22-p23")))                                # fewer verses
    world.edit(MCKAY10, ("/scriptures/bofm/2-ne/3?", "/scriptures/bofm/1-ne/3?"))               # another book
    world.edit(BIRTH, ("[Joseph Smith Translation, ", "[See also "))                            # KJV Matt. 3 ends at 17
    world.edit(OATH, (">1&#xa0;Corinthians 11:11</a>", ">Jude 11</a>"), ("/scriptures/nt/1-cor/11?lang=eng&amp;id=p11#p11",
                                                                        "/scriptures/nt/jude/1?lang=eng&amp;id=p12"))
    code, out = build(fetched(tmp_path, world), sources)
    assert code == 1 and "4 scripture link(s) are not stored as their page prints them" in out, out[-2500:]
    assert (f"{CH14}: prints 'D&C 107:22–24', links /scriptures/dc-testament/dc/107?lang=eng&id=p22-p23#p22, stored "
            "['D&C 107:22–23']") in out
    assert f"{MCKAY10}: prints '2 Nephi 3:6–15'" in out and f"{BIRTH}: prints 'Matthew 3:24–26'" in out
    assert f"{OATH}: prints 'Jude 11'" in out and "stored ['Jude 1:12']" in out
    assert "LINKS_UNLIKE_PRINT" in out, "the message says where a Church error goes"


def test_a_number_after_a_book_of_one_chapter_is_a_verse(tmp_path, sources):
    """The Church prints "Jude 3" for Jude 1:3; and a chapter range after the word "chapters"."""
    world = load_world().edit(CH14, (LINK, '/scriptures/nt/jude/1?lang=eng&amp;id=p3#p3">Jude 3</a>'))
    world.edit(MCKAY10, ("/scriptures/nt/rom/1?lang=eng&amp;id=p16#p16\">Romans 1:16<",
                         "/scriptures/nt/matt/5-7?lang=eng\">Matthew, chapters 5–7<"))
    db = fetched(tmp_path, world)
    code, out = build(db, sources)
    assert code == 0 and "322 links, 322 match" in out, out[-2500:]
    assert q(db, "SELECT reference FROM block_scripture WHERE link_text IN ('Jude 3', 'Matthew, chapters 5–7') "
                 "ORDER BY block_id, seq") == [("Jude 1:3",), ("Matt. 5",), ("Matt. 6",), ("Matt. 7",)]


@pytest.mark.parametrize("words", ["verses 22–24", "the last verses"])
def test_what_the_words_leave_out_is_checked_against_the_address(tmp_path, sources, monkeypatch, words):
    """"Verse 18" names no chapter and no book: stored in another, it shows as little in the print."""
    from utils.scripture_links import Scriptures
    resolve = Scriptures.resolve

    def elsewhere(self, url, jst=False):
        found = resolve(self, url, jst)
        return [{**r, "chapter": 108} for r in found] if "/dc/107?lang=eng&id=p22-p24" in url else found
    monkeypatch.setattr(Scriptures, "resolve", elsewhere)
    world = load_world().edit(CH14, (LINK, LINK.replace("D&amp;C 107:22–24", words)))
    code, out = build(fetched(tmp_path, world), sources)
    assert code == 1 and f"{CH14}: prints {words!r}" in out, out[-2500:]
    assert "stored ['D&C 108:22–24']: not where its address starts" in out


def test_known_and_unreadable_links_are_built_and_reported(tmp_path, sources, monkeypatch):
    other = LINK.replace("p22-p24", "p22-p23")
    href = "/scriptures/dc-testament/dc/107?lang=eng&id=p22-p23#p22"
    monkeypatch.setitem(config.teachings_books.LINKS_UNLIKE_PRINT, (CH14, "D&C 107:22–24", href),
                        ("a verse short", ["D&C 107:22–23"]))
    world = load_world().edit(CH14, (LINK, other), (">107</a>", ">107, and 108</a>"))
    world.edit(MCKAY10, (">2&#xa0;Nephi 3:6–15</a>", ">a word from Lehi</a>"))
    db = fetched(tmp_path, world)
    code, out = build(db, sources)
    assert code == 0, out[-2500:]
    assert "322 links, 319 match, 1 print several chapters and open the first, 0 name no verses, 1 exceptions, " \
           "1 unreadable" in out, out[-2500:]
    assert f"exception: {CH14} 'D&C 107:22–24': a verse short" in out
    assert f"unreadable: {MCKAY10}: prints 'a word from Lehi'" in out
    # a known mistake of the Church's excuses no other one, nor one of ours, in the same link
    monkeypatch.setitem(config.teachings_books.LINKS_UNLIKE_PRINT, (CH14, "D&C 107:22–24", href),
                        ("a verse short", ["D&C 107:22"]))
    code, out = build(db, sources)
    assert code == 1 and "stored ['D&C 107:22–23']: LINKS_UNLIKE_PRINT expects ['D&C 107:22']" in out, out[-2500:]


def test_a_check_that_can_no_longer_read_the_pages_fails(tmp_path, sources):
    """Were the Church to print references another way, the check must not go silent."""
    world = load_world().rewrite(CH5, lambda body: re.sub(r'(class="scripture-ref"[^>]*>)[^<]*<', r"\1here<", body))
    code, out = build(fetched(tmp_path, world), sources)
    assert code == 1 and "print a reference utils/printed_references.py cannot read" in out, out[-1500:]


def test_links_the_church_writes_another_way_are_refused(tmp_path, sources):
    """The parser finds a scripture link by its class and the resolver reads its address. Were the Church to change
    either, no verse would list the passage any more: the build must stop and say so, not count fewer links."""
    world = load_world()
    world.rewrite(CH14, lambda body: body.replace('class="scripture-ref"', 'class="verse-link"'))
    world.rewrite(CH5, lambda body: re.sub(r'href="/scriptures/([^"]*)">[^<]*<', r'href="/library/\1">here<', body))
    world.rewrite(MCKAY10, lambda body: body.replace('class="scripture-ref" href="/scriptures/', 'href="/library/'))
    world.rewrite(OATH, lambda body: re.sub(r'<a class="scripture-ref" href=("[^"]*")>([^<]*)</a>',
                                            r'<button data-to=\1>\2</button>', body))
    code, out = build(fetched(tmp_path, world), sources)
    assert code == 1, out[-2500:]
    lines = {uri: [x for x in out.splitlines() if x.strip().startswith(uri + ":")] for uri in (CH14, CH5, MCKAY10, OATH)}
    assert "has not the class scripture-ref" in lines[CH14][0], "another class"
    assert len(lines[CH5]) == 23 and all("its address is no scripture chapter" in x for x in lines[CH5]), \
        "another address, under words that print no reference"
    assert "has not the class scripture-ref" in lines[MCKAY10][0], "both: the words still print references"
    assert "13 scripture address(es) are in no link" in lines[OATH][0], "no <a> element any more"
