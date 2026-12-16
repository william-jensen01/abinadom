"""scripts/teachings_release.py: what install and prepare share is tested in test_scripture_release.py; here, that a
teachings.db holding only the fetched raw layer is refused before anything is prepared."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import teachings_release as tr  # noqa: E402
from utils import raw_store  # noqa: E402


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
