#!/usr/bin/env python3
"""Build the normalized layer of teachings.db (books, pages, blocks, footnotes, source talks, scripture links, embed
units) from its raw layer. Offline: no Church requests, no embedding.

  --db PATH             the teachings.db to build in place (default $SCI_DB_DIR/teachings.db, else db/teachings.db)
  --core-db PATH        core.<N>.db, read for the conference talks footnotes cite (default $SCI_DB_DIR/core.<N>.db)
  --scripture-db PATH   the built scripture.db scripture links are resolved against (default $SCI_DB_DIR/scripture.db)

Each book of config/teachings_books.py is read from its stored title page along nextUri to its end; every page its
stored table of contents links must be on that walk, and chapter numbers must increase along it. Every page is parsed
(extractors/teachings_content.py) and checked: no unknown page kind, heading, container or element; the stored blocks
hold every word of the page but its media; every footnote hangs on a stored block; no id is given twice. Any problem fails the build,
listing them all, and leaves teachings.db as it was (run scripts/fetch_teachings.py again, or name the new category in
extractors/teachings_content.py). Otherwise the normalized tables are dropped and recreated in ONE transaction; the
raw layer is never touched.

Every block is stored with its decision (embed, store, or skip for media text such as image captions). Footnotes are
matched to conference talks by db/teachings_sources.py's rules; the talks named are copied from core.<N>.db. Scripture
links of a block and of its footnotes are resolved against scripture.db (utils/scripture_links.py), a Bible link that the
text right before it calls the Joseph Smith Translation in its JST book; one that is not resolved is kept with the
reason. `build_meta.build_id` is a sha256 over the normalized tables' content: the same
raw layer, core.<N>.db and scripture.db give the same build_id.

Before the tables are committed, every scripture link of every stored page is checked against the reference the page
prints for it and the start of its address (check_links): a link that is missing from them, or stored with another
book, chapter, verse or numbering, fails the build. A scripture link is known by its class, its address or its words,
and one that names no verses must lead to a study help or front matter, so links the Church writes another way are
refused, not overlooked. A link the Church itself points elsewhere than it prints goes into LINKS_UNLIKE_PRINT
(config/teachings_books.py), with the reason and the references its address gives.
"""
import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from itertools import groupby

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config.book_resolver import BookResolver  # noqa: E402
from config.scripture_books import BIBLE_VOLUMES  # noqa: E402
from config.teachings_books import BOOKS, LANG, LINKS_UNLIKE_PRINT  # noqa: E402
from db import CORE_DB_PATH, SCRIPTURE_DB_PATH, TEACHINGS_DB_PATH  # noqa: E402
from extractors import rsc  # noqa: E402
from utils import printed_references  # noqa: E402
from utils.scripture_links import Scriptures, ScripturesError, names_jst  # noqa: E402

# The page parser (extractors/teachings_content.py, db/teachings_sources.py) needs BeautifulSoup: it is imported
# where a build uses it, so scripts/teachings_release.py, which imports build_id_of, stays standard library only.
PROSE, SKIP = "prose", "skip"     # extractors.teachings_content's role and decision values

SCHEMA = os.path.join(ROOT, "db", "teachings_schema.sql")
MARKER = "-- ==== normalized layer ===="
# hashed into build_id, in this order
TABLES = ["book", "page", "block", "note", "block_note", "talk", "block_source", "block_scripture", "embed_unit",
          "unit_block"]
SITE = "https://www.churchofjesuschrist.org/study"
HREF = re.compile(r'href="([^"]+)"')
SAMPLE = 10


class BuildError(Exception):
    pass


def link(uri: str, html_id: str = "") -> str:
    return f"{SITE}{uri}?lang={LANG}" + (f"#{html_id}" if html_id else "")


def bare(uri: str) -> str:
    """A study URI without query or fragment, as the raw layer stores pages."""
    return uri.split("#")[0].split("?")[0]


# ---------------------------------------------------------------------------
# Reading the raw layer
# ---------------------------------------------------------------------------

def read_books(conn) -> dict:
    """{book slug: [page object, ...] in nextUri order from the title page}; raises BuildError listing every book
    whose walk cannot be read from the stored pages."""
    latest = {i: t for i, t in conn.execute("SELECT identifier, json FROM raw_latest WHERE endpoint = 'page' AND "
                                            "lang = ?", (LANG,))}
    books, problems = {}, []
    for slug in BOOKS:
        toc_uri, prefix = f"/manual/{slug}", f"/manual/{slug}/"
        try:
            pages, uri = [], prefix + "title-page"
            while uri:
                if uri not in latest:
                    raise BuildError(f"{slug}: {uri} is not stored"
                                     + (f" (nextUri of {pages[-1]['uri']})" if pages else ""))
                if any(p["uri"] == uri for p in pages):
                    raise BuildError(f"{slug}: nextUri of {pages[-1]['uri']} leads back to {uri}")
                try:
                    page = rsc.page(latest[uri])
                except rsc.RscError as e:
                    raise BuildError(f"{slug}: {uri}: {e}")
                if page["uri"] != uri:
                    raise BuildError(f"{slug}: the page stored as {uri} is {page['uri']}")
                pages.append(page)
                uri = bare(page["nextUri"]) if page["nextUri"] else None
                if uri and not uri.startswith(prefix):
                    raise BuildError(f"{slug}: nextUri {uri} of {pages[-1]['uri']} leaves the book")
            if toc_uri not in latest:
                raise BuildError(f"{slug}: its table of contents {toc_uri} is not stored")
            walked = {p["uri"] for p in pages}
            linked = {bare(html.unescape(h)) for h in HREF.findall(rsc.page(latest[toc_uri])["body"])}
            missing = sorted(u for u in linked if u.startswith(prefix) and u not in walked)
            if missing:
                raise BuildError(f"{slug}: the table of contents links {len(missing)} page(s) the walk from the title "
                                 f"page does not reach: {', '.join(missing)}")
            books[slug] = pages
        except (BuildError, rsc.RscError) as e:
            problems.append(str(e))
    if problems:
        raise BuildError(f"{len(problems)} book(s) cannot be read from the raw layer (run scripts/fetch_teachings.py):"
                         "\n  " + "\n  ".join(problems))
    return books


def parse_books(books: dict) -> dict:
    """{book slug: [Page, ...]}: every page parsed and checked; raises BuildError listing every problem."""
    from extractors.teachings_content import BOOKS as PRESIDENTS, check_page
    parsed, problems = {}, []
    for slug, pages in books.items():
        parsed[slug] = []
        for page in pages:
            p, found = check_page(page)
            problems += found
            if p is not None:
                parsed[slug].append(p)
    for slug, pages in parsed.items():
        if not pages or pages[0].kind != "title-page":
            problems.append(f"{slug}: its first page is not a title page")
            continue
        if pages[0].title != PRESIDENTS[slug]:
            problems.append(f"{slug}: title page h1 {pages[0].title!r}, not the president {PRESIDENTS[slug]!r}")
        if series_title(pages[0]) is None:
            problems.append(f"{slug}: the title page names no series title")
        numbers = [p.chapter_number for p in pages if p.kind == "chapter"]
        if any(a >= b for a, b in zip(numbers, numbers[1:])):
            problems.append(f"{slug}: chapter numbers in walk order are {numbers}, not increasing")
        dup = [s for s, n in Counter(p.slug for p in pages).items() if n > 1]
        if dup:
            problems.append(f"{slug}: page slugs on the walk twice: {dup}")
    if problems:
        raise BuildError(f"{len(problems)} problem(s) in the stored pages; nothing was built:\n  "
                         + "\n  ".join(problems))
    return parsed


def series_title(title_page):
    """"Teachings of Presidents of the Church": the title page's series-title line, else its title number."""
    for b in title_page.blocks:
        if b.element == "p.series-title":
            return b.text
    return title_page.title_number


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------

def paragraph_numbers(page) -> dict:
    """{unit data-aid: ¶ number}: the prose units of the page that are not skipped (headings and citation lines have
    none), numbered from 1 in page order."""
    out = {}
    for b in page.blocks:
        if b.role == PROSE and b.region != "citation" and b.decision != SKIP and b.unit not in out:
            out[b.unit] = len(out) + 1
    return out


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _note_order(key: str):
    m = re.fullmatch(r"note(\d+)", key)
    return (0, int(m.group(1)), "") if m else (1, 0, key)


def scripture_links(page, scriptures: Scriptures):
    """Each scripture link of a page's blocks and of their footnotes, resolved: (block, seq, note or None, href, link
    text, ref) per item a link resolves to (Scriptures.resolve), seq counting a block's items from 1, its own links
    first, then its footnotes' in note order. A Bible link the text right before it calls the Joseph Smith Translation
    is read in its JST book (names_jst)."""
    notes_on = {}
    for n in sorted(page.notes, key=lambda n: _note_order(n.key)):
        notes_on.setdefault(n.pid, []).append(n)
    for b in page.blocks:
        hrefs = [(None, *x) for x in zip(b.scripture_hrefs, b.scripture_texts, b.scripture_before, strict=True)]
        hrefs += [(n, *x) for n in notes_on.get(b.data_aid, [])
                  for x in zip(n.scripture_hrefs, n.scripture_texts, n.scripture_before, strict=True)]
        seq = 0
        for note, href, text, before in hrefs:
            for ref in scriptures.resolve(href, jst=names_jst(before, text)):
                seq += 1
                yield b, seq, note, href, text, ref


class Writer:
    def __init__(self, conn, index, scriptures: Scriptures):
        self.conn, self.index, self.scriptures = conn, index, scriptures
        self.talks = set()
        self.unresolved = Counter()
        self.unresolved_sample = []

    def insert(self, table: str, row: dict) -> int:
        return self.conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                                 list(row.values())).lastrowid

    def book(self, book_id: int, slug: str, pages: list) -> None:
        from extractors.teachings_content import BOOKS as PRESIDENTS
        self.insert("book", dict(book_id=book_id, slug=slug, president=PRESIDENTS[slug],
                                 title=f"{series_title(pages[0])}: {pages[0].title}", toc_uri=f"/manual/{slug}",
                                 link=link(f"/manual/{slug}")))
        for seq, page in enumerate(pages, 1):
            self.page(book_id, seq, page)

    def page(self, book_id: int, seq: int, page) -> None:
        from db.teachings_sources import resolve_page
        from extractors.teachings_content import embed_units
        from loaders.shared_transforms import teachings_text     # the loader rebuilds embed_text with it
        page_id = self.insert("page", dict(book_id=book_id, seq=seq, uri=page.uri, slug=page.slug, kind=page.kind,
                                           chapter_number=page.chapter_number, title=page.title,
                                           title_number=page.title_number, seo_title=page.seo_title,
                                           link=link(page.uri)))
        paras = paragraph_numbers(page)
        block_ids, by_seq = {}, {}
        for b in page.blocks:
            by_seq[b.seq] = block_ids[b.data_aid] = self.insert("block", dict(
                page_id=page_id, seq=b.seq, para=paras.get(b.unit) if b.role == PROSE and b.region != "citation"
                and b.decision != SKIP else None, data_aid=b.data_aid, html_id=b.id, element=b.element, role=b.role,
                region=b.region, section=b.section, section_key=b.section_key, subsection=b.subsection,
                subsection_number=b.subsection_number, minor_heading=b.minor_heading, container=b.container,
                unit_aid=b.unit, decision=b.decision, text=b.text, link=link(page.uri, b.id)))

        note_sources, block_sources = resolve_page(page, self.index)
        note_ids = {}
        for seq, n in enumerate(sorted(page.notes, key=lambda n: _note_order(n.key)), 1):
            src = note_sources[n.key]
            if src.talk_id is not None:
                self.talks.add(src.talk_id)
            note_ids[n.key] = self.insert("note", dict(
                page_id=page_id, seq=seq, key=n.key, marker=n.marker, block_id=block_ids[n.pid], data_aid=n.data_aid,
                text=n.text, html=n.html, reference_uris_json=_json(n.reference_uris), links_json=_json(n.links),
                source_talk_id=src.talk_id, source_method=src.method, source_reason=src.reason))
        for b in page.blocks:
            for seq, key in enumerate((k for k in b.notes if k in note_ids), 1):
                self.insert("block_note", dict(block_id=by_seq[b.seq], seq=seq, note_id=note_ids[key]))
        for b in page.blocks:      # resolve_page names blocks by data-aid: a repeated one is each block holding it
            s = block_sources.get(b.data_aid)
            if s is not None and (s.via == "next_note" or s.note_key in b.notes):
                self.talks.add(s.talk_id)
                self.insert("block_source", dict(block_id=by_seq[b.seq], talk_id=s.talk_id, method=s.method,
                                                 note_id=note_ids[s.note_key], via=s.via))

        for b, seq, note, href, text, ref in scripture_links(page, self.scriptures):
            if "unresolved" in ref:
                self.unresolved[ref["unresolved"]] += 1
                if len(self.unresolved_sample) < SAMPLE:
                    self.unresolved_sample.append(f"{page.where()} {b.data_aid} {href}: {ref['unresolved']}")
            self.insert("block_scripture", dict(
                block_id=by_seq[b.seq], seq=seq, note_id=note_ids[note.key] if note else None, href=href,
                link_text=text, reference=ref.get("reference"), book=ref.get("book"), chapter=ref.get("chapter"),
                verse_start=ref.get("verse_start"), verse_end=ref.get("verse_end"), unresolved=ref.get("unresolved")))

        for aid, blocks, text in embed_units(page.blocks):
            first = blocks[0]
            embed_text = teachings_text(page.president, page.title, first.subsection, text)
            unit_id = self.insert("embed_unit", dict(
                unit_key=f"{page.book}/{page.slug}/{aid}", page_id=page_id, block_id=by_seq[first.seq],
                para=paras[aid], text=text, embed_text=embed_text, words=len(text.split())))
            for seq, b in enumerate(blocks, 1):
                self.insert("unit_block", dict(unit_id=unit_id, seq=seq, block_id=by_seq[b.seq]))

    def copy_talks(self) -> None:
        for tid in sorted(self.talks):
            t = self.index.talks[tid]
            self.insert("talk", dict(talk_id=tid, title=t["title"], date=t["date"], speaker=t["speaker"],
                                     uri=self.index.uri_of.get(tid)))


# ---------------------------------------------------------------------------
# Checking the stored links against the printed references
# ---------------------------------------------------------------------------

MAX_UNREADABLE = 0.01     # of all links: above it the check no longer checks
MAX_LISTED = 100          # problems printed: when the Church changes its links, every one is a problem

# abbreviations the pages print that config/book_resolver.py does not read
PRINTED_BOOKS = {"Exod.": "Exodus", "Doc. & Cov.": "D&C", "Article of Faith": "Articles of Faith"}


def printed_books(scripture_conn) -> BookResolver:
    """The books by every name a page prints them under, from scripture.db's book table."""
    cols = ["book_id", "uri", "name", "cite_abbr", "core_book_id", "num_chapters"]
    return BookResolver(dict(zip(cols, r)) for r in
                        scripture_conn.execute(f"SELECT {', '.join(cols)} FROM book ORDER BY sort"))


def check_links(conn, parsed: dict, pages: dict, scripture_conn) -> list:
    """Raise BuildError listing every scripture link of the pages that is not stored, or is stored with other
    references than its page prints or its address starts with; else the report's lines. From the page's HTML straight
    to block_scripture's rows: what the page parser or the link resolver makes of a link in between is not consulted."""
    printed = Printed(scripture_conn)
    count, problems, notes, excepted = Counter(), [], [], set()
    for page in (p for book in parsed.values() for p in book):
        raw = pages[page.uri]
        stored = {}
        for key, *row in conn.execute(
                "SELECT n.key, s.href, s.link_text, s.book, s.chapter, s.verse_start, s.verse_end, s.unresolved "
                "FROM block_scripture s JOIN block k USING (block_id) JOIN page p USING (page_id) "
                "LEFT JOIN note n USING (note_id) WHERE p.uri = ? ORDER BY s.block_id, s.seq", (page.uri,)):
            stored.setdefault(key, []).append(row)
        places = {None: raw["body"]} | {k: n["text"] for k, n in raw["associatedContent"]["footnotes"].items()}
        for key, html_text in places.items():
            where = page.uri + (f" {key}" if key else "")
            if unread := printed_references.unread_addresses(html_text):
                problems.append(f"{where}: {len(unread)} scripture address(es) are in no link this check reads, the "
                                f"first {unread[0]}")
            # the same link twice in a row is stored as twice the same rows
            found = printed_references.links(html_text, printed.is_book)
            shown = [list(g) for _, g in groupby(found, lambda x: (x.href, x.words))]
            rows = [list(g) for _, g in groupby(stored.get(key, []), lambda r: r[:2])]
            count["total"] += sum(map(len, shown))
            on_page, in_db = [(g[0].href, g[0].words) for g in shown], [tuple(g[0][:2]) for g in rows]
            if on_page != in_db:
                i = next((i for i, (a, b) in enumerate(zip(on_page, in_db)) if a != b), min(len(on_page), len(in_db)))
                unmarked = i < len(shown) and not shown[i][0].marked
                problems.append(f"{where}: its links are not the stored ones: the page has {on_page[i:i + 1]}, "
                                f"stored is {in_db[i:i + 1]}" + (" (the link has not the class scripture-ref, by which "
                                                                 "the page parser finds them)" if unmarked else ""))
                continue
            for same, all_rows in zip(shown, rows):
                each, rest = divmod(len(all_rows), len(same))
                for i, x in enumerate(same):
                    kind, refs, why = (printed.compare(x, all_rows[i * each:(i + 1) * each]) if not rest
                                       else ("wrong", [], "another number of times"))
                    exception = (page.uri, x.words, x.href)
                    if kind == "wrong" and exception in LINKS_UNLIKE_PRINT:
                        reason, expected = LINKS_UNLIKE_PRINT[exception]
                        excepted.add(exception)
                        if refs == expected:
                            kind = "exception"
                            notes.append(f"exception: {where} {x.words!r}: {reason}")
                        else:
                            why = f"LINKS_UNLIKE_PRINT expects {expected}"
                    count[kind] += 1
                    said = f"{where}: prints {x.words!r}{' (JST)' if x.jst else ''}, links {x.href}, stored {refs}"
                    if kind == "wrong":
                        problems.append(said + (f": {why}" if why else ""))
                    elif kind == "unreadable":
                        notes.append(f"unreadable: {said}")
    if problems:
        more = [f"... and {len(problems) - MAX_LISTED} more"] if len(problems) > MAX_LISTED else []
        raise BuildError(f"{len(problems)} scripture link(s) are not stored as their page prints them; nothing was "
                         "built. Where the Church's own link differs from its print, add it to LINKS_UNLIKE_PRINT "
                         "(config/teachings_books.py) with the reason:\n  " + "\n  ".join(problems[:MAX_LISTED] + more))
    if count["unreadable"] > max(1, MAX_UNREADABLE * count["total"]):
        raise BuildError(f"{count['unreadable']} of {count['total']} scripture links print a reference "
                         "utils/printed_references.py cannot read, so they are not checked; nothing was built:\n  "
                         + "\n  ".join(n for n in notes if n.startswith("unreadable")))
    notes += [f"exception no longer needed: {' '.join(e)}" for e in LINKS_UNLIKE_PRINT
              if e[0] in pages and e not in excepted]
    return [f"links as printed: {count['total']} links, {count['match']} match, {count['first chapter']} print several "
            f"chapters and open the first, {count['no verses']} name no verses, {count['exception']} exceptions, "
            f"{count['unreadable']} unreadable", *(f"  {n}" for n in notes)]


class Printed:
    """What scripture.db says of the books a page prints and an address names, to compare a link's stored rows with."""

    def __init__(self, scripture_conn):
        self.resolver = printed_books(scripture_conn)
        self.cite = {uri.removeprefix("/scriptures/"): cite for uri, cite in
                     scripture_conn.execute("SELECT uri, cite_abbr FROM book")}
        self.pages = {"/scriptures"} | {uri for uri, in scripture_conn.execute("SELECT uri FROM page")}

    def book(self, name: str):
        found = self.resolver.resolve(PRINTED_BOOKS.get(name, name))
        return found[0] if found else None

    def is_book(self, name: str) -> bool:
        return self.book(name) is not None

    def compare(self, x, rows: list) -> tuple:
        """(kind, the stored references, what is wrong beyond the print) of one link: match | first chapter | no
        verses | unreadable | wrong."""
        unresolved = [r[6] for r in rows if r[6]]
        refs = unresolved or [f"{r[2]} {r[3]}" + (f":{r[4]}" if r[4] else "") + (f"–{r[5]}" if r[5] != r[4] else "")
                              for r in rows]
        at = printed_references.start(x.href)
        if at is None:                          # a study help's entry, the title page: verses neither printed nor stored
            if x.spans is None and len(unresolved) == len(rows) and self.names_no_verses(x.href):
                return "no verses", refs, ""
            return "wrong", refs, "its address is no scripture chapter, study help or front matter"
        if unresolved:
            return "wrong", refs, ""
        if tuple(rows[0][2:5]) != (self.cited(at[0], x.jst), *at[1:]):
            return "wrong", refs, "not where its address starts"
        if x.spans is None:
            return "unreadable", refs, ""
        book = self.book(x.book) if x.book else None
        if x.book and (book is None or {r[2] for r in rows} != {("JST " if x.jst else "") + book["cite_abbr"]}):
            return "wrong", refs, ""
        spans = [tuple(r[3:6]) for r in rows]
        if printed_references.agrees(x, spans, one_chapter=book is not None and book["num_chapters"] == 1):
            return "match", refs, ""
        return ("first chapter" if printed_references.opens_first_chapter(x, spans) else "wrong"), refs, ""

    def cited(self, book: str, jst: bool):
        """The stored name of an address's book ("nt/matt": "Matt."), in the numbering its page's words call for."""
        volume, name = book.split("/")
        if volume == "jst":
            bible = [f"{v}/{name.removeprefix('jst-')}" for v in BIBLE_VOLUMES]
            return next((f"JST {self.cite[b]}" for b in bible if b in self.cite), None)
        return ("JST " if jst and volume in BIBLE_VOLUMES else "") + self.cite.get(book, "")

    def names_no_verses(self, href: str) -> bool:
        path = bare(href)
        return path in self.pages or re.match(r"/scriptures/(bd|tg|gs|triple-index)(/|$)", path) is not None


def build_id_of(conn) -> str:
    h = hashlib.sha256()
    for table in TABLES:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
        h.update(f"#{table}:{','.join(cols)}\n".encode())
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY {', '.join(str(i + 1) for i in range(len(cols)))}"):
            h.update(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
    return h.hexdigest()


# a paragraph of a Teachings section (db/teachings_sources.py: the blocks that take the next footnote's talk)
TEACHING_PARAGRAPH = ("k.section_key = 'teachings' AND k.role = 'prose' AND k.region = 'body' "
                      "AND k.container IN ('', 'list', 'poetry', 'citation-info')")


def summary(conn) -> list:
    """Lines: per book pages, blocks (words) by decision, embed units, Teachings paragraphs with a source talk."""
    stats = {}
    for slug, kind, decision, text in conn.execute(
            "SELECT b.slug, 'block', k.decision, k.text FROM block k JOIN page p USING (page_id) JOIN book b "
            "USING (book_id) UNION ALL SELECT b.slug, 'unit', 'embed', u.text FROM embed_unit u JOIN page p "
            "USING (page_id) JOIN book b USING (book_id)"):
        n, words = stats.get((slug, kind, decision), (0, 0))
        stats[(slug, kind, decision)] = (n + 1, words + len(text.split()))
    lines = []
    for slug, pages, sourced, teaching in conn.execute(
            "SELECT b.slug, (SELECT COUNT(*) FROM page p WHERE p.book_id = b.book_id), "
            f"(SELECT COUNT(*) FROM block_source s JOIN block k USING (block_id) JOIN page p USING (page_id) "
            f" WHERE p.book_id = b.book_id AND {TEACHING_PARAGRAPH}), "
            f"(SELECT COUNT(*) FROM block k JOIN page p USING (page_id) WHERE p.book_id = b.book_id "
            f" AND {TEACHING_PARAGRAPH}) FROM book b ORDER BY b.book_id"):
        part = ", ".join("{} {} ({} words)".format(d, *stats.get((slug, "block", d), (0, 0)))
                         for d in ("embed", "store", "skip"))
        units = stats.get((slug, "unit", "embed"), (0, 0))
        lines.append(f"  {slug}: {pages} pages; blocks {part}; {units[0]} embed units ({units[1]} words); "
                     f"{sourced}/{teaching} Teachings paragraphs with a source talk")
    return lines


def build(db_path: str, core_path: str, scripture_path: str) -> int:
    started = time.monotonic()
    if not os.path.exists(db_path):
        print(f"ERROR: {db_path} does not exist; run scripts/fetch_teachings.py first", file=sys.stderr)
        return 1
    conn = sqlite3.connect(db_path, isolation_level=None)
    scriptures = None
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'raw_latest'").fetchone():
            raise BuildError(f"{db_path} has no raw layer; run scripts/fetch_teachings.py first")
        if not os.path.isfile(core_path):
            raise BuildError(f"core db not found at {core_path} (--core-db); footnotes are matched to its talks")
        books = read_books(conn)
        parsed = parse_books(books)
        from db.teachings_sources import TalkIndex
        index = TalkIndex(core_path)
        scriptures = Scriptures(scripture_path)

        with open(SCHEMA, encoding="utf-8") as f:
            ddl = f.read().split(MARKER, 1)[1]
        drops = "".join(f"DROP TABLE IF EXISTS {t};" for t in ["build_meta", *reversed(TABLES)])
        conn.executescript("BEGIN;" + drops + ddl)   # the transaction stays open until COMMIT below
        try:
            w = Writer(conn, index, scriptures)
            for book_id, slug in enumerate(BOOKS, 1):
                w.book(book_id, slug, parsed[slug])
            w.copy_talks()
            link_lines = check_links(conn, parsed, {p["uri"]: p for pages in books.values() for p in pages},
                                     scriptures.conn)
            build_id = build_id_of(conn)
            meta = {"build_id": build_id, "core_db": os.path.basename(core_path),
                    "scripture_build_id": scriptures.build_id,
                    "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            conn.executemany("INSERT INTO build_meta (key, value) VALUES (?, ?)", sorted(meta.items()))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        lines = summary(conn)
        links = conn.execute("SELECT COUNT(*), COUNT(reference) FROM block_scripture").fetchone()
    except (BuildError, ScripturesError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
        if scriptures is not None:
            scriptures.close()
    print(f"build ok: {len(parsed)} books, {sum(len(p) for p in parsed.values())} pages, every page checked")
    print("\n".join(lines))
    print(f"scripture links: {links[1]} resolved, {links[0] - links[1]} unresolved")
    for reason, n in w.unresolved.most_common():
        print(f"  unresolved {n}: {reason}")
    for line in w.unresolved_sample:
        print(f"  e.g. {line}")
    print("\n".join(link_lines))
    print(f"source talks: {len(w.talks)}")
    print(f"build_id: {build_id} ({time.monotonic() - started:.0f}s)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=TEACHINGS_DB_PATH,
                    help="teachings.db to build in place (default $SCI_DB_DIR/teachings.db, else db/teachings.db)")
    ap.add_argument("--core-db", default=CORE_DB_PATH,
                    help="core.<N>.db the footnotes' talks are read from (default $SCI_DB_DIR/core.<N>.db)")
    ap.add_argument("--scripture-db", default=SCRIPTURE_DB_PATH,
                    help="the built scripture.db to resolve links against (default $SCI_DB_DIR/scripture.db)")
    args = ap.parse_args(argv)
    return build(args.db, args.core_db, args.scripture_db)


if __name__ == "__main__":
    sys.exit(main())
