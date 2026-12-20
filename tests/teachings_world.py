"""Shared harness for the teachings tests: none of them needs a private database.

`core_db` and `scripture_db` make the two databases the build reads from small recorded extracts (core.json,
scripture.json); `teachings_built` (session) is the test world's teachings.db, fetched and built by the real scripts
against them, and `teachings_loaded` the same loaded into the embedded Weaviate. Both are shared: a test that changes
something works on a copy (`copy_db`).

A fake Church study site (`FakeStudySite`) serving the page data recorded from the live site on 2026-12-16 in
tests/fixtures/teachings/ (scripts/record_teachings_fixtures.py: each response cut to the rows extractors/rsc.py
reads), restricted to the pages of a `StudyWorld`. Like the live site it answers a request with the header `RSC: 1`
by a 307 to `…&_rsc` and then `text/x-component`; without the header it serves HTML. Requests' HTTPAdapter.send is
patched, so the fetcher must use `requests` (as utils.church_api does).
"""
import contextlib
import copy
import json
import re
import shutil
import sqlite3
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from config.teachings_books import BOOKS, COLLECTION_URI
from extractors import rsc
from tests.scripture_world import ROOT, run_script, scripture_db_at

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "teachings"
HOST = "www.churchofjesuschrist.org"
TAYLOR = "teachings-john-taylor"
NELSON = "teachings-of-presidents-of-the-church-russell-m-nelson"


FIELDING_SMITH = "teachings-of-presidents-of-the-church-joseph-fielding-smith"
COLLECTION = "PresidentsTeachings"


def _recorded(uri: str) -> str:
    return (FIXTURE_DIR / (uri.lstrip("/") + ".rsc")).read_bytes().decode("utf-8")


class StudyWorld:
    """What the fake site serves. `pages[slug]`: the book's page URIs in walk order (the fake rewrites each page's
    nextUri to the next of them, and its table of contents to link only them, plus `extra_links[slug]`).
    `recorded[uri]`: the recorded response. `fail[uri] = status` fails a request; `mangle[uri](text)` changes a
    response."""

    def __init__(self, pages: dict, recorded: dict):
        self.pages, self.recorded = pages, recorded
        self.extra_links: dict = {}
        self.fail: dict = {}
        self.mangle: dict = {}

    def copy(self) -> "StudyWorld":
        w = StudyWorld(copy.deepcopy(self.pages), dict(self.recorded))
        w.extra_links = copy.deepcopy(self.extra_links)
        w.fail, w.mangle = dict(self.fail), dict(self.mangle)
        return w

    def without(self, slug: str, uri: str) -> "StudyWorld":
        """A copy whose book `slug` no longer has page `uri` (as before the Church added it)."""
        w = self.copy()
        w.pages[slug] = [u for u in w.pages[slug] if u != uri]
        return w

    def edit(self, uri: str, *changes) -> "StudyWorld":
        """Serve page `uri` with each (old, new) of `changes` applied (edited)."""
        def mangle(text):
            for old, new in changes:
                text = edited(text, old, new)
            return text
        self.mangle[uri] = mangle
        return self

    def rewrite(self, uri: str, change) -> "StudyWorld":
        """Serve page `uri` with change(body) as its body."""
        def mangle(text):
            table = rsc.rows(text)
            _, page = rsc.locate(table, rsc.PAGE_KEYS)
            row = page["body"][1:]
            table[row] = ("T", change(table[row][1]))
            return rsc.stream(table)
        self.mangle[uri] = mangle
        return self

    def all_pages(self) -> list:
        return [u for slug in BOOKS for u in self.pages[slug]]

    def respond(self, uri: str):
        """(status, body text) the site serves for a study URI."""
        if uri in self.fail:
            return self.fail[uri], "boom"
        if uri == COLLECTION_URI:
            text = self.recorded[uri]
        elif (m := re.fullmatch(r"/manual/([^/]+)", uri)) and m.group(1) in self.pages:
            text = self._toc(m.group(1))
        elif any(uri in pages for pages in self.pages.values()):
            text = self._page(uri)
        else:
            return 404, "not found"
        return 200, self.mangle[uri](text) if uri in self.mangle else text

    def _page(self, uri: str) -> str:
        slug = uri.split("/")[2]
        chain = self.pages[slug]
        i = chain.index(uri)
        text = self.recorded[uri]
        old = rsc.page(text)["nextUri"]
        new = f"{chain[i + 1]}?lang=eng" if i + 1 < len(chain) else "$undefined"
        return text.replace(f'"nextUri":{json.dumps(old if old is not None else "$undefined")}',
                            f'"nextUri":{json.dumps(new)}')

    def _toc(self, slug: str) -> str:
        keep = set(self.pages[slug]) | set(self.extra_links.get(slug, ()))
        uri = f"/manual/{slug}"
        table = rsc.rows(self.recorded[uri])
        _, obj = rsc.locate(table, rsc.PAGE_KEYS)
        body_id = obj["body"][1:]

        def link(m):
            return m.group(0) if m.group(1) in keep else ""
        body = re.sub(r'<li[^>]*>\s*<a href="([^"?#]+)[^"]*"[^>]*>.*?</a>\s*</li>\s*', link, table[body_id][1],
                      flags=re.S)
        body += "".join(f'<li><a href="{u}?lang=eng" class="list-tile"><p class="title">{u}</p></a></li>'
                        for u in self.extra_links.get(slug, ()))
        table[body_id] = ("T", body)
        return rsc.stream(table)


def edited(text: str, old: str, new: str) -> str:
    """A recorded response with `old` replaced by `new`, once, in the page's body (a text row, whose byte length is
    rewritten to match) or, where the body does not hold it, in the rest (the footnotes, as JSON)."""
    table = rsc.rows(text)
    _, obj = rsc.locate(table, rsc.PAGE_KEYS)
    body = obj["body"][1:]
    if old in table[body][1]:
        table[body] = ("T", table[body][1].replace(old, new, 1))
        return rsc.stream(table)
    assert old in text, f"the page does not hold {old!r}"
    return text.replace(old, new, 1)


def load_world() -> StudyWorld:
    """The test world from tests/fixtures/teachings/ (manifest.json lists the pages per book)."""
    manifest = json.loads((FIXTURE_DIR / "manifest.json").read_text())
    pages = {slug: [f"/manual/{slug}/{name}" for name in manifest["books"][slug]] for slug in BOOKS}
    uris = [COLLECTION_URI] + [f"/manual/{slug}" for slug in BOOKS] + [u for p in pages.values() for u in p]
    return StudyWorld(pages, {u: _recorded(u) for u in uris})


class FakeStudySite:
    """Patches requests' HTTPAdapter.send to serve `world` at https://www.churchofjesuschrist.org/study.
    `requests` records each page-data request (the leg after the 307) as dict(t, uri, lang, rsc, ua)."""

    def __init__(self, world: StudyWorld):
        self.world = world
        self.requests: list = []

    def uris(self) -> list:
        return [r["uri"] for r in self.requests]

    def __enter__(self):
        from requests.adapters import HTTPAdapter
        from requests.models import Response
        from requests.utils import get_encoding_from_headers

        site = self
        self._orig = HTTPAdapter.send

        def send(adapter, request, **kwargs):
            u = urlparse(request.url)
            if u.hostname != HOST:
                return site._orig(adapter, request, **kwargs)
            q = parse_qs(u.query, keep_blank_values=True)
            uri = u.path.removeprefix("/study")
            resp = Response()
            resp.url, resp.request = request.url, request
            is_rsc = request.headers.get("RSC") == "1"
            if is_rsc and "_rsc" not in q:
                resp.status_code, resp._content = 307, b""
                resp.headers["Location"] = f"{u.path}?{u.query}&_rsc"
                return resp
            if is_rsc:
                site.requests.append(dict(t=time.monotonic(), uri=uri, lang=q.get("lang", [None])[0], rsc=is_rsc,
                                          ua=request.headers.get("User-Agent", "")))
            if not is_rsc:
                status, body, ctype = 200, "<!DOCTYPE html><html></html>", "text/html; charset=utf-8"
            elif q.get("lang") != ["eng"]:
                status, body, ctype = 404, "no such language", "text/plain"
            else:
                status, body = site.world.respond(uri)
                ctype = "text/x-component" if status == 200 else "text/plain"
            resp.status_code = status
            resp.headers["Content-Type"] = ctype
            resp.encoding = get_encoding_from_headers(resp.headers)    # as requests does: Latin-1 for text/x-component
            resp._content = body.encode("utf-8")
            return resp

        HTTPAdapter.send = send
        return self

    def __exit__(self, *exc):
        from requests.adapters import HTTPAdapter
        HTTPAdapter.send = self._orig
        return False


def fetch_into(db, world: StudyWorld, *args, fast: bool = True):
    """Run scripts/fetch_teachings.py --db `db` against `world`; returns (exit code, output, FakeStudySite)."""
    with FakeStudySite(world) as site:
        code, out = run_script("fetch_teachings.py", "--db", db, *args, fast=fast)
    return code, out, site


def latest(db, identifier: str, endpoint: str = "page"):
    from tests.scripture_world import q
    rows = q(db, "SELECT json FROM raw_latest WHERE endpoint=? AND identifier=? AND lang='eng'", (endpoint, identifier))
    return rows[0][0] if rows else None


@contextlib.contextmanager
def teachings_db_at(path):
    """Point the in-process server at `path` as its teachings.db (db.TEACHINGS_DB_PATH) until the block exits."""
    import db as dbpkg
    old = dbpkg.TEACHINGS_DB_PATH
    dbpkg.TEACHINGS_DB_PATH = str(path)
    try:
        yield
    finally:
        dbpkg.TEACHINGS_DB_PATH = old


# ---------------------------------------------------------------------------
# The databases the build reads, from recorded extracts
# ---------------------------------------------------------------------------

def _fill(conn, table: str, extract: dict) -> None:
    cols = extract["columns"]
    conn.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", extract["rows"])


def core_db(path) -> Path:
    """A core.<N>.db holding the real rows of the talks the test world's footnotes cite, and of those beside them."""
    conn = sqlite3.connect(path)
    for table, extract in json.loads((FIXTURE_DIR / "core.json").read_text()).items():
        conn.execute(f"CREATE TABLE {table} ({', '.join(extract['columns'])})")
        _fill(conn, table, extract)
    conn.commit()
    conn.close()
    return Path(path)


def scripture_db(path) -> Path:
    """A scripture.db with every book, chapter and verse number of the real one, in both numberings, and no text:
    a verse's text is its number."""
    data = json.loads((FIXTURE_DIR / "scripture.json").read_text())
    conn = sqlite3.connect(path)
    conn.executescript((ROOT / "db" / "scripture_schema.sql").read_text())
    for table in ("volume", "book", "page"):
        _fill(conn, table, data[table])
    books = {uri: (book_id, core_id) for book_id, uri, core_id in
             conn.execute("SELECT book_id, uri, core_book_id FROM book")}
    for uri, chapters in data["verses"].items():
        for n, verses in chapters.items():
            page = conn.execute("INSERT INTO page (uri, book_id, kind, title, sort) VALUES (?, ?, 'chapter', ?, 0)",
                                (f"{uri}/{n}", books[uri][0], f"Chapter {n}")).lastrowid
            chapter = conn.execute("INSERT INTO chapter (page_id, book_id, number, title) VALUES (?, ?, ?, ?)",
                                   (page, books[uri][0], n, f"Chapter {n}")).lastrowid
            conn.executemany("INSERT INTO verse (chapter_id, book_id, chapter, verse, aid, pid_html_id, text, text_html) "
                             "VALUES (?, ?, ?, ?, '', ?, ?, '')",
                             [(chapter, books[uri][0], n, v, f"p{v}", str(v)) for v in range(1, verses + 1)])
    for uri, chapters in data["jst_verses"].items():
        conn.executemany("INSERT INTO jst_verse (book_id, core_book_id, chapter, verse, source_flag, text) "
                         "VALUES (?, ?, ?, ?, 'F', ?)",
                         [(*books[uri], n, v, str(v)) for n, verses in chapters.items() for v in range(1, verses + 1)])
    conn.execute("INSERT INTO build_meta (key, value) VALUES ('build_id', 'extract')")
    conn.commit()
    conn.close()
    return Path(path)


# ---------------------------------------------------------------------------
# The built and the loaded test world
# ---------------------------------------------------------------------------

def build(db, sources: dict) -> tuple:
    """Run scripts/build_teachings.py on `db`; returns (exit code, output)."""
    return run_script("build_teachings.py", "--db", db, "--core-db", sources["core"], "--scripture-db",
                      sources["scripture"])


def load(env: dict, db, *args) -> tuple:
    """Run scripts/run_teachings_pipeline.py on `db`; returns (exit code, output)."""
    return run_script("run_teachings_pipeline.py", "--db", db, *args, env=env)


def copy_db(src, dst) -> Path:
    shutil.copy(src, dst)
    return Path(dst)


@pytest.fixture(scope="session")
def sources(tmp_path_factory) -> dict:
    """The databases the build reads: {"core": path, "scripture": path}."""
    d = tmp_path_factory.mktemp("teachings-sources")
    return {"core": core_db(d / "core.db"), "scripture": scripture_db(d / "scripture.db")}


@pytest.fixture(scope="session")
def teachings_fetched(tmp_path_factory) -> Path:
    db = tmp_path_factory.mktemp("teachings-fetched") / "teachings.db"
    code, out, _ = fetch_into(db, load_world())
    assert code == 0, out[-1500:]
    return db


@pytest.fixture(scope="session")
def teachings_built(tmp_path_factory, teachings_fetched, sources) -> Path:
    db = copy_db(teachings_fetched, tmp_path_factory.mktemp("teachings-built") / "teachings.db")
    code, out = build(db, sources)
    assert code == 0, out[-3000:]
    return db


@pytest.fixture(scope="module")
def teachings_loaded(teachings_built, sources, weaviate_env):
    """teachings_built loaded into the embedded Weaviate, the in-process server reading it and the scripture extract:
    the env call_tools takes. The collection is removed afterwards."""
    client, env = weaviate_env
    client.collections.delete(COLLECTION)
    code, out = load(env, teachings_built)
    assert code == 0, out[-2000:]
    with teachings_db_at(teachings_built), scripture_db_at(sources["scripture"]):
        yield env
    client.collections.delete(COLLECTION)
