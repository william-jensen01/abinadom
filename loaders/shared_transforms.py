"""
Shared data transformation utilities for all vector DB loaders.

Contains rich_metadata and all prepare_* functions (Weaviate/Qdrant native-list format).
Importable without installing weaviate-client or qdrant-client.
No DB-client dependencies — pure data transforms using stdlib and project models only.
"""

import logging
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, NamedTuple

sys.path.append(str(Path(__file__).parent.parent))

from config.pipeline_config import UNCHECKED_STORY_PARAGRAPH
from models.talk_metadata import TalkMetadata
from models.paragraph_data import ParagraphData, TalkParagraphs
from models.citation_data import CitationData, TalkCitations
from models.footnote_data import FootnoteData, TalkFootnotes
from models.validation_report import ValidationReport

logger = logging.getLogger(__name__)


# Type alias — kept as tuple to match the loader iteration pattern
TalkBundle = tuple[TalkMetadata, TalkParagraphs, TalkCitations, TalkFootnotes, ValidationReport]


# =============================================================================
# Metadata normalization helpers
# =============================================================================


def rich_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    """
    Normalize a metadata dict for Weaviate and Qdrant native array support.

    Rules applied:
      - None values: removed
      - Empty lists: removed (Weaviate rejects empty arrays for TEXT_ARRAY / INT_ARRAY)
      - Lists: kept as-is (no joining or flattening)
      - str / int / float / bool: kept as-is
    """
    return {k: v for k, v in meta.items() if v is not None and v != []}


# =============================================================================
# Transformation functions
# =============================================================================


def talk_vector_text(title: str | None, preview: str | None, kicker: str | None, topics: list[str] | None,
                     stories: list[str] | None = None) -> str:
    """Text embedded as the talk vector: title, blank line, preview, kicker, topics, story labels. Empty parts are
    left out."""
    text = title or ""
    body = [line for line in (preview, kicker) if line]
    if topics:
        body.append(f"Topics: {', '.join(topics)}")
    if stories:
        body.append(f"Stories: {'; '.join(' '.join(label.split()) for label in stories)}")
    if body:
        text += "\n\n" + "\n".join(body)
    return text



def prepare_talk_record(
    metadata: TalkMetadata,
    annotation_texts: list[str],
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    paragraphs: TalkParagraphs | None = None,
) -> tuple[str, dict[str, Any], str, list[float] | None]:
    """
    Transform a TalkMetadata into a (document, metadata, id, vector|None) tuple.

    Uses rich_metadata() so list fields (topics) are preserved as native Python lists.
    The generated questions and stories become flat arrays: likely_questions
    holds the question texts, stories the labels, story_paragraphs each story's paragraph.
    A story's paragraph number is kept only when the story passes the quote check against
    `paragraphs` (story_outcome() is "attached"); otherwise it is UNCHECKED_STORY_PARAGRAPH, so get_talk
    never points at a paragraph the quote wasn't found in.

    Args:
        metadata:         Talk metadata output for this talk.
        annotation_texts: Text strings from annotation paragraphs (may be empty).
        embed_fn:         Optional callable (list[str]) -> list[list[float]]. When None, vector is None.
        paragraphs:       The talk's paragraphs, for the story quote check.

    Returns:
        (document, metadata_dict, doc_id, vector|None)
    """
    by_number = {p.paragraph_number: p for p in paragraphs.paragraphs} if paragraphs is not None else {}
    document = talk_vector_text(metadata.title, metadata.talk_preview, metadata.kicker, metadata.topics,
                                [st["label"] for st in metadata.stories])
    raw_meta = asdict(metadata)
    raw_meta["likely_questions"] = [q["q"] for q in metadata.likely_questions]
    raw_meta["stories"] = [st["label"] for st in metadata.stories]
    raw_meta["story_paragraphs"] = [
        st["paragraph"] if story_outcome(st, by_number) == "attached" else UNCHECKED_STORY_PARAGRAPH for st in metadata.stories
    ]
    meta = rich_metadata(raw_meta)
    if annotation_texts:
        meta["annotations"] = "|".join(annotation_texts)
    doc_id = f"talk_{metadata.talk_id}"
    vector = embed_fn([document])[0] if embed_fn is not None else None
    return document, meta, doc_id, vector


def quote_text(s: str) -> str:
    """Normalise text for the story-quote check.

    The same rule the generation check used (scripts/talk_metadata/checks.py loose()):
    format characters (Unicode category Cf: soft hyphens, zero-width spaces) are dropped,
    curly quotes become straight, whitespace runs become one space.
    Case and punctuation still have to match. On SCI 55 + sci55-pv1, 21,786 of the 21,789
    quotes match exactly and the other 3 differ only in a curly apostrophe.
    """
    if not s.isascii():
        s = "".join(c for c in s if c < "\x80" or unicodedata.category(c) != "Cf")
        s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip()


def story_outcome(story: dict[str, Any], by_number: dict[int, Any]) -> str:
    """Where a story's pointer lands: "attached" when its quote appears in its paragraph's text
    (quote_text() on both sides), else "missing_paragraph", "annotation" or "quote_not_found".
    by_number maps paragraph_number -> paragraph."""
    para = by_number.get(story["paragraph"])
    if para is None:
        return "missing_paragraph"
    if para.source_type == "annotation":
        return "annotation"
    if quote_text(story["quote"]) not in quote_text(para.text):
        return "quote_not_found"
    return "attached"


def attach_talk_pointers(
    metadata: TalkMetadata | None,
    paragraphs: TalkParagraphs,
    stats: Counter | None = None,
) -> dict[int, dict[str, list[str]]]:
    """
    Map paragraph_number -> {"stories": [labels], "likely_questions": [questions]}.

    A story attaches to its paragraph only when its quote appears in that paragraph's text
    (quote_text() on both sides). A question attaches to its evidence paragraph. Pointers to
    an annotation paragraph (no paragraph record) or to a paragraph that doesn't exist stay
    on the talk only. Every pointer is counted in stats under "<stories|questions>_<outcome>",
    outcome one of attached, quote_not_found, annotation, missing_paragraph.
    """
    attached: dict[int, dict[str, list[str]]] = {}
    if metadata is None or not (metadata.stories or metadata.likely_questions):
        return attached
    stats = stats if stats is not None else Counter()
    by_number = {p.paragraph_number: p for p in paragraphs.paragraphs}

    def target(number: int, kind: str):
        para = by_number.get(number)
        if para is None:
            stats[f"{kind}_missing_paragraph"] += 1
        elif para.source_type == "annotation":
            stats[f"{kind}_annotation"] += 1
        else:
            return para
        return None

    for st in metadata.stories:
        outcome = story_outcome(st, by_number)
        stats[f"stories_{outcome}"] += 1
        if outcome == "attached":
            attached.setdefault(st["paragraph"], {}).setdefault("stories", []).append(st["label"])
    for q in metadata.likely_questions:
        para = target(q["evidence"], "questions")
        if para is None:
            continue
        stats["questions_attached"] += 1
        attached.setdefault(para.paragraph_number, {}).setdefault("likely_questions", []).append(q["q"])
    return attached


def format_pointer_stats(stats: Counter) -> list[str]:
    """Load-summary lines for attach_talk_pointers() counts (empty when nothing was counted)."""
    lines = []
    for kind in ("stories", "questions"):
        outcomes = {k[len(kind) + 1:]: v for k, v in sorted(stats.items()) if k.startswith(kind + "_")}
        if not outcomes:
            continue
        total = sum(outcomes.values())
        attached = outcomes.pop("attached", 0)
        missed = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in outcomes.items()) or "none"
        lines.append(f"{kind.capitalize()} on paragraphs: {attached} of {total} attached (talk only: {missed})")
    return lines


def prepare_paragraph_records(
    paragraphs: TalkParagraphs,
    talk_metadata: TalkMetadata | None = None,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    pointer_stats: Counter | None = None,
) -> tuple[list[tuple[str, dict[str, Any], str, list[float] | None]], list[str]]:
    """
    Transform TalkParagraphs into records, splitting by source_type.

    Uses rich_metadata() so list fields are preserved as native Python lists.
    Annotation paragraphs (source_type == "annotation") are excluded from records;
    their text is collected and returned for folding into talk metadata.

    Args:
        paragraphs:    Paragraph extraction output container.
        talk_metadata: Optional talk metadata. When provided, speaker_name,
            title, conference_year, and conference_month are injected into each
            paragraph record's metadata (with title_generated, true when that
            title is the generated one), and the talk's stories and likely
            questions that point at a paragraph are attached to it
            (attach_talk_pointers).
        embed_fn:      Optional callable (list[str]) -> list[list[float]]. When None, vector is None.
        pointer_stats: Optional Counter that attach_talk_pointers() adds its counts to.

    Returns:
        (list_of_records, annotation_texts)
    """
    records: list[tuple[str, dict[str, Any], str, list[float] | None]] = []
    annotation_texts: list[str] = []
    pointers = attach_talk_pointers(talk_metadata, paragraphs, pointer_stats)
    for para in paragraphs.paragraphs:
        if para.source_type == "annotation":
            annotation_texts.append(para.text)
            continue
        document = para.text
        raw_meta = asdict(para)
        meta = rich_metadata(raw_meta)
        if talk_metadata is not None:
            meta["speaker_name"] = talk_metadata.speaker_name
            meta["title"] = talk_metadata.title
            meta["title_generated"] = talk_metadata.title_generated
            meta["conference_year"] = talk_metadata.conference_year
            meta["conference_month"] = talk_metadata.conference_month
        meta.update(pointers.get(para.paragraph_number, {}))
        doc_id = f"para_{para.paragraph_id}"
        vector = embed_fn([document])[0] if embed_fn is not None else None
        records.append((document, meta, doc_id, vector))
    return records, annotation_texts


def prepare_citation_records(
    citations: TalkCitations,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
) -> list[tuple[str, dict[str, Any], str, list[float] | None]]:
    """
    Transform TalkCitations into records.

    Uses rich_metadata() so list fields (verse_list) are preserved as native Python lists.
    ALL citations are included regardless of whether their parent paragraph is an annotation.

    Args:
        citations: Citation extraction output container.
        embed_fn:  Optional callable (list[str]) -> list[list[float]]. When None, vector is None.

    Returns:
        List of (document, metadata, id, vector|None) tuples.
    """
    records: list[tuple[str, dict[str, Any], str, list[float] | None]] = []
    for cite in citations.citations:
        document = cite.context_window if cite.context_window else cite.citation_text_raw
        raw_meta = asdict(cite)
        meta = rich_metadata(raw_meta)
        doc_id = f"cite_{cite.citation_id}_{cite.paragraph_id}"
        vector = embed_fn([document])[0] if embed_fn is not None else None
        records.append((document, meta, doc_id, vector))
    return records


def prepare_footnote_records(
    footnotes: TalkFootnotes,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
) -> list[tuple[str, dict[str, Any], str, list[float] | None]]:
    """
    Transform TalkFootnotes into records.

    Uses rich_metadata() so list fields are preserved as native Python lists.

    Args:
        footnotes: Footnote extraction output container.
        embed_fn:  Optional callable (list[str]) -> list[list[float]]. When None, vector is None.

    Returns:
        List of (document, metadata, id, vector|None) tuples.
    """
    records: list[tuple[str, dict[str, Any], str, list[float] | None]] = []
    for fn in footnotes.footnotes:
        document = fn.context_window if fn.context_window else fn.footnote_text_raw
        raw_meta = asdict(fn)
        meta = rich_metadata(raw_meta)
        doc_id = f"fn_{fn.footnote_id}"
        vector = embed_fn([document])[0] if embed_fn is not None else None
        records.append((document, meta, doc_id, vector))
    return records


# =============================================================================
# Bundle preparation
# =============================================================================


def prepare_talk_bundle(
    metadata: TalkMetadata,
    paragraphs: TalkParagraphs,
    citations: TalkCitations,
    footnotes: TalkFootnotes,
    validation_report: ValidationReport,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    pointer_stats: Counter | None = None,
) -> dict[str, list[tuple[str, dict[str, Any], str, list[float] | None]]]:
    """
    Prepare a complete set of Weaviate/Qdrant records for a single talk across all 4 collections.

    Uses rich_metadata() throughout — list fields (topics, verse_list) are preserved as
    native Python lists rather than joined strings.

    If validation_report.is_valid is False:
        Log a WARNING and return empty lists for all 4 collections.

    Raises:
        ValueError: If embed_fn returns a different number of vectors than records.

    Args:
        metadata:           Talk metadata output.
        paragraphs:         Paragraph extraction output.
        citations:          Citation extraction output.
        footnotes:          Footnote extraction output.
        validation_report:  Validation output.
        embed_fn:           Optional callable (list[str]) -> list[list[float]]. When None, vector is None.
        pointer_stats:      Optional Counter for the story/question attachment counts (attach_talk_pointers).

    Returns:
        dict with keys "talks", "paragraphs", "citations", "footnotes",
        each mapping to a list of (document, metadata, id, vector|None) tuples.
    """
    if not validation_report.is_valid:
        logger.warning(
            "Skipping talk_id=%s — failed validation. Errors: %s",
            metadata.talk_id,
            validation_report.errors,
        )
        return {"talks": [], "paragraphs": [], "citations": [], "footnotes": []}

    # Phase 1: prepare all records WITHOUT embedding (embed_fn=None)
    paragraph_records, annotation_texts = prepare_paragraph_records(
        paragraphs, talk_metadata=metadata, embed_fn=None, pointer_stats=pointer_stats
    )
    talk_record = prepare_talk_record(metadata, annotation_texts, embed_fn=None, paragraphs=paragraphs)
    citation_records = prepare_citation_records(citations, embed_fn=None)
    footnote_records = prepare_footnote_records(footnotes, embed_fn=None)

    all_records = [talk_record] + paragraph_records + citation_records + footnote_records

    # Phase 2: batch-embed all documents in one call
    if embed_fn is not None:
        texts = [doc for doc, _meta, _id, _vec in all_records]
        vectors = embed_fn(texts)
        if len(vectors) != len(all_records):
            # Raise rather than skip: an empty result would let the caller count
            # the talk as loaded when nothing was written.
            raise ValueError(
                f"embed_fn returned {len(vectors)} vectors for {len(all_records)} "
                f"records (talk_id={metadata.talk_id})"
            )
        all_records = [
            (doc, meta, doc_id, vec)
            for (doc, meta, doc_id, _), vec in zip(all_records, vectors)
        ]

    # Phase 3: redistribute back into per-collection lists
    n_talk = 1
    n_para = len(paragraph_records)
    n_cite = len(citation_records)
    talk_recs = all_records[:n_talk]
    para_recs = all_records[n_talk : n_talk + n_para]
    cite_recs = all_records[n_talk + n_para : n_talk + n_para + n_cite]
    fn_recs   = all_records[n_talk + n_para + n_cite :]

    return {
        "talks": talk_recs,
        "paragraphs": para_recs,
        "citations": cite_recs,
        "footnotes": fn_recs,
    }


class PreparedTalk(NamedTuple):
    """A talk's records ready to load, built wherever there is CPU to spare (an extraction worker).

    records:       prepare_talk_bundle() output; a record's vector is a list of floats, the float32 bytes
                   of a cached vector (config.embedding.vector_from_blob), or None when it still has to be embedded.
    pointer_stats: this talk's attach_talk_pointers() counts.
    """
    talk_id: int
    records: dict[str, list[tuple[str, dict[str, Any], str, Any]]]
    pointer_stats: Counter


def prepare_talk(
    bundle: TalkBundle,
    lookup: Callable[[list[str]], list[bytes | None]] | None = None,
) -> PreparedTalk:
    """
    Build a talk's records without embedding them; lookup (config.embedding.CacheLookup) fills in the
    vectors the embedding cache already holds, as float32 bytes. The loader embeds the rest.
    """
    stats: Counter = Counter()
    records = prepare_talk_bundle(*bundle, embed_fn=None, pointer_stats=stats)
    if lookup is not None:
        flat = [(key, i) for key, rows in records.items() for i in range(len(rows))]
        if flat:
            blobs = lookup([records[key][i][0] for key, i in flat])
            for (key, i), blob in zip(flat, blobs):
                if blob is not None:
                    doc, meta, doc_id, _ = records[key][i]
                    records[key][i] = (doc, meta, doc_id, blob)
    return PreparedTalk(bundle[0].talk_id, records, stats)


def record_document(key: str, props: dict[str, Any]) -> str | None:
    """
    The text a stored object was embedded from, rebuilt from its properties.

    key: a WEAVIATE_COLLECTION_NAMES key (talks, paragraphs, citations, footnotes), or verses, chapters
    (WEAVIATE_SCRIPTURE_COLLECTION_NAMES), hymns or teachings. The inverse of how each loader picks the text it embeds,
    so scripts/seed_embedding_cache.py can file an object's stored vector under that text. None for any other key.
    """
    if key == "talks":
        return talk_vector_text(props.get("title"), props.get("talk_preview"), props.get("kicker"),
                                props.get("topics"), props.get("stories"))
    if key == "paragraphs":
        return props.get("text")
    if key == "citations":
        return props.get("context_window") or props.get("citation_text_raw")
    if key == "footnotes":
        return props.get("context_window") or props.get("footnote_text_raw")
    if key == "verses":
        return props.get("context_window")
    if key == "chapters":
        return chapter_text(props.get("reference"), props.get("title"), props.get("intro"), props.get("summary"))
    if key == "hymns":
        return hymn_text(props.get("title"), props.get("lyrics"), props.get("topics"))
    if key == "teachings":
        return teachings_text(props.get("president"), props.get("title"), props.get("subsection"), props.get("text"))
    return None


def load_talk_bundles(bundles: list[TalkBundle], loader) -> dict:
    """Load a list of talk bundles into the given loader. Returns a summary dict."""
    skipped_talks = []
    talks_inserted = 0
    paragraphs_inserted = 0
    citations_inserted = 0
    footnotes_inserted = 0

    for metadata, paragraphs, citations, footnotes, validation_report in bundles:
        if not validation_report.is_valid:
            skipped_talks.append(metadata.talk_id)
            continue
        loader.load((metadata, paragraphs, citations, footnotes, validation_report))
        talks_inserted += 1
        paragraphs_inserted += sum(
            1 for p in paragraphs.paragraphs if p.source_type != "annotation"
        )
        citations_inserted += len(citations.citations)
        footnotes_inserted += len(footnotes.footnotes)

    # Drain any records the loader buffered internally (no-op for non-buffering loaders)
    loader.flush()

    return {
        "talks_inserted": talks_inserted,
        "paragraphs_inserted": paragraphs_inserted,
        "citations_inserted": citations_inserted,
        "footnotes_inserted": footnotes_inserted,
        "skipped_talks": skipped_talks,
        "skipped_count": len(skipped_talks),
    }


# =============================================================================
# Scriptures
# =============================================================================

class ScriptureBundle(NamedTuple):
    """One unit of a scripture load (a book, a JST-only book, or the front matter), read out of scripture.db.

    verses:     canonical verse rows, ordered by (chapter, verse). Keys: book, book_uri, cite_abbr, volume, chapter,
                verse, text, aid, footnote_count, jst_refs (list[str]), has_jst (bool)
    jst_verses: the `F` JST verse rows in JST numbering. Keys: book, book_uri, cite_abbr, volume, chapter, verse,
                text, kjv_refs (list[str])
    chapters:   chapter/section/document pages. Keys: page_uri, book (or None), volume, number (or None),
                cite_abbr (or None), title, summary, intro, kind, verse_count
    """
    verses: list
    jst_verses: list
    chapters: list


def _records(pending: list, skip, embed_fn) -> list[tuple[str, dict[str, Any], str, list[float] | None]]:
    """pending = [(embed string, metadata, doc_id)]: drop the skipped ones, then embed the rest in one call."""
    pending = [(text, rich_metadata(meta), doc_id) for text, meta, doc_id in pending if not (skip and skip(doc_id))]
    vectors = embed_fn([p[0] for p in pending]) if embed_fn is not None and pending else [None] * len(pending)
    return [(*p, vec) for p, vec in zip(pending, vectors)]


def prepare_verse_records(
    verses: list[dict],
    jst_verses: list[dict],
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    radius: int = 1,
    skip: Callable[[str], bool] | None = None,
) -> list[tuple[str, dict[str, Any], str, list[float] | None]]:
    """
    Transform scripture verse rows into (document, metadata, doc_id, vector|None) tuples for ScriptureVerses.

    Canonical verses embed "{book} {chapter}:{verse}\\n{prev}\\n{this}\\n{next}": the window holds `radius` neighbours
    each side, never crosses a chapter, and is stored as `context_window`. JST (`F`) verses embed alone as
    "JST {book} {chapter}:{verse}\\n{text}". `skip(doc_id)` drops a record already loaded before anything is embedded;
    windows are built from the whole chapter, so skipping never changes the rest.
    """
    pending = []
    chapters: dict[Any, list[dict]] = {}
    for v in verses:
        chapters.setdefault((v["book_uri"], v["chapter"]), []).append(v)
    for chapter in chapters.values():
        for i, v in enumerate(chapter):
            doc_id = f"verse_{v['book_uri']}_{v['chapter']}_{v['verse']}"
            near = chapter[max(0, i - radius): i + radius + 1]
            window = f"{v['book']} {v['chapter']}:{v['verse']}\n" + "\n".join(n["text"] for n in near)
            pending.append((window, {
                "variant": "standard", "book": v["book"], "book_uri": v["book_uri"], "cite_abbr": v["cite_abbr"],
                "volume": v["volume"], "chapter": v["chapter"], "verse": v["verse"],
                "reference": f"{v['cite_abbr']} {v['chapter']}:{v['verse']}", "text": v["text"],
                "has_jst": bool(v.get("has_jst")), "jst_refs": list(v.get("jst_refs") or []), "aid": v.get("aid"),
                "footnote_count": v.get("footnote_count", 0), "context_window": window, "doc_id_str": doc_id,
            }, doc_id))
    for j in jst_verses:
        doc_id = f"jst_{j['book_uri']}_{j['chapter']}_{j['verse']}"
        window = f"JST {j['book']} {j['chapter']}:{j['verse']}\n{j['text']}"
        pending.append((window, {
            "variant": "jst", "book": j["book"], "book_uri": j["book_uri"], "cite_abbr": j["cite_abbr"],
            "volume": j["volume"], "chapter": j["chapter"], "verse": j["verse"],
            "reference": f"JST {j['cite_abbr']} {j['chapter']}:{j['verse']}", "text": j["text"],
            "kjv_refs": list(j.get("kjv_refs") or []), "footnote_count": 0, "context_window": window,
            "doc_id_str": doc_id,
        }, doc_id))
    return _records(pending, skip, embed_fn)


def chapter_text(reference: str, title: str | None, intro: str | None, summary: str | None) -> str:
    """Text embedded for a ScriptureChapters object: "{reference}: {title}\n{intro}\n{summary}", empty parts as ""."""
    return f"{reference}: {title or ''}\n{intro or ''}\n{summary or ''}"


def hymn_text(title: str, lyrics: str, topics: list[str] | None) -> str:
    """Text embedded for a Hymns object: title, blank line, lyrics, then "Topics: ..." when it has any."""
    return f"{title}\n\n{lyrics}" + (f"\n\nTopics: {', '.join(topics)}" if topics else "")


def teachings_text(president: str, title: str, subsection: str | None, text: str) -> str:
    """Text embedded for a PresidentsTeachings object (teachings.db embed_unit.embed_text): "<president>: <page
    title>", the subsection heading when there is one, and the paragraph, one per line."""
    return "\n".join(x for x in (f"{president}: {title}", subsection, text) if x)


def prepare_chapter_records(
    chapters: list[dict],
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    skip: Callable[[str], bool] | None = None,
) -> list[tuple[str, dict[str, Any], str, list[float] | None]]:
    """
    Transform chapter/section/document page rows into ScriptureChapters tuples.

    The reference is "{cite_abbr} {number}" ("Alma 32", "D&C 45"); a page with no book or number (front matter) is
    referenced by its title. The vector is over "{reference}: {title}\\n{intro}\\n{summary}".
    """
    pending = []
    for c in chapters:
        doc_id = f"chapter_{c['page_uri']}"
        has_number = c.get("cite_abbr") and c.get("number") is not None
        reference = f"{c['cite_abbr']} {c['number']}" if has_number else c["title"]
        text = chapter_text(reference, c.get("title"), c.get("intro"), c.get("summary"))
        pending.append((text, {
            "book": c.get("book"), "volume": c.get("volume"), "chapter": c.get("number"), "reference": reference,
            "title": c.get("title"), "summary": c.get("summary"), "intro": c.get("intro"), "kind": c["kind"],
            "verse_count": c.get("verse_count", 0), "uri": c["page_uri"], "doc_id_str": doc_id,
        }, doc_id))
    return _records(pending, skip, embed_fn)
