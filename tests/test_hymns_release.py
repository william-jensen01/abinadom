"""scripts/hymns_release.py: install a built hymns.db from a GitHub release, or prepare one for publishing.

What install and prepare share is tested in test_scripture_release.py; here, what is the hymns': the tag, which
release is the newest, and that the raw layer comes along. The databases are small ones the test makes (the full
schema, one raw response, one hymn row, a build_meta whose build_id is the tables' real hash).
"""
import gzip
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_hymns  # noqa: E402
import hymns_release as hr  # noqa: E402
from tests.release_server import ReleaseServer  # noqa: E402

RAW = ("song", "the-morning-breaks", "eng", "2026-12-15T01:00:00Z", "0" * 64, '{"title": "The Morning Breaks"}')


def make_db(path: Path, title="The Morning Breaks", built_at="2026-12-15T01:37:00Z", build_id=None) -> str:
    conn = sqlite3.connect(path)
    conn.executescript((ROOT / "db" / "raw_schema.sql").read_text() + (ROOT / "db" / "hymns_schema.sql").read_text())
    conn.execute("INSERT INTO raw_response VALUES (?, ?, ?, ?, ?, ?)", RAW)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(hymn)")]
    conn.execute(f"INSERT INTO hymn ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                 [1 if c == "hymn_id" else title if c == "title" else "x" for c in cols])
    real = build_hymns.build_id_of(conn)
    conn.executemany("INSERT INTO build_meta (key, value) VALUES (?, ?)",
                     [("build_id", build_id or real), ("built_at", built_at), ("scripture_build_id", "9c1079dd")])
    conn.commit()
    conn.close()
    return real


def gz_db(tmp_path, file, **kw):
    build_id = make_db(tmp_path / file, **kw)
    return build_id, gzip.compress((tmp_path / file).read_bytes())


def tag(build_id, date="20261215"):
    return f"hymns-{date}-{build_id[:8]}"


def Releases(releases=(), per_page=None):
    return ReleaseServer(hr.ASSET, releases, per_page=per_page)


def install(server, dest, *args):
    return hr.main(["install", "--db", str(dest), *server.urls, *args])


def test_installs_newest_hymns_release_with_its_raw_layer(tmp_path, capsys):
    new_id, new = gz_db(tmp_path, "new.db")
    old_id, old = gz_db(tmp_path, "old.db", title="older", built_at="2026-11-01T00:00:00Z")
    releases = [("scripture-sci55-20261231-9c1079dd", None), ("talk-metadata-generated-sci55-pv1", None),
                (tag(old_id, "20261101"), old), (tag(new_id), new)]
    dest = tmp_path / "data" / "hymns.db"
    with Releases(releases, per_page=1) as s:
        assert install(s, dest) == 0, capsys.readouterr()
    assert hr.build_meta(dest)["build_id"] == new_id, "the newest-dated hymns release, other kinds' tags ignored"
    assert s.downloads() == [f"/download/{tag(new_id)}/{hr.ASSET}"]
    conn = sqlite3.connect(dest)
    assert conn.execute("SELECT * FROM raw_response").fetchall() == [RAW], \
        "the raw layer must come along, so fetch_hymns.py fetches only songs published since"
    conn.close()


def test_no_hymns_release_says_so(tmp_path, capsys):
    with Releases([("scripture-sci55-20261108-9c1079dd", None)]) as s:
        assert install(s, tmp_path / "hymns.db") == 1
    assert "no hymns-* release" in capsys.readouterr().err and not (tmp_path / "hymns.db").exists()


def test_other_build_needs_force(tmp_path, capsys):
    build_id, data = gz_db(tmp_path, "rel.db")
    dest = tmp_path / "hymns.db"
    mine = make_db(dest, title="local build")
    with Releases([(tag(build_id), data)]) as s:
        assert install(s, dest) == 1 and "--force" in capsys.readouterr().err
        assert hr.build_meta(dest)["build_id"] == mine
        assert install(s, dest, "--force") == 0
    assert hr.build_meta(dest)["build_id"] == build_id


def test_prepare_writes_a_hymns_release_that_installs(tmp_path, capsys):
    db = tmp_path / "hymns.db"
    build_id = make_db(db)
    with Releases() as s:
        assert hr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", s.urls[-1]]) == 0
    out = capsys.readouterr().out
    folder = tmp_path / "out" / tag(build_id)
    assert sorted(p.name for p in folder.iterdir()) == ["NOTES.md", "SHA256SUMS", "hymns.db.gz"]
    assert f"gh release create {tag(build_id)} {folder}/hymns.db.gz {folder}/SHA256SUMS" in out
    assert "--latest=false" in out
    assert "setup_data.py hymns --from-release" in (folder / "NOTES.md").read_text()

    dest = tmp_path / "data" / "hymns.db"
    with Releases([(tag(build_id), (folder / hr.ASSET).read_bytes())]) as s:
        assert install(s, dest) == 0
    assert hr.build_meta(dest)["build_id"] == build_id


def test_prepare_refuses_inconsistent_build_id(tmp_path, capsys):
    db = tmp_path / "hymns.db"
    make_db(db, build_id="deadbeef" + "0" * 56)
    with Releases() as s:
        assert hr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", s.urls[-1]]) == 1
    assert "hash to" in capsys.readouterr().err and not (tmp_path / "out").exists()
