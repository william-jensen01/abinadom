"""scripts/build_teachings.py on a teachings.db fetched from the fake Church study site (tests/teachings_world.py:
every book's title page, John Taylor's introduction, chapter 14 and list of paintings, Russell M. Nelson's chapter 28),
against the real core.55.db and scripture.db (read-only). Expected values are the recorded pages' facts.
"""
import sqlite3
import sys
from pathlib import Path

import pytest

from config.teachings_books import BOOKS
from tests.scripture_world import need_core_db, need_full_db, need_real_db, q, q1, run_script
from tests.teachings_world import NELSON, TAYLOR, fetch_into, load_world

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import teachings_release as tr  # noqa: E402
from build_teachings import TABLES, build_id_of  # noqa: E402
from tests.release_server import ReleaseServer  # noqa: E402

CH14 = f"/manual/{TAYLOR}/chapter-14"
CH28 = f"/manual/{NELSON}/28-becoming-peacemakers"


def build(db, *args):
    return run_script("build_teachings.py", "--db", db, "--core-db", need_core_db(), "--scripture-db",
                      need_full_db(), *args)


def fetched(tmp_path, world=None, name="teachings.db"):
    db = tmp_path / name
    code, out, _ = fetch_into(db, world or load_world())
    assert code == 0, out[-1500:]
    return db


def tables(db):
    return {t: q(db, f"SELECT * FROM {t} ORDER BY rowid") for t in TABLES}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    db = fetched(tmp_path_factory.mktemp("built"))
    code, out = build(db)
    assert code == 0, out[-3000:]
    return db, out


def test_role_and_decision_names_match_the_parser():
    import build_teachings
    from extractors import teachings_content
    assert (build_teachings.PROSE, build_teachings.SKIP) == (teachings_content.PROSE, teachings_content.SKIP)


def test_books_and_pages_in_walk_order(built):
    db, out = built
    assert "every page checked" in out
    books = q(db, "SELECT book_id, slug, president, title, link FROM book ORDER BY book_id")
    assert [b[1] for b in books] == list(BOOKS)
    assert books[2][2:] == ("John Taylor", "Teachings of Presidents of the Church: John Taylor",
                            f"https://www.churchofjesuschrist.org/study/manual/{TAYLOR}?lang=eng")
    # Monson's and Nelson's title pages carry the series as a title number, not a series-title line
    assert books[15][3] == "Teachings of Presidents of the Church: Thomas S. Monson"
    pages = q(db, "SELECT p.seq, p.slug, p.kind, p.chapter_number, p.title FROM page p JOIN book b USING (book_id) "
                  "WHERE b.slug = ? ORDER BY p.seq", (TAYLOR,))
    assert pages == [(1, "title-page", "title-page", None, "John Taylor"),
                     (2, "introduction", "introduction", None, "Introduction"),
                     (3, "chapter-14", "chapter", 14, "The Responsibilities and Order of the Priesthood"),
                     (4, "list-of-paintings", "list-of-visuals", None, "List of Paintings")]
    assert q1(db, "SELECT COUNT(*) FROM page") == len(BOOKS) + 3 + 1


def test_a_chapter_blocks_notes_and_paragraph_numbers(built):
    from extractors import rsc
    from extractors.teachings_content import embed_units, parse_page
    from tests.teachings_world import _recorded
    db, _ = built
    page = parse_page(rsc.page(_recorded(CH14)))
    rows = q(db, "SELECT k.seq, k.data_aid, k.decision, k.text, k.para, k.link FROM block k JOIN page p USING "
                 "(page_id) WHERE p.uri = ? ORDER BY k.seq", (CH14,))
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [(b.seq, b.data_aid, b.decision, b.text) for b in page.blocks]
    intro = next(r for r in rows if r[1] == "128273935")       # the opening quote: the page's first ¶
    assert intro[4] == 1 and intro[5].endswith(f"{CH14}?lang=eng#intro1")
    assert all(r[4] is None for r in rows[:4]), "citation lines, title number and title have no ¶ number"
    notes = q(db, "SELECT n.key, n.marker, k.data_aid, n.text FROM note n JOIN block k USING (block_id) "
                  "JOIN page p ON p.page_id = n.page_id WHERE p.uri = ? ORDER BY n.seq", (CH14,))
    assert len(notes) == 15 and notes[0] == ("note1", "1.", "128273935",
                                             "The Gospel Kingdom, sel. G. Homer Durham (1943), 159.")
    units = q(db, "SELECT u.unit_key, u.para, u.text, u.embed_text FROM embed_unit u JOIN page p USING (page_id) "
                  "WHERE p.uri = ? ORDER BY u.unit_id", (CH14,))
    assert [(u[0], u[2]) for u in units] == [(f"{TAYLOR}/chapter-14/{aid}", text)
                                            for aid, _, text in embed_units(page.blocks)]
    sub = next(u for u in units if "\n" in u[3] and u[3].count("\n") >= 2)
    assert sub[3].startswith("John Taylor: The Responsibilities and Order of the Priesthood\n")
    assert sub[3].endswith("\n" + sub[2])


def test_skipped_media_text_is_kept_flagged(built):
    db, _ = built
    skipped = q(db, "SELECT k.container, k.text, k.para FROM block k JOIN page p USING (page_id) WHERE p.uri = ? "
                    "AND k.decision = 'skip'", (CH28,))
    assert skipped and {c for c, _, _ in skipped} <= {"fig:video", "fig:image", ""} and all(t for _, t, _ in skipped)
    assert all(p is None for _, _, p in skipped)
    assert not q(db, "SELECT 1 FROM unit_block u JOIN block k USING (block_id) WHERE k.decision != 'embed'")


def test_sources_and_talks(built):
    db, _ = built
    # Nelson chapter 28: footnotes link the general conference talks they cite (rule 1)
    rows = q(db, "SELECT s.via, s.method, t.title, t.speaker, t.uri FROM block_source s JOIN talk t USING (talk_id) "
                 "JOIN block k USING (block_id) JOIN page p USING (page_id) WHERE p.uri = ?", (CH28,))
    assert rows and {r[3] for r in rows} == {"Russell M. Nelson"} and all("gc_link" in r[1] for r in rows)
    assert all(r[4].startswith("/general-conference/") for r in rows)
    assert {r[0] for r in rows} == {"note", "next_note"}
    # every talk a note or block names is copied, and only those
    named = {r[0] for r in q(db, "SELECT source_talk_id FROM note WHERE source_talk_id IS NOT NULL UNION "
                                 "SELECT talk_id FROM block_source")}
    assert named == {r[0] for r in q(db, "SELECT talk_id FROM talk")}
    assert q1(db, "SELECT COUNT(*) FROM block_source s JOIN block k USING (block_id) JOIN page p USING (page_id) "
                  "WHERE p.uri = ?", (CH14,)) == 0, "John Taylor has no conference talk in core"


def test_scripture_links(built):
    db, _ = built
    rows = q(db, "SELECT k.data_aid, s.note_id IS NOT NULL, s.reference, s.book, s.chapter, s.verse_start, "
                 "s.verse_end, s.unresolved FROM block_scripture s JOIN block k USING (block_id) "
                 "JOIN page p USING (page_id) WHERE p.uri = ? ORDER BY s.block_id, s.seq", (CH14,))
    assert (0, "D&C 107:22–24", "D&C", 107, 22, 24, None) in [r[1:] for r in rows]
    assert all((r[2] is None) == (r[7] is not None) for r in rows), "a row is resolved or has a reason"
    # the link text as the page shows it, beside the reference it resolves to
    texts = q(db, "SELECT s.link_text, s.reference FROM block_scripture s JOIN block k USING (block_id) "
                  "JOIN page p USING (page_id) WHERE p.uri = ? AND s.reference = 'D&C 107:22–24'", (CH14,))
    assert texts and all(t == "D&C 107:22–24" for t, _ in texts), texts


def test_rebuild_is_identical(built, tmp_path):
    db, _ = built
    before, meta = tables(db), dict(q(db, "SELECT key, value FROM build_meta"))
    copy = tmp_path / "again.db"
    sqlite3.connect(db).backup(conn := sqlite3.connect(copy))
    conn.close()
    code, out = build(copy)
    assert code == 0, out[-1500:]
    assert tables(copy) == before
    again = dict(q(copy, "SELECT key, value FROM build_meta"))
    assert again["build_id"] == meta["build_id"] == build_id_of(sqlite3.connect(copy))
    assert set(again) == {"build_id", "built_at", "core_db", "scripture_build_id"}


def test_a_failing_build_lists_every_problem_and_keeps_the_last_build(tmp_path):
    world = load_world()
    world.mangle[CH14] = lambda text: _body(text, '<div class="body-block">', '<div class="sidebar">')
    world.mangle[CH28] = lambda text: _body(text, ">Related Talks<", ">More Talks<")
    db = fetched(tmp_path, world)
    code, out = build(db)
    assert code == 1
    assert "2 problem(s)" in out and "chapter-14: unknown container div.sidebar" in out, out[-1500:]
    assert "unknown h2 heading 'More Talks'" in out
    assert not q(db, "SELECT name FROM sqlite_master WHERE name = 'block'"), "nothing may be built"

    good = fetched(tmp_path, name="good.db")
    assert build(good)[0] == 0
    before = tables(good)
    code, out, _ = fetch_into(good, world, "--refresh")       # the broken pages become the stored latest
    assert code == 0, out[-1500:]
    assert build(good)[0] == 1 and tables(good) == before


def test_a_page_missing_from_the_walk_fails_naming_it(tmp_path):
    db = fetched(tmp_path)
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM raw_response WHERE identifier = ?", (CH14,))
    conn.commit()
    conn.close()
    code, out = build(db)
    assert code == 1 and f"{CH14} is not stored (nextUri of /manual/{TAYLOR}/introduction)" in out, out[-1500:]


def test_release_prepare_takes_the_build(built, tmp_path):
    db, _ = built
    meta = tr.build_meta(db)
    assert tr.build_id_of(sqlite3.connect(db)) == meta["build_id"]
    with ReleaseServer(tr.ASSET, []) as s:
        assert tr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", s.urls[-1]]) == 0
    folder = tmp_path / "out" / tr.KIND.tag_of(meta)
    assert sorted(p.name for p in folder.iterdir()) == ["NOTES.md", "SHA256SUMS", "teachings.db.gz"]


def _body(text, old, new):
    from extractors import rsc
    table = rsc.rows(text)
    _, obj = rsc.locate(table, rsc.PAGE_KEYS)
    rid = obj["body"][1:]
    assert old in table[rid][1]
    table[rid] = ("T", table[rid][1].replace(old, new, 1))
    return rsc.stream(table)


# The Joseph Smith Translation links of the real pages, read from the real teachings.db's raw layer (the stored
# pages, whatever its built tables) and resolved as the build does (build_teachings.scripture_links); each expected
# reference is the JST verses the link's text names, each in scripture.db's jst_verse.
JST_PAGES = {
    "teachings-joseph-smith/chapter-6": [("Joseph Smith Translation, Matthew 3:43–46", "JST Matt. 3:43–46")],
    "teachings-joseph-smith/chapter-8": [("Joseph Smith Translation, Hebrews 7:3", "JST Heb. 7:3")],
    "teachings-joseph-smith/chapter-47": [("Joseph Smith Translation of the Bible, Genesis 50:24–36",
                                           "JST Gen. 50:24–36")],
    # plain Bible links the text right before calls the Joseph Smith Translation ("[Joseph Smith Translation, <a>")
    "teachings-of-presidents-of-the-church-joseph-fielding-smith/chapter-25-the-birth-of-jesus-christ-good-tidings-"
    "of-great-joy": [("Matthew 3:24–26", "JST Matt. 3:24–26")],
    "teachings-of-presidents-of-the-church-lorenzo-snow/chapter-8-search-me-o-god-and-know-my-heart": [
        ("Exodus 32:12", "JST Ex. 32:12")],
    "teachings-of-presidents-of-the-church-joseph-fielding-smith/chapter-12-the-oath-and-covenant-of-the-priesthood": [
        ("Hebrews 7:3", "JST Heb. 7:3")],
}


def test_jst_links_of_the_stored_pages(scripture_copy):
    from build_teachings import scripture_links
    from config.teachings_books import LANG
    from extractors import rsc
    from extractors.teachings_content import check_page
    from tests.test_teachings_store import FULL_TEACHINGS_DB
    from utils.scripture_links import Scriptures
    path = need_real_db(FULL_TEACHINGS_DB, "teachings db (SCI_TEST_TEACHINGS_DB)")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    with Scriptures(str(scripture_copy)) as scriptures:
        for slug, expected in JST_PAGES.items():
            row = conn.execute("SELECT json FROM raw_latest WHERE endpoint = 'page' AND lang = ? AND identifier = ?",
                               (LANG, f"/manual/{slug}")).fetchone()
            assert row, f"/manual/{slug} is not stored"
            page, problems = check_page(rsc.page(row[0]))
            assert page is not None and not problems, problems
            jst = [(text, ref.get("reference") or ref.get("unresolved")) for _, _, _, href, text, ref
                   in scripture_links(page, scriptures) if "/jst/" in href or ref.get("book", "").startswith("JST ")]
            assert jst == expected, slug
    conn.close()
