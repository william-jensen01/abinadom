"""utils/printed_references.py: the references the Church prints, read from the page's words. Every form is one the
17 Teachings books print; the expected reading is a person's. (The comparison with what is stored is tested through
the build: tests/test_teachings_build.py.)"""
import pytest

from utils.printed_references import links, read


@pytest.mark.parametrize("words,book,spans", [
    ("D&C 107:22–24", "D&C", [(107, 22, 24)]),
    ("D&C 88:118", "D&C", [(88, 118, 118)]),
    ("84:33–44, 109–10", None, [(84, 33, 44), (84, 109, 110)]),             # the shorter end is shorthand
    ("107:99–100", None, [(107, 99, 100)]),
    ("Moses 6:26–7:69", "Moses", [(6, 26, None), (7, 1, 69)]),
    ("Genesis 6:1–8:21", "Genesis", [(6, 1, None), (7, None, None), (8, 1, 21)]),
    ("Isaiah 53", "Isaiah", [(53, None, None)]),
    ("Moroni 4–5", "Moroni", [(4, None, None), (5, None, None)]),
    ("D&C 121, 122, and 123", "D&C", [(121, None, None), (122, None, None), (123, None, None)]),
    ("verses 14–17 and 28–33", None, [(None, 14, 17), (None, 28, 33)]),
    ("V. 38", None, [(None, 38, 38)]),
    ("chapter 10, verse 4", None, [(10, 4, 4)]),
    ("chapters 5–7", None, [(5, None, None), (6, None, None), (7, None, None)]),
    ("sections 121–23", "Doctrine and Covenants", [(121, None, None), (122, None, None), (123, None, None)]),
    ("section 89", "Doctrine and Covenants", [(89, None, None)]),
    ("section 21 verses 4–6", "Doctrine and Covenants", [(21, 4, 6)]),
    ("see Prov. 23:7", "Prov.", [(23, 7, 7)]),
    ("Joseph Smith Translation, Matthew 3:43–46", "Matthew", [(3, 43, 46)]),
    ("Article of Faith 3", "Article of Faith", [(None, 3, 3)]),             # an article is a verse of the one chapter
])
def test_printed_forms(words, book, spans):
    assert read(words) == (book, tuple(spans))


@pytest.mark.parametrize("words", ["fourth verse", "Bible Dictionary", "76th section of the Doctrine and Covenants"])
def test_words_without_a_readable_reference(words):
    assert read(words) == (None, None)


def test_a_link_takes_book_and_numbering_from_the_words_around_it():
    def page(html):
        return [(x.words, x.book, x.jst) for x in links(html)]
    ref = '<a class="scripture-ref" href="/x">{}</a>'.format
    assert page(f"<p>See {ref('D&amp;C 20:38')}; {ref('84:18')}.</p><p>{ref('107:1')}</p>") == [
        ("D&C 20:38", "D&C", False), ("84:18", "D&C", False), ("107:1", None, False)], "the book carries, in a paragraph"
    assert page(f"<p>[Joseph Smith Translation, {ref('Matthew 3:24')}.] See {ref('Luke 1:1')}.</p>") == [
        ("Matthew 3:24", "Matthew", True), ("Luke 1:1", "Luke", False)]
    # David O. McKay chapter 9: the Bible verse, whose footnote gives the Joseph Smith Translation
    assert page(f"<p>(see Joseph Smith Translation in {ref('Matthew 19:26')}, footnote a)</p>") == [
        ("Matthew 19:26", "Matthew", False)]
