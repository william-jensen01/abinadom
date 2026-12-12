"""Shared harness for the hymns acceptance tests (docs/hymns/ACCEPTANCE.md).

- A fake Church music API (`FakeMusicAPI`) that serves the responses recorded from the live site on 2026-12-12 in
  tests/fixtures/hymns/, restricted to the songs of a `MusicWorld`. Requests' HTTPAdapter.send is patched, so the
  fetcher must use `requests` (as utils.church_api does).
- In-process runs of the hymns scripts (`run_script` from tests/scripture_world.py).
- `hymns_db_at`: points the in-process server at a hymns.db (db.HYMNS_DB_PATH), as scripture_db_at does for
  scripture.db.
- Reference helpers that derive expected values from the Church responses alone (never from the implementation).
- Real-data guards: the real hymns.db is SCI_TEST_HYMNS_DB when set (a hymns.db made by fetch_hymns.py anywhere, so a
  worktree never has to put one into the production checkout), else the one beside the other dbs (DB_DIR, or
  SCI_TEST_DB_DIR). A missing one fails the real-data tests unless SCI_TEST_SKIP_REAL_DB=1, like the scripture tests.
"""
import contextlib
import copy
import html as html_lib
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from config.scripture_books import BOOK_CROSSWALK
from db import DB_DIR
from tests.scripture_world import FULL_DB, call_tools, need_real_db, run_script  # noqa: F401  (re-exported)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "hymns"
# The real hymns.db for the real-data tests (test_hymns_full.py): SCI_TEST_HYMNS_DB, else the db dir's hymns.db. Only
# ever copied, never opened in place.
FULL_HYMNS_DB = Path(os.environ.get("SCI_TEST_HYMNS_DB") or Path(DB_DIR) / "hymns.db")

MUSIC_HOST = "www.churchofjesuschrist.org"
MUSIC_API_PATH = "/media/music/api"
BOOKS = ("hymns-for-home-and-church", "hymns", "childrens-songbook")   # fact: songBookData slugs, live 2026-12-12
# The plain titles get_hymn and search accept besides the slug (decision 6).
PLAIN_TITLES = {"hymns-for-home-and-church": "Hymns for Home and Church", "hymns": "Hymns",
                "childrens-songbook": "Children’s Songbook"}
HYMNS_COLLECTION = "Hymns"
NEW_SONG = ("hymns-for-home-and-church", "a-quiet-night")   # #1212: absent from the first fetch of the incremental test


def _load(name: str):
    return json.loads((FIXTURE_DIR / name).read_text())


# ---------------------------------------------------------------------------
# The world: which songs the fake site lists, and their recorded responses
# ---------------------------------------------------------------------------

class MusicWorld:
    """What the fake music site serves. `songs[book]` is the book's song list as [(number, slug)] in book order;
    `listing[(book, slug)]` its songsFilteredList entry; `song[slug]` the `api?type=song` response; `book_list[book]`
    and `book_info[book]` the recorded songBookData and book responses (songList filtered to `songs[book]`).
    `page_cap`: the most entries one songsFilteredList response holds, whatever `limit` asks for (a test lowers it
    to make the fetcher page with `offset` until it has `total` entries)."""

    def __init__(self, songs: dict, listing: dict, song: dict, book_list: dict, book_info: dict):
        self.songs, self.listing, self.song, self.book_list, self.book_info = songs, listing, song, book_list, book_info
        self.unlisted: set = set()      # (book, slug) left out of songsFilteredList while songBookData lists them
        self.page_cap = 10_000

    def copy(self) -> "MusicWorld":
        w = MusicWorld(*(copy.deepcopy(x) for x in (self.songs, self.listing, self.song, self.book_list,
                                                    self.book_info)))
        w.unlisted = set(self.unlisted)
        w.page_cap = self.page_cap
        return w

    def without(self, book: str, slug: str) -> "MusicWorld":
        """A copy whose `book` no longer lists `slug` (as before the Church released it)."""
        w = self.copy()
        w.songs[book] = [(n, s) for n, s in w.songs[book] if s != slug]
        return w

    def entries(self):
        """Every (book, number, slug, listing entry, song data) the world lists, in book order."""
        for b in BOOKS:
            for n, s in self.songs[b]:
                yield b, n, s, self.listing[(b, s)], self.song[s]["data"]

    # -- responses --------------------------------------------------------------------------------------------
    def respond(self, typ: str, ident: str):
        if typ == "songBookData" and ident in self.book_list:
            r = copy.deepcopy(self.book_list[ident])
            keep = [s for n, s in self.songs[ident]]
            if "songList" in r["data"][0]:       # a shape-change test may have renamed it: serve that as it is
                r["data"][0]["songList"] = [x for x in r["data"][0]["songList"] if x["slug"] in keep]
            return 200, r
        if typ == "songsFilteredList":
            try:
                f = json.loads(ident)
            except ValueError:
                return 400, {"error": "identifier is not JSON"}
            if not isinstance(f, dict) or "limit" not in f or "orderByKey" not in f:
                # fact: live 2026-12-12, a filter without limit, or without orderByKey, gets HTTP 500 {"data": []}
                return 500, {"data": [], "correlationToken": "fake"}
            books = [b for b in BOOKS if b in (f.get("bookQueryList") or [])]
            data = [copy.deepcopy(self.listing[(b, s)]) for b in books for _, s in self.songs[b]
                    if (b, s) not in self.unlisted]
            off, lim = int(f.get("offset") or 0), min(int(f["limit"]), self.page_cap)
            return 200, {"data": data[off:off + lim], "limit": lim, "offset": off, "total": len(data),
                         "correlationToken": "fake"}
        if typ == "song" and ident in self.song and any(s == ident for b in BOOKS for _, s in self.songs[b]):
            return 200, copy.deepcopy(self.song[ident])
        if typ == "book" and ident in self.book_info:
            return 200, copy.deepcopy(self.book_info[ident])
        if typ == "collectionFilters":      # recorded for one book at a time (whole books, not cut to the world)
            try:
                books = json.loads(ident)
            except ValueError:
                return 400, {"error": "identifier is not JSON"}
            if isinstance(books, list) and len(books) == 1 and books[0] in BOOKS:
                return 200, _load(f"collectionFilters.{books[0]}.json")
        return 404, {"error": "not found"}


def load_world() -> MusicWorld:
    """The fast-test world from tests/fixtures/hymns/ (manifest.json lists the songs per book)."""
    manifest = _load("manifest.json")
    songs = {b: [(e["number"], e["slug"]) for e in manifest["books"][b]] for b in BOOKS}
    listing, song = {}, {}
    for b in BOOKS:
        for e in _load(f"listing.{b}.json")["data"]:
            listing[(b, e["slug"])] = e
    for b in BOOKS:
        for _, s in songs[b]:
            song[s] = _load(f"song.{s}.json")
    book_list = {b: _load(f"songBookData.{b}.json") for b in BOOKS}
    book_info = {b: _load(f"book.{b}.json") for b in BOOKS}
    return MusicWorld(songs, listing, song, book_list, book_info)


# ---------------------------------------------------------------------------
# Fake music API
# ---------------------------------------------------------------------------

class FakeMusicAPI:
    """Patches requests' HTTPAdapter.send to serve `world` at https://www.churchofjesuschrist.org/media/music/api.

    Like the live site (docs/hymns/HANDOFF.md §2.1): `type`, `lang` and `identifier` query parameters; JSON
    identifiers must be URL-encoded (CloudFront answers 400 to raw braces, brackets or quotes); a songsFilteredList
    filter without `limit` or `orderByKey` gets 500. The fake also answers 400 when `lang` is not `eng`. `requests` records every request as a dict (t, type, identifier, lang, ua, url).
    `fail[(type, identifier)] = status` makes that request fail."""

    def __init__(self, world: MusicWorld):
        self.world = world
        self.requests: list[dict] = []
        self.fail: dict = {}

    def of_type(self, typ: str) -> list[str]:
        return [r["identifier"] for r in self.requests if r["type"] == typ]

    def __enter__(self):
        import time

        from requests.adapters import HTTPAdapter
        from requests.models import Response

        api = self
        self._orig = HTTPAdapter.send

        def send(adapter, request, **kwargs):
            u = urlparse(request.url)
            if u.hostname != MUSIC_HOST:
                return api._orig(adapter, request, **kwargs)
            q = parse_qs(u.query)
            typ = q.get("type", [""])[0]
            ident = unquote(q.get("identifier", [""])[0]) if "identifier" in q else ""
            lang = q.get("lang", [None])[0]
            api.requests.append(dict(t=time.monotonic(), type=typ, identifier=ident, lang=lang,
                                     ua=request.headers.get("User-Agent", ""), url=request.url))
            resp = Response()
            resp.url, resp.request = request.url, request
            resp.headers["Content-Type"] = "application/json"
            if u.path != MUSIC_API_PATH:
                status, body = 404, {"error": f"no such endpoint {u.path}"}
            elif re.search(r'[{}\[\]"]', u.query):
                status, body = 400, {"error": "CloudFront: unencoded JSON in the query string"}
            elif lang != "eng":
                status, body = 400, {"error": f"lang={lang!r}"}
            elif (typ, ident) in api.fail:
                status, body = api.fail[(typ, ident)], {"error": "boom"}
            else:
                status, body = api.world.respond(typ, ident)
            resp.status_code = status
            resp._content = json.dumps(body).encode()
            return resp

        HTTPAdapter.send = send
        return self

    def __exit__(self, *exc):
        from requests.adapters import HTTPAdapter
        HTTPAdapter.send = self._orig
        return False


# ---------------------------------------------------------------------------
# Pointing the in-process server at a hymns.db
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def hymns_db_at(path):
    """Point the in-process server at `path` as its hymns.db (db.HYMNS_DB_PATH) until the block exits."""
    import db as dbpkg
    missing = object()
    old = getattr(dbpkg, "HYMNS_DB_PATH", missing)
    dbpkg.HYMNS_DB_PATH = str(path)
    try:
        yield
    finally:
        if old is missing:
            del dbpkg.HYMNS_DB_PATH
        else:
            dbpkg.HYMNS_DB_PATH = old


@contextlib.contextmanager
def dbs_at(hymns, scripture):
    """hymns_db_at and scripture_db_at together."""
    from tests.scripture_world import scripture_db_at
    with hymns_db_at(hymns), scripture_db_at(scripture):
        yield


# ---------------------------------------------------------------------------
# Reference helpers: expected values from the Church responses alone
# ---------------------------------------------------------------------------

def plain(fragment: str) -> str:
    """Text of an HTML fragment: tags dropped, entities decoded, whitespace runs (incl. no-break spaces) as one
    space, trimmed."""
    s = re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", " ", fragment))
    return " ".join(html_lib.unescape(s).split())


def paragraphs(body: str) -> list[str]:
    """The plain text of each <p> of an HTML body (a verseBody or fullCreditsText), in order, empty ones dropped."""
    return [t for t in (plain(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.S)) if t]


STANZA_TYPES = ("Verse", "Chorus", "Bridge")   # fact: verseType values in the live song records; "Instructions" is
                                                # a note ("About this hymn", scripture prose), not a stanza


def expected_stanzas(song: dict) -> list[dict]:
    """[{type, number|None, lines}] for each non-Instructions verse of a song record, in the Church's order."""
    out = []
    for v in song["verses"]:
        if v["verseType"] == "Instructions":
            continue
        out.append({"type": v["verseType"], "number": v["verseNumber"] if v["verseType"] == "Verse" else None,
                    "lines": paragraphs(v["verseBody"])})
    return out


def stanza_key(stanza: dict) -> tuple:
    """(type, number) of a stanza or a search result's `stanza`: number only on a Verse (other keys are allowed, and a
    number on a Chorus or Bridge is not compared) (user, 2026-12-12)."""
    return stanza.get("type"), stanza.get("number") if stanza.get("type") == "Verse" else None


def lines_of(text: str) -> list[str]:
    """A stanza text as normalized lines (whitespace runs as one space), for comparing with `expected_stanzas`."""
    return [" ".join(x.split()) for x in (text or "").split("\n") if x.strip()]


def stored_listing(db, book: str) -> dict | None:
    """A book's songsFilteredList as hymns.db's raw layer holds it (ACCEPTANCE.md Interfaces): the page at offset 0
    under identifier `<book>`, each further page under `<book>@<offset>`, every page the response unmodified. Returns
    {"data": the pages' entries in order, "total": the API's total}, or None when nothing is stored for the book.
    Pages are followed from offset 0 by the entries each holds until `total` is reached (a stale page past the end is
    never read); a page whose `offset` is not the one it is stored under fails the test."""
    from tests.scripture_world import q
    data, total, off = [], None, 0
    while True:
        ident = book if off == 0 else f"{book}@{off}"
        rows = q(db, "SELECT json FROM raw_latest WHERE endpoint='songsFilteredList' AND identifier=? AND lang='eng'",
                 (ident, ))
        if not rows:
            assert off == 0, f"songsFilteredList {book}: {len(data)} of {total} entries stored, no page {ident!r}"
            return None
        page = json.loads(rows[0][0])
        assert int(page.get("offset") or 0) == off, f"songsFilteredList page {ident!r} holds offset {page.get('offset')}"
        total = page["total"] if total is None else total
        data += page["data"]
        off += len(page["data"])
        if off >= total or not page["data"]:
            return {"data": data, "total": total}


def same_link(item: dict, link: dict) -> bool:
    """Whether a get_hymn `scriptures` item comes from the song record's link `link`: `link_url` is the linkUrl
    verbatim, or `link_text` is its linkText under plain() (ACCEPTANCE.md Interfaces)."""
    return item.get("link_url") == link["linkUrl"] or plain(item.get("link_text") or "") == plain(link["linkText"])


_LINK = re.compile(r"^/scriptures/(?P<vol>[a-z-]+)/(?P<book>[a-z0-9-]+(?:/fac)?)/(?P<ch>\d+)(?:-(?P<ch_end>\d+))?"
                   r"(?:\?id=(?P<ids>[^#]*))?(?:#.*)?$")


def parse_link(url: str):
    """(volume, book path, first chapter, last chapter, ranges) for a study-path linkUrl, or None when it is not one.
    ranges is None for a whole-chapter link (no ?id=, or a chapter range such as /gen/6-8), else [(first, last)] from
    "p7-p8,p36" ([(7, 8), (36, 36)]). A parenthesised part ("p21(p14-p30)", context) is dropped: only the main
    verses count (user, 2026-12-12)."""
    m = _LINK.match(url)
    if not m:
        return None
    ch = int(m.group("ch"))
    ch_end = int(m.group("ch_end")) if m.group("ch_end") else ch
    ids = m.group("ids")
    if ids is None:
        return m.group("vol"), m.group("book"), ch, ch_end, None
    if ch_end != ch:
        return None
    ranges = []
    for part in re.sub(r"\([^)]*\)", "", ids).split(","):
        nums = [int(x) for x in re.findall(r"p(\d+)", part)]
        if not nums or len(nums) > 2:
            return None
        ranges.append((nums[0], nums[-1]))
    return m.group("vol"), m.group("book"), ch, ch_end, ranges


def cite_reference(cite: str, chapter: int, first=None, last=None) -> str:
    """get_verse's reference form: "Isa. 60", "Isa. 60:1", "Isa. 60:1–3" (en dash)."""
    if first is None:
        return f"{cite} {chapter}"
    return f"{cite} {chapter}:{first}" if last in (None, first) else f"{cite} {chapter}:{first}–{last}"


def expected_link_spans(url: str):
    """[(cite, chapter, first verse, last verse)] a linkUrl must resolve to (verses None for a whole chapter: one per
    chapter of a chapter range), or None when this helper cannot say (not a study path, or a book outside
    config/scripture_books.py)."""
    p = parse_link(url)
    if p is None:
        return None
    vol, book, ch, ch_end, ranges = p
    cite = (BOOK_CROSSWALK.get((vol, book)) or (None,))[0]
    if cite is None:
        return None
    if ranges is None:
        return [(cite, c, None, None) for c in range(ch, ch_end + 1)]
    return [(cite, ch, a, b) for a, b in ranges]


def expected_link_refs(url: str):
    """The references (get_verse form) a linkUrl must resolve to, or None (see expected_link_spans)."""
    spans = expected_link_spans(url)
    return None if spans is None else [cite_reference(c, ch, a, b) for c, ch, a, b in spans]


def expected_verse_hymn(spans, cite: str, chapter: int, lo: int, hi: int):
    """(refs, whole_chapter) get_verse must give for one hymn whose links resolve to `spans` when verses lo..hi of
    `cite` `chapter` are requested, or None when the hymn links none of them (user, 2026-12-12): a whole-chapter link
    gives the chapter reference and whole_chapter; otherwise each linked range overlapping the request gives the
    overlap, in verse order."""
    mine = [(a, b) for c, ch, a, b in spans if c == cite and ch == chapter]
    if not mine:
        return None
    if any(a is None for a, _ in mine):
        return [cite_reference(cite, chapter)], True
    refs = [cite_reference(cite, chapter, max(a, lo), min(b, hi)) for a, b in sorted(set(mine)) if a <= hi and b >= lo]
    return (refs, False) if refs else None


def expected_notes(song: dict) -> list[str]:
    """get_hymn's `notes`: the plain text of each "Instructions" entry of a song record, in the Church's order
    (paragraphs joined by a space; compare with whitespace runs as one space)."""
    return [" ".join(paragraphs(v["verseBody"])) for v in song["verses"] if v["verseType"] == "Instructions"]


def norm_ws(text: str) -> str:
    return " ".join((text or "").split())


ARRANGEMENT_SUFFIXES = ("-mens-choir", "-women", "-men")   # fact: slugs of the choir arrangements in hymns, live


def arrangement_pairs(entries) -> set:
    """{(arrangement number, congregational number)} in Hymns (1985), from its listing entries alone: an entry whose
    slug ends in a choir suffix is an arrangement of the entry with the same title whose slug has no such suffix."""
    plain_entries = [e for e in entries if not e["slug"].endswith(ARRANGEMENT_SUFFIXES)]
    pairs = set()
    for e in entries:
        if e["slug"].endswith(ARRANGEMENT_SUFFIXES):
            for c in plain_entries:
                if c["title"] == e["title"]:
                    pairs.add((e["songNumber"], c["songNumber"]))
    return pairs


def topic_matches(topic: str, tag: str) -> bool:
    """Decision 6's topic rule: case-insensitive, whole words; a multi-word topic matches its words in sequence."""
    words = [w for w in re.findall(r"\w+", topic.lower())]
    tag_words = re.findall(r"\w+", tag.lower())
    n = len(words)
    return n > 0 and any(tag_words[i:i + n] == words for i in range(len(tag_words) - n + 1))


def hymn_key(x: dict) -> tuple:
    """(book, number) of a tool result item."""
    return x.get("book"), x.get("number")


def call_tools_raw(env: dict, calls: list[tuple[str, dict]], unset: tuple = ()) -> list[str]:
    """Like call_tools, but returns each tool's raw text (for byte-for-byte comparisons)."""
    import asyncio
    import importlib

    from tests.scripture_world import _server_env, _tool_text

    async def go():
        from fastmcp import Client
        import server
        importlib.reload(server)
        out = []
        async with Client(server.mcp) as c:
            for name, args in calls:
                try:
                    out.append(_tool_text(await c.call_tool(name, args, raise_on_error=False)))
                except Exception as e:  # noqa: BLE001
                    out.append(f"TOOL ERROR: {e}")
        return out

    with _server_env(env, unset):
        return asyncio.run(go())


# get_verse calls whose output today (main @ 59c3e9a, before hymns) is recorded in
# tests/fixtures/hymns/get_verse_golden.json, on the fixture scripture world (tests/scripture_world.py built_db).
# None of them shows a JST verse (those rows come from core.db, which a new SCI release may change).
GOLDEN_CALLS = [
    {"book": "Psalms", "chapter": 23, "verse_start": 1},
    {"book": "Psalms", "chapter": 23},
    {"book": "John", "chapter": 3, "verse_start": 16},
    {"book": "Alma", "chapter": 32, "verse_start": 21, "verse_end": 23, "include_footnotes": False},
    {"book": "Moroni", "chapter": 10, "verse_start": 4, "verse_end": 5},
    {"book": "D&C", "chapter": 76, "verse_start": 22, "verse_end": 24},
    {"book": "Genesis", "chapter": 1, "verse_start": 1},
    {"book": "Genesis", "chapter": 9, "verse_start": 8},
    {"book": "Isaiah", "chapter": 53, "verse_start": 5},
    {"book": "Hezekiah", "chapter": 1},
    {"book": "Alma", "chapter": 99, "verse_start": 1},
]


# ---------------------------------------------------------------------------
# Fixtures (imported by tests/conftest.py)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def music_world():
    return load_world()


@pytest.fixture(scope="session")
def scripture_copy(tmp_path_factory):
    """A temp copy of the real scripture.db (the verse ids hymns link to). Fails when it is missing, like the other
    real-db fixtures; SCI_TEST_SKIP_REAL_DB=1 skips."""
    src = need_real_db(FULL_DB, "scripture db")
    dst = tmp_path_factory.mktemp("hymn-scripture") / "scripture.db"
    shutil.copy(src, dst)
    return dst


def fetch_into(db: Path, world: MusicWorld, *args, fast: bool = True):
    """Run fetch_hymns.py into `db` against `world`; returns (exit code, output, FakeMusicAPI)."""
    with FakeMusicAPI(world) as api:
        code, out = run_script("fetch_hymns.py", "--db", db, *args, fast=fast)
    return code, out, api


def build(db: Path, scripture: Path):
    return run_script("build_hymns.py", "--db", db, "--scripture-db", scripture)


@pytest.fixture(scope="session")
def hymns_fetched(tmp_path_factory, music_world):
    """A hymns.db holding the fake world's responses, produced by scripts/fetch_hymns.py."""
    db = tmp_path_factory.mktemp("hymns-fetched") / "hymns.db"
    code, out, _ = fetch_into(db, music_world)
    assert code == 0, f"fetch_hymns.py failed ({code}):\n{out[-2000:]}"
    return db


@pytest.fixture(scope="session")
def hymns_built(tmp_path_factory, hymns_fetched, scripture_copy):
    """hymns_fetched after build_hymns.py, linked against the real scripture.db (copy)."""
    db = tmp_path_factory.mktemp("hymns-built") / "hymns.db"
    shutil.copy(hymns_fetched, db)
    code, out = build(db, scripture_copy)
    assert code == 0, f"build_hymns.py failed ({code}):\n{out[-2000:]}"
    return db


@pytest.fixture(scope="module")
def hymn_tools(hymns_built, scripture_copy, weaviate_env):
    """call(calls) -> results: the MCP tools of the in-process server reading hymns_built and the scripture copy
    (embedded Weaviate with the talk collections only; no Hymns collection is needed by get_hymn / get_verse)."""
    _, env = weaviate_env

    def call(calls, env_over=None, hymns=None):
        with dbs_at(hymns or hymns_built, scripture_copy):
            return call_tools(dict(env, **(env_over or {})), calls)
    return call


@pytest.fixture(scope="module")
def hymns_loaded(hymns_built, scripture_copy, weaviate_env):
    """hymns_built loaded into the embedded Weaviate by run_hymns_pipeline.py (fake embedder). Returns
    (db, client, env); the in-process server reads hymns_built and the scripture copy for the rest of the module."""
    client, env = weaviate_env
    if client.collections.exists(HYMNS_COLLECTION):
        client.collections.delete(HYMNS_COLLECTION)
    code, out = run_script("run_hymns_pipeline.py", "--db", hymns_built, env=env)
    assert code == 0, f"run_hymns_pipeline.py failed ({code}):\n{out[-2000:]}"
    with dbs_at(hymns_built, scripture_copy):
        yield hymns_built, client, env
    if client.collections.exists(HYMNS_COLLECTION):
        client.collections.delete(HYMNS_COLLECTION)


def need_full_hymns_db():
    return need_real_db(FULL_HYMNS_DB, "hymns db (SCI_TEST_HYMNS_DB=<a hymns.db made by fetch_hymns.py> to use another)")


@pytest.fixture(scope="session")
def full_hymns_built(tmp_path_factory, scripture_copy):
    """build_hymns.py run on a temp copy of the real hymns.db (the real file is never opened by a test)."""
    src = need_full_hymns_db()
    db = tmp_path_factory.mktemp("hymns-full") / "hymns.db"
    shutil.copy(src, db)
    code, out = build(db, scripture_copy)
    print(out[-3000:])
    assert code == 0, f"build_hymns.py failed on the real hymns.db ({code}):\n{out[-2500:]}"
    return db
