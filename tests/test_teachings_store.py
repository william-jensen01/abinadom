"""db/teachings.py, the server's read-only teachings.db store.

First on a teachings.db fetched from the fake Church study site and built (tests/teachings_world.py, real core.55.db
and scripture.db); then on the real teachings.db: SCI_TEST_TEACHINGS_DB (a teachings.db fetched and built anywhere),
else the db dir's teachings.db. Teachings are optional: without SCI_TEST_TEACHINGS_DB a missing teachings.db skips the
real-data tests; with it, a missing or unbuilt one fails them. Facts are the site's on 2026-12-16.
"""
import os
import re
import sqlite3
import sys
from pathlib import Path

import pytest

from db import DB_DIR
from tests.scripture_world import need_core_db, need_full_db, need_real_db, run_script
from tests.teachings_world import TAYLOR, fetch_into, load_world

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

FULL_TEACHINGS_DB = Path(os.environ.get("SCI_TEST_TEACHINGS_DB") or Path(DB_DIR) / "teachings.db")
BENSON = "teachings-of-presidents-of-the-church-ezra-taft-benson"


def store_of(path):
    from db.teachings import TeachingsStore, open_teachings_db
    database = open_teachings_db(str(path))
    assert database is not None, f"{path} is not a built teachings.db (scripts/build_teachings.py)"
    return TeachingsStore(database)


# ---------------------------------------------------------------------------
# On the fixture world
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def small(tmp_path_factory):
    db = tmp_path_factory.mktemp("small") / "teachings.db"
    code, out, _ = fetch_into(db, load_world())
    assert code == 0, out[-1500:]
    code, out = run_script("build_teachings.py", "--db", db, "--core-db", need_core_db(), "--scripture-db",
                           need_full_db())
    assert code == 0, out[-3000:]
    return store_of(db)


def test_missing_or_unbuilt_db_is_none(tmp_path):
    from db.teachings import open_teachings_db
    from utils import raw_store
    assert open_teachings_db(str(tmp_path / "nothing.db")) is None
    raw_store.connect(str(tmp_path / "raw.db")).close()
    assert open_teachings_db(str(tmp_path / "raw.db")) is None, "a fetched, never built teachings.db is not usable"


@pytest.mark.parametrize("name", ["John Taylor", "john taylor", "Taylor", "teachings-john-taylor", "john-taylor",
                                  "Teachings of Presidents of the Church: John Taylor", "Teachings of John Taylor"])
def test_resolve_book(small, name):
    assert small.resolve_book(name) == TAYLOR


def test_resolve_book_never_guesses(small):
    assert small.resolve_book("Smith") is None, "three presidents are named Smith"
    assert small.resolve_book("Joseph F Smith") == "teachings-joseph-f-smith"
    assert small.resolve_book("joseph smith") == "teachings-joseph-smith"
    assert "Unknown Teachings book 'Nobody'" in small.chapter("Nobody", chapter=1)


def test_chapter_in_order_with_paragraph_numbers_headings_and_notes(small):
    c = small.chapter("John Taylor", chapter=14)
    assert (c["book"], c["page"], c["chapter"], c["title"]) == (
        TAYLOR, "chapter-14", 14, "The Responsibilities and Order of the Priesthood")
    assert c["link"] == f"https://www.churchofjesuschrist.org/study/manual/{TAYLOR}/chapter-14?lang=eng"
    assert c["previous"]["page"] == "introduction" and c["next"]["page"] == "list-of-paintings"
    paras = [b["para"] for b in c["blocks"] if "para" in b]
    assert paras == sorted(set(paras)) == list(range(1, len(paras) + 1)), "¶ numbers run 1..n in order"
    intro = c["blocks"][4]
    assert (intro["para"], intro["element"], intro["notes"]) == (1, "p.intro", ["1"])
    assert intro["link"].endswith("#intro1")
    h3 = [b for b in c["blocks"] if b.get("element") == "h3"]
    assert h3 and all(b["role"] == "heading" and "para" not in b and b["subsection"] for b in h3)
    # defaults left out: role prose, element p, decision embed; section and subsection where they change
    prose = [b for b in c["blocks"] if "role" not in b]
    assert prose and all(b.get("decision", "embed") in ("embed", "store") for b in prose)
    context, teaching = {}, []
    for b in c["blocks"]:
        context.update({k: b[k] for k in ("section", "subsection") if k in b})
        if "role" not in b and context.get("section") == "Teachings of John Taylor":
            teaching.append((b, dict(context)))
    assert teaching and all(ctx["subsection"] for _, ctx in teaching)
    assert sum("section" in b for b, _ in teaching) == 0, "the h2 and h3 headings carry them, not each paragraph"
    assert len(c["footnotes"]) == 15 and c["footnotes"][0] == {
        "marker": "1", "text": "The Gospel Kingdom, sel. G. Homer Durham (1943), 159."}
    assert c["talks"] == {}
    assert small.chapter("John Taylor", page="chapter-14") == c
    assert small.chapter("John Taylor", page="The Responsibilities and Order of the Priesthood") == c


def number_first(f: dict) -> bool:
    """The footnote's text opens with its own marker number ("1. Ezra ..." under marker "1"): it would show twice."""
    return re.match(rf"\s*{re.escape(f['marker'])}\b", f["text"]) is not None


def test_footnotes_have_their_number_once(small):
    # the page's footnote {"marker": "1.", "text": "<p ...>The Gospel Kingdom, ...</p>"}: the number is the marker
    notes = small.chapter("John Taylor", chapter=14)["footnotes"]
    assert [f["marker"] for f in notes] == [str(i) for i in range(1, 16)]
    assert not [f for f in notes if number_first(f)]


def test_chapter_asks(small):
    assert "either a chapter number or a page" in small.chapter("Taylor")
    assert "No chapter 99" in small.chapter("Taylor", chapter=99)
    assert small.contents("Taylor")["pages"][2] == {"page": "chapter-14", "kind": "chapter", "chapter": 14,
                                                     "title": "The Responsibilities and Order of the Priesthood"}


def test_media_only_on_request(small):
    nelson = "Russell M. Nelson"
    plain, media = small.chapter(nelson, chapter=28), small.chapter(nelson, chapter=28, include_media=True)
    assert all(b.get("decision") != "skip" for b in plain["blocks"])
    skipped = [b for b in media["blocks"] if b.get("decision") == "skip"]
    assert skipped and len(media["blocks"]) == len(plain["blocks"]) + len(skipped)


def test_sources_carry_the_talk(small):
    c = small.chapter("Russell M. Nelson", chapter=28)
    sourced = [b for b in c["blocks"] if "source" in b]
    assert sourced and {b["source"]["via"] for b in sourced} == {"note", "next_note"}
    for b in sourced:
        assert b["source"]["talk_id"].startswith("talk_"), "get_talk's talk_id form"
        t = c["talks"][b["source"]["talk_id"]]
        assert t["speaker"] == "Russell M. Nelson" and t["link"].startswith(
            "https://www.churchofjesuschrist.org/study/general-conference/")


def test_verse_passages(small):
    hits = small.verse_passages("D&C", 107, 22, 24)
    taylor = [h for h in hits if h["book"] == TAYLOR and h["page"] == "chapter-14"]
    assert taylor and taylor[0]["refs"] == ["D&C 107:22–24"] and taylor[0]["chapter"] == 14
    assert "D&C 107:22–24" in taylor[0]["text"] and "via_note" not in taylor[0]
    assert small.verse_passages("D&C", 107, 23, 23)[0]["refs"] == ["D&C 107:23"], "the overlap with the verses read"
    assert not [h for h in small.verse_passages("D&C", 107, 90, 91) if h["link"] == taylor[0]["link"]], \
        "a link to verses 22–24 does not list the passage for verses 90–91"


# ---------------------------------------------------------------------------
# On the real teachings.db
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def full():
    if not os.environ.get("SCI_TEST_TEACHINGS_DB") and not FULL_TEACHINGS_DB.exists():
        pytest.skip(f"no teachings.db at {FULL_TEACHINGS_DB} (SCI_TEST_TEACHINGS_DB=<a built teachings.db> to use one)")
    return store_of(need_real_db(FULL_TEACHINGS_DB, "teachings db (SCI_TEST_TEACHINGS_DB)"))


def test_full_build_id_is_its_tables(full):
    from build_teachings import build_id_of
    conn = sqlite3.connect(f"file:{FULL_TEACHINGS_DB}?mode=ro", uri=True)
    assert build_id_of(conn) == dict(conn.execute("SELECT key, value FROM build_meta"))["build_id"]


def test_full_books(full):
    books = full.books()
    assert len(books) == 17 and sum(b["pages"] for b in books) == 580
    assert [(b["president"], b["chapters"]) for b in books[:3]] == [("Joseph Smith", 47), ("Brigham Young", 48),
                                                                  ("John Taylor", 24)]
    assert books[-1]["title"] == "Teachings of Presidents of the Church: Russell M. Nelson"


def test_full_every_chapter_reads_in_order(full):
    for b in full.books():
        pages = full.contents(b["book"])["pages"]
        assert pages[0]["kind"] == "title-page"
        chapters = [p["chapter"] for p in pages if p["kind"] == "chapter"]
        assert chapters == list(range(1, b["chapters"] + 1)), b["book"]


def test_full_footnotes_have_their_number_once(full):
    nelson = full.chapter("Russell M. Nelson", chapter=15)["footnotes"]
    assert nelson[0] == {"marker": "1", "text": "Ezra Taft Benson, in Sheri Dew, Insights from a Prophet’s Life: "
                                                "Russell M. Nelson (2019), 174."}
    assert nelson[3]["marker"] == "4" and nelson[3]["text"].startswith("“Sweet Power of Prayer,”")
    notes = [f for b in full.books() for p in full.contents(b["book"])["pages"]
             for f in full.chapter(b["book"], page=p["page"])["footnotes"]]
    assert len(notes) == 9334 and not [f for f in notes if number_first(f)]


def test_full_rule_5_source(full):
    c = full.chapter("Ezra Taft Benson", page="chapter-8-the-power-of-the-word")
    sourced = {b["source"]["talk_id"]: b["source"]["method"] for b in c["blocks"] if "source" in b}
    assert sourced.get("talk_4274") in ("title_match", "repeat_title")
    assert c["talks"]["talk_4274"] == {"title": "The Power of the Word", "date": "1986-04-04", "speaker": "Ezra Taft Benson",
                                "link": "https://www.churchofjesuschrist.org/study/general-conference/1986/04/"
                                        "the-power-of-the-word?lang=eng"}


def test_full_repeated_data_aid_is_two_paragraphs(full):
    # fact: Nelson chapter 27 has two paragraphs with data-aid 173725740
    c = full.chapter("Russell M. Nelson", chapter=27)
    twins = [b for b in c["blocks"] if b["link"].endswith(("#p_dGGcr", "#p_xRF2H"))]
    assert [b["text"][:32] for b in twins] == ["President Nelson has proclaimed:", "“Family love is wonderful. Nothi"]
    assert twins[1]["para"] == twins[0]["para"] + 1


def test_full_verse_passages(full):
    hits = full.verse_passages("Moro.", 10, 4, 5)
    taylor = next(h for h in hits if h["book"] == TAYLOR and h["page"] == "chapter-23")
    assert taylor["refs"] == ["Moro. 10:4–5"] and taylor["section"] == "Suggestions for Study and Discussion"
    for h in hits:
        assert h["refs"] and h["link"].startswith("https://www.churchofjesuschrist.org/study/manual/")
    assert any(h.get("via_note") for h in full.verse_passages("Moses", 1, 39, 39)), \
        "a footnote's scripture link lists its paragraph"
