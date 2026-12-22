#!/usr/bin/env python3
"""Build the hymn records and the hymn-verse links of hymns.db from its raw layer.

  --db PATH             the hymns.db to build in place (default $SCI_DB_DIR/hymns.db, else db/hymns.db)
  --scripture-db PATH   the built scripture.db the links are resolved against (default $SCI_DB_DIR/scripture.db)

One record per (book, number) each book's stored songBookData lists, from its songsFilteredList entry (number,
section, tags) and its song record (title, stanzas, notes, credits, tune, media, scripture links), and the "About the
Hymns" page the record links, when it links one (extractors/hymn_about.py). The scriptures the page lists join the
record's own, marked from_about, less those the record has already. Fails, naming them, when a listed song has no
listing entry, no song record or no stored page, so a build never leaves a listed song or its page out.
Otherwise drops and recreates the normalized tables in ONE transaction; the raw layer is never touched.

Scripture links (`/scriptures/<volume>/<book>/<chapter>[?id=p1-p3,p7]`) become references in get_verse's form
(utils/scripture_links.py); a link whose book, chapter or verses are not in scripture.db is kept with the reason.
`build_meta.build_id` is a sha256 over the normalized tables' content.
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
from extractors import hymn_about  # noqa: E402
from utils import study_pages  # noqa: E402
from utils.raw_store import RawStore  # noqa: E402
from utils.scripture_links import Scriptures, ScripturesError  # noqa: E402

SCHEMA = os.path.join(ROOT, "db", "hymns_schema.sql")
MARKER = "-- ==== normalized layer ===="
TABLES = ["hymn", "hymn_link"]   # hashed into build_id, in this order
SAMPLE = 10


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
# Reading the raw layer
# ---------------------------------------------------------------------------

def read_raw(conn):
    """{book: [(slug, number)]}, {book: {(slug, number): listing entry}}, {slug: song record},
    {slug: its "About the Hymns" page, parsed, if it links one}; raises BuildError when a book's lists are not stored,
    or a listed song has no listing entry, no song record, or a page that is not stored or cannot be read."""
    raw = RawStore(conn, LANG)

    def latest(endpoint, identifier):
        text = raw.latest(endpoint, identifier)
        return json.loads(text) if text else None

    def about_page(song):
        uri = hymn_about.page_uri(song)
        if uri is None:
            return None
        text = raw.latest("about", uri)
        if text is None:
            raise hymn_about.AboutError(f"no stored page {uri}")
        return hymn_about.parse(uri, study_pages.read(uri, text)["body"])

    lists, listings, songs, abouts, problems = {}, {}, {}, {}, []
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
            try:
                abouts[slug] = about_page(record["data"])
            except (hymn_about.AboutError, study_pages.PageError) as e:
                problems.append(f"{slug}: {e}")
    if problems:
        raise BuildError(f"{len(problems)} listed song(s) cannot be built (run scripts/fetch_hymns.py): "
                         + "; ".join(problems))
    return lists, listings, songs, abouts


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

def hymn_row(book: str, number: str, slug: str, entry: dict, song: dict, scriptures: Scriptures, about: dict = None):
    """(hymn column values, scripture items)."""
    stanzas = [{"type": v["verseType"], **({"number": v.get("verseNumber")} if v["verseType"] == "Verse" else {}),
                "text": "\n".join(paragraphs(v["verseBody"]))}
               for v in song["verses"] if v["verseType"] != "Instructions"]
    notes = [text for v in song["verses"] if v["verseType"] == "Instructions"
             and (text := note_text(hymn_about.without_link(v["verseBody"])))]
    items = [dict(link_url=link["linkUrl"], link_text=plain(link["linkText"]), **ref)
             for link in song["scriptures"] for ref in scriptures.resolve(link["linkUrl"])]
    about = dict(about or {})
    have = {x.get("reference") for x in items}
    for link in about.pop("scriptures", []):
        for ref in scriptures.resolve(link["link_url"]):
            if "unresolved" in ref or ref["reference"] not in have:
                items.append(dict(link, **ref, from_about=True))
                have.add(ref.get("reference"))
    row = dict(book_slug=book, number=number, slug=slug, lang=LANG, title=plain(song["title"]),
               section=entry["bookSectionTitle"], tune=song["tunes"][0]["name"] if song["tunes"] else None,
               topics_json=_json(entry["tags"]), stanzas_json=_json(stanzas), notes_json=_json(notes),
               credits_json=_json(paragraphs(song["fullCreditsText"])),
               media_json=_json([{"type": a["assetType"], "url": a["distributionUrl"]} for a in song["assets"]]),
               scriptures_json=_json(items), about_json=_json(about) if about else None)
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
        lists, listings, songs, abouts = read_raw(conn)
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
                    row, items = hymn_row(book, number, slug, listings[book][(slug, number)], songs[slug], scriptures,
                                          abouts[slug])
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
    except (BuildError, ScripturesError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
        if scriptures is not None:
            scriptures.close()
    print("build ok: " + ", ".join(f"{b}={len(lists[b])}" for b in BOOKS)
          + f"; links: {links} resolved, {unresolved} unresolved; arrangements: {len(arranged)}"
          + f"; \"About the Hymns\" pages: {sum(a is not None for a in abouts.values())}")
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
