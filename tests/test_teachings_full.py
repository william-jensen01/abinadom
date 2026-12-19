"""All 17 books, built again by the current code from the pages of SCI_TEST_TEACHINGS_DB (any fetched teachings.db; it
is copied, never written). The build does the checking: every page understood, no word lost, every scripture link as the
Church printed it, every book complete. Run it after changing the parser, the resolver or a build check; it takes about
a minute. Page facts are tested on recorded pages (test_teachings_build.py, test_teachings_tools.py).
"""
import os
import re
from pathlib import Path

import pytest

from server import search_teachings
from tests.scripture_world import need_core_db, need_full_db, need_real_db, q, q1
from tests.teachings_world import build, copy_db


@pytest.mark.skipif(not os.environ.get("SCI_TEST_TEACHINGS_DB"),
                    reason="SCI_TEST_TEACHINGS_DB=<a fetched teachings.db> not set: not proved that all 17 books build")
def test_the_17_books_build(tmp_path):
    source = need_real_db(Path(os.environ["SCI_TEST_TEACHINGS_DB"]), "teachings db (SCI_TEST_TEACHINGS_DB)")
    db = copy_db(source, tmp_path / "teachings.db")
    code, out = build(db, {"core": need_core_db(), "scripture": need_full_db()})
    assert code == 0, out[-3000:]
    assert (q1(db, "SELECT COUNT(*) FROM book"), q1(db, "SELECT COUNT(*) FROM page")) == (17, 580)   # on 2026-12-16
    links = re.search(r"links as printed: (\d+) links.* (\d+) unreadable", out)
    print(links.group(0))
    assert int(links.group(1)) > 7000 and int(links.group(2)) <= 5, links.group(0)
    assert "exception no longer needed" not in out, out
    # what search_teachings documents as its section and kind filters is what the searchable paragraphs have
    section, kind = re.search(r"\n\s+section: (.*?)\n\s+kind: (.*?)\n\s+chapter: ", search_teachings.__doc__,
                              re.S).groups()
    for column, documented in (("k.section_key", section), ("p.kind", kind)):
        found = {v for v, in q(db, f"SELECT DISTINCT {column} FROM embed_unit u JOIN block k USING (block_id) JOIN page p "
                                   "ON p.page_id = u.page_id")} - {None}
        assert found == set(re.findall(r'"([a-z-]+)"', documented)), column
    # each footnote's number is its marker; the text must not show it again
    notes = q(db, "SELECT marker, text FROM note")
    twice = [n for n in notes if re.match(rf"\s*{re.escape(n[0].rstrip('.'))}\b", n[1])]
    assert len(notes) > 9000 and not twice, twice[:5]
