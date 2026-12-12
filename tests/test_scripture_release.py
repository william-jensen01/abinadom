"""scripts/scripture_release.py: publish a built scripture.db as a GitHub release, install one from a release.

The databases here are small ones the test makes (the normalized schema, one volume row, a build_meta whose build_id
is the tables' real hash). GitHub is a local fake: the API on 127.0.0.1, asset downloads redirected to "storage" on
localhost, which refuses an Authorization header as GitHub's signed storage URLs do.
"""
import gzip
import hashlib
import json
import os
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_scriptures  # noqa: E402
import scripture_release as sr  # noqa: E402

REPO = "owner/repo"


def make_db(path: Path, name="Old Testament", sci="55", built_at="2026-11-08T00:08:08Z", build_id=None) -> str:
    ddl = (ROOT / "db" / "scripture_schema.sql").read_text().split(build_scriptures.MARKER, 1)[1]
    conn = sqlite3.connect(path)
    conn.executescript(ddl)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(volume)")]
    conn.execute(f"INSERT INTO volume ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                 [1 if c.endswith("id") else name for c in cols])
    real = build_scriptures.build_id_of(conn)
    conn.executemany("INSERT INTO build_meta (key, value) VALUES (?, ?)",
                     [("build_id", build_id or real), ("core_db_version", sci), ("built_at", built_at),
                      ("raw_pages", "1"), ("schema_version", "1")])
    conn.commit()
    conn.close()
    return real


def gz_of(path: Path) -> bytes:
    return gzip.compress(path.read_bytes())


class FakeGitHub:
    """releases: [(tag, published_at, asset bytes or None)]. digest_override: {tag: digest} sent instead.
    upload_status: the answer to an asset upload (201 stores it). Publish requests land in created/uploads/deleted.
    private: API requests without an Authorization header get 404, as GitHub answers for a private repo."""

    def __init__(self, releases=(), digest_override=None, upload_status=201, private=False):
        self.log, self.auth_at_storage, self.auth_at_api, self.private = [], [], [], private
        self.created, self.uploads, self.deleted, self.upload_status = [], [], [], upload_status
        self.assets, self.releases = {}, []
        for i, (tag, when, data) in enumerate(releases, 1):
            assets = []
            if data is not None:
                self.assets[i] = data
                digest = (digest_override or {}).get(tag) or "sha256:" + hashlib.sha256(data).hexdigest()
                assets.append({"name": sr.ASSET, "size": len(data), "digest": digest,
                               "url": f"API/repos/{REPO}/releases/assets/{i}"})
            self.releases.append({"tag_name": tag, "published_at": when, "draft": False, "assets": assets})
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, code, body=b"", ctype="application/json", headers=()):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?")[0]
                outer.log.append(path)
                base = f"/repos/{REPO}/releases"
                if path.startswith("/storage/"):
                    outer.auth_at_storage.append(self.headers.get("Authorization"))
                    if self.headers.get("Authorization"):
                        return self.send(400, b"signed URL and Authorization header")
                    return self.send(200, outer.assets[int(path.rsplit("/", 1)[1])], "application/octet-stream")
                outer.auth_at_api.append(self.headers.get("Authorization"))
                if outer.private and not self.headers.get("Authorization"):
                    return self.send(404, b'{"message": "Not Found"}')
                if path == base:
                    return self.send(200, json.dumps(outer.view()).encode())
                if path.startswith(base + "/tags/"):
                    tag = path.rsplit("/", 1)[1]
                    hit = [r for r in outer.view() if r["tag_name"] == tag]
                    return self.send(200, json.dumps(hit[0]).encode()) if hit else self.send(404, b"{}")
                if path.startswith(base + "/assets/"):
                    i = path.rsplit("/", 1)[1]
                    return self.send(302, headers=[("Location", f"http://localhost:{outer.port}/storage/{i}")])
                self.send(404, b"{}")

            def do_POST(self):
                path, _, query = self.path.partition("?")
                outer.log.append(path)
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if path == f"/repos/{REPO}/releases":
                    rel = json.loads(body)
                    outer.created.append(rel)
                    rid = 100 + len(outer.created)
                    up = f"{outer.api}/uploads/repos/{REPO}/releases/{rid}/assets{{?name,label}}"
                    return self.send(201, json.dumps({"id": rid, "upload_url": up}).encode())
                if path.startswith("/uploads/"):
                    if outer.upload_status == 201:
                        outer.uploads.append((path, query, self.headers.get("Content-Type"), body))
                    return self.send(outer.upload_status, b"{}")
                self.send(404, b"{}")

            def do_DELETE(self):
                outer.deleted.append(self.path)
                self.send(204)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.api = f"http://127.0.0.1:{self.port}"

    def view(self):
        return [{**r, "assets": [{**a, "url": a["url"].replace("API", self.api)} for a in r["assets"]]}
                for r in self.releases]

    def __enter__(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def gh(monkeypatch, tmp_path):
    def use(server, sci="55", token="test-token"):
        monkeypatch.setattr(sr, "API", server.api)
        monkeypatch.setattr(sr, "SCI_DB_VERSION", sci)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        if token:
            monkeypatch.setenv("GITHUB_TOKEN", token)
        else:   # anonymous: no token variables and no gh to ask
            monkeypatch.delenv("GITHUB_TOKEN", raising=False)
            (tmp_path / "no-gh").mkdir(exist_ok=True)
            monkeypatch.setenv("PATH", str(tmp_path / "no-gh"))
        return server
    return use


@pytest.fixture
def built(tmp_path):
    """A release's db (built_at 2026-11-08) and its gz, outside the install dir."""
    src = tmp_path / "src"
    src.mkdir()
    build_id = make_db(src / "scripture.db")
    return build_id, gz_of(src / "scripture.db")


def tag(build_id, sci="55", date="20261108"):
    return f"scripture-sci{sci}-{date}-{build_id[:8]}"


def install(dest, *args):
    return sr.main(["install", "--db", str(dest), "--repo", REPO, *args])


def test_installs_newest_release_for_sci_version(tmp_path, gh, built, capsys):
    build_id, data = built
    other = tmp_path / "other.db"
    other_id = make_db(other, name="older build")
    sci57 = tmp_path / "sci57.db"
    make_db(sci57, sci="57")
    releases = [(tag(other_id, date="20261001"), "2026-10-01T00:00:00Z", gz_of(other)),
                (tag(build_id), "2026-11-08T00:00:00Z", data),
                ("scripture-sci57-20261201-aaaaaaaa", "2026-12-01T00:00:00Z", gz_of(sci57)),
                ("talk-metadata-generated-sci55-pv1", "2026-12-04T00:00:00Z", None)]
    dest = tmp_path / "data" / "scripture.db"
    with gh(FakeGitHub(releases)) as s:
        assert install(dest) == 0, capsys.readouterr()
    assert sr.build_meta(dest)["build_id"] == build_id, "the newest scripture-sci55-* release, not sci57's"
    assert s.auth_at_storage == [None], "the token must not follow the redirect to storage"
    assert [p.name for p in dest.parent.iterdir()] == ["scripture.db"], "the staging dir must be removed"


def test_public_repo_installs_without_token(tmp_path, gh, built):
    build_id, data = built
    dest = tmp_path / "data" / "scripture.db"
    with gh(FakeGitHub([(tag(build_id), "2026-11-08T00:00:00Z", data)]), token=None) as s:
        assert sr.token() is None
        assert install(dest) == 0
    assert sr.build_meta(dest)["build_id"] == build_id
    assert s.auth_at_api and set(s.auth_at_api + s.auth_at_storage) == {None}, "anonymous: no Authorization sent"


def test_private_repo_without_token_says_how(tmp_path, gh, built, capsys):
    build_id, data = built
    with gh(FakeGitHub([(tag(build_id), "2026-11-08T00:00:00Z", data)], private=True), token=None):
        assert install(tmp_path / "scripture.db") == 1
    err = capsys.readouterr().err
    assert "404" in err and "GITHUB_TOKEN" in err and "private" in err


def test_publish_without_token_is_refused(tmp_path, gh, capsys):
    db = tmp_path / "scripture.db"
    make_db(db)
    with gh(FakeGitHub(), token=None) as s:
        assert sr.main(["publish", "--db", str(db), "--repo", REPO]) == 1
    assert "token" in capsys.readouterr().err and s.log == []


def test_same_build_is_kept_without_download(tmp_path, gh, built, capsys):
    build_id, data = built
    dest = tmp_path / "scripture.db"
    make_db(dest)
    before = dest.read_bytes()
    with gh(FakeGitHub([(tag(build_id), "2026-11-08T00:00:00Z", data)])) as s:
        assert install(dest) == 0
    assert not any(p.startswith("/storage/") for p in s.log), "nothing to download for the same build"
    assert dest.read_bytes() == before and "already holds" in capsys.readouterr().out


def test_other_build_needs_force(tmp_path, gh, built, capsys):
    build_id, data = built
    dest = tmp_path / "scripture.db"
    mine = make_db(dest, name="local build")
    with gh(FakeGitHub([(tag(build_id), "2026-11-08T00:00:00Z", data)])):
        assert install(dest) == 1
        assert "--force" in capsys.readouterr().err
        assert sr.build_meta(dest)["build_id"] == mine, "refused: the local file stays"
        assert install(dest, "--force") == 0
    assert sr.build_meta(dest)["build_id"] == build_id


def test_explicit_tag(tmp_path, gh, built):
    build_id, data = built
    other = tmp_path / "other.db"
    other_id = make_db(other, name="older build")
    dest = tmp_path / "scripture.db"
    with gh(FakeGitHub([(tag(other_id, date="20261001"), "2026-10-01T00:00:00Z", gz_of(other)),
                        (tag(build_id), "2026-11-08T00:00:00Z", data)])):
        assert install(dest, "--tag", tag(other_id, date="20261001")) == 0
    assert sr.build_meta(dest)["build_id"] == other_id


def test_digest_mismatch_installs_nothing(tmp_path, gh, built, capsys):
    build_id, data = built
    dest = tmp_path / "scripture.db"
    t = tag(build_id)
    with gh(FakeGitHub([(t, "2026-11-08T00:00:00Z", data)], digest_override={t: "sha256:" + "0" * 64})):
        assert install(dest) == 1
    assert "sha256" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [tmp_path / "src"], "no db and no staging dir left behind"


def test_build_id_that_does_not_match_tables_is_refused(tmp_path, gh, capsys):
    bad = tmp_path / "bad.db"
    make_db(bad, build_id="deadbeef" + "0" * 56)
    dest = tmp_path / "data" / "scripture.db"
    with gh(FakeGitHub([(tag("deadbeef"), "2026-11-08T00:00:00Z", gz_of(bad))])):
        assert install(dest) == 1
    assert "hash to" in capsys.readouterr().err and not dest.exists()


def test_tag_and_file_must_agree(tmp_path, gh, built, capsys):
    build_id, data = built
    dest = tmp_path / "data" / "scripture.db"
    with gh(FakeGitHub([("scripture-sci55-20261108-ffffffff", "2026-11-08T00:00:00Z", data)])):
        assert install(dest) == 1
    assert "the file says build" in capsys.readouterr().err and not dest.exists()


def test_no_release_for_sci_version_names_the_others(tmp_path, gh, built, capsys):
    build_id, data = built
    with gh(FakeGitHub([(tag(build_id), "2026-11-08T00:00:00Z", data)]), sci="57"):
        assert install(tmp_path / "x.db") == 1
    err = capsys.readouterr().err
    assert "SCI_DB_VERSION=57" in err and tag(build_id) in err


# ----------------------------------------------------------------------------- publish
def publish(db):
    return sr.main(["publish", "--db", str(db), "--repo", REPO])


def test_publish_creates_tagged_release(tmp_path, gh):
    db = tmp_path / "scripture.db"
    build_id = make_db(db)
    with gh(FakeGitHub()) as s:
        assert publish(db) == 0
    assert [c["tag_name"] for c in s.created] == [tag(build_id)]
    assert s.created[0]["make_latest"] == "false", "a scripture release must not become the repo's Latest"
    (path, query, ctype, body), = s.uploads
    assert path.endswith("/releases/101/assets") and query == f"name={sr.ASSET}" and ctype == "application/gzip"
    unpacked = tmp_path / "unpacked.db"
    unpacked.write_bytes(gzip.decompress(body))
    assert sr.build_meta(unpacked)["build_id"] == build_id
    assert sorted(p.name for p in tmp_path.iterdir()) == ["scripture.db", "unpacked.db"], "no staging dir left"


def test_publish_existing_tag_does_nothing(tmp_path, gh, built):
    build_id, data = built
    db = tmp_path / "scripture.db"
    make_db(db)
    with gh(FakeGitHub([(tag(build_id), "2026-11-08T00:00:00Z", data)])) as s:
        assert publish(db) == 0
    assert s.created == [] and s.uploads == []


def test_publish_failed_upload_removes_release_and_tag(tmp_path, gh):
    db = tmp_path / "scripture.db"
    build_id = make_db(db)
    with gh(FakeGitHub(upload_status=500)) as s:
        assert publish(db) == 1
    assert s.deleted == [f"/repos/{REPO}/releases/101", f"/repos/{REPO}/git/refs/tags/{tag(build_id)}"]


def test_publish_refuses_inconsistent_build_id(tmp_path, gh, capsys):
    db = tmp_path / "scripture.db"
    make_db(db, build_id="deadbeef" + "0" * 56)
    with gh(FakeGitHub()) as s:
        assert publish(db) == 1
    assert "hash to" in capsys.readouterr().err and s.created == []
