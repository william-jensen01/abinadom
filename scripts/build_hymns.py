#!/usr/bin/env python3
"""Build the hymn records and the hymn-verse links of hymns.db from its raw layer.

  --db PATH             the hymns.db to build in place (default $SCI_DB_DIR/hymns.db, else db/hymns.db)
  --scripture-db PATH   the built scripture.db the links are resolved against (default $SCI_DB_DIR/scripture.db)

One record per (book, number) each book's stored songBookData lists, from its songsFilteredList entry (number,
section, tags) and its song record (title, stanzas, notes, credits, tune, media, scripture links). Fails, naming
them, when a listed song has no listing entry or no song record, so a build never leaves a listed song out.
Otherwise drops and recreates the normalized tables in ONE transaction; the raw layer is never touched.

Scripture links (`/scriptures/<volume>/<book>/<chapter>[?id=p1-p3,p7]`) become references in get_verse's form: each
verse range of the id list, a parenthesised part being context only (`p21(p14-p30)` is verse 21); no id list is the
whole chapter, and a chapter range (`gen/6-8`) each of its chapters. A link whose book, chapter or verses are not in
scripture.db is kept with the reason. `build_meta.build_id` is a sha256 over the normalized tables' content.
"""
import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config.hymn_books import ARRANGEMENT_BOOK, ARRANGEMENT_SUFFIXES, BOOKS, LANG  # noqa: E402
from db import HYMNS_DB_PATH, SCRIPTURE_DB_PATH  # noqa: E402

SCHEMA = os.path.join(ROOT, "db", "hymns_schema.sql")
MARKER = "-- ==== normalized layer ===="
TABLES = ["hymn", "hymn_link"]   # hashed into build_id, in this order
SAMPLE = 10
LINK = re.compile(r"^/scriptures/(?P<book>[a-z0-9-]+/[a-z0-9/-]+?)/(?P<ch>\d+)(?:-(?P<ch_end>\d+))?"
                  r"(?:\?id=(?P<ids>[^#]*))?(?:#.*)?$")
ID_RANGE = re.compile(r"^p(\d+)(?:-p(\d+))?$")


class BuildError(Exception):
    pass


# ---------------------------------------------------------------------------
# HTML to plain text
# ---------------------------------------------------------------------------

def plain(fragment: str) -> str:
    """Text of an HTML fragment: tags dropped (<br> as a space), entities decoded, whitespace runs as one space."""
    s = re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", " ", fragment or ""))
    return " ".join(html.unescape(s).split())


def paragraphs(body: str) -> list[str]:
    """The plain text of each <p> of an HTML body, in order, empty ones dropped."""
    return [t for t in (plain(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", body or "", re.S)) if t]


def note_text(body: str) -> str:
    """An Instructions entry as plain text, one line per <p> and per <br> inside it."""
    paras = re.findall(r"<p\b[^>]*>(.*?)</p>", body or "", re.S)
    return "\n".join(t for p in paras for t in (plain(x) for x in re.split(r"<br\s*/?>", p)) if t)


# ---------------------------------------------------------------------------
# Scripture links
# ---------------------------------------------------------------------------

def format_reference(cite: str, chapter: int, first=None, last=None) -> str:
    """get_verse's reference form: "Isa. 60", "Isa. 60:1", "Isa. 60:1–3"."""
    if first is None:
        return f"{cite} {chapter}"
    return f"{cite} {chapter}:{first}" if last in (None, first) else f"{cite} {chapter}:{first}–{last}"


class Scriptures:
    """Book, chapter and verse lookups in a built scripture.db (read-only)."""

    def __init__(self, path: str):
        if not os.path.isfile(path):
            raise BuildError(f"scripture.db not found at {path} (--scripture-db); hymn links are resolved against it")
        self.conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            self.books = {uri: (book_id, cite) for book_id, uri, cite in
                          self.conn.execute("SELECT book_id, uri, cite_abbr FROM book")}
            self.build_id = (self.conn.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
                             or (None,))[0]
        except sqlite3.DatabaseError as e:
            self.conn.close()
            raise BuildError(f"{path} is not a built scripture.db: {e}")
        self._verses = {}

    def close(self) -> None:
        self.conn.close()

    def last_verse(self, book_id: int, chapter: int):
        """The chapter's last verse number, 0 for a chapter without verses, None when there is no such chapter."""
        key = (book_id, chapter)
        if key not in self._verses:
            row = self.conn.execute("SELECT c.chapter_id, MAX(v.verse) FROM chapter c LEFT JOIN verse v USING "
                                    "(chapter_id) WHERE c.book_id = ? AND c.number = ? GROUP BY c.chapter_id",
                                    key).fetchone()
            self._verses[key] = None if row is None else (row[1] or 0)
        return self._verses[key]

    def resolve(self, url: str) -> list[dict]:
        """The references a link names: [{reference, book, chapter, verse_start, verse_end}] or, for a whole
        chapter, [{reference, book, chapter, whole_chapter: True}]; an item that cannot be resolved is
        {unresolved: reason}."""
        m = LINK.match(url or "")
        if not m:
            return [{"unresolved": "not a scripture chapter link (/scriptures/<volume>/<book>/<chapter>)"}]
        book = self.books.get(f"/scriptures/{m.group('book')}")
        if book is None:
            return [{"unresolved": f"book /scriptures/{m.group('book')} is not in scripture.db"}]
        book_id, cite = book
        first = int(m.group("ch"))
        last = int(m.group("ch_end")) if m.group("ch_end") else first
        ids = m.group("ids")
        if last < first or (last != first and ids is not None):
            return [{"unresolved": f"cannot read the chapter range {first}-{last}"
                                   + (" with verses" if ids is not None else "")}]
        if ids is None:
            return [self._chapter(book_id, cite, c) for c in range(first, last + 1)]
        top = self.last_verse(book_id, first)
        if top is None:
            return [{"unresolved": f"{format_reference(cite, first)} is not in scripture.db"}]
        out = []
        for part in re.sub(r"\([^)]*\)", "", ids).split(","):
            r = ID_RANGE.match(part.strip())
            if not r:
                out.append({"unresolved": f"cannot read the verse list {ids!r}"})
                continue
            a, b = int(r.group(1)), int(r.group(2) or r.group(1))
            if not 1 <= a <= b <= top:
                out.append({"unresolved": f"verses {a}–{b} are not all in {format_reference(cite, first)} "
                                          f"({top} verses in scripture.db)"})
                continue
            out.append({"reference": format_reference(cite, first, a, b), "book": cite, "chapter": first,
                        "verse_start": a, "verse_end": b})
        return out

    def _chapter(self, book_id: int, cite: str, chapter: int) -> dict:
        if self.last_verse(book_id, chapter) is None:
            return {"unresolved": f"{format_reference(cite, chapter)} is not in scripture.db"}
        return {"reference": format_reference(cite, chapter), "book": cite, "chapter": chapter, "whole_chapter": True}


# ---------------------------------------------------------------------------
# Reading the raw layer
# ---------------------------------------------------------------------------

def read_raw(conn):
    """{book: [(slug, number)]}, {book: {(slug, number): listing entry}}, {slug: song record}; raises BuildError
    when a book's lists are not stored, or a listed song has no listing entry or no song record."""
    def latest(endpoint, identifier):
        row = conn.execute("SELECT json FROM raw_latest WHERE endpoint = ? AND identifier = ? AND lang = ?",
                           (endpoint, identifier, LANG)).fetchone()
        return json.loads(row[0]) if row else None

    lists, listings, songs, problems = {}, {}, {}, []
    for book in BOOKS:
        data = latest("songBookData", book)
        if data is None:
            raise BuildError(f"no songBookData stored for {book}; run scripts/fetch_hymns.py first")
        lists[book] = [(s["slug"], s["songNumber"]) for s in data["data"][0]["songList"]]
        entries, total, offset = [], None, 0
        while total is None or offset < total:
            page = latest("songsFilteredList", book if offset == 0 else f"{book}@{offset}")
            if page is None:
                raise BuildError(f"songsFilteredList {book}: {offset} of {total} entries stored "
                                 f"(no page at offset {offset}); run scripts/fetch_hymns.py")
            total = page["total"] if total is None else total
            entries += page["data"]
            offset += len(page["data"])
            if not page["data"]:
                break
        listings[book] = {(e["slug"], e["songNumber"]): e for e in entries}
        problems += [f"{book} #{n} ({s}): no songsFilteredList entry" for s, n in lists[book]
                     if (s, n) not in listings[book]]
    for slug in dict.fromkeys(s for b in BOOKS for s, _ in lists[b]):
        record = latest("song", slug)
        if record is None:
            problems += [f"{b} #{n} ({s}): no stored song record" for b in BOOKS for s, n in lists[b] if s == slug]
        else:
            songs[slug] = record["data"]
    if problems:
        raise BuildError(f"{len(problems)} listed song(s) cannot be built (run scripts/fetch_hymns.py): "
                         + "; ".join(problems))
    return lists, listings, songs


def arrangements(entries: list[dict]) -> dict:
    """{arrangement number: congregational number} among one book's listing entries."""
    plain_entries = [e for e in entries if not e["slug"].endswith(ARRANGEMENT_SUFFIXES)]
    out = {}
    for e in entries:
        if e["slug"].endswith(ARRANGEMENT_SUFFIXES):
            matches = [c["songNumber"] for c in plain_entries if c["title"] == e["title"]]
            if len(matches) > 1:
                raise BuildError(f"{ARRANGEMENT_BOOK} #{e['songNumber']} ({e['slug']}) is an arrangement of "
                                 f"several songs titled {e['title']!r}: {matches}")
            if matches:
                out[e["songNumber"]] = matches[0]
    return out


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------

def hymn_row(book: str, number: str, slug: str, entry: dict, song: dict, scriptures: Scriptures):
    """(hymn column values, scripture items)."""
    stanzas = [{"type": v["verseType"], **({"number": v.get("verseNumber")} if v["verseType"] == "Verse" else {}),
                "text": "\n".join(paragraphs(v["verseBody"]))}
               for v in song["verses"] if v["verseType"] != "Instructions"]
    notes = [note_text(v["verseBody"]) for v in song["verses"] if v["verseType"] == "Instructions"]
    items = [dict(link_url=link["linkUrl"], link_text=plain(link["linkText"]), **ref)
             for link in song["scriptures"] for ref in scriptures.resolve(link["linkUrl"])]
    row = dict(book_slug=book, number=number, slug=slug, lang=LANG, title=plain(song["title"]),
               section=entry["bookSectionTitle"], tune=song["tunes"][0]["name"] if song["tunes"] else None,
               topics_json=_json(entry["tags"]), stanzas_json=_json(stanzas), notes_json=_json(notes),
               credits_json=_json(paragraphs(song["fullCreditsText"])),
               media_json=_json([{"type": a["assetType"], "url": a["distributionUrl"]} for a in song["assets"]]),
               scriptures_json=_json(items))
    return row, items


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def build_id_of(conn) -> str:
    h = hashlib.sha256()
    for table in TABLES:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
        h.update(f"#{table}:{','.join(cols)}\n".encode())
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY {', '.join(str(i + 1) for i in range(len(cols)))}"):
            h.update(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
    return h.hexdigest()


def build(db_path: str, scripture_path: str) -> int:
    if not os.path.exists(db_path):
        print(f"ERROR: {db_path} does not exist; run scripts/fetch_hymns.py first", file=sys.stderr)
        return 1
    conn = sqlite3.connect(db_path, isolation_level=None)
    scriptures = None
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'raw_latest'").fetchone():
            raise BuildError(f"{db_path} has no raw layer; run scripts/fetch_hymns.py first")
        lists, listings, songs = read_raw(conn)
        scriptures = Scriptures(scripture_path)
        arranged = arrangements([listings[ARRANGEMENT_BOOK][k] for k in lists[ARRANGEMENT_BOOK]])

        with open(SCHEMA, encoding="utf-8") as f:
            ddl = f.read().split(MARKER, 1)[1]
        drops = "".join(f"DROP TABLE IF EXISTS {t};" for t in ["build_meta", *reversed(TABLES)])
        conn.executescript("BEGIN;" + drops + ddl)   # the transaction stays open until COMMIT below
        try:
            links = unresolved = 0
            report = []
            for book in BOOKS:
                for slug, number in lists[book]:
                    row, items = hymn_row(book, number, slug, listings[book][(slug, number)], songs[slug], scriptures)
                    if book == ARRANGEMENT_BOOK and number in arranged:
                        row.update(arrangement_of_book=book, arrangement_of_number=arranged[number])
                    hymn_id = conn.execute(f"INSERT INTO hymn ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                                           list(row.values())).lastrowid
                    for seq, x in enumerate(items):
                        if "unresolved" in x:
                            unresolved += 1
                            report.append(f"{book} #{number} {x['link_url']}: {x['unresolved']}")
                            continue
                        conn.execute("INSERT INTO hymn_link (hymn_id, seq, book, chapter, verse_start, verse_end) "
                                     "VALUES (?,?,?,?,?,?)", (hymn_id, seq, x["book"], x["chapter"],
                                                              x.get("verse_start"), x.get("verse_end")))
                        links += 1
            build_id = build_id_of(conn)
            meta = {"build_id": build_id, "scripture_build_id": scriptures.build_id,
                    "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            conn.executemany("INSERT INTO build_meta (key, value) VALUES (?, ?)", sorted(meta.items()))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    except BuildError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
        if scriptures is not None:
            scriptures.close()
    print("build ok: " + ", ".join(f"{b}={len(lists[b])}" for b in BOOKS)
          + f"; links: {links} resolved, {unresolved} unresolved; arrangements: {len(arranged)}")
    for line in report[:SAMPLE]:
        print(f"  unresolved: {line}")
    if len(report) > SAMPLE:
        print(f"  ... {len(report) - SAMPLE} more unresolved")
    print(f"build_id: {build_id}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=HYMNS_DB_PATH, help="hymns.db to build in place (default $SCI_DB_DIR/hymns.db, else db/hymns.db)")
    ap.add_argument("--scripture-db", default=SCRIPTURE_DB_PATH,
                    help="the built scripture.db to resolve links against (default $SCI_DB_DIR/scripture.db)")
    args = ap.parse_args(argv)
    return build(args.db, args.scripture_db)


if __name__ == "__main__":
    sys.exit(main())
