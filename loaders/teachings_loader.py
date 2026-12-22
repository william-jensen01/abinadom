"""
Teachings loader: the PresidentsTeachings collection in Weaviate, one object per embedded paragraph of teachings.db
(table embed_unit), loaded incrementally (loaders/incremental.py): UUIDs are generate_uuid5 over
"teachings_<unit_key>", and a reload embeds only the paragraphs whose content_hash changed. The vector is made from
embed_unit.embed_text ("<president>: <page title>", the subsection heading, the paragraph).

Searched (BM25 and hybrid): text, subsection and title (the page title). Filterable as whole values: book (slug),
president, page (slug), kind (page kind), section_key, chapter_number, source_talk_id. A partial load (some books)
passes scope=("book", slugs) so the other books' objects stay.
"""
import sqlite3

from weaviate.classes.config import DataType, Property, Tokenization
from weaviate.util import generate_uuid5

from config.pipeline_config import WEAVIATE_TEACHINGS_COLLECTION
from loaders.incremental import IncrementalLoader, content_hash


def _field(name: str, data_type=DataType.TEXT) -> Property:
    """Filterable as a whole value, never keyword-searched."""
    return Property(name=name, data_type=data_type, tokenization=Tokenization.FIELD, index_searchable=False)


def _shown(name: str) -> Property:
    """Returned with results only: neither searched nor filtered."""
    return Property(name=name, data_type=DataType.TEXT, index_searchable=False, index_filterable=False)


def _words(name: str) -> Property:
    return Property(name=name, data_type=DataType.TEXT, tokenization=Tokenization.WORD)


PROPERTIES = [
    _field("book"), _field("president"), _field("page"), _field("kind"), _field("section_key"),
    _field("content_hash"), _field("doc_id_str"),
    Property(name="chapter_number", data_type=DataType.INT), Property(name="para", data_type=DataType.INT),
    Property(name="source_talk_id", data_type=DataType.INT),
    _words("text"), _words("subsection"), _words("title"),
    _shown("book_title"), _shown("section"), _shown("link"),
    _shown("source_talk_title"), _shown("source_talk_date"), _shown("source_talk_speaker"),
]

UNITS_SQL = (
    "SELECT u.unit_id, u.unit_key, u.para, u.text, u.embed_text, b.slug AS book, b.president, b.title AS book_title, "
    "p.slug AS page, p.kind, p.chapter_number, p.title, k.section, k.section_key, k.subsection, k.link, "
    "s.talk_id AS source_talk_id, t.title AS source_talk_title, t.date AS source_talk_date, "
    "t.speaker AS source_talk_speaker "
    "FROM embed_unit u JOIN page p ON p.page_id = u.page_id JOIN book b ON b.book_id = p.book_id "
    "JOIN block k ON k.block_id = u.block_id LEFT JOIN block_source s ON s.block_id = u.block_id "
    "LEFT JOIN talk t ON t.talk_id = s.talk_id ")


def read_units(path: str, books: list[str] | None = None) -> list[dict]:
    """The embed units of a built teachings.db (of `books` only, by slug, when given), in unit order."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        where = f"WHERE b.slug IN ({','.join('?' * len(books))}) " if books else ""
        return [dict(r) for r in conn.execute(UNITS_SQL + where + "ORDER BY u.unit_id", books or [])]
    except sqlite3.OperationalError:
        raise SystemExit(f"{path} is not built; run scripts/build_teachings.py first")
    finally:
        conn.close()


def teachings_uuid(unit_key: str) -> str:
    return str(generate_uuid5(f"teachings_{unit_key}"))


def prepare_unit(row: dict) -> tuple[str, dict]:
    """(text to embed, object properties) for one read_units row. Text properties without a value are "";
    integer ones are left out."""
    props = {k: row[k] or "" for k in ("book", "president", "book_title", "page", "kind", "section_key", "section",
                                       "subsection", "title", "text", "link", "source_talk_title",
                                       "source_talk_date", "source_talk_speaker")}
    props.update({k: row[k] for k in ("chapter_number", "source_talk_id") if row[k] is not None})
    # nothing that moves when a paragraph is added elsewhere (unit_id): every later one would count as changed
    props.update(para=row["para"], doc_id_str=row["unit_key"])
    text = row["embed_text"]
    props["content_hash"] = content_hash(text, props)
    return text, props


class TeachingsLoader(IncrementalLoader):
    NAME = WEAVIATE_TEACHINGS_COLLECTION
    PROPERTIES = PROPERTIES
    LABEL = "teachings paragraphs"
    PROBE_PROPERTIES = ["text"]
    SEARCH_PROPERTIES = None      # search_teachings (tools/teachings_tools.py) names none

    def uuid(self, row: dict) -> str:
        return teachings_uuid(row["unit_key"])

    def prepare(self, row: dict) -> tuple[str, dict]:
        return prepare_unit(row)

    def probe_query(self, props: dict) -> str:
        """The paragraph's first 12 words."""
        return " ".join(props["text"].split()[:12])
