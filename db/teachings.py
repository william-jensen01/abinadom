"""Read-only access to teachings.db for the MCP server (the normalized layer scripts/build_teachings.py writes).

    database = open_teachings_db()          # teachings.db in SCI_DB_DIR, or None when it is missing or not built
    store = TeachingsStore(database)
    store.books()                            # the 17 books, in the order of the presidents
    store.resolve_book("john taylor")        # a book slug from its slug, short slug, president or title, or None
    store.contents(book)                     # a book's pages in order, or a message string
    store.chapter(book, chapter=14)          # one page: blocks in order with ¶ numbers, headings, footnotes, talks
    store.chapter(book, page="introduction")
    store.verse_passages("Isa.", 60, 1, 3)   # passages linking any of Isaiah 60:1–3, for get_verse

The same `db.Database` as hymns.db: a read-only connection, the 5s query timeout. The server needs no core.<N>.db:
the talks footnotes cite are copied into teachings.db by the build.
"""
import json
import logging
import os
import re
from collections import Counter
from typing import Optional

import db
from config.teachings_books import PRESIDENTS
from db import DEFAULT_TIMEOUT, Database
from tools.scripture_tools import format_reference

log = logging.getLogger("sci-db")

SITE = "https://www.churchofjesuschrist.org/study"

# Tables and key columns the server reads (normalized layer)
EXPECTED_TEACHINGS_TABLES = {
    "book": ["book_id", "slug", "president", "title", "link"],
    "page": ["page_id", "book_id", "seq", "uri", "slug", "kind", "chapter_number", "title", "title_number", "link"],
    "block": ["block_id", "page_id", "seq", "para", "data_aid", "html_id", "element", "role", "region", "section",
              "section_key", "subsection", "subsection_number", "minor_heading", "container", "decision", "text",
              "link"],
    "note": ["note_id", "page_id", "seq", "key", "marker", "block_id", "text", "links_json", "source_talk_id",
             "source_method"],
    "block_note": ["block_id", "seq", "note_id"],
    "talk": ["talk_id", "title", "date", "speaker", "uri"],
    "block_source": ["block_id", "talk_id", "method", "note_id", "via"],
    "block_scripture": ["block_id", "seq", "note_id", "reference", "book", "chapter", "verse_start", "verse_end"],
    "embed_unit": ["unit_id", "unit_key", "page_id", "block_id", "para", "text", "embed_text"],
    "build_meta": ["key", "value"],
}

# Page kinds whose prose is searchable: the passages get_verse lists come from these (not the index or title page).
PROSE_KINDS = ("chapter", "introduction", "life-and-ministry", "ministry", "historical-summary", "appendix")


def open_teachings_db(path: Optional[str] = None, timeout: int = DEFAULT_TIMEOUT) -> Optional[Database]:
    """A read-only Database on teachings.db (default: `db.TEACHINGS_DB_PATH`), or None when it is missing, empty, or
    not built. Never raises: teachings are optional and the other tools must not depend on them."""
    path = path or db.TEACHINGS_DB_PATH
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        log.warning("teachings.db not found or empty at %s", path)
        return None
    database = Database(path, timeout=timeout)
    database.set_expected_schema(EXPECTED_TEACHINGS_TABLES, os.path.basename(path))
    try:
        database.select("SELECT 1 FROM build_meta LIMIT 1")  # opens the connection and checks the schema
    except Exception as e:  # noqa: BLE001 — SchemaError, sqlite3.DatabaseError, ...
        log.warning("teachings.db at %s is not usable: %s", path, e)
        database.close()
        return None
    return database


def name_key(text: str) -> str:
    """Lowercase, ’ as ', periods dropped, whitespace and hyphen runs as one space: how book names are compared
    ("Joseph F Smith", "joseph-f-smith" and "Joseph F. Smith" are one key)."""
    t = (text or "").replace("’", "'").replace(".", " ").replace("-", " ").lower()
    return " ".join(t.split())


def talk_key(talk_id: int) -> str:
    """A talk id as get_talk takes it: "talk_6801"."""
    return f"talk_{talk_id}"


def talk_link(uri: Optional[str]) -> Optional[str]:
    return f"{SITE}{uri}?lang=eng" if uri else None


def book_keys(books) -> dict:
    """{name_key: slug} for books [(slug, president, title or None)]: each book by its slug, its slug without
    "teachings-[of-presidents-of-the-church-]", its president, "Teachings of <president>", its title, and the
    president's surname when no other president has it."""
    books = list(books)
    last = Counter(president.split()[-1] for _, president, _ in books)
    keys = {}
    for slug, president, title in books:
        short = re.sub(r"^teachings-(of-presidents-of-the-church-)?", "", slug)
        surname = president.split()[-1]
        for name in (slug, short, president, title, f"Teachings of {president}",
                     *([surname] if last[surname] == 1 else [])):
            if name:
                keys[name_key(name)] = slug
    return keys


# Book names from config/teachings_books.py: resolve a book where teachings.db is missing (search_teachings' filter)
CONFIG_BOOK_KEYS = book_keys((slug, president, None) for slug, president in PRESIDENTS.items())


def resolve_book_name(name: str) -> Optional[str]:
    """TeachingsStore.resolve_book without teachings.db (no book titles): the slug, or None."""
    return CONFIG_BOOK_KEYS.get(name_key(name))


def unknown_book(name: str) -> str:
    return (f"Unknown Teachings book '{name}'. Use a president's name or a book slug: "
            + ", ".join(f"{president} ({slug})" for slug, president in PRESIDENTS.items()) + ".")


class TeachingsStore:
    def __init__(self, database: Database):
        self.db = database
        self._books = self.db.select("SELECT book_id, slug, president, title, link FROM book ORDER BY book_id")
        self._keys = book_keys((b["slug"], b["president"], b["title"]) for b in self._books)

    # -- books --------------------------------------------------------------------------------------------------
    def resolve_book(self, name: str) -> Optional[str]:
        """The slug of the book named by its slug, its slug without "teachings-[of-presidents-of-the-church-]", its
        president ("John Taylor"), his surname when no other president has it ("Taylor", not "Smith") or its title,
        ignoring capitals and periods; None when none is."""
        return self._keys.get(name_key(name))

    def unknown_book(self, name: str) -> str:
        return unknown_book(name)

    def books(self) -> list[dict]:
        """[{book, president, title, link, chapters, pages}] in the order of the presidents."""
        counts = {r["book_id"]: r for r in self.db.select(
            "SELECT book_id, COUNT(*) AS pages, COUNT(chapter_number) AS chapters FROM page GROUP BY book_id")}
        return [{"book": b["slug"], "president": b["president"], "title": b["title"], "link": b["link"],
                 "chapters": counts[b["book_id"]]["chapters"], "pages": counts[b["book_id"]]["pages"]}
                for b in self._books]

    def _book(self, name: str):
        slug = self.resolve_book(name)
        return next((b for b in self._books if b["slug"] == slug), None)

    def contents(self, book: str):
        """{book, president, title, link, pages: [{page, kind, chapter?, title}]} in book order, or a message."""
        b = self._book(book)
        if b is None:
            return self.unknown_book(book)
        pages = self.db.select("SELECT slug, kind, chapter_number, title FROM page WHERE book_id = ? ORDER BY seq",
                               (b["book_id"],))
        return {"book": b["slug"], "president": b["president"], "title": b["title"], "link": b["link"],
                "pages": [_page_ref(p) for p in pages]}

    # -- one page -----------------------------------------------------------------------------------------------
    def chapter(self, book: str, chapter: Optional[int] = None, page: Optional[str] = None,
                include_media: bool = False):
        """One page of a book, by chapter number or by page slug (or its title, capitals ignored): {book, president,
        book_title, page, kind, chapter?, title, title_number, link, previous?, next?, blocks, footnotes, talks}, or a
        message string.

        blocks, in page order: {para? (¶ number, prose only), role? (heading | citation; prose when absent),
        element? (p when absent), section?, subsection?, subsection_number?, minor_heading?, container?, decision?
        (store | skip; embed when absent), text, link, notes? (footnote markers), source? {talk_id, via, method},
        scriptures? [references]}. section, subsection, subsection_number and minor_heading are on every heading,
        and on a prose block where they change from the block before (absent: as before; null: none). Skipped media text (image
        captions, video titles, map labels) only with include_media. footnotes: {marker, text, links?, talk_id?,
        method?}. talks: {talk_id: {title, date, speaker, link?}} for every talk named on the page. Talk ids are
        get_talk's ("talk_6801")."""
        b = self._book(book)
        if b is None:
            return self.unknown_book(book)
        if (chapter is None) == (page is None):
            return "Give either a chapter number or a page (e.g. chapter=14, or page='introduction')."
        if chapter is not None:
            p = self.db.select_one("SELECT * FROM page WHERE book_id = ? AND chapter_number = ?",
                                   (b["book_id"], int(chapter)))
        else:
            p = next((r for r in self.db.select("SELECT * FROM page WHERE book_id = ? ORDER BY seq", (b["book_id"],))
                      if r["slug"] == page.strip().lower() or name_key(r["title"]) == name_key(page)), None)
        if p is None:
            last = self.db.scalar("SELECT MAX(chapter_number) FROM page WHERE book_id = ?", (b["book_id"],))
            asked = f"chapter {chapter}" if chapter is not None else f"page '{page}'"
            return (f"No {asked} in {b['title']} (chapters 1–{last}; contents lists its other pages).")

        out = {"book": b["slug"], "president": b["president"], "book_title": b["title"], "page": p["slug"],
               "kind": p["kind"]}
        if p["chapter_number"] is not None:
            out["chapter"] = p["chapter_number"]
        out.update(title=p["title"], title_number=p["title_number"], link=p["link"])
        for key, seq in (("previous", p["seq"] - 1), ("next", p["seq"] + 1)):
            other = self.db.select_one("SELECT slug, kind, chapter_number, title FROM page WHERE book_id = ? AND "
                                       "seq = ?", (b["book_id"], seq))
            if other:
                out[key] = _page_ref(other)

        notes = self.db.select("SELECT n.note_id, n.key, n.marker, n.text, n.links_json, n.source_talk_id, "
                               "n.source_method FROM note n WHERE n.page_id = ? ORDER BY n.seq", (p["page_id"],))
        markers = {n["note_id"]: n["marker"].rstrip(".") for n in notes}
        block_notes = {}
        for r in self.db.select("SELECT bn.block_id, bn.note_id FROM block_note bn JOIN block k USING (block_id) "
                                "WHERE k.page_id = ? ORDER BY bn.block_id, bn.seq", (p["page_id"],)):
            block_notes.setdefault(r["block_id"], []).append(markers[r["note_id"]])
        sources = {r["block_id"]: r for r in self.db.select(
            "SELECT s.block_id, s.talk_id, s.via, s.method FROM block_source s JOIN block k USING (block_id) "
            "WHERE k.page_id = ?", (p["page_id"],))}
        scriptures = {}
        for r in self.db.select("SELECT s.block_id, s.reference FROM block_scripture s JOIN block k USING (block_id) "
                                "WHERE k.page_id = ? AND s.note_id IS NULL AND s.reference IS NOT NULL "
                                "ORDER BY s.block_id, s.seq", (p["page_id"],)):
            scriptures.setdefault(r["block_id"], []).append(r["reference"])

        blocks, context = [], (None, None, None, None)
        for k in self.db.select("SELECT * FROM block WHERE page_id = ? ORDER BY seq", (p["page_id"],)):
            if k["decision"] == "skip" and not include_media:
                continue
            item = {}
            if k["para"] is not None:
                item["para"] = k["para"]
            for col, default in (("role", "prose"), ("element", "p")):
                if k[col] != default:
                    item[col] = k[col]
            here = (k["section"], k["subsection"], k["subsection_number"], k["minor_heading"])
            if k["role"] != "prose" or here != context:      # headings carry them, prose blocks where they change
                for col, value, before in zip(("section", "subsection", "subsection_number", "minor_heading"), here,
                                              context):
                    if value or before:                          # null: the block has none where the one before had
                        item[col] = value
            context = here
            if k["container"]:
                item["container"] = k["container"]
            if k["decision"] != "embed":
                item["decision"] = k["decision"]
            item.update(text=k["text"], link=k["link"])
            if k["block_id"] in block_notes:
                item["notes"] = block_notes[k["block_id"]]
            if k["block_id"] in sources:
                s = sources[k["block_id"]]
                item["source"] = {"talk_id": talk_key(s["talk_id"]), "via": s["via"], "method": s["method"]}
            if k["block_id"] in scriptures:
                item["scriptures"] = scriptures[k["block_id"]]
            blocks.append(item)
        out["blocks"] = blocks

        footnotes = []
        for n in notes:
            item = {"marker": n["marker"].rstrip("."), "text": n["text"]}
            links = json.loads(n["links_json"])
            if links:
                item["links"] = links
            if n["source_talk_id"] is not None:
                item.update(talk_id=talk_key(n["source_talk_id"]), method=n["source_method"])
            footnotes.append(item)
        out["footnotes"] = footnotes
        talk_ids = sorted({s["talk_id"] for s in sources.values()}
                          | {n["source_talk_id"] for n in notes if n["source_talk_id"] is not None})
        out["talks"] = self.talks(talk_ids)
        return out

    def talks(self, talk_ids) -> dict:
        """{"talk_<id>": {title, date, speaker, link?}} of the conference talks teachings.db names."""
        ids = list(talk_ids)
        if not ids:
            return {}
        rows = self.db.select(f"SELECT * FROM talk WHERE talk_id IN ({','.join('?' * len(ids))}) ORDER BY talk_id",
                              ids)
        out = {}
        for t in rows:
            out[talk_key(t["talk_id"])] = {"title": t["title"], "date": t["date"], "speaker": t["speaker"]}
            if t["uri"]:
                out[talk_key(t["talk_id"])]["link"] = talk_link(t["uri"])
        return out

    # -- get_verse ----------------------------------------------------------------------------------------------
    def verse_passages(self, cite: str, chapter: int, lo: int, hi: int) -> list[dict]:
        """The prose passages (searchable page kinds, media left out) whose text or footnotes link any of verses
        lo..hi of `cite` `chapter`, in book order: [{book, president, page, chapter?, title, para, section, text,
        link, refs, whole_chapter?, via_note?, source_talk?, book_id, section_key, element, subsection}]. refs: each linked
        range's overlap with lo..hi, or the chapter for a whole-chapter link; `via_note` when only a footnote of the
        passage links it; source_talk {talk_id ("talk_<id>"), title, date, speaker} when it is excerpted from a
        conference talk."""
        rows = self.db.select(
            "SELECT s.block_id, s.note_id, s.verse_start, s.verse_end, k.para, k.section, k.section_key, k.element, "
            "k.subsection, "
            "k.text, k.link, p.slug AS page, p.chapter_number, p.title, b.book_id, b.slug AS book, b.president, "
            "bs.talk_id, t.title AS talk_title, t.date AS talk_date, t.speaker AS talk_speaker FROM block_scripture s "
            "JOIN block k USING (block_id) JOIN page p USING (page_id) JOIN book b USING (book_id) "
            "LEFT JOIN block_source bs ON bs.block_id = s.block_id LEFT JOIN talk t ON t.talk_id = bs.talk_id "
            f"WHERE s.book = ? AND s.chapter = ? AND k.role = 'prose' AND k.decision != 'skip' "
            f"AND p.kind IN ({','.join('?' * len(PROSE_KINDS))}) ORDER BY s.block_id, s.seq",
            (cite, chapter, *PROSE_KINDS))
        by_block: dict[int, list] = {}
        for r in rows:
            by_block.setdefault(r["block_id"], []).append(r)
        out = []
        for links in by_block.values():
            links = [x for x in links if x["verse_start"] is None or (x["verse_start"] <= hi and x["verse_end"] >= lo)]
            if not links:
                continue
            r = links[0]
            item = {"book": r["book"], "president": r["president"], "page": r["page"]}
            if r["chapter_number"] is not None:
                item["chapter"] = r["chapter_number"]
            item.update(title=r["title"], para=r["para"], section=r["section"], text=r["text"], link=r["link"])
            if any(x["verse_start"] is None for x in links):
                item.update(refs=[format_reference(cite, chapter)], whole_chapter=True)
            else:
                item["refs"] = [format_reference(cite, chapter, max(a, lo), min(b, hi))
                                for a, b in sorted({(x["verse_start"], x["verse_end"]) for x in links})]
            if all(x["note_id"] is not None for x in links):
                item["via_note"] = True
            if r["talk_id"] is not None:
                item["source_talk"] = {"talk_id": talk_key(r["talk_id"]), "title": r["talk_title"],
                                       "date": r["talk_date"], "speaker": r["talk_speaker"]}
            item.update(book_id=r["book_id"], section_key=r["section_key"], element=r["element"],
                        subsection=r["subsection"])
            out.append(item)
        return out


def _page_ref(p: dict) -> dict:
    ref = {"page": p["slug"], "kind": p["kind"]}
    if p["chapter_number"] is not None:
        ref["chapter"] = p["chapter_number"]
    ref["title"] = p["title"]
    return ref
