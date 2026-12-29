"""Derive scenario checks from the SQLite dbs: expected values come from the data, never from what a tool returns.

    pipenv run python scripts/scenarios_generate.py [--db-dir /srv/projects/lds-sci-mcp/db] [--seed 55]

Writes scenarios/generated/<tool>.toml (one file per tool, replaced on every run). Sampling is spread over decades,
speakers and books and stable across SCI releases: candidates are ranked by a hash of the seed and their stable id
(talk id, book/chapter/verse; see Pick), never by list position, so an item picked from one release is picked from
the next too while it still qualifies and no new item outranks it. Each scenario's `source` says which rows its expected
values came from. Paragraphs are not stored in the dbs: they are what the pipeline's extractor
(extractors/paragraphs.process_talk_paragraphs) makes of talkbody.TextRaw, minus annotation paragraphs, as the
loader does. Citation records likewise: core citations with no anchor in the talk HTML are never loaded
(Data.citation_gap), and scenarios built from Weaviate's citation records leave them out.

Opens the dbs read-only (sqlite `mode=ro`). Hand-written scenarios live in scenarios/handwritten.toml and
scenarios/from_experience.toml; known_fail markers are kept in KNOWN_FAIL below so regeneration keeps them.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import hashlib
import inspect
import re
import sqlite3
import sys
from array import array
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "scenarios" / "generated"
DEFAULT_DB_DIR = os.environ.get("SCI_TEST_DB_DIR") or os.environ.get("SCI_DB_DIR") or str(ROOT / "db")
VERSION = os.environ.get("SCI_DB_VERSION", "55")

# Scenarios that fail against the server for a reason found and confirmed to be a server/data bug (not a wrong
# check). Keyed by scenario id: the reason, or (reason, [targets]) when it fails only on some targets (prod runs an
# older image than main). The generator writes them as `known_fail` / `known_fail_targets`.
KNOWN_FAIL: dict[str, str | tuple[str, list[str]]] = {
    "corpus_stats.citations_total": (
        "71 core.db citations of 35 conference talks have no anchor in the talk's HTML, so the pipeline loads no "
        "citation record for them (it warns 'citation IDs in DB but not in HTML'); e.g. talk 2723 has 13 in core.db "
        "and get_talk_citations returns none. find_by_scripture misses those talks; get_citing_talks (core.db) has them. "
        "Other citation scenarios leave these citations out (Data.citation_gap)"),
    "get_talk_citations.unloaded": (
        "every core.db citation of this talk lacks an anchor in the talk's HTML, so the pipeline loads none of them "
        "(it warns 'citation IDs in DB but not in HTML') and get_talk_citations returns 'No citations found'. Same "
        "data gap as corpus_stats.citations_total"),
    "find_by_scripture.unnamed_verse_in_span": (
        "find_by_scripture matches a citation whose verse_start..verse_end (core MinVerse..MaxVerse) spans the verse, "
        "so a citation of scattered verses is reported for verses it does not name: for JS—H 1:11 it adds talks 1352 "
        "(cites 10,13), 7576 (6,12) and 7577 (10,18). The citation's own verse list (core citation_verse) should "
        "decide"),
    "find_by_scripture.abbreviation": (
        "the prod image (built 2026-11-16) predates 8b17a11 (2026-11-19), which resolves abbreviations like 'D&C' "
        "and '1 Ne.' to core book ids; on prod they return 'No talks found citing that scripture.'", ["prod"]),
}


def norm(s) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(s).lower()))


def ro(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise SystemExit(f"missing {path}")
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def span(a, b) -> str:
    return str(a) if b is None or b == a else f"{a}–{b}"


_GAP: dict = {}


def _gap_init(db_dir: str) -> None:
    logging.disable(logging.WARNING)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from db import Database
    from extractors.citations import fetch_all_books
    _GAP["content"] = Database(str(Path(db_dir) / f"content.{VERSION}.db"))
    _GAP["core"] = Database(str(Path(db_dir) / f"core.{VERSION}.db"))
    _GAP["books"] = fetch_all_books(_GAP["core"])


def _gap_worker(talk_ids: list[int]) -> dict[int, set[int]]:
    """The pipeline's paragraphs -> contexts -> citations steps (extractors/pipeline.process_talk_pipeline) for each
    talk; returns the talks with core citation ids that yield no loaded citation."""
    from config.schemas import PARAGRAPH_CONFIG
    from extractors.citations import fetch_citations_for_talk, process_talk_citations
    from extractors.html_parsing_utils import ParagraphHTMLContext
    from extractors.paragraphs import process_talk_paragraphs
    content, core, books = _GAP["content"], _GAP["core"], _GAP["books"]
    parser = PARAGRAPH_CONFIG.get("html_parser", "html.parser")
    out = {}
    for tid in talk_ids:
        db_ids = {r["ID"] for r in fetch_citations_for_talk(core, tid)}
        tp, _ = process_talk_paragraphs(content, tid, PARAGRAPH_CONFIG)
        loaded: set[int] = set()
        if tp is not None:
            ctx = {p.paragraph_id: ParagraphHTMLContext(p.text_raw, parser) for p in tp.paragraphs if p.text_raw}
            try:
                tc, _ = process_talk_citations(core, tid, tp.paragraphs, books, PARAGRAPH_CONFIG, contexts=ctx)
                loaded = {c.citation_id for c in tc.citations}
            except Exception:       # the pipeline loads no citations for the talk then
                pass
        if db_ids - loaded:
            out[tid] = db_ids - loaded
    return out


def _gap_cache_file(db_dir: Path) -> Path:
    """Where citation_gap's answer is kept between runs. The name is a hash of everything the answer comes from (both
    dbs' contents, the extractors and what they import, the HTML parsers), so a change to any of them is a new file."""
    from importlib.metadata import version
    h = hashlib.sha256(repr((sys.version, version("beautifulsoup4"), version("html5lib"))).encode())
    for f in (_gap_init, _gap_worker):
        h.update(inspect.getsource(f).encode())
    code = [p for d in ("extractors", "config", "db", "utils", "models") for p in sorted((ROOT / d).glob("*.py"))]
    for path in [*code, db_dir / f"content.{VERSION}.db", db_dir / f"core.{VERSION}.db"]:
        with open(path, "rb") as f:
            h.update(path.name.encode() + hashlib.file_digest(f, "sha256").digest())
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "lds-sci-mcp"
    return cache / f"citation_gap-{h.hexdigest()[:32]}.json"


class Data:
    def __init__(self, db_dir: Path):
        self.core = ro(db_dir / f"core.{VERSION}.db")
        self.content = ro(db_dir / f"content.{VERSION}.db")
        self.scr = ro(db_dir / "scripture.db")
        self.db_dir = db_dir
        self._paras: dict[int, list[str]] = {}
        self._minimal: dict[int, str] | None = None
        self._df: Counter | None = None
        self._talks_with: dict[str, list[int]] | None = None
        self._words: list[str] | None = None
        self._gap: dict[int, set[int]] | None = None
        self._generated: dict[int, sqlite3.Row] | None = None

    def q(self, conn, sql, *args):
        return conn.execute(sql, args).fetchall()

    # -- talks ---------------------------------------------------------------
    TALK_SQL = """SELECT t.ID, t.Title, t.Date, s.GivenNames, s.LastNames, c.Year, c.Annual, cs.Description AS sess,
                         cs.Abbr AS sess_abbr, c.ID AS conf_id
                  FROM talk t JOIN speaker s ON s.ID = t.SpeakerID JOIN conference_talk ct ON ct.TalkID = t.ID
                  JOIN conf_session cs ON cs.ID = ct.SessionID JOIN conference c ON c.ID = cs.ConferenceID"""

    def conference_talks(self):
        return self.q(self.core, self.TALK_SQL + " ORDER BY t.ID")

    @staticmethod
    def speaker_name(r) -> str:
        g, l = (r["GivenNames"] or "").strip(), (r["LastNames"] or "").strip()
        return f"{g} {l}" if g and l else (l or g or "Unknown Speaker")

    @staticmethod
    def month(r) -> str:
        return "April" if r["Annual"] == "A" else "October"

    def numbered_paragraphs(self, talk_id: int) -> list[tuple[int, str]]:
        """(paragraph_number, text) of the talk's paragraphs as the pipeline extracts and loads them (annotation
        paragraphs left out; the loader stores the extractor's paragraph_number)."""
        if talk_id not in self._paras:
            from db import Database
            from config.schemas import PARAGRAPH_CONFIG
            from extractors.paragraphs import process_talk_paragraphs
            tp, _ = process_talk_paragraphs(Database(str(self.db_dir / f"content.{VERSION}.db")), talk_id,
                                            PARAGRAPH_CONFIG)
            self._paras[talk_id] = [(p.paragraph_number, p.text) for p in (tp.paragraphs if tp else [])
                                    if p.source_type != "annotation"]
        return self._paras[talk_id]

    def paragraphs(self, talk_id: int) -> list[str]:
        """The talk's paragraph texts as the pipeline extracts and loads them (annotation paragraphs left out)."""
        return [t for _, t in self.numbered_paragraphs(talk_id)]

    def generated(self) -> dict[int, sqlite3.Row]:
        """core talk_generated rows by talk id (the generated talk metadata the build wrote). Empty
        when the db has no such table (built before it existed): talks then keep the Church's values."""
        if self._generated is None:
            has = self.q(self.core, "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'talk_generated'")
            self._generated = {r["talk_id"]: r for r in self.q(self.core, "SELECT * FROM talk_generated")} if has else {}
        return self._generated

    def church_preview(self, talk_id: int) -> str | None:
        rows = self.q(self.core, "SELECT talk_preview FROM talk_metadata WHERE talk_id = ?", talk_id)
        return rows[0][0] if rows else None

    def citation_gap(self) -> dict[int, set[int]]:
        """{conference talk id: core citation ids the pipeline loads no record for}. Decided as the pipeline decides:
        extractors.citations.process_talk_citations over the extractor's paragraphs (annotation paragraphs included,
        as the loader keeps their citations); a core citation row it returns no CitationData for is not loaded (it
        warns 'citation IDs in DB but not in HTML'). Talks run in parallel; the result is cached for the run, and on
        disk (_gap_cache_file) for the next ones."""
        if self._gap is None:
            cached = _gap_cache_file(self.db_dir)
            if cached.exists():
                self._gap = {int(t): set(ids) for t, ids in json.loads(cached.read_text()).items()}
                return self._gap
            ids = [r[0] for r in self.q(self.core, "SELECT DISTINCT c.TalkID FROM citation c JOIN conference_talk ct "
                                                   "ON ct.TalkID = c.TalkID ORDER BY 1")]
            from concurrent.futures import ProcessPoolExecutor
            chunks = [ids[i::32] for i in range(32)]
            self._gap = {}
            with ProcessPoolExecutor(min(8, os.cpu_count() or 1), initializer=_gap_init,
                                     initargs=(str(self.db_dir),)) as ex:
                for part in ex.map(_gap_worker, chunks):
                    self._gap.update(part)
            cached.parent.mkdir(parents=True, exist_ok=True)
            tmp = cached.with_suffix(f".{os.getpid()}.tmp")     # another run never reads half a file
            tmp.write_text(json.dumps({t: sorted(ids) for t, ids in self._gap.items()}))
            tmp.replace(cached)
        return self._gap

    def gap_citations(self) -> set[int]:
        return set().union(*self.citation_gap().values())

    def touches_gap(self, core_book_id: int, chapter: int, verse: int | None = None) -> bool:
        """Whether an unloaded citation (citation_gap) is in this chapter and, given a verse, names it or spans it
        (MinVerse..MaxVerse; no verses = the whole chapter): expected values there would count a citation the
        server has no record of."""
        if not hasattr(self, "_gap_rows"):
            ids = sorted(self.gap_citations())
            rows = self.q(self.core, f"SELECT ID, BookID, Chapter, MinVerse, MaxVerse FROM citation WHERE ID IN "
                                     f"({','.join('?' * len(ids))})", *ids) if ids else []
            named = defaultdict(set)
            for cid, v in (self.q(self.core, f"SELECT CitationID, Verse FROM citation_verse WHERE CitationID IN "
                                             f"({','.join('?' * len(ids))})", *ids) if ids else []):
                named[cid].add(v)
            self._gap_rows = [(r["BookID"], r["Chapter"], r["MinVerse"], r["MaxVerse"], named[r["ID"]]) for r in rows]
        for b, ch, lo, hi, named in self._gap_rows:
            if b != core_book_id or ch != chapter:
                continue
            if verse is None or verse in named or lo is None or hi is None or lo <= verse <= hi:
                return True
        return False

    def minimal_texts(self) -> dict[int, str]:
        if self._minimal is None:
            self._minimal = {r[0]: norm(r[1] or "") for r in self.q(self.content, "SELECT TalkID, TextMinimal FROM talkbody")}
        return self._minimal

    def talks_with(self) -> dict[str, list[int]]:
        """The talks whose body holds each word."""
        if self._talks_with is None:
            self._talks_with = defaultdict(list)
            for talk_id, t in self.minimal_texts().items():
                for w in set(t.split()):
                    self._talks_with[w].append(talk_id)
        return self._talks_with

    def doc_freq(self) -> Counter:
        """In how many talk bodies each word occurs."""
        if self._df is None:
            self._df = Counter({w: len(ids) for w, ids in self.talks_with().items()})
        return self._df

    def talks_containing(self, phrase: str) -> int:
        n, texts = norm(phrase), self.minimal_texts()
        # the first and last word may be part of a longer one there, those between are whole words: only the talks
        # that hold the least common of them can hold the phrase
        inner = n.split()[1:-1]
        ids = min((self.talks_with().get(w, ()) for w in inner), key=len) if inner else texts
        return sum(n in texts[i] for i in ids)

    def talks_nearly_containing(self, words: list[str], changed: int) -> set[int]:
        """The talks whose body holds `words` in a row with at most `changed` of them different."""
        if self._words is None:
            self._words, self._at, self._starts, self._ids = [], defaultdict(lambda: array("I")), [], []
            for talk_id, text in self.minimal_texts().items():
                self._starts.append(len(self._words))
                self._ids.append(talk_id)
                for w in text.split():
                    self._at[w].append(len(self._words))
                    self._words.append(w)
        # such a passage has at least one of any changed + 1 words in place: look around the least common ones
        rare = sorted(range(len(words)), key=lambda i: len(self._at.get(words[i], ())))[:changed + 1]
        starts = {at - i for i in rare for at in self._at.get(words[i], ()) if at >= i}
        return {self._ids[bisect_right(self._starts, at) - 1] for at in starts
                if sum(a != b for a, b in zip(words, self._words[at:at + len(words)])) <= changed}

    # -- scripture -----------------------------------------------------------
    def book(self, cite_abbr: str):
        return self.q(self.scr, "SELECT * FROM book WHERE cite_abbr = ?", cite_abbr)[0]

    def verse(self, book_id: int, chapter: int, verse: int):
        return self.q(self.scr, "SELECT v.*, c.summary FROM verse v JOIN chapter c ON c.chapter_id = v.chapter_id "
                                "WHERE v.book_id = ? AND v.chapter = ? AND v.verse = ?", book_id, chapter, verse)[0]

    def citing(self, core_book_id: int, chapter: int, verses: list[int]):
        """(titled talks {id: (title, date, is_conference)}, untitled talk ids) citing these verses (non-JST
        citations), from core.db citation + citation_verse."""
        rows = self.q(self.core, f"""SELECT DISTINCT c.TalkID, t.Title, t.Date,
                   EXISTS (SELECT 1 FROM conference_talk ct WHERE ct.TalkID = c.TalkID) AS conf
                   FROM citation c JOIN citation_verse cv ON cv.CitationID = c.ID JOIN talk t ON t.ID = c.TalkID
                   WHERE c.BookID = ? AND c.Chapter = ? AND cv.Verse IN ({','.join('?' * len(verses))})
                   AND IFNULL(c.Flag, '') != 'J'""", core_book_id, chapter, *verses)
        titled = {r["TalkID"]: (r["Title"], r["Date"], bool(r["conf"])) for r in rows if r["Title"]}
        return titled, {r["TalkID"] for r in rows if not r["Title"]} - titled.keys()

    def has_jst_links(self, book_id: int, chapter: int, verse: int) -> bool:
        """A Bible verse whose citing talks the tools also gather through JST (jst footnotes, appendix passages)."""
        jst_fn = self.q(self.scr, "SELECT 1 FROM footnote_ref r JOIN footnote f ON f.footnote_id = r.footnote_id "
                                  "JOIN verse v ON v.verse_id = f.verse_id WHERE v.book_id = ? AND v.chapter = ? "
                                  "AND v.verse = ? AND r.category = 'jst' LIMIT 1", book_id, chapter, verse)
        cmp_ = self.q(self.scr, "SELECT 1 FROM jst_passage_ref WHERE rel = 'compare' AND target_book_id = ? AND "
                                "target_chapter <= ? AND COALESCE(target_chapter_end, target_chapter) >= ? LIMIT 1",
                      book_id, chapter, chapter)
        return bool(jst_fn or cmp_)


# ---------------------------------------------------------------------------
# Scenario builders
# ---------------------------------------------------------------------------

def sc(id_, tool, args, checks, source, **extra):
    s = {"id": id_, "tool": tool, "args": args, "source": source, "checks": checks}
    s.update(extra)
    if id_ in KNOWN_FAIL:
        kf = KNOWN_FAIL[id_]
        s["known_fail"], targets = (kf, None) if isinstance(kf, str) else kf
        if targets:
            s["known_fail_targets"] = list(targets)
    return s


def measure(id_, tool, args, expect, source, set_name):
    """A measure: called with limit 20, its expected item's rank recorded under `set_name`; never a pass or fail."""
    if id_ in KNOWN_FAIL:
        raise SystemExit(f"KNOWN_FAIL names {id_!r}, a measure: measures never fail")
    return {"id": id_, "tool": tool, "args": {**args, "limit": 20}, "source": source, "measure": set_name,
            "expect": expect, "checks": []}


HOLDOUT = ".holdout"


class Pick:
    """Stable sampling: candidates are ranked by sha256(seed, label, the candidate's stable id) and the lowest wins.
    A release that adds rows changes a pick only if a new candidate outranks it or it stops qualifying; list order
    and pool size don't matter (a seeded RNG over list positions would reshuffle every pick when rows are added).
    `key` must give an id that names the item across releases (talk id, book/chapter/verse), never a count."""

    def __init__(self, seed: str):
        self.seed = seed

    def order(self, items, key, label: str) -> list:
        h = lambda x: hashlib.sha256(f"{self.seed}:{label}:{key(x)!r}".encode()).digest()
        return sorted(items, key=h)

    def one(self, items, key, label: str):
        items = list(items)
        if not items:
            raise SystemExit(f"no candidates for {label}")
        return self.order(items, key, label)[0]

    def some(self, items, n: int, key, label: str) -> list:
        return self.order(items, key, label)[:n]


TALK = lambda r: r["ID"]


def by_decade(talks, pick: Pick, label: str, per=1, decades=range(1940, 2030, 10), pred=lambda r: True):
    buckets = defaultdict(list)
    for r in talks:
        if pred(r):
            buckets[r["Year"] // 10 * 10].append(r)
    out = []
    for d in decades:
        out += pick.some(buckets[d], per, TALK, f"{label}:{d}")
    return out


def quote_sentence(d: Data, talk_id: int, pick: Pick, rare_words: int = 0) -> str | None:
    """A sentence of the talk (60–170 chars, a whole plain sentence) whose wording occurs in no other talk body.
    rare_words: how many of its words (4+ letters) must be in at most 1% of talk bodies."""
    paras = d.paragraphs(talk_id)
    cands = []
    for p in paras[1:-1] or paras:
        for s in re.split(r"(?<=[.!?”])\s+", p):
            s = s.strip()
            # a whole plain sentence: starts with a capital, no scripture refs or numbers, no brackets
            if (60 <= len(s) <= 170 and len(norm(s).split()) >= 10 and s[:1].isupper()
                    and not re.search(r"[\d()\[\]]", s)):
                cands.append(s)
    cands = pick.order(cands, lambda s: s, f"sentence:{talk_id}")
    if rare_words:
        df, n_docs = d.doc_freq(), len(d.minimal_texts())
        cands = [s for s in cands if sum(len(w) >= 4 and w.isalpha() and df[w] <= 0.01 * n_docs
                                         for w in set(norm(s).split())) >= rare_words]
    for s in cands[:25]:
        if d.talks_containing(s) == 1:
            return s
    return None


def distinctive_sentence(d: Data, talk_id: int, pick: Pick) -> str | None:
    """quote_sentence with at least two rare words: keyword search ranks by words, not phrases, so a sentence of
    only common words is not a fair keyword lookup."""
    return quote_sentence(d, talk_id, pick, rare_words=2)


def talk_header(d: Data, r) -> tuple[list[str], str]:
    """get_talk's header lines and Stories line ("" when none) for talk r, from the data: core talk/speaker/
    conference/conf_session, and talk_generated for the best title (marked "(descriptive title)" when
    generated), content_type, the best preview (on one line, labelled "Preview (generated summary)" when generated)
    and the stories, each with its paragraph number only when its quote is in that paragraph's extractor text (the
    loader's check; otherwise the label alone). A talk with no talk_generated row keeps the Church's title and
    preview (core talk_metadata) and has no content type or stories."""
    g = d.generated().get(r["ID"])
    title = (g["title"] if g else r["Title"]) or ""
    if g and g["title_generated"]:
        title += " (descriptive title)"
    lines = [f"Speaker: {d.speaker_name(r)}", f"Title: {title}", f"Conference: {d.month(r)} {r['Year']}",
             f"Session: {r['sess']}"]
    if g and g["content_type"]:
        lines.append(f"Content type: {g['content_type']}")
    preview = g["talk_preview"] if g else d.church_preview(r["ID"])
    if preview:
        label = "Preview (generated summary)" if g and g["preview_generated"] else "Preview"
        lines.append(f"{label}: " + " ".join(preview.split()))
    stories = json.loads(g["stories"]) if g else []
    if not stories:
        return lines, ""
    from loaders.shared_transforms import quote_text
    paras = dict(d.numbered_paragraphs(r["ID"]))
    items = []
    for st in stories:
        label = " ".join(st["label"].split())
        text = paras.get(st["paragraph"])
        checked = text is not None and quote_text(st["quote"]) in quote_text(text)
        items.append(f"{label} (¶{st['paragraph']})" if checked else label)
    return lines, "Stories: " + "; ".join(items)


def talk_checks(d: Data, r) -> list | None:
    """text_startswith (header + Stories line) and talk_body checks for get_talk on talk r; None when the talk's
    paragraphs can't be told apart in the output (no paragraphs, or a paragraph holding a blank line)."""
    paras = d.numbered_paragraphs(r["ID"])
    if not paras or any("\n\n" in t for _, t in paras):
        return None
    lines, story_line = talk_header(d, r)
    start = "\n".join(lines) + "\n\n" + (story_line + "\n\n" if story_line else "")
    return [
        {"type": "text_startswith", "value": start},
        {"type": "talk_body", "header_lines": len(lines), "stories": story_line, "numbered": True,
         "count": len(paras), "first": f"¶{paras[0][0]} {paras[0][1]}", "last": f"¶{paras[-1][0]} {paras[-1][1]}"},
    ]


TALK_SOURCE = ("core talk/speaker/conference/conf_session and talk_generated (best title, content_type, preview, "
               "stories) for talk {id}; paragraphs and their numbers: extractor over content talkbody {id} "
               "(annotation paragraphs dropped)")


def gen_get_talk(d: Data, pick: Pick, talks) -> list:
    out = []
    picks = by_decade(talks, pick, "talk", decades=(1940, 1960, 1980, 2000, 2020))
    for r in picks:
        checks = talk_checks(d, r)
        if checks:
            out.append(sc(f"get_talk.{r['Year']}.talk_{r['ID']}", "get_talk", {"talk_id": f"talk_{r['ID']}"}, checks,
                          TALK_SOURCE.format(id=r["ID"])))
    # bare numeric id is accepted too
    r = picks[-1]
    title_line = talk_header(d, r)[0][1]
    out.append(sc(f"get_talk.numeric_id.{r['ID']}", "get_talk", {"talk_id": str(r["ID"])},
                  [{"type": "text_startswith", "value": f"Speaker: {d.speaker_name(r)}\n{title_line}\n"}],
                  f"core talk {r['ID']} (best title: talk_generated); the docstring accepts '8820' as well as "
                  f"'talk_8820'"))
    gen = d.generated()
    if gen:
        untitled = [r for r in talks if gen.get(r["ID"]) and gen[r["ID"]]["title_generated"]
                    and talk_checks(d, r)]
        r = pick.one(untitled, TALK, "untitled")
        out.append(sc(f"get_talk.untitled.talk_{r['ID']}", "get_talk", {"talk_id": f"talk_{r['ID']}"},
                      talk_checks(d, r),
                      f"core talk {r['ID']} is titled {r['Title']!r}; talk_generated title_generated = 1. "
                      + TALK_SOURCE.format(id=r["ID"])))
        r = next((t for t in talks if t["ID"] == 1), None)
        if r is not None and gen.get(1) and talk_checks(d, r):
            from loaders.shared_transforms import quote_text
            paras = dict(d.numbered_paragraphs(1))
            held = [st for st in json.loads(gen[1]["stories"])
                    if st["paragraph"] in paras and quote_text(st["quote"]) in quote_text(paras[st["paragraph"]])]
            out.append(sc("get_talk.stories.talk_1", "get_talk", {"talk_id": "talk_1"}, talk_checks(d, r) + [
                {"type": "text_contains", "value": [f"\n\n¶{st['paragraph']} {paras[st['paragraph']]}" for st in held]
                 + [f"{' '.join(st['label'].split())} (¶{st['paragraph']})" for st in held]},
            ], f"talk_generated stories of talk 1 ({len(held)} whose quote is in its paragraph's extractor text; "
               f"the sugar factory decision is ¶16). " + TALK_SOURCE.format(id=1)))
    non_conf = d.q(d.core, "SELECT ID FROM talk WHERE ID NOT IN (SELECT TalkID FROM conference_talk) "
                           "AND Title != '' ORDER BY ID")
    nc = pick.one(non_conf, TALK, "non_conference")["ID"]
    max_id = d.q(d.core, "SELECT MAX(ID) FROM talk")[0][0]
    out += [
        sc("get_talk.error.bad_format", "get_talk", {"talk_id": "abc"},
           [{"type": "error_message", "contains": ["Invalid talk_id", "abc"]}], "no talk id is non-numeric"),
        sc("get_talk.error.unknown_id", "get_talk", {"talk_id": f"talk_{max_id + 100000}"},
           [{"type": "error_message", "contains": "No talk found"}], f"core talk MAX(ID) = {max_id}"),
        sc(f"get_talk.error.non_conference.{nc}", "get_talk", {"talk_id": f"talk_{nc}"},
           [{"type": "error_message", "contains": "No talk found"}],
           f"core talk {nc} has no conference_talk row (get_talk serves conference talks only)"),
    ]
    return out


EXACT_QUOTE_SAMPLE = 20


# Short quotes and longer ones are measured apart: with one word of six or seven wrong, little is left to find them by.
# {set: (fewest words, most words, sample size)}. Of 60 short quotes, a change from 35% to 61% ranked first (what #59's
# word minimum did) is 16 quotes, three times the chance difference between two samples; of 40, only 2.4 times. Longer
# quotes are found more evenly, so 40 do.
MISREMEMBERED = {"misremembered_short": (6, 10, 60), "misremembered_long": (11, 30, 40)}

# Ordinary words that stand in for one another in a sentence remembered wrong: a word becomes another of its line.
SAME_KIND = [line.split() for line in """
    the a an this that our your my his her their every
    some many all most any few several
    i we you he she they
    me us him them
    of in on at by for with from to into through about upon among
    and but or so yet
    because when while if as though since until where
    is was are were
    has have had
    will would can could may might should must shall
    do does did
    not never
    very so truly really quite
    even just only also still
    now then here there
    how why
    said told asked
    see know think feel believe
    make give take bring
    good great new old little wonderful
    more less
    who which what
""".strip().splitlines()]
# Any other word becomes an ordinary one with the same ending. Those of the last line serve as noun and as verb.
SAME_ENDING = [(ending, words.split()) for ending, words in (
    ("ing", "working giving looking making living coming helping turning"),
    ("ed", "asked wanted turned called worked needed looked helped"),
    ("ly", "surely simply clearly quickly gladly greatly mostly kindly"),
    ("s", "things days times places friends hands words years"),
    ("", "work help hope need change place call care turn look"))]


def ordinary_words(word: str) -> list[str]:
    """The words `word` can be misremembered as."""
    for kind in SAME_KIND:
        if word in kind:
            return kind
    return next(words for ending, words in SAME_ENDING if word.endswith(ending))


def misremember(sentence: str, pick: Pick) -> tuple[str, list[str]] | None:
    """(the sentence with one word in five replaced, at least one, by an ordinary word it doesn't hold; what was
    replaced). Which words and by what comes from the hash. Names stay as they are, so a capitalised word is replaced
    only when it is a common little word. None when too few words can be replaced."""
    tokens = sentence.split()
    held = set(norm(sentence).split())
    places = {}
    for i, token in enumerate(tokens):
        m = re.fullmatch(r"(\W*)([A-Za-z]+)(\W*)", token)
        if m and (m[2].islower() or any(m[2].lower() in kind for kind in SAME_KIND)):
            places[i] = m
    n = max(1, round(len(norm(sentence).split()) / 5))
    if len(places) < n:
        return None
    changes = []
    for i in sorted(pick.some(places, n, lambda i: i, f"misremember:{sentence}")):
        before, word, after = places[i].groups()
        options = [w for w in ordinary_words(word.lower()) if w not in held and w != "an"]   # "an" fits few next words
        if not options:
            return None
        new = pick.one(options, lambda w: w, f"word:{i}:{sentence}")
        held.add(new)
        if new == "i" or (word[0].isupper() and (i == 0 or word != "I")):
            new = new.capitalize()
        tokens[i] = before + new + after
        changes.append(f"{word} -> {new}")
    return " ".join(tokens), changes


def misremembered_quote(d: Data, talk_id: int, pick: Pick, fewest: int, most: int) -> tuple | None:
    """(sentence, the same misremembered, what was replaced) of the talk: a whole plain sentence of so many words that
    no other talk body holds, not even with as many words different as were replaced (it would answer as well)."""
    paras = d.paragraphs(talk_id)
    cands = {s for p in paras[1:-1] or paras for s in re.split(r"(?<=[.!?”])\s+", p.strip())
             if fewest <= len(norm(s).split()) <= most and s[:1].isupper()
             and re.search(r"(?<!\b[A-Z])(?<!\b[DMJS]r)(?<!\bMrs)[.!?]”?$", s)     # not cut off after "David O." or “wise”
             and not re.search(r"[\d()\[\]]", s)}
    for s in pick.order(cands, lambda s: s, f"sentence:{talk_id}"):
        altered = misremember(s, pick)
        if (altered and d.talks_containing(s) == 1
                and d.talks_nearly_containing(norm(altered[0]).split(), len(altered[1])) == {talk_id}):
            return s, *altered
    return None


def misremembered_measures(d: Data, pick: Pick, talks, exclude: set[int]) -> list:
    """A sentence of a talk with one word in five wrong, on default paragraph search: short and longer ones, each a
    corpus-wide sample and its holdout. No talk is used twice, nor any of `exclude`."""
    out, used = [], set(exclude)
    for name, (fewest, most, size) in MISREMEMBERED.items():
        for suffix in ("", HOLDOUT):
            n = 0
            for r in pick.order([r for r in talks if r["ID"] not in used], TALK, name + suffix):
                found = misremembered_quote(d, r["ID"], pick, fewest, most)
                if not found:
                    continue
                sentence, query, changes = found
                used.add(r["ID"])
                out.append(measure(f"search.{name}{'_holdout' if suffix else ''}.talk_{r['ID']}", "search",
                                   {"query": query, "collection": "paragraphs"},
                                   {"path": "results", "key": "talk_id", "value": f"talk_{r['ID']}",
                                    "contains": {"snippet": sentence}},
                                   f"sentence of talk {r['ID']} ({r['Year']}) paragraph text (extractor over content "
                                   f"talkbody), changed here: {', '.join(changes)}; no other talkbody.TextMinimal "
                                   f"holds it, or comes as close to the changed wording", name + suffix))
                n += 1
                if n == size:
                    break
    return out


def quote_sample(d: Data, pick: Pick, talks, label: str, exclude=frozenset()) -> list:
    """EXACT_QUOTE_SAMPLE (talk row, sentence): conference talks in hash order, each with its first quote_sentence."""
    out = []
    for r in pick.order([r for r in talks if r["ID"] not in exclude], TALK, label):
        s = quote_sentence(d, r["ID"], pick)
        if s:
            out.append((r, s))
        if len(out) == EXACT_QUOTE_SAMPLE:
            break
    return out


def exact_quote_measures(d: Data, pick: Pick, talks) -> list:
    """An exact sentence of a talk on default paragraph search, flat (exact_quote_default) and grouped by talk
    (exact_quote_grouped), over a corpus-wide sample and its holdout; then the misremembered ones, of other talks."""
    out = []
    main = quote_sample(d, pick, talks, "exact_quote_default")
    held = quote_sample(d, pick, talks, "exact_quote_default" + HOLDOUT, exclude={r["ID"] for r, _ in main})
    for suffix, sample in (("", main), (HOLDOUT, held)):
        for r, s in sample:
            src = (f"sentence of talk {r['ID']} ({r['Year']}) paragraph text (extractor over content talkbody); its "
                   f"wording occurs in no other talkbody.TextMinimal")
            tag = "_holdout" if suffix else ""
            out.append(measure(f"search.exact_quote{tag}.talk_{r['ID']}", "search",
                               {"query": s, "collection": "paragraphs"},
                               {"path": "results", "key": "talk_id", "value": f"talk_{r['ID']}",
                                "contains": {"snippet": s}}, src, "exact_quote_default" + suffix))
            out.append(measure(f"search.exact_quote_grouped{tag}.talk_{r['ID']}", "search",
                               {"query": s, "collection": "paragraphs", "group_by_talk": True},
                               {"path": "groups", "key": "talk_id", "value": f"talk_{r['ID']}"}, src,
                               "exact_quote_grouped" + suffix))
    return out + misremembered_measures(d, pick, talks, {r["ID"] for r, _ in main + held})


SELF_RETRIEVAL_SAMPLE = 10


def gen_self_retrieval(d: Data, pick: Pick, talks) -> list:
    """Vector-only search (alpha 1) for a record's own embedded text finds that record in the top 3: catches missing
    or broken vectors, a wrong embedding model or prefix, or vectors made from the wrong text. The text is built as
    the loader builds it (prepare_talk_record over extract_talk_metadata; the extractor's paragraph text;
    prepare_verse_records over the scripture store); records whose text isn't unique are skipped."""
    from db import Database
    from extractors.talk_metadata import extract_talk_metadata, fetch_all_talks
    from loaders.shared_transforms import prepare_talk_record, prepare_verse_records
    from scripts.run_scripture_pipeline import read_store
    out = []
    conf_ids = {r["ID"] for r in talks}
    docs = {}
    for row in fetch_all_talks(Database(str(d.db_dir / f"core.{VERSION}.db"))):
        md = extract_talk_metadata(row)
        if md.talk_id in conf_ids:
            docs[md.talk_id] = prepare_talk_record(md, [])[0]
    doc_count = Counter(docs.values())
    unique = [r for r in talks if r["ID"] in docs and doc_count[docs[r["ID"]]] == 1]
    for r in pick.some(unique, SELF_RETRIEVAL_SAMPLE, TALK, "self_retrieval_talk"):
        out.append(sc(f"search.self_retrieval.talks.talk_{r['ID']}", "search",
                      {"query": docs[r["ID"]], "collection": "talks", "alpha": 1.0, "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{r['ID']}", "k": 3},
        ], f"talk {r['ID']}'s vector text: prepare_talk_record over extract_talk_metadata (core talk, talk_generated "
           f"best values and story labels); no other conference talk has the same text"))
    found = []
    for r in pick.order(talks, TALK, "self_retrieval_paragraph"):
        paras = d.numbered_paragraphs(r["ID"])
        texts = Counter(norm(t) for _, t in paras)
        cands = [(n, t) for n, t in paras if norm(t) and texts[norm(t)] == 1]
        for n, t in pick.order(cands, lambda x: x[0], f"self_retrieval_paragraph:{r['ID']}"):
            if d.talks_containing(t) == 1:
                found.append((r, n, t))
                break
        if len(found) == SELF_RETRIEVAL_SAMPLE:
            break
    for r, n, t in found:
        out.append(sc(f"search.self_retrieval.paragraphs.talk_{r['ID']}_p{n}", "search",
                      {"query": t, "collection": "paragraphs", "alpha": 1.0, "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{r['ID']}", "k": 3,
             "contains": {"snippet": t}},
        ], f"paragraph {n} of talk {r['ID']}: its extractor text, which the loader embeds as is; occurs in no other "
           f"talkbody.TextMinimal and once in the talk"))
    _, units = read_store(str(d.db_dir / "scripture.db"))
    verses = [rec for _, u in units for rec in prepare_verse_records(u.verses, u.jst_verses)]
    vdoc = Counter(rec[0] for rec in verses)
    vcands = [rec for rec in verses if vdoc[rec[0]] == 1]
    for doc, meta, doc_id, _ in pick.some(vcands, SELF_RETRIEVAL_SAMPLE, lambda rec: rec[2], "self_retrieval_verse"):
        out.append(sc(f"search.self_retrieval.verses.{norm(meta['reference']).replace(' ', '_')}", "search",
                      {"query": doc, "collection": "scripture_verses", "alpha": 1.0, "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "reference", "value": meta["reference"], "k": 3},
        ], f"{doc_id}'s vector text: prepare_verse_records over the scripture store (read_store of scripture.db); "
           f"no other verse record has the same text"))
    return out


def gen_search(d: Data, pick: Pick, talks) -> list:
    out = []
    # --- phrase lookups: a sentence found in exactly one talk body ---
    phrase_talks = by_decade(talks, pick, "phrase", per=1, decades=(1940, 1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020))
    found = []
    for r in phrase_talks:
        s = distinctive_sentence(d, r["ID"], pick)
        if s:
            found.append((r, s))
    for r, s in found[::2]:
        out.append(sc(f"search.phrase_keyword.talk_{r['ID']}", "search",
                      {"query": s, "collection": "paragraphs", "limit": 5, "alpha": 0.0}, [
            {"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{r['ID']}", "k": 3,
             "contains": {"snippet": s}},
        ], f"sentence of talk {r['ID']} ({r['Year']}) paragraph text (extractor over content talkbody); "
           f"its wording occurs in no other talkbody.TextMinimal"))
    out += exact_quote_measures(d, pick, talks)

    # --- title lookup on the talks collection ---
    titles = Counter(norm(r["Title"]) for r in talks)
    tcands = [r for r in talks if titles[norm(r["Title"])] == 1 and len(norm(r["Title"]).split()) >= 4]
    for r in by_decade(tcands, pick, "title", decades=(1960, 2010)):
        out.append(sc(f"search.title.talk_{r['ID']}", "search",
                      {"query": r["Title"], "collection": "talks", "alpha": 0.0, "query_properties": ["title"],
                       "limit": 5},
                      [{"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{r['ID']}", "k": 3}],
                      f"core talk {r['ID']} title; no other conference talk has this title"))

    # --- filters (browse: empty query) ---
    by_speaker = defaultdict(list)
    for r in talks:
        by_speaker[d.speaker_name(r)].append(r)
    names = list(by_speaker)
    scands = []
    for name, rs in by_speaker.items():
        last = (rs[0]["LastNames"] or "").strip()
        # speakers whose last talk is before 2016: a new release adds none of their talks
        if 15 <= len(rs) <= 80 and last and sum(last in n for n in names) == 1 and max(r["Year"] for r in rs) < 2016:
            scands.append((name, last, rs))
    first = lambda x: min(r["Year"] for r in x[2])
    spk = lambda x: x[0]
    for name, last, rs in [pick.one([x for x in scands if first(x) < 1960], spk, "speaker_early"),
                           pick.one([x for x in scands if first(x) >= 1980], spk, "speaker_late")]:
        out.append(sc(f"search.filter_speaker.{norm(last).replace(' ', '_')}", "search",
                      {"query": "", "collection": "talks", "speaker": last, "limit": 20}, [
            {"type": "num", "path": "total", "eq": len(rs)},
            {"type": "all", "path": "results[].speaker_name", "op": "eq", "value": name},
            {"type": "len", "path": "results", "eq": min(20, len(rs))},
        ], f"core: {len(rs)} conference talks by speaker '{name}'; no other speaker's name contains '{last}'"))
        out.append(sc(f"search.filter_speaker_query.{norm(last).replace(' ', '_')}", "search",
                      {"query": "the Savior's love", "collection": "paragraphs", "speaker": last, "limit": 10}, [
            {"type": "all", "path": "results[].speaker_name", "op": "eq", "value": name},
            {"type": "within", "path": "results[].talk_id", "values": [f"talk_{r['ID']}" for r in rs]},
        ], f"core: the {len(rs)} conference talks by '{name}'"))

    conf = defaultdict(list)
    for r in talks:
        conf[(r["Year"], d.month(r))].append(r)
    ym = lambda k: k
    for (y, m) in [pick.one([k for k in conf if k[0] < 1970], ym, "conf_early"),
                   pick.one([k for k in conf if 1990 <= k[0] < 2020], ym, "conf_late")]:
        rs = conf[(y, m)]
        out.append(sc(f"search.filter_conference.{y}_{m}", "search",
                      {"query": "", "collection": "talks", "year": y, "season": m, "limit": 20}, [
            {"type": "num", "path": "total", "eq": len(rs)},
            {"type": "all", "path": "results[].conference_year", "op": "eq", "value": y},
            {"type": "all", "path": "results[].conference_month", "op": "eq", "value": m},
            {"type": "within", "path": "results[].talk_id", "values": [f"talk_{r['ID']}" for r in rs]},
        ], f"core: {len(rs)} conference_talk rows in the {m} {y} conference (Annual {'A' if m == 'April' else 'S'})"))
    # session (exact session abbr) within one year
    y, m = pick.one([k for k in conf if 1980 <= k[0] < 2020], ym, "session")
    sess = Counter(r["sess_abbr"] for r in conf[(y, m)])
    abbr = sorted(sess)[0]
    rs_all = [r for r in talks if r["Year"] == y and r["sess_abbr"] == abbr]
    out.append(sc(f"search.filter_session.{y}.{norm(abbr).replace(' ', '_')}", "search",
                  {"query": "", "collection": "talks", "year": y, "session": abbr, "limit": 20}, [
        {"type": "num", "path": "total", "eq": len(rs_all)},
        {"type": "within", "path": "results[].talk_id", "values": [f"talk_{r['ID']}" for r in rs_all]},
    ], f"core: {len(rs_all)} conference talks in {y} sessions with conf_session.Abbr '{abbr}'"))
    # year range
    lo, hi = 1985, 1987
    rs = [r for r in talks if lo <= r["Year"] <= hi]
    out.append(sc(f"search.filter_year_range.{lo}_{hi}", "search",
                  {"query": "", "collection": "talks", "year_from": lo, "year_to": hi, "limit": 20}, [
        {"type": "num", "path": "total", "eq": len(rs)},
        {"type": "all", "path": "results[].conference_year", "op": "ge", "value": lo},
        {"type": "all", "path": "results[].conference_year", "op": "le", "value": hi},
    ], f"core: {len(rs)} conference talks with conference.Year {lo}–{hi}"))
    # hybrid query + year filter on paragraphs; every hit in that year
    out.append(sc("search.filter_year_query.1975", "search",
                  {"query": "repentance and forgiveness", "year": 1975, "limit": 10}, [
        {"type": "all", "path": "results[].conference_year", "op": "eq", "value": 1975},
        {"type": "within", "path": "results[].talk_id", "values": [f"talk_{r['ID']}" for r in talks if r["Year"] == 1975]},
    ], "core: conference talks of 1975"))
    # paragraphs of one conference year: the extractor's count for every talk of the year
    y = 1957
    n = sum(len(d.paragraphs(r["ID"])) for r in talks if r["Year"] == y)
    out.append(sc(f"search.paragraph_total.{y}", "search", {"query": "", "collection": "paragraphs", "year": y,
                                                             "limit": 1},
                  [{"type": "num", "path": "total", "eq": n}],
                  f"extractor paragraphs (annotations dropped) of the {sum(r['Year'] == y for r in talks)} "
                  f"conference talks of {y}"))
    # cites_scripture=True: each hit's talk has citations in core
    unloaded = d.gap_citations()
    cited = {r[1] for r in d.q(d.core, "SELECT ID, TalkID FROM citation") if r[0] not in unloaded}
    out.append(sc("search.filter_cites_scripture.1990", "search",
                  {"query": "prayer", "year": 1990, "cites_scripture": True, "limit": 10}, [
        {"type": "within", "path": "results[].talk_id", "values": sorted(f"talk_{t}" for t in cited
                                                                         if any(r["ID"] == t and r["Year"] == 1990
                                                                                for r in talks))},
        {"type": "all", "path": "results[].conference_year", "op": "eq", "value": 1990},
    ], "core: 1990 conference talks with at least one loaded citation row (one with an anchor in the HTML)"))
    # sort_by on the talks collection: first is the earliest / latest talk date
    dates = sorted({r["Date"] for r in talks})
    for order, dt in (("date_asc", dates[0]), ("date_desc", dates[-1])):
        ids = [f"talk_{r['ID']}" for r in talks if r["Date"] == dt]
        out.append(sc(f"search.sort.{order}", "search", {"query": "", "collection": "talks", "sort_by": order,
                                                          "limit": 1},
                      [{"type": "within", "path": "results[].talk_id", "values": ids},
                       {"type": "num", "path": "total", "eq": len(talks)}],
                      f"core: the {len(ids)} conference talks dated {dt} ({'earliest' if order == 'date_asc' else 'latest'})"))

    # --- scripture collections ---
    vols = d.q(d.scr, "SELECT volume_id, title FROM volume ORDER BY sort")
    all_verse_norm = Counter(norm(r[0]) for r in d.q(d.scr, "SELECT text FROM verse"))
    for vol in [vols[1], vols[2], vols[3]]:
        cands = d.q(d.scr, "SELECT v.*, b.cite_abbr FROM verse v JOIN book b ON b.book_id = v.book_id WHERE "
                           "b.volume_id = ? AND length(v.text) BETWEEN 90 AND 220 ORDER BY v.verse_id", vol[0])
        v = pick.one([c for c in cands if all_verse_norm[norm(c["text"])] == 1], lambda c: c["verse_id"],
                     f"verse_text:{vol[0]}")
        ref = f"{v['cite_abbr']} {v['chapter']}:{v['verse']}"
        out.append(sc(f"search.verse_text.{norm(ref).replace(' ', '_')}", "search",
                      {"query": v["text"], "collection": "scripture_verses", "alpha": 0.0, "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "reference", "value": ref, "k": 3,
             "contains": {"snippet": v["text"]}},
        ], f"scripture verse {v['verse_id']} ({ref}) text; no other verse has the same text"))
    summaries = d.q(d.scr, "SELECT c.*, b.cite_abbr FROM chapter c JOIN book b ON b.book_id = c.book_id "
                           "WHERE c.summary IS NOT NULL AND c.summary != '' ORDER BY c.chapter_id")
    first_clause = Counter(norm(c["summary"].split("—")[0]) for c in summaries)
    sc_cands = [c for c in summaries if first_clause[norm(c["summary"].split("—")[0])] == 1
                and 40 <= len(c["summary"].split("—")[0]) <= 120]
    for c in pick.some(sc_cands, 2, lambda c: c["chapter_id"], "chapter_summary"):
        ref = f"{c['cite_abbr']} {c['number']}"
        clause = c["summary"].split("—")[0]
        out.append(sc(f"search.chapter_summary.{norm(ref).replace(' ', '_')}", "search",
                      {"query": clause, "collection": "scripture_chapters", "alpha": 0.0, "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "reference", "value": ref, "k": 3},
        ], f"scripture chapter {c['chapter_id']} ({ref}) summary, first clause; unique among chapter summaries"))
    alma = d.book("Alma")
    out.append(sc("search.verse_book_filter.alma", "search",
                  {"query": "faith", "collection": "scripture_verses", "book": "Alma", "limit": 10}, [
        {"type": "all", "path": "results[].reference", "op": "startswith", "value": "Alma "},
        {"type": "all", "path": "results[].chapter", "op": "le", "value": alma["num_chapters"]},
        {"type": "len", "path": "results", "eq": 10},
    ], f"scripture book {alma['book_id']} (Alma, cite_abbr 'Alma', {alma['num_chapters']} chapters)"))

    out += gen_search_generated_metadata(d, pick, talks)
    out += gen_self_retrieval(d, pick, talks)

    # --- refusals ---
    out += [
        sc("search.error.unknown_collection", "search", {"query": "faith", "collection": "sermons"},
           [{"type": "error_message", "contains": ["Unknown collection", "sermons"]}], "collections: config"),
        sc("search.error.empty_query_no_filter", "search", {"query": "   "},
           [{"type": "error_message", "contains": "Provide a query"}], "docstring"),
        sc("search.error.group_by_talks", "search", {"query": "faith", "collection": "talks", "group_by_talk": True},
           [{"type": "error_message", "contains": "group_by_talk"}], "docstring: group_by_talk is paragraphs only"),
        sc("search.error.book_on_paragraphs", "search", {"query": "faith", "book": "Alma"},
           [{"type": "error_message", "contains": "scripture"}], "docstring: book applies to scripture collections"),
        sc("search.error.sort_citations", "search", {"query": "", "collection": "citations", "sort_by": "date_desc"},
           [{"type": "error_message", "contains": "sort_by"}], "citations have no date field"),
        sc("search.error.content_type_on_paragraphs", "search", {"query": "faith", "content_type": "sermon"},
           [{"type": "error_message", "contains": ["content_type", "talks"]}],
           "docstring: content_type describes a whole talk, talks collection only"),
        sc("search.error.bad_content_type", "search", {"query": "faith", "collection": "talks",
                                                        "content_type": "homily"},
           [{"type": "error_message", "contains": ["content_type", "homily"]}],
           "content types: sermon, brief_remarks, report, read_for_speaker, prayer, sustaining, other"),
        sc("search.error.bad_variant", "search", {"query": "faith", "collection": "scripture_verses",
                                                   "variant": "apocrypha"},
           [{"type": "error_message", "contains": ["variant", "apocrypha"]}], "variants: standard, jst, both"),
    ]
    return out


GENERATED_FLAGS = ("title_generated", "preview_generated", "kicker_generated", "topics_generated")


def talk_field_checks(gen, rs) -> list:
    """Each talk result's preview, kicker and first story label (talk_generated best values; contained, so
    whitespace differences don't count), and which results carry stories_generated: the talks with stories."""
    checks = []
    for r in rs:
        g = gen[r["ID"]]
        stories = json.loads(g["stories"])
        contains = {"preview": g["talk_preview"] or "", "kicker": g["kicker"] or ""}
        if stories:
            contains["stories"] = stories[0]["label"]
        checks.append({"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{r['ID']}",
                       "k": len(rs), "contains": contains})
    checks.append({"type": "where", "path": "results", "key": "talk_id", "field": "stories_generated",
                   "values": [f"talk_{r['ID']}" for r in rs if json.loads(gen[r["ID"]]["stories"])]})
    return checks


TALK_STORY_SAMPLE = 40
QUESTION_SAMPLE = 40
PROPERTY_SAMPLE = 20


def story_label_sample(pick: Pick, gen, talks, label: str = "talk_story", n: int = TALK_STORY_SAMPLE,
                       exclude=frozenset()) -> list:
    """n (talk id, story), one per talk, from every conference talk's stories whose label is unique among all labels
    and has at least three content words: a corpus-wide sample for default talk search."""
    from scripts.talk_metadata.checks import STOPWORDS
    conf_ids = {r["ID"] for r in talks}
    label_count = Counter(norm(st["label"]) for g in gen.values() for st in json.loads(g["stories"]))
    cands = [(tid, st) for tid, g in gen.items() if tid in conf_ids and tid not in exclude
             for st in json.loads(g["stories"])
             if label_count[norm(st["label"])] == 1
             and sum(len(w) >= 3 and w not in STOPWORDS for w in norm(st["label"]).split()) >= 3]
    out, seen = [], set()
    for tid, st in pick.order(cands, lambda x: (x[0], x[1]["label"]), label):
        if tid not in seen:
            seen.add(tid)
            out.append((tid, st))
        if len(out) == n:
            break
    return out


def question_sample(d: Data, pick: Pick, gen, talks, label: str = "question_default", n: int = QUESTION_SAMPLE,
                    exclude=frozenset()) -> list:
    """n (talk id, question, evidence paragraph number, paragraph text), one per talk, from every conference talk's
    likely questions whose text is unique among all questions and whose evidence paragraph is loaded (extractor text
    on one line, so the snippet check can compare it)."""
    conf_ids = {r["ID"] for r in talks}
    q_count = Counter(norm(q["q"]) for g in gen.values() for q in json.loads(g["likely_questions"]))
    cands = [(tid, q) for tid, g in gen.items() if tid in conf_ids and tid not in exclude
             for q in json.loads(g["likely_questions"]) if q_count[norm(q["q"])] == 1]
    out, seen = [], set()
    for tid, q in pick.order(cands, lambda x: (x[0], x[1]["q"]), label):
        if tid in seen:
            continue
        text = dict(d.numbered_paragraphs(tid)).get(q["evidence"])
        if not text or "\n" in text:
            continue
        seen.add(tid)
        out.append((tid, q["q"], q["evidence"], text))
        if len(out) == n:
            break
    return out


def attached_story_sample(d: Data, pick: Pick, gen, talks, n: int = PROPERTY_SAMPLE) -> list:
    """n (talk id, story, paragraph text), one per talk, from every conference talk's stories whose label is unique
    among all labels and that the loader attaches to its paragraph (the quote is in the paragraph's extractor text,
    which is on one line, so the snippet check can compare it)."""
    from loaders.shared_transforms import quote_text
    conf_ids = {r["ID"] for r in talks}
    label_count = Counter(norm(st["label"]) for g in gen.values() for st in json.loads(g["stories"]))
    cands = [(tid, st) for tid, g in gen.items() if tid in conf_ids for st in json.loads(g["stories"])
             if label_count[norm(st["label"])] == 1]
    out, seen = [], set()
    for tid, st in pick.order(cands, lambda x: (x[0], x[1]["label"]), "story_property"):
        if tid in seen:
            continue
        text = dict(d.numbered_paragraphs(tid)).get(st["paragraph"])
        if not text or "\n" in text or quote_text(st["quote"]) not in quote_text(text):
            continue
        seen.add(tid)
        out.append((tid, st, text))
        if len(out) == n:
            break
    return out


def gen_search_generated_metadata(d: Data, pick: Pick, talks) -> list:
    """Scenarios for the generated talk metadata, all from core talk_generated: the content_type
    filter, the *_generated flags on talk results, and paragraph search landing on the paragraph a story or likely
    question points to. None when the db has no talk_generated rows."""
    gen = d.generated()
    if not gen:
        return []
    out = []
    conf_ids = {r["ID"] for r in talks}
    by_type = defaultdict(list)
    for tid, g in gen.items():
        if tid in conf_ids and g["content_type"]:
            by_type[g["content_type"]].append(tid)
    for ct in sorted(by_type):
        ids = sorted(by_type[ct])
        checks = [{"type": "num", "path": "total", "eq": len(ids)},
                  {"type": "all", "path": "results[].content_type", "op": "eq", "value": ct}]
        checks.append({"type": "set_eq", "path": "results[].talk_id", "values": [f"talk_{t}" for t in ids]}
                      if len(ids) <= 20 else
                      {"type": "within", "path": "results[].talk_id", "values": [f"talk_{t}" for t in ids]})
        if len(ids) <= 20 or ct == "brief_remarks":
            out.append(sc(f"search.content_type.{ct}", "search",
                          {"query": "", "collection": "talks", "content_type": ct, "limit": 20}, checks,
                          f"core talk_generated: {len(ids)} conference talks with content_type '{ct}'"))
    for ct, query in (("prayer", "we pray in the name of Jesus Christ, amen"),
                      ("report", "auditing department report of church finances")):
        if by_type.get(ct):
            out.append(sc(f"search.content_type_query.{ct}", "search",
                          {"query": query, "collection": "talks", "content_type": ct, "limit": 10}, [
                {"type": "all", "path": "results[].content_type", "op": "eq", "value": ct},
                {"type": "within", "path": "results[].talk_id", "values": [f"talk_{t}" for t in sorted(by_type[ct])]},
            ], f"core talk_generated: the {len(by_type[ct])} conference talks with content_type '{ct}'"))
    sessions = defaultdict(list)
    for r in talks:
        sessions[(r["Year"], d.month(r), r["sess_abbr"], r["sess"])].append(r)
    abbr_count = Counter((y, m, a) for (y, m, a, _) in sessions)
    for flag in GENERATED_FLAGS:
        cands = [k for k, rs in sessions.items() if abbr_count[k[:3]] == 1 and len(rs) <= 20
                 and all(r["ID"] in gen for r in rs) and {gen[r["ID"]][flag] for r in rs} == {0, 1}]
        y, m, abbr, desc = pick.one(cands, lambda k: k, f"flags_session:{flag}")
        rs = sessions[(y, m, abbr, desc)]
        checks = [{"type": "set_eq", "path": "results[].talk_id", "values": [f"talk_{r['ID']}" for r in rs]},
                  {"type": "set_eq", "path": "results", "fields": ["talk_id", "content_type"],
                   "values": [[f"talk_{r['ID']}", gen[r["ID"]]["content_type"]] for r in rs]}]
        checks += [{"type": "where", "path": "results", "key": "talk_id", "field": f,
                    "values": [f"talk_{r['ID']}" for r in rs if gen[r["ID"]][f]]} for f in GENERATED_FLAGS]
        checks += [{"type": "where", "path": "results", "key": "talk_id", "field": f, "value": False, "values": []}
                   for f in GENERATED_FLAGS]
        checks += talk_field_checks(gen, rs)
        n = sum(gen[r["ID"]][flag] for r in rs)
        out.append(sc(f"search.generated_flags.{flag}.{y}_{m}.{norm(abbr).replace(' ', '_')}", "search",
                      {"query": "", "collection": "talks", "year": y, "season": m, "session": abbr, "limit": 20},
                      checks,
                      f"core: the {len(rs)} talks of the {m} {y} session '{desc}' ({abbr}); talk_generated flags, "
                      f"content_type, best preview and kicker, and story labels ({n} with {flag}, {len(rs) - n} "
                      f"with the Church's value)"))
    conf_talks = defaultdict(list)
    for r in talks:
        conf_talks[(r["Year"], d.month(r))].append(r)
    for generated in (True, False):
        def scope(r):
            last = (r["LastNames"] or "").strip()
            if not re.fullmatch(r"[A-Za-z]{4,}", last):
                return None
            same = [t for t in conf_talks[(r["Year"], d.month(r))] if last.lower() in d.speaker_name(t).lower()]
            if all(t["ID"] in gen and bool(gen[t["ID"]]["title_generated"]) is generated for t in same):
                return last
            return None
        cands = [r for r in talks if r["ID"] in gen and bool(gen[r["ID"]]["title_generated"]) is generated]
        found = None
        for r in pick.order(cands, TALK, f"title_generated_paragraph:{generated}")[:40]:
            last = scope(r)
            sentence = distinctive_sentence(d, r["ID"], pick) if last else None
            if sentence:
                found = (r, last, sentence)
                break
        if not found:
            continue
        r, last, sentence = found
        tid = r["ID"]
        flag_check = ({"type": "all", "path": "results[].title_generated", "op": "eq", "value": True} if generated
                      else {"type": "where", "path": "results", "key": "talk_id", "field": "title_generated",
                            "values": []})
        out.append(sc(f"search.paragraph_title_{'generated' if generated else 'church'}.talk_{tid}", "search",
                      {"query": sentence, "collection": "paragraphs", "alpha": 0.0, "speaker": last,
                       "year": r["Year"], "season": d.month(r), "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{tid}", "k": 3,
             "contains": {"snippet": sentence, "title": gen[tid]["title"]}},
            flag_check,
        ], f"core talk {tid} is titled {r['Title']!r}; talk_generated title {gen[tid]['title']!r}, title_generated "
           f"= {int(generated)}, as for every {d.month(r)} {r['Year']} conference talk whose speaker's name holds "
           f"{last!r}. The sentence is from its paragraph text (extractor) and occurs in no other "
           f"talkbody.TextMinimal"))
    for tid, st, text in attached_story_sample(d, pick, gen, talks):
        out.append(sc(f"search.story_property.talk_{tid}_p{st['paragraph']}", "search",
                      {"query": st["label"], "collection": "paragraphs", "alpha": 0.0,
                       "query_properties": ["stories"], "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{tid}", "k": 5,
             "contains": {"snippet": text, "stories": st["label"]}, "equals": {"stories_generated": True}},
        ], f"talk_generated story of talk {tid} (label unique among all story labels) pointing at paragraph "
           f"{st['paragraph']}, whose extractor text holds the story's quote; the loader puts the label on that "
           f"paragraph's stories"))
    for tid, q, n, text in question_sample(d, pick, gen, talks, "question_property", PROPERTY_SAMPLE):
        out.append(sc(f"search.question_property.talk_{tid}_p{n}", "search",
                      {"query": q, "collection": "paragraphs", "alpha": 0.0,
                       "query_properties": ["likely_questions"], "limit": 5}, [
            {"type": "in_top", "path": "results", "key": "talk_id", "value": f"talk_{tid}", "k": 5,
             "contains": {"snippet": text}},
        ], f"talk_generated likely question of talk {tid} (unique among all questions) with evidence paragraph "
           f"{n}: the loader puts it on that paragraph's likely_questions; the paragraph text from the extractor"))
    stories = story_label_sample(pick, gen, talks)
    held = story_label_sample(pick, gen, talks, "talk_story" + HOLDOUT, exclude={t for t, _ in stories})
    for suffix, sample in (("", stories), (HOLDOUT, held)):
        for tid, st in sample:
            out.append(measure(f"search.talk_story{'_holdout' if suffix else ''}.talk_{tid}", "search",
                               {"query": st["label"], "collection": "talks"},
                               {"path": "results", "key": "talk_id", "value": f"talk_{tid}",
                                "contains": {"stories": st["label"]}},
                               f"talk_generated story label of talk {tid} (unique among all story labels); the loader "
                               f"puts every label on the talk's stories", "story_label_to_talk" + suffix))
    questions = question_sample(d, pick, gen, talks)
    held = question_sample(d, pick, gen, talks, "question_default" + HOLDOUT, exclude={t for t, *_ in questions})
    for suffix, sample in (("", questions), (HOLDOUT, held)):
        for tid, q, n, text in sample:
            out.append(measure(f"search.question_default{'_holdout' if suffix else ''}.talk_{tid}_p{n}", "search",
                               {"query": q, "collection": "paragraphs"},
                               {"path": "results", "key": "talk_id", "value": f"talk_{tid}",
                                "contains": {"snippet": text}},
                               f"talk_generated likely question of talk {tid} (unique among all questions) with "
                               f"evidence paragraph {n}; the paragraph text from the extractor",
                               "question_to_paragraph" + suffix))
    return out


def gen_get_talk_citations(d: Data, pick: Pick, talks) -> list:
    out = []
    counts = {r[0]: r[1] for r in d.q(d.core, "SELECT TalkID, COUNT(*) FROM citation GROUP BY TalkID")}
    gap = d.citation_gap()
    cands = [r for r in talks if 3 <= counts.get(r["ID"], 0) <= 40 and r["ID"] not in gap]
    for r in by_decade(cands, pick, "citations", decades=(1950, 1980, 2010)):
        rows = d.q(d.core, "SELECT b.FullName, c.Chapter, c.Verses FROM citation c JOIN book b ON b.ID = c.BookID "
                           "WHERE c.TalkID = ?", r["ID"])
        out.append(sc(f"get_talk_citations.talk_{r['ID']}", "get_talk_citations", {"talk_id": f"talk_{r['ID']}"}, [
            {"type": "len", "path": "", "eq": len(rows)},
            {"type": "set_eq", "path": "", "fields": ["book", "chapter", "verses"],
             "values": sorted([[x["FullName"], x["Chapter"], x["Verses"]] for x in rows], key=str)},
            {"type": "sorted", "path": "[].paragraph_number", "order": "asc"},
        ], f"core citation rows of talk {r['ID']} ({r['Year']}), book.FullName; all have an anchor in the talk HTML"))
    # the citation gap itself: the gap talk with the most citations, every one unloaded
    conf = {r["ID"]: r for r in talks}
    tid = max((t for t, ids in gap.items() if len(ids) == counts[t]), key=lambda t: (counts[t], -t))
    rows = d.q(d.core, "SELECT b.FullName, c.Chapter, c.Verses FROM citation c JOIN book b ON b.ID = c.BookID "
                       "WHERE c.TalkID = ?", tid)
    out.append(sc("get_talk_citations.unloaded", "get_talk_citations", {"talk_id": f"talk_{tid}"}, [
        {"type": "len", "path": "", "eq": len(rows)},
        {"type": "set_eq", "path": "", "fields": ["book", "chapter", "verses"],
         "values": sorted([[x["FullName"], x["Chapter"], x["Verses"]] for x in rows], key=str)},
    ], f"core citation rows of talk {tid} ({conf[tid]['Year']}); none has an anchor in the talk HTML (citation_gap)"))
    none = [r for r in talks if r["ID"] not in counts and 1960 <= r["Year"] < 2020]
    r = pick.one(none, TALK, "no_citations")
    out += [
        sc(f"get_talk_citations.none.talk_{r['ID']}", "get_talk_citations", {"talk_id": f"talk_{r['ID']}"},
           [{"type": "error_message", "contains": "No citations found"}], f"core: talk {r['ID']} has no citation rows"),
        sc("get_talk_citations.error.bad_format", "get_talk_citations", {"talk_id": "talk_x1"},
           [{"type": "error_message", "contains": "Invalid talk_id"}], "non-numeric id"),
    ]
    return out


def gen_find_by_scripture(d: Data, pick: Pick, talks) -> list:
    out = []
    conf = {r["ID"]: r for r in talks}

    def verse_talks(core_book_id, ch, v):
        return {r[0] for r in d.q(d.core, "SELECT DISTINCT c.TalkID FROM citation c JOIN citation_verse cv ON "
                                          "cv.CitationID = c.ID WHERE c.BookID = ? AND c.Chapter = ? AND cv.Verse = ?",
                                  core_book_id, ch, v) if r[0] in conf}

    def overlap_talks(core_book_id, ch, v):
        """talks with a citation whose MinVerse..MaxVerse spans v"""
        return {r[0] for r in d.q(d.core, "SELECT DISTINCT TalkID FROM citation WHERE BookID = ? AND Chapter = ? "
                                          "AND MinVerse <= ? AND MaxVerse >= ?", core_book_id, ch, v, v)
                if r[0] in conf}

    # verses cited in 3–30 conference talks, where every spanning citation really names the verse
    full_name = {r[0]: r[1] for r in d.q(d.core, "SELECT ID, FullName FROM book")}
    for abbr in ("Mosiah", "Matt.", "Ether", "D&C"):
        b = d.book(abbr)
        # the book's own name, which core.db also spells that way, except the abbreviation case ("D&C")
        name = abbr if abbr == "D&C" else b["name"]
        assert abbr == "D&C" or full_name[b["core_book_id"]] == name, (abbr, name)
        label = "abbreviation" if abbr == "D&C" else "verse"
        cands = d.q(d.core, "SELECT c.Chapter, cv.Verse, COUNT(DISTINCT c.TalkID) n FROM citation c JOIN citation_verse "
                            "cv ON cv.CitationID = c.ID JOIN conference_talk ct ON ct.TalkID = c.TalkID WHERE c.BookID = ? "
                            "GROUP BY 1, 2 HAVING n BETWEEN 3 AND 30 ORDER BY 1, 2", b["core_book_id"])
        cands = pick.order(cands, lambda c: (c[0], c[1]), f"verse:{abbr}")
        for ch, v, _ in cands:
            if d.touches_gap(b["core_book_id"], ch, v):
                continue
            exact = verse_talks(b["core_book_id"], ch, v)
            if exact == overlap_talks(b["core_book_id"], ch, v):
                id_ = ("find_by_scripture.abbreviation" if label == "abbreviation"
                       else f"find_by_scripture.verse.{norm(abbr).replace(' ', '_')}_{ch}_{v}")
                out.append(sc(id_, "find_by_scripture",
                              {"book": name, "chapter": ch, "verse_start": v, "limit": 100}, [
                    {"type": "set_eq", "path": "[].talk_id", "values": sorted(f"talk_{t}" for t in exact)},
                ], f"core citation_verse rows for BookID {b['core_book_id']} {ch}:{v}, conference talks only; no "
                   f"unloaded citation (citation_gap) names or spans it"))
                break
    # the false-overlap case: a citation of scattered verses (e.g. 3,5,29,35) spans a verse it does not name
    bk = {r["core_book_id"]: r for r in d.q(d.scr, "SELECT * FROM book WHERE core_book_id IS NOT NULL")}
    gaps = []
    unloaded = d.gap_citations()
    for r in d.q(d.core, "SELECT c.ID, c.BookID, c.Chapter, c.MinVerse, c.MaxVerse FROM citation c JOIN conference_talk ct "
                         "ON ct.TalkID = c.TalkID WHERE c.Verses LIKE '%,%' AND c.MaxVerse - c.MinVerse >= 6 ORDER BY c.ID"):
        if r["ID"] in unloaded or r["BookID"] not in bk or full_name[r["BookID"]] != bk[r["BookID"]]["name"]:
            continue
        named = {x[0] for x in d.q(d.core, "SELECT Verse FROM citation_verse WHERE CitationID = ?", r["ID"])}
        for v in range(r["MinVerse"] + 1, r["MaxVerse"]):
            if v not in named:
                gaps.append((r["BookID"], r["Chapter"], v))
                break
    bid, ch, v = pick.one([g for g in gaps if not d.touches_gap(*g)], lambda g: g, "unnamed_verse")
    b = bk[bid]
    exact = verse_talks(bid, ch, v)
    out.append(sc("find_by_scripture.unnamed_verse_in_span",
                  "find_by_scripture", {"book": b["name"], "chapter": ch, "verse_start": v, "limit": 100}, [
        {"type": "set_eq", "path": "[].talk_id", "values": sorted(f"talk_{t}" for t in exact)},
    ], f"core citation_verse rows for BookID {bid} {ch}:{v} (conference talks); some citation in this chapter names "
       f"scattered verses spanning {v} without naming it ({b['cite_abbr']} {ch}:{v}); no unloaded citation there"))
    # a whole chapter cited by few talks
    b = d.book("Alma")
    chs = d.q(d.core, "SELECT c.Chapter, COUNT(*) n FROM citation c JOIN conference_talk ct ON ct.TalkID = c.TalkID "
                      "WHERE c.BookID = ? GROUP BY 1 HAVING n BETWEEN 5 AND 40 ORDER BY 1", b["core_book_id"])
    ch = pick.one([c for c in chs if not d.touches_gap(b["core_book_id"], c[0])], lambda c: c[0], "chapter")[0]
    tl = {r[0] for r in d.q(d.core, "SELECT DISTINCT TalkID FROM citation WHERE BookID = ? AND Chapter = ?",
                            b["core_book_id"], ch) if r[0] in conf}
    out.append(sc(f"find_by_scripture.chapter.alma_{ch}", "find_by_scripture", {"book": "Alma", "chapter": ch,
                                                                                 "limit": 100}, [
        {"type": "set_eq", "path": "[].talk_id", "values": sorted(f"talk_{t}" for t in tl)},
    ], f"core citation rows for BookID {b['core_book_id']} chapter {ch}, conference talks only; no unloaded "
       f"citation in the chapter"))
    out.append(sc("find_by_scripture.error.unknown_book", "find_by_scripture", {"book": "Hezekiah", "chapter": 1},
                  [{"type": "error_message", "contains": "No talks found"}], "no book 'Hezekiah' in scripture.db or core"))
    return out


def gen_get_citing_talks(d: Data, pick_: Pick, talks) -> list:
    out = []

    def pick(abbr, lo, hi, bible=False):
        b = d.book(abbr)
        cands = d.q(d.core, "SELECT c.Chapter, cv.Verse, COUNT(DISTINCT c.TalkID) n FROM citation c JOIN citation_verse cv "
                            "ON cv.CitationID = c.ID WHERE c.BookID = ? GROUP BY 1, 2 HAVING n BETWEEN ? AND ? ORDER BY 1, 2",
                    b["core_book_id"], lo, hi)
        cands = pick_.order(cands, lambda c: (c[0], c[1]), f"citing:{abbr}")
        for ch, v, _ in cands:
            if bible and d.has_jst_links(b["book_id"], ch, v):
                continue
            if not d.q(d.scr, "SELECT 1 FROM verse WHERE book_id = ? AND chapter = ? AND verse = ?", b["book_id"], ch, v):
                continue
            return b, ch, v
        raise SystemExit(f"no verse for {abbr}")

    def full_set(b, ch, v, label, bible=False):
        titled, untitled = d.citing(b["core_book_id"], ch, [v])
        ref = f"{b['cite_abbr']} {ch}:{v}"
        checks = [
            {"type": "eq", "path": "reference", "value": ref},
            {"type": "num", "path": "total", "eq": len(titled)},
            {"type": "set_eq", "path": "citing_talks", "fields": ["talk_id", "get_talk_available"],
             "values": sorted([[f"talk_{t}", c] for t, (_, _, c) in titled.items()])},
            {"type": "sorted", "path": "citing_talks[].date", "order": "desc"},
            {"type": "eq", "path": "next_offset", "value": None} if len(titled) <= 100 else None,
        ]
        if untitled:
            checks.append({"type": "num", "path": "untitled_talks_omitted", "eq": len(untitled)})
        return sc(f"get_citing_talks.{label}.{norm(ref).replace(' ', '_')}", "get_citing_talks",
                  {"book": b["cite_abbr"], "chapter": ch, "verse_start": v, "limit": 100},
                  [c for c in checks if c],
                  f"core citation + citation_verse (non-JST) for BookID {b['core_book_id']} {ch}:{v}; titled talks; "
                  + ("no jst footnote or JST appendix compare range on this verse" if bible else "no JST for this book"))

    out.append(full_set(*pick("Ether", 5, 60), "full"))
    out.append(full_set(*pick("D&C", 5, 60), "full"))
    out.append(full_set(*pick("Rom.", 5, 60, bible=True), "full", bible=True))

    # a heavily cited verse: paging, newest-first page dates, conference_only total, oldest order
    b, ch, v = pick("Moro.", 120, 400)
    titled, _ = d.citing(b["core_book_id"], ch, [v])
    ref = f"{b['cite_abbr']} {ch}:{v}"
    dates = sorted((dt or "" for _, dt, _ in titled.values()), reverse=True)
    key = norm(ref).replace(" ", "_")
    src = f"core citation + citation_verse (non-JST) for BookID {b['core_book_id']} {ch}:{v}; {len(titled)} titled talks"
    out.append(sc(f"get_citing_talks.page1.{key}", "get_citing_talks", {"book": "Moroni", "chapter": ch, "verse_start": v}, [
        {"type": "num", "path": "total", "eq": len(titled)},
        {"type": "eq", "path": "limit", "value": 25},
        {"type": "eq", "path": "next_offset", "value": 25},
        {"type": "eq", "path": "citing_talks[].date", "value": dates[:25]},
        {"type": "within", "path": "citing_talks[].talk_id", "values": sorted(f"talk_{t}" for t in titled)},
    ], src))
    out.append(sc(f"get_citing_talks.oldest_page2.{key}", "get_citing_talks",
                  {"book": "Moroni", "chapter": ch, "verse_start": v, "order": "oldest", "limit": 10, "offset": 10}, [
        {"type": "eq", "path": "citing_talks[].date", "value": sorted(dates)[10:20]},
        {"type": "eq", "path": "offset", "value": 10},
    ], src))
    conf_n = sum(1 for _, _, c in titled.values() if c)
    out.append(sc(f"get_citing_talks.conference_only.{key}", "get_citing_talks",
                  {"book": "Moroni", "chapter": ch, "verse_start": v, "conference_only": True, "limit": 100}, [
        {"type": "num", "path": "total", "eq": conf_n},
        {"type": "all", "path": "citing_talks[].get_talk_available", "op": "eq", "value": True},
    ], src + f"; {conf_n} with a conference_talk row"))
    out += [
        sc("get_citing_talks.error.bad_order", "get_citing_talks", {"book": "John", "chapter": 3, "verse_start": 16,
                                                                     "order": "sideways"},
           [{"type": "error_message", "contains": "order"}], "docstring: order is newest or oldest"),
        sc("get_citing_talks.error.no_chapter", "get_citing_talks", {"book": "Jude", "chapter": 2, "verse_start": 1},
           [{"type": "error_message", "contains": "No chapter 2"}], "scripture book Jude has 1 chapter"),
    ]
    return out


def gen_get_verse(d: Data, pick: Pick) -> list:
    out = []
    for abbr in ("Gen.", "Luke", "Hel.", "D&C", "Abr."):
        b = d.book(abbr)
        v = pick.one(d.q(d.scr, "SELECT v.*, c.summary FROM verse v JOIN chapter c ON c.chapter_id = v.chapter_id "
                                "WHERE v.book_id = ? ORDER BY v.verse_id", b["book_id"]),
                     lambda v: (v["chapter"], v["verse"]), f"verse:{abbr}")
        ref = f"{abbr} {v['chapter']}:{v['verse']}"
        markers = [r[0] for r in d.q(d.scr, "SELECT marker FROM footnote WHERE verse_id = ? ORDER BY footnote_id",
                                     v["verse_id"])]
        checks = [
            {"type": "eq", "path": "reference", "value": ref},
            {"type": "eq", "path": "verses[0].text", "value": v["text"]},
            {"type": "eq", "path": "chapter_summary", "value": v["summary"] or ""},
            {"type": "len", "path": "verses", "eq": 1},
        ]
        if markers:
            checks.append({"type": "eq", "path": "verses[0].footnotes[].marker", "value": markers})
        out.append(sc(f"get_verse.{norm(ref).replace(' ', '_')}", "get_verse",
                      {"book": b["name"], "chapter": v["chapter"], "verse_start": v["verse"]}, checks,
                      f"scripture verse {v['verse_id']}, its chapter summary and footnote rows"))
    # a range, by abbreviation
    b = d.book("Mosiah")
    ch = pick.one(range(1, b["num_chapters"] + 1), lambda c: c, "range")
    vs = d.q(d.scr, "SELECT verse, text FROM verse WHERE book_id = ? AND chapter = ? AND verse BETWEEN 3 AND 7 "
                    "ORDER BY verse", b["book_id"], ch)
    out.append(sc(f"get_verse.range.mosiah_{ch}_3_7", "get_verse", {"book": "Mosiah", "chapter": ch, "verse_start": 3,
                                                                     "verse_end": 7, "include_footnotes": False}, [
        {"type": "eq", "path": "reference", "value": f"Mosiah {ch}:3–7"},
        {"type": "eq", "path": "verses[].verse", "value": [r[0] for r in vs]},
        {"type": "eq", "path": "verses[].text", "value": [r[1] for r in vs]},
    ], f"scripture verse rows Mosiah {ch}:3–7"))
    # whole chapter
    b = d.book("Ps.")
    ch = pick.one(range(1, 151), lambda c: c, "psalm")
    n = d.q(d.scr, "SELECT COUNT(*) FROM verse WHERE book_id = ? AND chapter = ?", b["book_id"], ch)[0][0]
    out.append(sc(f"get_verse.chapter.ps_{ch}", "get_verse", {"book": "Psalms", "chapter": ch, "include_footnotes": False}, [
        {"type": "len", "path": "verses", "eq": n},
        {"type": "eq", "path": "reference", "value": f"Ps. {ch}"},
    ], f"scripture: {n} verse rows in Psalm {ch}"))
    # single-chapter shorthand: ("Jude", 3) is Jude 1:3
    v = d.verse(d.book("Jude")["book_id"], 1, 3)
    out.append(sc("get_verse.one_chapter_book.jude_3", "get_verse", {"book": "Jude", "chapter": 3}, [
        {"type": "eq", "path": "reference", "value": "Jude 1:3"},
        {"type": "eq", "path": "verses[0].text", "value": v["text"]},
    ], f"scripture verse {v['verse_id']} (Jude has one chapter; docstring: ('Jude', 3) means Jude 1:3)"))
    # JST numbering
    j = pick.one(d.q(d.scr, "SELECT * FROM jst_verse WHERE core_book_id = 101 AND source_flag = 'F' ORDER BY jst_verse_id"),
                 lambda j: (j["chapter"], j["verse"]), "jst")
    out.append(sc(f"get_verse.jst.gen_{j['chapter']}_{j['verse']}", "get_verse",
                  {"book": "JST Genesis", "chapter": j["chapter"], "verse_start": j["verse"]}, [
        {"type": "eq", "path": "verses[0].text", "value": j["text"]},
        {"type": "eq", "path": "verses[0].verse", "value": j["verse"]},
    ], f"scripture jst_verse {j['jst_verse_id']} (core scripture {j['core_id']})"))
    # citing talks count on a Book of Mormon verse
    b = d.book("Alma")
    cands = d.q(d.core, "SELECT c.Chapter, cv.Verse FROM citation c JOIN citation_verse cv ON cv.CitationID = c.ID "
                        "WHERE c.BookID = ? GROUP BY 1, 2 HAVING COUNT(DISTINCT c.TalkID) BETWEEN 10 AND 80 ORDER BY 1, 2",
                b["core_book_id"])
    ch, v = pick.one(cands, lambda c: (c[0], c[1]), "citing_count")
    titled, untitled = d.citing(b["core_book_id"], ch, [v])
    checks = [{"type": "num", "path": "citing_talks_count", "eq": len(titled)}]
    if untitled:
        checks.append({"type": "num", "path": "untitled_talks_omitted", "eq": len(untitled)})
    out.append(sc(f"get_verse.citing_count.alma_{ch}_{v}", "get_verse",
                  {"book": "Alma", "chapter": ch, "verse_start": v, "include_citing_talks": True,
                   "include_footnotes": False}, checks,
                  f"core citation + citation_verse for BookID {b['core_book_id']} {ch}:{v}: distinct titled talks"))
    b = d.book("Alma")
    last = d.q(d.scr, "SELECT MAX(verse) FROM verse WHERE book_id = ? AND chapter = 32", b["book_id"])[0][0]
    out += [
        sc("get_verse.error.unknown_book", "get_verse", {"book": "Hezekiah", "chapter": 1},
           [{"type": "error_message", "contains": ["Unknown book", "Hezekiah"]}], "no such book in scripture.db"),
        sc("get_verse.error.verse_out_of_range", "get_verse", {"book": "Alma", "chapter": 32, "verse_start": last + 1},
           [{"type": "error_message", "contains": f"No verse {last + 1}"}], f"scripture: Alma 32 has {last} verses"),
        sc("get_verse.error.chapter_out_of_range", "get_verse",
           {"book": "Alma", "chapter": b["num_chapters"] + 1, "verse_start": 1},
           [{"type": "error_message", "contains": f"No chapter {b['num_chapters'] + 1}"}],
           f"scripture: Alma has {b['num_chapters']} chapters"),
        sc("get_verse.error.reversed_range", "get_verse", {"book": "Alma", "chapter": 32, "verse_start": 9, "verse_end": 3},
           [{"type": "error_message", "contains": "before"}], "verse_end < verse_start"),
    ]
    return out


def gen_get_chapter_overview(d: Data, pick: Pick) -> list:
    out = []
    for abbr in ("Isa.", "3 Ne.", "D&C"):
        b = d.book(abbr)
        c = pick.one(d.q(d.scr, "SELECT * FROM chapter WHERE book_id = ? ORDER BY number", b["book_id"]),
                     lambda c: c["number"], f"chapter:{abbr}")
        n = d.q(d.scr, "SELECT COUNT(*) FROM verse WHERE chapter_id = ?", c["chapter_id"])[0][0]
        top = d.q(d.scr, "SELECT COUNT(*) n FROM footnote_ref r JOIN footnote f ON f.footnote_id = r.footnote_id "
                         "JOIN verse v ON v.verse_id = f.verse_id WHERE v.chapter_id = ? AND r.category != 'jst' "
                         "AND r.target_help IS NULL AND r.target_chapter IS NOT NULL "
                         "GROUP BY r.target_uri, r.target_chapter, r.target_verse_start, r.target_verse_end "
                         "ORDER BY n DESC LIMIT 1", c["chapter_id"])
        ref = f"{abbr} {c['number']}"
        checks = [
            {"type": "eq", "path": "reference", "value": ref},
            {"type": "eq", "path": "title", "value": c["title"]},
            {"type": "eq", "path": "summary", "value": c["summary"] or ""},
            {"type": "eq", "path": "intro", "value": c["intro"] or ""},
            {"type": "num", "path": "verse_count", "eq": n},
        ]
        if top:
            checks.append({"type": "num", "path": "top_cross_references[0].count", "eq": top[0][0]})
        out.append(sc(f"get_chapter_overview.{norm(ref).replace(' ', '_')}", "get_chapter_overview",
                      {"book": b["name"] if abbr != "D&C" else "D&C", "chapter": c["number"]}, checks,
                      f"scripture chapter {c['chapter_id']}; its verse rows; most frequent scripture target of its "
                      "footnote_ref rows (no study helps, no jst)"))
    b = d.book("Moro.")
    out += [
        sc("get_chapter_overview.error.no_chapter", "get_chapter_overview", {"book": "Moroni", "chapter": b["num_chapters"] + 1},
           [{"type": "error_message", "contains": f"No chapter {b['num_chapters'] + 1}"}],
           f"scripture: Moroni has {b['num_chapters']} chapters"),
        sc("get_chapter_overview.error.jst", "get_chapter_overview", {"book": "JST Genesis", "chapter": 9},
           [{"type": "error_message", "contains": "JST"}], "docstring: standard works' chapters only"),
    ]
    return out


def gen_find_cross_references(d: Data, pick: Pick) -> list:
    out = []
    for abbr in ("Prov.", "2 Ne.", "D&C"):
        b = d.book(abbr)
        v = pick.one(d.q(d.scr, "SELECT v.* FROM verse v WHERE v.book_id = ? AND EXISTS (SELECT 1 FROM footnote f "
                                "WHERE f.verse_id = v.verse_id) ORDER BY v.verse_id", b["book_id"]),
                     lambda v: (v["chapter"], v["verse"]), f"xref:{abbr}")
        markers = [r[0] for r in d.q(d.scr, """SELECT f.marker FROM footnote f WHERE f.verse_id = ? AND EXISTS (
            SELECT 1 FROM footnote_ref r WHERE r.footnote_id = f.footnote_id AND r.target_help IS NULL AND
            (r.target_uri IS NOT NULL OR r.target_chapter IS NOT NULL OR r.target_jst_verse_id IS NOT NULL))
            ORDER BY f.footnote_id""", v["verse_id"])]
        incoming = d.q(d.scr, """SELECT DISTINCT sb.cite_abbr, sv.chapter, sv.verse FROM footnote_ref r
            JOIN footnote f ON f.footnote_id = r.footnote_id JOIN verse sv ON sv.verse_id = f.verse_id
            JOIN book sb ON sb.book_id = sv.book_id
            WHERE r.target_book_id = ? AND r.target_chapter = ? AND r.target_help IS NULL AND sv.verse_id != ?
            AND (r.target_verse_start IS NULL OR (r.target_verse_start <= ? AND
                 COALESCE(r.target_verse_end, r.target_verse_start) >= ?))""",
                         b["book_id"], v["chapter"], v["verse_id"], v["verse"], v["verse"])
        ref = f"{abbr} {v['chapter']}:{v['verse']}"
        out.append(sc(f"find_cross_references.{norm(ref).replace(' ', '_')}", "find_cross_references",
                      {"book": abbr, "chapter": v["chapter"], "verse": v["verse"]}, [
            {"type": "eq", "path": "reference", "value": ref},
            {"type": "eq", "path": "outgoing[].marker", "value": markers},
            {"type": "set_eq", "path": "incoming[].reference",
             "values": sorted({f"{r[0]} {r[1]}:{r[2]}" for r in incoming})},
        ], f"scripture verse {v['verse_id']}: its footnotes with a non-study-help ref (outgoing); footnote_ref rows of "
           "other verses targeting it, by verse range or whole chapter (incoming)"))
    b = d.book("Alma")
    last = d.q(d.scr, "SELECT MAX(verse) FROM verse WHERE book_id = ? AND chapter = 5", b["book_id"])[0][0]
    out.append(sc("find_cross_references.error.no_verse", "find_cross_references",
                  {"book": "Alma", "chapter": 5, "verse": last + 1},
                  [{"type": "error_message", "contains": f"No verse {last + 1}"}], f"scripture: Alma 5 has {last} verses"))
    return out


def gen_corpus_stats(d: Data, pick: Pick, talks) -> list:
    out = []
    per_year = Counter(r["Year"] for r in talks)
    out.append(sc("corpus_stats.talks_total", "corpus_stats", {}, [
        {"type": "num", "path": "total", "eq": len(talks)}], "core: conference_talk rows (all joined to a talk)"))
    out.append(sc("corpus_stats.talks_by_year", "corpus_stats", {"group_by": "conference_year", "limit": 200}, [
        {"type": "set_eq", "path": "groups", "fields": ["value", "count"],
         "values": sorted([[y, n] for y, n in per_year.items()])}], "core: conference talks per conference.Year"))
    per_speaker = Counter(d.speaker_name(r) for r in talks)
    top = per_speaker.most_common(6)
    out.append(sc("corpus_stats.talks_top_speakers", "corpus_stats", {"group_by": "speaker_name", "limit": 5}, [
        {"type": "eq", "path": "groups[].count", "value": [n for _, n in top[:5]]},
        {"type": "within", "path": "groups", "fields": ["value", "count"],
         "values": [[s, n] for s, n in per_speaker.items() if n >= top[4][1]]}],
        "core: conference talks per speaker (GivenNames LastNames)"))
    n_cit = d.q(d.core, "SELECT COUNT(*) FROM citation c JOIN conference_talk ct ON ct.TalkID = c.TalkID")[0][0]
    out.append(sc("corpus_stats.citations_total", "corpus_stats", {"collection": "citations"}, [
        {"type": "num", "path": "total", "eq": n_cit}], "core: citation rows of conference talks"))
    nv = d.q(d.scr, "SELECT COUNT(*) FROM verse")[0][0]
    nj = d.q(d.scr, "SELECT COUNT(*) FROM jst_verse WHERE source_flag = 'F'")[0][0]
    per_vol = {r[0]: r[1] for r in d.q(d.scr, "SELECT vo.title, COUNT(*) FROM verse v JOIN book b ON b.book_id = v.book_id "
                                              "JOIN volume vo ON vo.volume_id = b.volume_id GROUP BY 1")}
    for t, n in d.q(d.scr, "SELECT vo.title, COUNT(*) FROM jst_verse j JOIN book b ON b.book_id = j.book_id JOIN volume vo "
                           "ON vo.volume_id = b.volume_id WHERE j.source_flag = 'F' GROUP BY 1"):
        per_vol[t] += n
    out.append(sc("corpus_stats.verses_by_volume", "corpus_stats", {"collection": "scripture_verses", "group_by": "volume"}, [
        {"type": "num", "path": "total", "eq": nv + nj},
        {"type": "set_eq", "path": "groups", "fields": ["value", "count"], "values": sorted(map(list, per_vol.items()))},
    ], f"scripture: {nv} verse rows + {nj} jst_verse rows with source_flag F, per volume of their book"))
    out.append(sc("corpus_stats.verses_by_variant", "corpus_stats", {"collection": "scripture_verses", "group_by": "variant"}, [
        {"type": "set_eq", "path": "groups", "fields": ["value", "count"], "values": [["jst", nj], ["standard", nv]]},
    ], "scripture: verse rows (standard) and jst_verse F rows (jst)"))
    nc = d.q(d.scr, "SELECT COUNT(*) FROM chapter")[0][0]
    out.append(sc("corpus_stats.chapters_total", "corpus_stats", {"collection": "scripture_chapters"}, [
        {"type": "num", "path": "total", "eq": nc}], "scripture: chapter rows"))
    out += [
        sc("corpus_stats.error.unknown_collection", "corpus_stats", {"collection": "hymns"},
           [{"type": "error_message", "contains": ["Unknown collection", "hymns"]}], "collections: config"),
        sc("corpus_stats.error.unknown_group_by", "corpus_stats", {"collection": "scripture_verses", "group_by": "author"},
           [{"type": "error_message", "contains": ["Unknown group_by", "author"]}], "scripture_verses has no 'author'"),
    ]
    return out


# ---------------------------------------------------------------------------
# TOML output (no dependency: values are strings, numbers, bools, lists and inline tables)
# ---------------------------------------------------------------------------

def tv(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(tv(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {tv(x)}" for k, x in v.items() if x is not None) + " }"
    if v is None:
        raise ValueError("TOML has no null")
    raise TypeError(type(v))


def to_toml(scenarios: list[dict], header: str) -> str:
    lines = [f"# {line}" if line else "#" for line in header.splitlines()] + [""]
    for s in scenarios:
        lines.append("[[scenario]]")
        for k in ("id", "tool", "source", "known_fail", "known_fail_targets", "measure"):
            if k in s:
                lines.append(f"{k} = {tv(s[k])}")
        lines.append(f"args = {tv(s['args'])}")
        if "measure" in s:
            lines.append(f"expect = {tv(s['expect'])}")
            lines.append("")
            continue
        lines.append("checks = [")
        for c in s["checks"]:
            # None values (JSON null) can't be written in TOML: an `eq` to null becomes `eq_null`
            c = dict(c)
            if c.get("type") == "eq" and c.get("value") is None:
                c = {"type": "eq_null", "path": c["path"]}
            lines.append(f"  {tv(c)},")
        lines.append("]")
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db-dir", default=DEFAULT_DB_DIR)
    ap.add_argument("--seed", type=int, default=55)
    ap.add_argument("--out", default=str(OUT_DIR))
    a = ap.parse_args(argv)
    logging.disable(logging.WARNING)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    d = Data(Path(a.db_dir))
    talks = d.conference_talks()
    gens = {
        "search": lambda r: gen_search(d, r, talks),
        "get_talk": lambda r: gen_get_talk(d, r, talks),
        "get_talk_citations": lambda r: gen_get_talk_citations(d, r, talks),
        "find_by_scripture": lambda r: gen_find_by_scripture(d, r, talks),
        "get_citing_talks": lambda r: gen_get_citing_talks(d, r, talks),
        "get_verse": lambda r: gen_get_verse(d, r),
        "get_chapter_overview": lambda r: gen_get_chapter_overview(d, r),
        "find_cross_references": lambda r: gen_find_cross_references(d, r),
        "corpus_stats": lambda r: gen_corpus_stats(d, r, talks),
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    total, ids = 0, set()
    for tool, gen in gens.items():
        scen = gen(Pick(f"{a.seed}:{tool}"))      # per tool, so one generator's changes don't reshuffle others
        header = (f"GENERATED by scripts/scenarios_generate.py (seed {a.seed}, SCI {VERSION}). Do not edit: rerun the\n"
                  f"generator. Expected values come from the dbs; see each scenario's `source`.")
        (out / f"{tool}.toml").write_text(to_toml(scen, header))
        ids |= {s["id"] for s in scen}
        print(f"{tool:24} {len(scen):3} scenarios")
        total += len(scen)
    print(f"{'total':24} {total:3}")
    for stale in sorted(set(KNOWN_FAIL) - ids):
        print(f"warning: KNOWN_FAIL names {stale!r}, which was not generated", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
