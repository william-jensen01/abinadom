"""scripts/teachings_release.py: what install and prepare share is tested in test_scripture_release.py; here, what is
the teachings': the tag, which release is the newest, that the raw layer comes along (prepare, then install), and
that a teachings.db holding only the fetched raw layer is refused before anything is prepared. The databases are small
ones the test makes (the full schema, one raw response, one book row, a build_meta whose build_id is the tables' real
hash)."""
import gzip
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_teachings  # noqa: E402
import teachings_release as tr  # noqa: E402
from tests.release_server import ReleaseServer  # noqa: E402
from utils import raw_store  # noqa: E402

RAW = ("page", "/manual/teachings-john-taylor/title-page", "eng", "2026-12-16T01:00:00Z", "0" * 64, "0:[]")


def make_db(path: Path, president="John Taylor", built_at="2026-12-16T01:37:00Z", build_id=None) -> str:
    conn = raw_store.connect(str(path))
    conn.executescript((ROOT / "db" / "teachings_schema.sql").read_text().split("-- ==== normalized layer ====")[1])
    conn.execute("INSERT INTO raw_response VALUES (?, ?, ?, ?, ?, ?)", RAW)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(book)")]
    conn.execute(f"INSERT INTO book ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                 [1 if c == "book_id" else president if c == "president" else "x" for c in cols])
    real = build_teachings.build_id_of(conn)
    conn.executemany("INSERT INTO build_meta (key, value) VALUES (?, ?)",
                     [("build_id", build_id or real), ("built_at", built_at), ("scripture_build_id", "9c1079dd")])
    conn.commit()
    conn.close()
    return real


def gz_db(tmp_path, file, **kw):
    build_id = make_db(tmp_path / file, **kw)
    return build_id, gzip.compress((tmp_path / file).read_bytes())


def tag(build_id, date="20261216"):
    return f"teachings-{date}-{build_id[:8]}"


def Releases(releases=(), per_page=None):
    return ReleaseServer(tr.ASSET, releases, per_page=per_page)


def install(server, dest, *args):
    return tr.main(["install", "--db", str(dest), *server.urls, *args])


def test_installs_newest_teachings_release_with_its_raw_layer(tmp_path, capsys):
    new_id, new = gz_db(tmp_path, "new.db")
    old_id, old = gz_db(tmp_path, "old.db", president="older", built_at="2026-11-01T00:00:00Z")
    releases = [("hymns-20261220-e93153e7", None), (tag(old_id, "20261101"), old), (tag(new_id), new),
                ("scripture-sci55-20261231-9c1079dd", None)]
    dest = tmp_path / "data" / "teachings.db"
    with Releases(releases, per_page=1) as s:
        assert install(s, dest) == 0, capsys.readouterr()
    assert tr.build_meta(dest)["build_id"] == new_id, "the newest-dated teachings release, other kinds' tags ignored"
    assert s.downloads() == [f"/download/{tag(new_id)}/{tr.ASSET}"]
    conn = sqlite3.connect(dest)
    assert conn.execute("SELECT * FROM raw_response").fetchall() == [RAW], \
        "the raw layer must come along, so fetch_teachings.py fetches only pages published since"
    conn.close()


def test_no_teachings_release_says_so(tmp_path, capsys):
    with Releases([("hymns-20261215-e93153e7", None)]) as s:
        assert install(s, tmp_path / "teachings.db") == 1
    assert "no teachings-* release" in capsys.readouterr().err and not (tmp_path / "teachings.db").exists()


def test_other_build_needs_force(tmp_path, capsys):
    build_id, data = gz_db(tmp_path, "rel.db")
    dest = tmp_path / "teachings.db"
    mine = make_db(dest, president="local build")
    with Releases([(tag(build_id), data)]) as s:
        assert install(s, dest) == 1 and "--force" in capsys.readouterr().err
        assert tr.build_meta(dest)["build_id"] == mine
        assert install(s, dest, "--force") == 0
    assert tr.build_meta(dest)["build_id"] == build_id


def test_prepare_writes_a_teachings_release_that_installs(tmp_path, capsys):
    db = tmp_path / "teachings.db"
    build_id = make_db(db)
    with Releases() as s:
        assert tr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", s.urls[-1]]) == 0
    out = capsys.readouterr().out
    folder = tmp_path / "out" / tag(build_id)
    assert sorted(p.name for p in folder.iterdir()) == ["NOTES.md", "SHA256SUMS", "teachings.db.gz"]
    assert f"gh release create {tag(build_id)} {folder}/teachings.db.gz {folder}/SHA256SUMS" in out
    assert "setup_data.py teachings --from-release" in (folder / "NOTES.md").read_text()

    dest = tmp_path / "data" / "teachings.db"
    with Releases([(tag(build_id), (folder / tr.ASSET).read_bytes())]) as s:
        assert install(s, dest) == 0
    assert tr.build_meta(dest)["build_id"] == build_id
    conn = sqlite3.connect(dest)
    assert conn.execute("SELECT * FROM raw_response").fetchall() == [RAW]
    assert conn.execute("SELECT president FROM book").fetchall() == [("John Taylor",)]
    conn.close()


def test_prepare_refuses_inconsistent_build_id(tmp_path, capsys):
    db = tmp_path / "teachings.db"
    make_db(db, build_id="deadbeef" + "0" * 56)
    with Releases() as s:
        assert tr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", s.urls[-1]]) == 1
    assert "hash to" in capsys.readouterr().err and not (tmp_path / "out").exists()


def test_prepare_refuses_a_db_that_was_never_built(tmp_path, capsys):
    db = tmp_path / "teachings.db"
    raw_store.connect(str(db)).close()
    assert tr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", "http://127.0.0.1:9"]) == 1
    err = capsys.readouterr().err
    assert "build_meta" in err and "build" in err, err
    assert not (tmp_path / "out").exists(), "nothing may be prepared from an unbuilt db"


def test_tag_names_date_and_build():
    meta = {"build_id": "0123abcd" + "0" * 56, "built_at": "2026-12-16T10:00:00Z"}
    assert tr.KIND.tag_of(meta) == "teachings-20261216-0123abcd"
    assert tr.pick(["hymns-20261220-11111111", "teachings-20261216-0123abcd", "teachings-20261101-22222222"]) \
        == "teachings-20261216-0123abcd"


def test_build_id_check_needs_only_the_standard_library(tmp_path):
    """teachings_release.py says "Standard library only": build_id_of must not pull in the page parser (bs4)."""
    import subprocess
    db = tmp_path / "teachings.db"
    conn = raw_store.connect(str(db))
    conn.executescript((ROOT / "db" / "teachings_schema.sql").read_text().split("-- ==== normalized layer ====")[1])
    conn.close()
    code = ("import sys, sqlite3; sys.path[:0] = ['scripts', '.']; import teachings_release as tr; "
            f"print(len(tr.build_id_of(sqlite3.connect({str(db)!r})))); print('bs4' in sys.modules)")
    out = subprocess.run([sys.executable, "-S", "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.split() == ["64", "False"], out.stderr[-1500:]
