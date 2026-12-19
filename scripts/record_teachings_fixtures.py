#!/usr/bin/env python3
"""Re-record the teachings tests' fixtures: the pages from the live Church study site or a fetched teachings.db, and
small extracts of core.<N>.db and scripture.db, so the tests need none of those databases.

manifest.json in --dir names, for each book, the pages of the test world (page names under /manual/<slug>/, in the
book's order). This saves the collection page, every book's table of contents and each manifest page, one file per
study URI (<dir>/<uri>.rsc), each cut to the rows extractors/rsc.py reads: the row holding the page object (or the
collection's sections) and every row it refers to, as the site sent them. It does not check them beyond that: run
the teachings tests afterwards and review the diff.

  --dir PATH            where to write (default tests/fixtures/teachings)
  --db PATH             take the responses from this teachings.db's raw layer instead (no requests)
  --core-db PATH        also write <dir>/core.json: of the conferences manifest.json names, the talks of the books'
                        presidents and the talks beside them, and the talks the pages link (facts about talks, no text)
  --scripture-db PATH   also write <dir>/scripture.json: every book, how many verses each chapter has (the Joseph Smith
                        Translation's too) and the pages that are neither chapters nor a book's contents (no text)

Exits non-zero, naming the URI, when a request fails or a response holds no page or collection object.
"""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.teachings_books import BOOKS, COLLECTION_URI, LANG  # noqa: E402
from db.teachings_sources import PRESIDENT_SPEAKER  # noqa: E402
from extractors import rsc  # noqa: E402
from utils import church_api  # noqa: E402

FIXTURE_DIR = ROOT / "tests" / "fixtures" / "teachings"


class RecordError(Exception):
    pass


def cut(text: str, keys) -> str:
    """`text` with only the row holding an object with `keys` and the rows that object refers to."""
    table = rsc.rows(text)
    rid, obj = rsc.locate(table, keys)
    if rid is None:
        raise RecordError(f"no row holds {', '.join(keys)}")
    keep = {rid} | rsc.references(obj, table)
    return rsc.stream({k: v for k, v in table.items() if k in keep})


def source(db):
    if db:
        conn = read_only(db)

        def stored(uri):
            row = conn.execute("SELECT json FROM raw_latest WHERE identifier = ? AND lang = ?", (uri, LANG)).fetchone()
            if not row:
                raise RecordError(f"{uri}: not in {db}")
            return row[0]
        return stored
    session = church_api.fresh_session()

    def live(uri):
        resp = church_api.get_page_data(session, uri, LANG)
        if resp.status_code != 200:
            raise RecordError(f"{uri}: HTTP {resp.status_code}")
        return resp.content.decode("utf-8")
    return live


def rows_of(conn, sql: str, params=()) -> dict:
    cur = conn.execute(sql, params)
    return {"columns": [c[0] for c in cur.description], "rows": [list(r) for r in cur]}


def core_extract(conn, conferences: list, pages: str) -> dict:
    """The rows of core.<N>.db the footnote rules read (db/teachings_sources.py TalkIndex). In each conference: the
    talks of the books' presidents, the talk before and after each by page, and the last talk (whose end page rule 5
    asks about); of every president at least one talk; the talks `pages` link."""
    conn.execute("CREATE TEMP TABLE president (SpeakerID)")
    for given, last in filter(None, PRESIDENT_SPEAKER.values()):
        conn.execute("INSERT INTO president SELECT ID FROM speaker WHERE GivenNames = ? AND LastNames = ?", (given, last))
    keep = {r[0] for r in conn.execute("SELECT MIN(t.ID) FROM talk t JOIN president USING (SpeakerID) "
                                       "WHERE t.Corpus IN ('E', 'G') GROUP BY SpeakerID")}
    presidents = {r[0] for r in conn.execute("SELECT SpeakerID FROM president")}
    links = set(re.findall(r"/general-conference/\d{4}/\d{2}/[a-z0-9-]+", pages))
    keep |= {t for t, uri in conn.execute("SELECT talk_id, uri_gc FROM talk_metadata") if uri in links}
    for name in conferences:
        kind, _, when = name.rpartition(" ") if name.startswith("issue") else name.partition("Report ")
        where = ("c.Publication != 'Conference Report' AND substr(c.IssueDate, 1, 7) = ?" if kind == "issue"
                 else "c.Publication = 'Conference Report' AND c.Year || ' ' || c.Annual = ?")
        talks = conn.execute(f"SELECT ct.TalkID, t.SpeakerID FROM conference_talk ct JOIN talk t ON t.ID = ct.TalkID JOIN "
                             f"conf_session s ON s.ID = ct.SessionID JOIN conference c ON c.ID = s.ConferenceID WHERE "
                             f"{where} ORDER BY CAST(ct.StartPageNum AS INTEGER), ct.TalkID", (when,)).fetchall()
        if not talks:
            raise RecordError(f"no conference {name!r} in core.db")
        for i, (talk, speaker) in enumerate(talks):
            if speaker in presidents:
                keep |= {t for t, _ in talks[max(0, i - 1):i + 2]} | {talks[-1][0]}
    ids = f"({', '.join(map(str, sorted(keep)))})"
    sessions = f"SELECT SessionID FROM conference_talk WHERE TalkID IN {ids}"
    return {"talk": rows_of(conn, f"SELECT ID, Corpus, Title, Date, SpeakerID FROM talk WHERE ID IN {ids} ORDER BY ID"),
            "speaker": rows_of(conn, f"SELECT ID, GivenNames, LastNames FROM speaker WHERE ID IN (SELECT SpeakerID FROM "
                                     f"talk WHERE ID IN {ids}) ORDER BY ID"),
            "talk_metadata": rows_of(conn, f"SELECT talk_id, uri_gc FROM talk_metadata WHERE talk_id IN {ids} ORDER BY 1"),
            "conference_talk": rows_of(conn, "SELECT TalkID, SessionID, StartPageNum, EndPageNum FROM conference_talk "
                                             f"WHERE TalkID IN {ids} ORDER BY TalkID"),
            "conf_session": rows_of(conn, f"SELECT ID, ConferenceID FROM conf_session WHERE ID IN ({sessions}) ORDER BY 1"),
            "conference": rows_of(conn, "SELECT ID, Year, Annual, IssueDate, Publication FROM conference WHERE ID IN "
                                        f"(SELECT ConferenceID FROM conf_session WHERE ID IN ({sessions})) ORDER BY 1")}


def scripture_extract(conn) -> dict:
    def counts(sql):
        out = {}
        for uri, chapter, n in conn.execute(sql):
            out.setdefault(uri, {})[chapter] = n
        return out
    return {"volume": rows_of(conn, "SELECT * FROM volume ORDER BY 1"), "book": rows_of(conn, "SELECT * FROM book ORDER BY 1"),
            "page": rows_of(conn, "SELECT uri, book_id, kind, title, sort FROM page WHERE kind IN ('front_matter', "
                                  "'volume_toc') ORDER BY page_id"),
            "verses": counts("SELECT b.uri, c.number, COUNT(v.verse_id) FROM chapter c JOIN book b USING (book_id) "
                             "LEFT JOIN verse v USING (chapter_id) WHERE c.number IS NOT NULL GROUP BY c.chapter_id "
                             "ORDER BY c.chapter_id"),
            "jst_verses": counts("SELECT b.uri, j.chapter, COUNT(*) FROM jst_verse j JOIN book b USING (book_id) "
                                 "GROUP BY j.book_id, j.chapter ORDER BY j.book_id, j.chapter")}


def write_json(path: Path, tables: dict) -> None:
    """One row a line, so a re-recording shows as a readable diff."""
    def lines(v):
        if "rows" not in v:
            return json.dumps(v, ensure_ascii=False)
        rows = ",\n  ".join(json.dumps(r, ensure_ascii=False) for r in v["rows"])
        return f'{{"columns": {json.dumps(v["columns"])}, "rows": [\n  {rows}]}}'
    path.write_text("{" + ",\n".join(f'"{k}": {lines(v)}' for k, v in tables.items()) + "}\n", encoding="utf-8")


def read_only(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=FIXTURE_DIR, help="where to write (default tests/fixtures/teachings)")
    ap.add_argument("--db", help="a teachings.db to take the responses from (no requests)")
    ap.add_argument("--core-db", help="also write core.json from this core.<N>.db")
    ap.add_argument("--scripture-db", help="also write scripture.json from this built scripture.db")
    args = ap.parse_args(argv)
    manifest = json.loads((args.dir / "manifest.json").read_text())
    get = source(args.db)
    wanted = [(COLLECTION_URI, ("sections",))]
    for slug in BOOKS:
        wanted.append((f"/manual/{slug}", rsc.PAGE_KEYS))
        wanted += [(f"/manual/{slug}/{name}", rsc.PAGE_KEYS) for name in manifest["books"].get(slug, [])]
    pages = []
    try:
        for uri, keys in wanted:
            try:
                text = cut(get(uri), keys)
            except (RecordError, rsc.RscError) as e:
                raise RecordError(f"{uri}: {e}")
            path = args.dir / (uri.lstrip("/") + ".rsc")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
            pages.append(text)
            print(f"{path.relative_to(args.dir)}: {len(text.encode('utf-8'))} bytes")
        if args.core_db:
            write_json(args.dir / "core.json",
                       core_extract(read_only(args.core_db), manifest["conferences"], "".join(pages)))
        if args.scripture_db:
            write_json(args.dir / "scripture.json", scripture_extract(read_only(args.scripture_db)))
    except RecordError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
