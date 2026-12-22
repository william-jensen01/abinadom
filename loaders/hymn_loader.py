"""
Hymn loader: the Hymns collection in Weaviate, one object per hymn record (book, number), loaded incrementally
(loaders/incremental.py): UUIDs are generate_uuid5 over "hymn_<book>_<number>", and a reload embeds only the records
whose content_hash changed.

Searched (BM25 and hybrid): title, lyrics (every stanza) and topics (the tags). about (byline, background and
principles of the hymn's "About the Hymns" page) is searched only when query_properties names it, and is not embedded:
searched by default, its prose outranks the words people remember of other hymns. Notes, credits and the other
properties are not searchable. topic_runs and section_runs hold every run of consecutive lowercase words of each
tag and of the section, so a filter matches whole words in sequence, ignoring case.
"""
import json

from weaviate.classes.config import DataType, Property, Tokenization
from weaviate.util import generate_uuid5

from config.hymn_books import SEARCH_PROPERTIES, word_runs
from config.pipeline_config import WEAVIATE_HYMNS_COLLECTION
from loaders.incremental import IncrementalLoader, content_hash
from loaders.shared_transforms import hymn_text


def _field(name: str, data_type=DataType.TEXT) -> Property:
    """Filterable as a whole value, never keyword-searched."""
    return Property(name=name, data_type=data_type, tokenization=Tokenization.FIELD, index_searchable=False)


PROPERTIES = [
    _field("book"), _field("number"), _field("slug"), _field("section"), _field("arrangement_of"),
    _field("topic_runs", DataType.TEXT_ARRAY), _field("section_runs", DataType.TEXT_ARRAY),
    _field("content_hash"), _field("doc_id_str"),
    Property(name="title", data_type=DataType.TEXT, tokenization=Tokenization.WORD),
    Property(name="lyrics", data_type=DataType.TEXT, tokenization=Tokenization.WORD),
    Property(name="topics", data_type=DataType.TEXT_ARRAY, tokenization=Tokenization.WORD),
    Property(name="about", data_type=DataType.TEXT, tokenization=Tokenization.WORD),    # one paragraph per line
    Property(name="stanzas_json", data_type=DataType.TEXT, index_searchable=False, index_filterable=False),
    Property(name="sort", data_type=DataType.INT),     # hymns.db order: book, then position in the book
]


def hymn_uuid(book: str, number: str) -> str:
    return str(generate_uuid5(f"hymn_{book}_{number}"))


def prepare_hymn(row: dict) -> tuple[str, dict]:
    """(text to embed, object properties) for one `hymn` row of hymns.db."""
    stanzas = json.loads(row["stanzas_json"])
    topics = json.loads(row["topics_json"])
    lyrics = "\n\n".join(s["text"] for s in stanzas)
    arrangement_of = (f"{row['arrangement_of_book']}/{row['arrangement_of_number']}"
                      if row.get("arrangement_of_book") else "")
    props = {
        "book": row["book_slug"], "number": row["number"], "slug": row["slug"], "title": row["title"],
        "section": row["section"] or "", "topics": topics, "lyrics": lyrics, "stanzas_json": row["stanzas_json"],
        "topic_runs": sorted({r for t in topics for r in word_runs(t)}), "section_runs": word_runs(row["section"]),
        "arrangement_of": arrangement_of, "sort": row["hymn_id"],
        "doc_id_str": f"hymn_{row['book_slug']}_{row['number']}",
    }
    if row.get("about_json"):
        about = json.loads(row["about_json"])
        props["about"] = "\n".join(p for part in ("byline", "background", "principles") for p in about.get(part, []))
    text = hymn_text(row["title"], lyrics, topics)
    props["content_hash"] = content_hash(text, props)
    return text, props


class HymnLoader(IncrementalLoader):
    NAME = WEAVIATE_HYMNS_COLLECTION
    PROPERTIES = PROPERTIES
    LABEL = "hymns"
    PROBE_PROPERTIES = ["title", "lyrics"]
    SEARCH_PROPERTIES = SEARCH_PROPERTIES

    def uuid(self, row: dict) -> str:
        return hymn_uuid(row["book_slug"], row["number"])

    def prepare(self, row: dict) -> tuple[str, dict]:
        return prepare_hymn(row)

    def probe_query(self, props: dict) -> str:
        """The first line of the lyrics, the title when there are none."""
        return next((line for line in (props.get("lyrics") or "").split("\n") if line.strip()), props["title"])
