"""Teachings of Presidents of the Church: which of our conference talks (core.<N>.db, E/G corpus) a paragraph is from.

Facts only, by these rules and no others (a footnote that none of them resolves to exactly one talk gives no talk):

1. `gc_link`: a link in the footnote to `/general-conference/YYYY/MM/<slug>` → the talk whose `talk_metadata.uri_gc`
   it is.
2. `conference_report`: "Conference Report, Apr.|Oct. YYYY, PAGE" → that conference (Publication 'Conference Report',
   Year, Annual A/S) → the talk of the book's president whose page range holds PAGE (the cited start page; where two
   talks hold it, the one whose range holds every cited page).
3. `ensign`: "Ensign|Liahona, Mon. YYYY, PAGE" → the conference whose issue that is (IssueDate's month, Publication
   Ensign/Liahona) → the talk of the book's president whose page range holds PAGE, as in rule 2. Ensign-era rows
   carry only a start page: a talk runs to the next talk's start page.
4. `repeat_title`: a short repeat citation `“Title,” PAGE.` → the talk an earlier footnote of the same page resolved,
   whose full citation names the same title (in the part of that footnote that names the talk: before its "see
   also", or after it for a "+see_also" match).
5. `title_match`: where rule 2 or 3 names several talks for one citation, or none while the cited pages reach the
   start of the conference's (issue's) last talk, whose end page core does not hold: the talk of the book's
   president in that same conference (issue) whose title equals a title the footnote quotes (curly and straight quotes,
   capitals, whitespace and trailing punctuation ignored). Exactly one such talk, or the citation names none.

A footnote whose citations resolve to two different talks gives none (never guess). A talk named only after the
footnote's first "see also", where the part before it neither quotes the talk's title nor cites a Conference Report,
is recorded with "+see_also" after its rules (the excerpt's own source is another work). A paragraph gets the talk of its
own footnote (its last marker, the one that ends the excerpt); a Teachings paragraph without a footnote takes the
next footnote in the same subsection (a footnote ends a multi-paragraph excerpt).

Read-only on core.<N>.db.
"""
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

import db
from extractors.teachings_content import Block, Note, Page

# The book's president as core.<N>.db's speaker table names him (GivenNames, LastNames), for rules 2 and 3. None:
# the president has no talk in the conference years core covers (1942 on); the "Joseph F. Smith" of 1942–46 there is
# the Patriarch, not the president (died 1918).
PRESIDENT_SPEAKER: Dict[str, Optional[Tuple[str, str]]] = {
    "teachings-joseph-smith": None,
    "teachings-brigham-young": None,
    "teachings-john-taylor": None,
    "teachings-wilford-woodruff": None,
    "teachings-of-presidents-of-the-church-lorenzo-snow": None,
    "teachings-joseph-f-smith": None,
    "teachings-heber-j-grant": ("Heber J.", "Grant"),
    "teachings-george-albert-smith": ("George Albert", "Smith"),
    "teachings-david-o-mckay": ("David O.", "McKay"),
    "teachings-of-presidents-of-the-church-joseph-fielding-smith": ("Joseph Fielding", "Smith"),
    "teachings-harold-b-lee": ("Harold B.", "Lee"),
    "teachings-spencer-w-kimball": ("Spencer W.", "Kimball"),
    "teachings-of-presidents-of-the-church-ezra-taft-benson": ("Ezra Taft", "Benson"),
    "teachings-of-presidents-of-the-church-howard-w-hunter": ("Howard W.", "Hunter"),
    "teachings-of-presidents-of-the-church-gordon-b-hinckley": ("Gordon B.", "Hinckley"),
    "teachings-of-presidents-of-the-church-thomas-s-monson": ("Thomas S.", "Monson"),
    "teachings-of-presidents-of-the-church-russell-m-nelson": ("Russell M.", "Nelson"),
}

GC_LINK = re.compile(r"/general-conference/(\d{4})/(\d{2})/([^?#\s\"]+)")
PAGES = r"(\d+)(?:\s*[–-]\s*(\d+))?"   # "134", "134–35", "99–101"
CONFERENCE_REPORT = re.compile(r"Conference Report,\s*(Apr|Oct)\.?\s*(\d{4}),\s*" + PAGES)
MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "June": 6, "July": 7, "Aug": 8, "Sept": 9, "Oct": 10,
          "Nov": 11, "Dec": 12}
ISSUE = re.compile(r"\b(?:Ensign|Liahona|Ensign or Liahona),\s*(" + "|".join(MONTHS) + r")\.?\s*(\d{4}),\s*" + PAGES)
# a short repeat citation: only a quoted title and a page (range)
REPEAT = re.compile(r"(?:See |In )?“([^”]+?),?”\s*(\d+)(?:[–-]\d+)?\.?")
TITLE_IN_FULL = re.compile(r"“([^”]+?),?”")
SEE_ALSO = re.compile(r"\bsee also\b", re.I)

# Paragraphs that inherit the next footnote (rule "a footnote ends a multi-paragraph excerpt"): prose of the
# Teachings sections, outside figures (study boxes, captions).
INHERIT_SECTIONS = {"teachings"}
INHERIT_CONTAINERS = {"", "list", "poetry", "citation-info"}


class TalkIndex:
    """The lookups the rules need, read once from core.<N>.db (read-only)."""

    def __init__(self, path: Optional[str] = None):
        path = path or db.CORE_DB_PATH
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            self.talks: Dict[int, dict] = {
                tid: {"title": title, "date": date, "speaker_id": sid, "speaker": f"{given} {last}".strip()}
                for tid, title, date, sid, given, last in conn.execute(
                    "SELECT t.ID, t.Title, t.Date, t.SpeakerID, s.GivenNames, s.LastNames FROM talk t "
                    "JOIN speaker s ON s.ID = t.SpeakerID WHERE t.Corpus IN ('E', 'G')")}
            self.by_uri: Dict[str, int] = {
                uri.split("?")[0].rstrip("/"): tid for tid, uri in
                conn.execute("SELECT talk_id, uri_gc FROM talk_metadata WHERE uri_gc LIKE '/%'") if tid in self.talks}
            self.speaker_ids: Dict[Tuple[str, str], Set[int]] = {}
            for sid, given, last in conn.execute("SELECT ID, GivenNames, LastNames FROM speaker"):
                self.speaker_ids.setdefault((given, last), set()).add(sid)
            # (Publication, key) → [(start, end, talk_id)] by start page; key = (year, 'A'|'S') or 'YYYY-MM'
            self.ranges: Dict[Tuple[str, object], List[Tuple[int, int, int]]] = {}
            self.uri_of: Dict[int, str] = {}
            for uri, tid in sorted(self.by_uri.items()):
                self.uri_of.setdefault(tid, uri)
            rows = conn.execute(
                "SELECT c.Publication, c.Year, c.Annual, c.IssueDate, ct.StartPageNum, ct.EndPageNum, ct.TalkID "
                "FROM conference_talk ct JOIN conf_session s ON s.ID = ct.SessionID "
                "JOIN conference c ON c.ID = s.ConferenceID").fetchall()
        finally:
            conn.close()
        grouped: Dict[Tuple[str, object], List[Tuple[int, Optional[int], int]]] = {}
        # (Publication, key) → every talk of that conference (issue), with or without page numbers (rule 5)
        self.in_key: Dict[Tuple[str, object], Set[int]] = {}
        # (Publication, key) → the start page of its last talk, when core holds no end page for it (rule 5)
        self.open_from: Dict[Tuple[str, object], int] = {}
        for pub, year, annual, issue, start, end, tid in rows:
            key = (pub, (int(year), annual)) if pub == "Conference Report" else ("issue", str(issue)[:7])
            if tid in self.talks:
                self.in_key.setdefault(key, set()).add(tid)
            if not str(start or "").isdigit():
                continue
            grouped.setdefault(key, []).append((int(start), int(end) if str(end or "").isdigit() else None, tid))
        for key, talks in grouped.items():
            talks.sort()
            last_start, last_end, _ = talks[-1]
            if last_end is None or last_end <= last_start:
                self.open_from[key] = last_start
            filled = []
            for i, (start, end, tid) in enumerate(talks):
                if key[0] == "issue":   # Ensign/Liahona: a talk runs to the next talk's start page
                    nxt = talks[i + 1][0] if i + 1 < len(talks) else None
                    end = max(end or start, nxt) if nxt is not None else (end or start)
                filled.append((start, end if end is not None else start, tid))
            self.ranges[key] = filled

    def president_ids(self, book: str) -> Set[int]:
        name = PRESIDENT_SPEAKER[book]
        if name is None:
            return set()
        ids = {sid for sid in self.speaker_ids.get(name, set())
               if any(t["speaker_id"] == sid for t in self.talks.values())}
        if len(ids) != 1:
            raise ValueError(f"{book}: speaker {name} is {len(ids)} speakers with conference talks in core, not 1")
        return ids

    def talks_at(self, key: Tuple[str, object], first: int, last: int, speakers: Set[int]) -> List[int]:
        """The president's talks whose page range holds all the cited pages first..last."""
        return [tid for start, end, tid in self.ranges.get(key, [])
                if start <= first and last <= end and self.talks[tid]["speaker_id"] in speakers]

    def titled(self, key: Tuple[str, object], titles: Set[str], speakers: Set[int]) -> List[int]:
        """The president's talks of that conference (issue) whose normalized title is one of `titles`."""
        return sorted(tid for tid in self.in_key.get(key, ()) if self.talks[tid]["speaker_id"] in speakers
                      and title_norm(self.talks[tid]["title"] or "") in titles)


@dataclass
class NoteSource:
    key: str
    talk_id: Optional[int]
    method: Optional[str]          # gc_link | conference_report | ensign | repeat_title | title_match ("+": several;
                                   # "+see_also": named only after "see also")
    found: Dict[int, List[str]] = field(default_factory=dict)  # every talk a rule named → the rules naming it
    reason: Optional[str] = None   # why no talk: none | ambiguous


@dataclass
class BlockSource:
    data_aid: str
    talk_id: int
    method: str                    # the note's method
    note_key: str                  # the footnote it comes from
    via: str                       # "note" (its own) or "next_note" (inherited)


def match_note(note: Note, book: str, index: TalkIndex, title_match: bool = True) -> NoteSource:
    """Rules 1–3 and 5 on one footnote (rule 4 needs the page: resolve_page). title_match=False leaves rule 5 out.

    A talk named only after the footnote's first "see also" gets "+see_also" after its rules in the method, unless
    the part before it quotes the talk's title or cites a Conference Report (the same sermon in another
    publication): the excerpt's own source is another work, the talk a further place to read it."""
    speakers = index.president_ids(book)
    found: Dict[int, List[str]] = {}
    in_see_also: Dict[int, List[bool]] = {}     # talk → for each citation naming it, whether it follows "see also"

    def name(tid: int, rule: str, after: bool) -> None:
        found.setdefault(tid, []).append(rule)
        in_see_also.setdefault(tid, []).append(after)

    after_links = _links_after_see_also(note)
    hrefs = note.links + [u.get("href", "") for u in note.reference_uris]
    for href in hrefs:
        m = GC_LINK.search(href or "")
        if m:
            tid = index.by_uri.get("/general-conference/{}/{}/{}".format(*m.groups()).rstrip("/"))
            if tid is not None:
                name(tid, "gc_link", href in after_links)
    see_also = SEE_ALSO.search(note.text)
    cut = see_also.start() if see_also else len(note.text)
    citations = []    # (rule, conference key, first page, last page, after "see also")
    for m in CONFERENCE_REPORT.finditer(note.text):
        key = ("Conference Report", (int(m.group(2)), "A" if m.group(1) == "Apr" else "S"))
        citations.append(("conference_report", key, *_pages(m.group(3), m.group(4)), m.start() >= cut))
    for m in ISSUE.finditer(note.text):
        key = ("issue", f"{m.group(2)}-{MONTHS[m.group(1)]:02d}")
        citations.append(("ensign", key, *_pages(m.group(3), m.group(4)), m.start() >= cut))
    titles = {title_norm(t) for t in TITLE_IN_FULL.findall(note.text)} if title_match else set()
    titles_before = {title_norm(t) for t in TITLE_IN_FULL.findall(note.text[:cut])}
    for rule, key, first, last, after in citations:
        talks = index.talks_at(key, first, first, speakers)          # the talk holding the cited start page
        if len(talks) > 1:                                           # two talks hold it: the one holding the range
            whole = [t for t in talks if t in index.talks_at(key, first, last, speakers)]
            talks = whole if len(whole) == 1 else talks
        open_from = index.open_from.get(key)
        if titles and (len(talks) > 1 or (not talks and open_from is not None and last >= open_from)):
            named = index.titled(key, titles, speakers)
            if len(named) == 1:
                talks, rule = named, "title_match"
                after = after or _title_of(index, named[0]) not in titles_before   # the title it matched
        for tid in talks:
            name(tid, rule, after)
    found = {tid: sorted(set(rules)) for tid, rules in found.items()}
    if len(found) == 1:
        tid, rules = next(iter(found.items()))
        before = note.text[:cut]
        if see_also and all(in_see_also[tid]) and _title_of(index, tid) not in titles_before \
                and not CONFERENCE_REPORT.search(before):
            rules = rules + ["see_also"]
        return NoteSource(note.key, tid, "+".join(rules), found)
    return NoteSource(note.key, None, None, found, "ambiguous" if found else "none")


def _title_of(index: TalkIndex, tid: int) -> str:
    return title_norm(index.talks[tid]["title"] or "")


def _links_after_see_also(note: Note) -> Set[str]:
    """The hrefs of the note's links that come after its first "see also" (none without one)."""
    soup = BeautifulSoup(note.html or "", "html.parser")
    text, after = "", set()
    for node in soup.descendants:
        if isinstance(node, NavigableString) and not isinstance(node, Comment):
            text += str(node)
        elif isinstance(node, Tag) and node.name == "a" and node.get("href") and SEE_ALSO.search(text):
            after.add(node["href"])
    return after


def resolve_page(page: Page, index: TalkIndex, title_match: bool = True
                 ) -> Tuple[Dict[str, NoteSource], Dict[str, BlockSource]]:
    """Every footnote's talk (rules 1–5) and every block's talk on one page: (by note key, by block data-aid)."""
    notes: Dict[str, NoteSource] = {}
    titles: Dict[str, NoteSource] = {}       # a full citation's title → its resolved source, in page order
    order = sorted(page.notes, key=_note_number)
    for note in order:
        src = match_note(note, page.book, index, title_match)
        rep = REPEAT.fullmatch(note.text.strip())
        if src.talk_id is None and src.reason == "none" and rep:
            earlier = titles.get(_title_key(rep.group(1)))
            if earlier is not None:
                src = NoteSource(note.key, earlier.talk_id, "repeat_title", {earlier.talk_id: ["repeat_title"]})
        if src.talk_id is not None and src.method != "repeat_title" and not rep:
            for t in TITLE_IN_FULL.findall(_cited_part(note.text, src.method)):
                titles.setdefault(_title_key(t), src)
        notes[note.key] = src

    blocks: Dict[str, BlockSource] = {}
    for b in page.blocks:
        own = [k for k in b.notes if k in notes]
        if own and notes[own[-1]].talk_id is not None:
            ns = notes[own[-1]]
            blocks[b.data_aid] = BlockSource(b.data_aid, ns.talk_id, ns.method, ns.key, "note")
    pending: List[Block] = []          # Teachings paragraphs without a footnote, waiting for the next one
    group = None
    for b in page.blocks:
        if b.role == "heading":            # a heading starts a new subsection
            pending, group = [], None
            continue
        if not _inherits(b):               # figures, captions, other sections: neither take nor give
            continue
        key = (b.section, b.subsection, b.minor_heading)
        if key != group:
            pending, group = [], key
        if not b.notes:
            pending.append(b)
            continue
        ns = notes.get(b.notes[0])         # the next footnote: the first marker of the next paragraph that has one
        if ns is not None and ns.talk_id is not None:
            for p in pending:
                blocks[p.data_aid] = BlockSource(p.data_aid, ns.talk_id, ns.method, ns.key, "next_note")
        pending = []
    return notes, blocks


def _cited_part(text: str, method: str) -> str:
    """The part of a footnote that names its talk: after its first "see also" for a "+see_also" match, else before
    it (the other part cites other works, whose titles a repeat citation must not take)."""
    m = SEE_ALSO.search(text)
    if m is None:
        return text
    return text[m.start():] if method.endswith("see_also") else text[:m.start()]


def _pages(first: str, last: Optional[str]) -> Tuple[int, int]:
    """A cited page or page range: "134" → (134, 134), "134"–"35" → (134, 135), "99"–"101" → (99, 101)."""
    if not last:
        return int(first), int(first)
    if len(last) < len(first):
        last = first[:len(first) - len(last)] + last
    return int(first), max(int(first), int(last))


def _inherits(b: Block) -> bool:
    return b.section_key in INHERIT_SECTIONS and b.role == "prose" and b.container in INHERIT_CONTAINERS \
        and b.region == "body"


def _note_number(note: Note) -> Tuple[int, str]:
    m = re.fullmatch(r"note(\d+)", note.key)
    return (int(m.group(1)) if m else 0, note.key)


def _title_key(title: str) -> str:
    return re.sub(r"\s+", " ", title).strip(" ,").lower()


QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def title_norm(title: str) -> str:
    """A title for rule 5's comparison: quotes straightened, capitals, whitespace runs and the trailing punctuation
    and quotes ignored."""
    t = re.sub(r"\s+", " ", title.translate(QUOTES)).strip().lower()
    return re.sub(r"[\s.,;:!?'\"]+$", "", t).lstrip("'\" ")
