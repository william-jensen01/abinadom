"""Shared harness for the hymns tests.

- A fake Church music API (`FakeMusicAPI`) that serves the responses recorded from the live site on 2026-12-12 in
  tests/fixtures/hymns/, restricted to the songs of a `MusicWorld`, and the study pages those songs link. Requests' HTTPAdapter.send is patched, so the
  fetcher must use `requests` (as utils.church_api does).
- In-process runs of the hymns scripts (`run_script` from tests/scripture_world.py).
- `hymns_db_at`: points the in-process server at a hymns.db (db.HYMNS_DB_PATH), as scripture_db_at does for
  scripture.db.
- Real-data guards: the real hymns.db is SCI_TEST_HYMNS_DB when set (a hymns.db made by fetch_hymns.py anywhere, so a
  worktree never has to put one into the production checkout), else the one beside the other dbs (DB_DIR, or
  SCI_TEST_DB_DIR). A missing one fails the real-data tests unless SCI_TEST_SKIP_REAL_DB=1, like the scripture tests.
"""
import contextlib
import copy
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from db import DB_DIR
from extractors import rsc
from tests.scripture_world import FULL_DB, call_tools, need_real_db, run_script  # noqa: F401  (re-exported)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "hymns"
# The real hymns.db for the real-data tests (test_hymns_full.py): SCI_TEST_HYMNS_DB, else the db dir's hymns.db. Only
# ever copied, never opened in place.
FULL_HYMNS_DB = Path(os.environ.get("SCI_TEST_HYMNS_DB") or Path(DB_DIR) / "hymns.db")

MUSIC_HOST = "www.churchofjesuschrist.org"
MUSIC_API_PATH = "/media/music/api"
BOOKS = ("hymns-for-home-and-church", "hymns", "childrens-songbook")   # fact: songBookData slugs, live 2026-12-12
# The plain titles get_hymn and search accept besides the slug.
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
    the recorded songBookData response (songList filtered to `songs[book]`).
    `about[uri]` is the page data of the "About the Hymns" page a song links.
    `page_cap`: the most entries one songsFilteredList response holds, whatever `limit` asks for (a test lowers it
    to make the fetcher page with `offset` until it has `total` entries)."""

    def __init__(self, songs: dict, listing: dict, song: dict, book_list: dict, about: dict):
        self.songs, self.listing, self.song, self.book_list, self.about = songs, listing, song, book_list, about
        self.unlisted: set = set()      # (book, slug) left out of songsFilteredList while songBookData lists them
        self.page_cap = 10_000

    def copy(self) -> "MusicWorld":
        w = MusicWorld(*(copy.deepcopy(x) for x in (self.songs, self.listing, self.song, self.book_list,
                                                    self.about)))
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
    about = {}
    for path in (FIXTURE_DIR / "about").glob("*.rsc"):
        text = path.read_bytes().decode("utf-8")
        about[rsc.page(text)["uri"]] = text
    return MusicWorld(songs, listing, song, book_list, about)


# ---------------------------------------------------------------------------
# Fake music API
# ---------------------------------------------------------------------------

class FakeMusicAPI:
    """Patches requests' HTTPAdapter.send to serve `world` at https://www.churchofjesuschrist.org/media/music/api,
    and its study pages' data at /study<uri>, recorded in `requests` as type "about" with the uri as identifier.

    Like the live site: `type`, `lang` and `identifier` query parameters; JSON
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

        def study_page(request, u, q):
            """Like the live site: the header RSC: 1 is answered 307 to …&_rsc, then 200 text/x-component."""
            resp = Response()
            resp.url, resp.request, resp._content = request.url, request, b""
            if request.headers.get("RSC") != "1":
                resp.status_code, resp.headers["Content-Type"] = 200, "text/html"
                return resp
            if "_rsc" not in q:
                resp.status_code, resp.headers["Location"] = 307, f"{u.path}?{u.query}&_rsc"
                return resp
            uri = u.path.removeprefix("/study")
            api.requests.append(dict(t=time.monotonic(), type="about", identifier=uri, lang=q.get("lang", [None])[0],
                                     ua=request.headers.get("User-Agent", ""), url=request.url))
            resp.status_code = api.fail.get(("about", uri), 200 if uri in api.world.about else 404)
            resp.headers["Content-Type"] = "text/x-component" if resp.status_code == 200 else "text/plain"
            resp._content = api.world.about.get(uri, "").encode("utf-8")
            return resp

        def send(adapter, request, **kwargs):
            u = urlparse(request.url)
            if u.hostname != MUSIC_HOST:
                return api._orig(adapter, request, **kwargs)
            q = parse_qs(u.query, keep_blank_values=True)
            if u.path.startswith("/study/"):
                return study_page(request, u, q)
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
# Reading results back
# ---------------------------------------------------------------------------

def stored_listing(db, book: str) -> dict | None:
    """A book's songsFilteredList as hymns.db's raw layer holds it: the page at offset 0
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
