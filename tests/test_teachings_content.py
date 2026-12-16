"""Teachings page parsing (extractors/teachings_content.py) on real pages.

tests/fixtures/teachings/*.json are page objects as the RSC stream carries them (footnotes under
associatedContent), taken from the site on 2026-12-16: John Taylor chapter 14 is the `RSC: 1` response itself; the
others are the same flight data embedded in the rendered pages (identical body and footnotes for the page both have).
"""
import copy
import json
from pathlib import Path

import pytest

from extractors.teachings_content import (EMBED, SKIP, STORE, TeachingsContentError, check_notes_attached, check_page,
                                          check_text_complete, embed_units, parse_page)

FIXTURES = Path(__file__).parent / "fixtures" / "teachings"
TAYLOR = "teachings-john-taylor__chapter-14"
NELSON = "teachings-of-presidents-of-the-church-russell-m-nelson__01-heavenly-fathers-plan-of-happiness"
MCKAY = "teachings-david-o-mckay__chapter-10"
MONSON_SUMMARY = "teachings-of-presidents-of-the-church-thomas-s-monson__historical-summary"


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(p.stem for p in FIXTURES.glob("*__*.json")))
def test_every_fixture_page_passes_the_build_checks(name):
    parsed, problems = check_page(load(name))
    assert problems == []
    assert parsed.blocks and all(b.decision in (EMBED, STORE, SKIP) for b in parsed.blocks)


def test_chapter_page_blocks_in_order_with_their_facts():
    page = parse_page(load(TAYLOR))
    assert (page.book, page.kind, page.chapter_number, page.title) == (
        "teachings-john-taylor", "chapter", 14, "The Responsibilities and Order of the Priesthood")
    assert (page.previous_uri, page.next_uri, page.toc_uri) == (
        "/manual/teachings-john-taylor/chapter-13", "/manual/teachings-john-taylor/chapter-15",
        "/manual/teachings-john-taylor")
    first = [(b.element, b.region, b.section_key, b.decision) for b in page.blocks[:7]]
    assert first == [("p.reference", "citation", None, STORE), ("p.short-reference", "citation", None, STORE),
                     ("p.title-number", "header", None, STORE), ("h1", "header", None, STORE),
                     ("p.intro", "header", None, EMBED), ("h2", "body", "life", STORE), ("p", "body", "life", EMBED)]
    intro = page.blocks[4]
    assert intro.data_aid == "128273935" and intro.notes == ["note1"]
    assert intro.text.startswith("The organization of the church is … according to the principles")   # verbatim
    note1 = next(n for n in page.notes if n.key == "note1")
    assert (note1.pid, note1.marker, note1.text) == ("128273935", "1.",
                                                     "The Gospel Kingdom, sel. G. Homer Durham (1943), 159.")
    teaching = [b for b in page.blocks if b.section_key == "teachings" and b.element == "p"]
    assert teaching and all(b.section == "Teachings of John Taylor" and b.subsection for b in teaching)
    assert any("…" in b.text for b in teaching)


def test_media_is_skipped_and_headings_are_kept():
    page = parse_page(load(NELSON))
    related = [b for b in page.blocks if b.section == "Related Talks"]
    assert related and all(b.decision == SKIP and b.container == "fig:video" for b in related[1:])
    assert {b.section_key for b in page.blocks if b.decision == EMBED} == {None, "life", "teachings", "invitations"}
    creation = next(b for b in page.blocks if b.minor_heading == "The Creation" and b.element == "p")
    assert (creation.subsection_number, creation.subsection.startswith("The Creation, the Fall")) == ("1", True)
    assert all(b.decision == STORE for b in page.blocks if b.element in ("h2", "h3", "h4") and b.section_key != "media")


def test_a_poem_and_a_table_row_are_one_unit():
    page = parse_page(load(MCKAY))
    poem = next(t for aid, bs, t in embed_units(page.blocks) if aid == "128261401")
    assert poem == ("Praise to the man who communed with Jehovah!\nJesus anointed “that Prophet and Seer”—\n"
                    "Blessed to open the last dispensation;\nKings shall extol him and nations revere.")
    cite = next(b for b in page.blocks if b.data_aid == "128261407")
    assert (cite.container, cite.decision, cite.text) == ("citation-info", STORE, "[See Hymns, no. 27]")
    summary = parse_page(load(MONSON_SUMMARY))
    assert summary.kind == "historical-summary"
    units = {aid: t for aid, bs, t in embed_units(summary.blocks)}
    assert units["143647573"] == "August 21, 1927\nBorn to G. Spencer Monson and Gladys Condie Monson in Salt Lake City, Utah."


@pytest.mark.parametrize("old, new, message", [
    ("From the Life of John Taylor", "From the Years of John Taylor",
     "teachings-john-taylor/chapter-14: unknown h2 heading 'From the Years of John Taylor'"),
    ('<div class="body-block">', '<div class="sidebar">', "teachings-john-taylor/chapter-14: unknown container div.sidebar"),
    ('<p data-aid="128273937"', '<p class="epigraph" data-aid="128273937"',
     "teachings-john-taylor/chapter-14: unknown element p.epigraph"),
])
def test_anything_unknown_fails_naming_book_page_and_element(old, new, message):
    page = load(TAYLOR)
    page["body"] = page["body"].replace(old, new, 1)
    with pytest.raises(TeachingsContentError, match=message):
        parse_page(page)


def test_the_checks_catch_dropped_text_and_detached_notes():
    page = load(TAYLOR)
    parsed = parse_page(page)
    parsed.blocks[20].text = parsed.blocks[20].text[:-20]
    assert "stored text differs from the body" in check_text_complete(page, parsed)[0]
    parsed = parse_page(page)
    parsed.blocks[4].decision = SKIP                 # the opening quote, note1's paragraph
    assert check_text_complete(page, parsed) and "note1 hangs on skipped" in check_notes_attached(parsed)[0]
    moved = copy.deepcopy(page)
    moved["associatedContent"]["footnotes"]["note2"]["pid"] = "128273938"   # a paragraph without its marker
    assert check_notes_attached(parse_page(moved)) == [
        "teachings-john-taylor/chapter-14: note2 pid 128273938 (p) has no marker for it"]


def test_a_repeated_data_aid_keeps_two_units_and_a_note_on_it_fails():
    # fact: Nelson chapter 27 has two paragraphs with data-aid 173725740 (ids p_dGGcr, p_xRF2H)
    page = load(TAYLOR)
    page["body"] = page["body"].replace('data-aid="128273938"', 'data-aid="128273937"', 1)
    parsed = parse_page(page)
    twins = [b for b in parsed.blocks if b.data_aid == "128273937"]
    assert len(twins) == 2 and [b.unit for b in twins] == [f"128273937#{b.id}" for b in twins]
    assert sum(1 for aid, bs, t in embed_units(parsed.blocks) if aid.startswith("128273937")) == 2
    assert check_text_complete(page, parsed) == []
    page["associatedContent"]["footnotes"]["note2"]["pid"] = "128273937"
    assert "note2 pid 128273937 names 2 blocks" in " ".join(check_notes_attached(parse_page(page)))


def test_html_comments_are_not_text():
    # fact: 25 Lorenzo Snow pages carry commented-out image captions
    page = load(TAYLOR)
    plain = parse_page(page)
    page["body"] = page["body"].replace('<div class="body-block">', '<div class="body-block"><!-- <figure class='
                                        '"image"><figcaption><p data-aid="1" id="figure1_p1">A caption</p>'
                                        '</figcaption></figure> -->', 1)
    parsed, problems = check_page(page)
    assert problems == [] and [b.text for b in parsed.blocks] == [b.text for b in plain.blocks]


def test_a_headerless_section_after_a_header_only_section_takes_its_heading():
    # as on Monson chapter 6 §5: the subsection's header sits alone in one section, its paragraphs in the next
    page = load(TAYLOR)
    head = ('<h3 data-aid="128273944" id="title4">There are two priesthoods, namely the Melchizedek and Aaronic.</h3>\n'
            '</header>\n')
    assert page["body"].count(head) == 1
    page["body"] = page["body"].replace(head, head + "</section>\n<section>\n")
    parsed, problems = check_page(page)
    assert problems == []
    split = [b for b in parsed.blocks if b.data_aid == "128273945"]
    assert [b.subsection for b in split] == ["There are two priesthoods, namely the Melchizedek and Aaronic."]
    assert [b.subsection for b in parse_page(load(TAYLOR)).blocks] == [b.subsection for b in parsed.blocks]


def test_footnote_marker_numbers_stay_in_the_text_but_are_not_embedded():
    # Joseph Smith and Lorenzo Snow pages print the marker's number inside a.note-ref ("dishonesty!6")
    page = load(TAYLOR)
    empty = '<sup class="marker" data-value="1" aria-label="1"></sup>'
    assert page["body"].count(empty) == 1
    page["body"] = page["body"].replace(empty, '<sup class="marker" data-value="1" aria-label="1">1</sup>')
    parsed = parse_page(page)
    intro = next(b for b in parsed.blocks if b.data_aid == "128273935")
    assert intro.text.endswith("God has revealed.1") and intro.plain.endswith("God has revealed.")
    [(_, _, text)] = [u for u in embed_units(parsed.blocks) if u[0] == "128273935"]
    assert text == intro.plain
