"""scripts/teachings_release.py, as far as it differs from the other releases: what install and prepare share
(checksums, --force, a build_id that is not the tables' own) is tested in test_scripture_release.py."""
import gzip
import sqlite3
import subprocess
import sys

from tests.release_server import ReleaseServer
from tests.scripture_world import ROOT, q
from tests.teachings_world import copy_db

sys.path.insert(0, str(ROOT / "scripts"))

import teachings_release as tr  # noqa: E402


def test_a_build_is_released_and_installed_with_its_raw_layer(teachings_built, tmp_path, capsys):
    """The raw layer must come along: scripts/fetch_teachings.py then fetches only pages published since."""
    with ReleaseServer(tr.ASSET, []) as s:
        assert tr.main(["prepare", "--db", str(teachings_built), "--out", str(tmp_path / "out"),
                        "--api-url", s.urls[-1]]) == 0
    [folder] = (tmp_path / "out").iterdir()
    meta = dict(q(teachings_built, "SELECT key, value FROM build_meta"))
    assert folder.name == f"teachings-{meta['built_at'][:10].replace('-', '')}-{meta['build_id'][:8]}"
    assert f"gh release create {folder.name} {folder}/teachings.db.gz {folder}/SHA256SUMS" in capsys.readouterr().out
    assert "setup_data.py teachings --from-release" in (folder / "NOTES.md").read_text()

    dest = tmp_path / "data" / "teachings.db"
    releases = [("hymns-20991220-e93153e7", None), ("teachings-20200101-00000000", b"an older one"),
                (folder.name, (folder / "teachings.db.gz").read_bytes()), ("scripture-sci55-20991231-9c1079dd", None)]
    with ReleaseServer(tr.ASSET, releases, per_page=1) as s:
        assert tr.main(["install", "--db", str(dest), *s.urls]) == 0, capsys.readouterr()
        assert s.downloads() == [f"/download/{folder.name}/teachings.db.gz"], "the newest of the teachings releases"
    for table in ("raw_response", "build_meta", "embed_unit", "block_scripture"):
        assert q(dest, f"SELECT * FROM {table}") == q(teachings_built, f"SELECT * FROM {table}"), table


def test_a_db_changed_after_its_build_is_refused(teachings_built, tmp_path, capsys):
    """build_id promises the content, whoever made the file: neither published nor installed."""
    db = copy_db(teachings_built, tmp_path / "teachings.db")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE embed_unit SET text = text || ' Amen.' WHERE unit_id = 1")
    conn.close()
    meta = dict(q(db, "SELECT key, value FROM build_meta"))
    tag = f"teachings-{meta['built_at'][:10].replace('-', '')}-{meta['build_id'][:8]}"
    with ReleaseServer(tr.ASSET, []) as s:
        assert tr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", s.urls[-1]]) == 1
    assert "its tables hash to" in capsys.readouterr().err and not (tmp_path / "out").exists()
    dest = tmp_path / "data" / "teachings.db"
    with ReleaseServer(tr.ASSET, [(tag, gzip.compress(db.read_bytes(), 1))]) as s:
        assert tr.main(["install", "--db", str(dest), *s.urls]) == 1
    assert "its tables hash to" in capsys.readouterr().err and not dest.exists()


def test_no_teachings_release_says_so(tmp_path, capsys):
    with ReleaseServer(tr.ASSET, [("hymns-20261215-e93153e7", None)]) as s:
        assert tr.main(["install", "--db", str(tmp_path / "teachings.db"), *s.urls]) == 1
    assert "no teachings-* release" in capsys.readouterr().err and not (tmp_path / "teachings.db").exists()


def test_a_db_that_was_never_built_is_not_released(teachings_fetched, tmp_path, capsys):
    db = copy_db(teachings_fetched, tmp_path / "teachings.db")
    assert tr.main(["prepare", "--db", str(db), "--out", str(tmp_path / "out"), "--api-url", "http://127.0.0.1:9"]) == 1
    err = capsys.readouterr().err
    assert "build_meta" in err and "build" in err, err
    assert not (tmp_path / "out").exists()


def test_the_installer_needs_only_the_standard_library(teachings_built):
    """It runs where nothing is installed: checking a build must not import the page parser (BeautifulSoup)."""
    code = ("import sys, sqlite3; sys.path[:0] = ['scripts', '.']; import teachings_release as tr; "
            f"print(tr.build_id_of(sqlite3.connect({str(teachings_built)!r})))")
    out = subprocess.run([sys.executable, "-S", "-c", code], cwd=ROOT, capture_output=True, text=True)
    build_id = q(teachings_built, "SELECT value FROM build_meta WHERE key = 'build_id'")[0][0]
    assert out.returncode == 0 and out.stdout.strip() == build_id, out.stderr[-1500:]
