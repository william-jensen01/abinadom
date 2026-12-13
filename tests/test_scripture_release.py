"""scripts/scripture_release.py: install a built scripture.db from a GitHub release, or prepare one for publishing.

The databases here are small ones the test makes (the normalized schema, one volume row, a build_meta whose build_id
is the tables' real hash). GitHub is a local stand-in for the public release download URLs and release list, as in
tests/talk_metadata_server.py:

    <url>/download/<tag>/scripture.db.gz   <url>/download/<tag>/SHA256SUMS   <url>/api/releases?per_page=..&page=..
"""
import gzip
import hashlib
import json
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_scriptures  # noqa: E402
import scripture_release as sr  # noqa: E402


def make_db(path: Path, name="Old Testament", sci="55", built_at="2026-11-08T00:08:08Z", build_id=None) -> str:
    ddl = (ROOT / "db" / "scripture_schema.sql").read_text().split(build_scriptures.MARKER, 1)[1]
    conn = sqlite3.connect(path)
    conn.executescript(ddl)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(volume)")]
    conn.execute(f"INSERT INTO volume ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                 [1 if c.endswith("id") or c == "sort" else name for c in cols])
    real = build_scriptures.build_id_of(conn)
    conn.executemany("INSERT INTO build_meta (key, value) VALUES (?, ?)",
                     [("build_id", build_id or real), ("core_db_version", sci), ("built_at", built_at),
                      ("raw_pages", "1"), ("schema_version", "1")])
    conn.commit()
    conn.close()
    return real


def tag(build_id, sci="55", date="20261108"):
    return f"scripture-sci{sci}-{date}-{build_id[:8]}"


class Releases:
    """releases: [(tag, scripture.db.gz bytes or None)], newest first as GitHub lists them. sums: {tag: SHA256SUMS}
    overriding the right one. per_page caps the list page size (to test paging). Every GET is logged as its path."""

    def __init__(self, releases=(), sums=None, per_page=None):
        self.assets = {t: d for t, d in releases if d is not None}
        self.tags = [t for t, _ in releases]
        self.sums = {t: f"{hashlib.sha256(d).hexdigest()}  {sr.ASSET}\n".encode() for t, d in self.assets.items()}
        self.sums.update(sums or {})
        self.per_page, self.log = per_page, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, status, body=b"Not Found"):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlparse(self.path)
                outer.log.append(u.path)
                parts = u.path.strip("/").split("/")
                if parts == ["api", "releases"]:
                    q = parse_qs(u.query)
                    per = min(int(q["per_page"][0]), outer.per_page or 100)
                    page = int(q["page"][0])
                    rows = [{"tag_name": t, "draft": False} for t in outer.tags][(page - 1) * per: page * per]
                    return self.send(200, json.dumps(rows).encode())
                if len(parts) == 3 and parts[0] == "download":
                    t, asset = parts[1], parts[2]
                    if asset == "SHA256SUMS" and t in outer.sums:
                        return self.send(200, outer.sums[t])
                    if asset == sr.ASSET and t in outer.assets:
                        return self.send(200, outer.assets[t])
                self.send(404)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.urls = ["--base-url", url + "/download", "--api-url", url + "/api/releases"]

    def downloads(self):
        return [p for p in self.log if p.endswith(sr.ASSET)]

    def __enter__(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def sci(monkeypatch):
    monkeypatch.setattr(sr, "SCI_DB_VERSION", "55")
    return lambda v: monkeypatch.setattr(sr, "SCI_DB_VERSION", v)


@pytest.fixture
def built(tmp_path):
    """A release's db (built 2026-11-08) as (build_id, gz bytes), outside the install dir."""
    src = tmp_path / "src"
    src.mkdir()
    build_id = make_db(src / "scripture.db")
    return build_id, gzip.compress((src / "scripture.db").read_bytes())


def gz_db(tmp_path, file, **kw):
    build_id = make_db(tmp_path / file, **kw)
    return build_id, gzip.compress((tmp_path / file).read_bytes())


def install(server, dest, *args):
    return sr.main(["install", "--db", str(dest), *server.urls, *args])


def test_installs_newest_release_for_sci_version(tmp_path, sci, built, capsys):
    build_id, data = built
    old_id, old = gz_db(tmp_path, "old.db", name="older build", built_at="2026-10-01T00:00:00Z")
    s57_id, s57 = gz_db(tmp_path, "s57.db", sci="57", built_at="2026-12-01T00:00:00Z")
    releases = [("talk-metadata-generated-sci55-pv1", None), (tag(s57_id, "57", "20261201"), s57),
                (tag(old_id, date="20261001"), old), (tag(build_id), data)]
    dest = tmp_path / "data" / "scripture.db"
    with Releases(releases, per_page=1) as s:
        assert install(s, dest) == 0, capsys.readouterr()
    assert sr.build_meta(dest)["build_id"] == build_id, "the newest-dated sci55 release, found across list pages"
    assert s.downloads() == [f"/download/{tag(build_id)}/{sr.ASSET}"]
    assert [p.name for p in dest.parent.iterdir()] == ["scripture.db"], "the staging dir must be removed"


def test_same_build_is_kept_without_download(tmp_path, sci, built, capsys):
    build_id, data = built
    dest = tmp_path / "scripture.db"
    make_db(dest)
    before = dest.read_bytes()
    with Releases([(tag(build_id), data)]) as s:
        assert install(s, dest) == 0
    assert s.downloads() == [] and dest.read_bytes() == before and "already holds" in capsys.readouterr().out


def test_other_build_needs_force(tmp_path, sci, built, capsys):
    build_id, data = built
    dest = tmp_path / "scripture.db"
    mine = make_db(dest, name="local build")
    with Releases([(tag(build_id), data)]) as s:
        assert install(s, dest) == 1
        assert "--force" in capsys.readouterr().err
        assert sr.build_meta(dest)["build_id"] == mine, "refused: the local file stays"
        assert install(s, dest, "--force") == 0
    assert sr.build_meta(dest)["build_id"] == build_id


def test_explicit_tag_needs_no_release_list(tmp_path, sci, built):
    build_id, data = built
    old_id, old = gz_db(tmp_path, "old.db", name="older build", built_at="2026-10-01T00:00:00Z")
    dest = tmp_path / "data" / "scripture.db"
    with Releases([(tag(build_id), data), (tag(old_id, date="20261001"), old)]) as s:
        assert install(s, dest, "--tag", tag(old_id, date="20261001")) == 0
    assert sr.build_meta(dest)["build_id"] == old_id
    assert not any(p.startswith("/api/") for p in s.log), "a given tag is fetched by its public URL alone"


def test_sha256_mismatch_installs_nothing(tmp_path, sci, built, capsys):
    build_id, data = built
    dest = tmp_path / "data" / "scripture.db"
    t = tag(build_id)
    with Releases([(t, data)], sums={t: f"{'0' * 64}  {sr.ASSET}\n".encode()}) as s:
        assert install(s, dest) == 1
    assert "SHA256SUMS" in capsys.readouterr().err
    assert list(dest.parent.iterdir()) == [], "no db and no staging dir left behind"


def test_build_id_that_does_not_match_tables_is_refused(tmp_path, sci, capsys):
    _, bad = gz_db(tmp_path, "bad.db", build_id="deadbeef" + "0" * 56)
    dest = tmp_path / "data" / "scripture.db"
    with Releases([(tag("deadbeef"), bad)]) as s:
        assert install(s, dest) == 1
    assert "hash to" in capsys.readouterr().err and not dest.exists()


def test_tag_and_file_must_agree(tmp_path, sci, built, capsys):
    _, data = built
    dest = tmp_path / "data" / "scripture.db"
    with Releases([("scripture-sci55-20261108-ffffffff", data)]) as s:
        assert install(s, dest) == 1
    assert "the file says build" in capsys.readouterr().err and not dest.exists()


def test_no_release_for_sci_version_names_the_others(tmp_path, sci, built, capsys):
    build_id, data = built
    sci("57")
    with Releases([(tag(build_id), data)]) as s:
        assert install(s, tmp_path / "x.db") == 1
    err = capsys.readouterr().err
    assert "SCI_DB_VERSION=57" in err and tag(build_id) in err


def test_missing_release_says_so(tmp_path, sci, capsys):
    with Releases() as s:
        assert install(s, tmp_path / "x.db", "--tag", "scripture-sci55-20261108-abcdef01") == 1
    assert "no release scripture-sci55-20261108-abcdef01" in capsys.readouterr().err


# ----------------------------------------------------------------------------- prepare
def prepare(server, db, out):
    return sr.main(["prepare", "--db", str(db), "--out", str(out), "--api-url", server.urls[-1]])


def test_prepare_writes_release_files_that_install(tmp_path, sci, capsys):
    db = tmp_path / "scripture.db"
    build_id = make_db(db)
    with Releases() as s:
        assert prepare(s, db, tmp_path / "out") == 0
    out = capsys.readouterr().out
    folder = tmp_path / "out" / tag(build_id)
    assert sorted(p.name for p in folder.iterdir()) == ["NOTES.md", "SHA256SUMS", sr.ASSET]
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [tag(build_id)], "no staging dir left"
    assert f"gh release create {tag(build_id)} {folder}/{sr.ASSET} {folder}/SHA256SUMS" in out
    assert "--latest=false" in out, "a scripture release must not become the repo's Latest"
    data = (folder / sr.ASSET).read_bytes()
    assert (folder / "SHA256SUMS").read_text() == f"{hashlib.sha256(data).hexdigest()}  {sr.ASSET}\n"

    dest = tmp_path / "data" / "scripture.db"
    with Releases([(tag(build_id), data)]) as s:
        assert install(s, dest) == 0
    assert sr.build_meta(dest)["build_id"] == build_id


def test_prepare_is_reproducible(tmp_path, sci):
    db = tmp_path / "scripture.db"
    build_id = make_db(db)
    with Releases() as s:
        assert prepare(s, db, tmp_path / "a") == 0 and prepare(s, db, tmp_path / "b") == 0
    a, b = (tmp_path / d / tag(build_id) / "SHA256SUMS" for d in "ab")
    assert a.read_text() == b.read_text(), "the same db prepares the same scripture.db.gz"


def test_prepare_published_tag_does_nothing(tmp_path, sci, built, capsys):
    build_id, data = built
    db = tmp_path / "scripture.db"
    make_db(db)
    with Releases([(tag(build_id), data)]) as s:
        assert prepare(s, db, tmp_path / "out") == 0
    assert "already published" in capsys.readouterr().out and not (tmp_path / "out").exists()


def test_prepare_refuses_inconsistent_build_id(tmp_path, sci, capsys):
    db = tmp_path / "scripture.db"
    make_db(db, build_id="deadbeef" + "0" * 56)
    with Releases() as s:
        assert prepare(s, db, tmp_path / "out") == 1
    assert "hash to" in capsys.readouterr().err and not (tmp_path / "out").exists()
