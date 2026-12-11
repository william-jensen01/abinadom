"""Build step talk_generated (db/one-off-migration/talk_generated.py): best-value rules (USE_SPEC §4), the
release choice, the table and its report (§3). Fixture dbs are tiny; the real-db tests read core.<version>.db."""

import json
import os
import sqlite3
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "db", "one-off-migration"))

import talk_generated as tg
from tests.scripture_world import need_core_db


def record(talk_id=1, preview_kind="missing", kicker_kind="missing", content_type="sermon", **extra):
    r = {
        "talk_id": talk_id,
        "official_preview_kind": preview_kind,
        "official_kicker_kind": kicker_kind,
        "content_type": content_type,
        "preview": "Generated preview.",
        "kicker": "Generated kicker.",
        "likely_questions": [{"q": "Why?", "evidence": 2}],
        "stories": [{"label": "a story", "kind": "personal", "paragraph": 3, "quote": "Once"}],
        "search_terms": ["term"],
        "skipped": {},
    }
    r.update(extra)
    if preview_kind == "summary":
        r.pop("preview")  # the release has no generated preview beside a Church summary
    if kicker_kind == "quote":
        r.pop("kicker")
    return r


CHURCH = {"title": "Faith", "preview": "Church preview.", "kicker": "Church kicker.", "topics": ["Faith"]}


# ---------------------------------------------------------------------------
# Best-value rules
# ---------------------------------------------------------------------------
class TestPreview:
    def test_summary_keeps_church(self):
        assert tg.best_preview(record(preview_kind="summary"), "Church summary.") == ("Church summary.", False)

    @pytest.mark.parametrize("kind", ["opening_lines", "pull_quote", "editorial_note"])
    def test_other_kinds_use_generated(self, kind):
        assert tg.best_preview(record(preview_kind=kind), "Church text.") == ("Generated preview.", True)

    def test_missing_uses_generated(self):
        assert tg.best_preview(record(preview_kind="missing"), None) == ("Generated preview.", True)

    def test_no_generated_keeps_church(self):
        assert tg.best_preview(record(preview_kind="pull_quote", preview=None), "Church.") == ("Church.", False)


class TestKicker:
    def test_quote_keeps_church(self):
        assert tg.best_kicker(record(kicker_kind="quote"), "Church quote.") == ("Church quote.", False)

    @pytest.mark.parametrize("kind", ["missing", "editorial_note"])
    def test_other_kinds_use_generated(self, kind):
        assert tg.best_kicker(record(kicker_kind=kind), "Note.") == ("Generated kicker.", True)

    @pytest.mark.parametrize("content_type", ["prayer", "sustaining"])
    def test_prayer_and_sustaining_keep_null(self, content_type):
        # As in the release (e.g. talks 525, 3130): kind missing, no generated kicker.
        r = record(content_type=content_type, kicker=None)
        assert tg.best_kicker(r, None) == (None, False)

    def test_prayer_with_church_quote_keeps_it(self):
        # Talk 7207, a prayer whose Church kicker is a quote.
        r = record(content_type="prayer", kicker_kind="quote")
        assert tg.best_kicker(r, "God our Eternal Father lives.") == ("God our Eternal Father lives.", False)


class TestTopics:
    def test_church_topics_win(self):
        assert tg.best_topics(record(topics=["x"]), ["Faith"]) == (["Faith"], False)

    def test_generated_when_church_has_none(self):
        assert tg.best_topics(record(topics=["inspiration"]), []) == (["inspiration"], True)

    def test_neither(self):
        assert tg.best_topics(record(), []) == ([], False)


class TestTitle:
    def test_untitled_uses_generated(self):
        assert tg.best_title(record(title="A descriptive title"), "Untitled") == ("A descriptive title", True)

    def test_titled_keeps_church(self):
        assert tg.best_title(record(title="A descriptive title"), "Faith") == ("Faith", False)

    def test_untitled_without_generated(self):
        assert tg.best_title(record(), "Untitled") == ("Untitled", False)


def test_best_values():
    best = tg.best_values(record(preview_kind="summary", kicker_kind="missing", topics=["t"]), CHURCH)
    assert best == {
        "title": "Faith", "title_generated": False,
        "talk_preview": "Church preview.", "preview_generated": False,
        "kicker": "Generated kicker.", "kicker_generated": True,
        "topics": ["Faith"], "topics_generated": False,
    }


# ---------------------------------------------------------------------------
# Release folder choice
# ---------------------------------------------------------------------------
def install(metadata_dir, sci, records=(), pv=1, manifest=True):
    path = metadata_dir / tg.release_name(sci, pv)
    (path / "talks").mkdir(parents=True)
    if manifest:
        (path / "manifest.json").write_text(json.dumps({"sci_release": sci, "prompt_version": pv}))
    for r in records:
        (path / "talks" / f"{r['talk_id']}.json").write_text(json.dumps(r))
    return path


class TestFindRelease:
    def test_exact(self, tmp_path):
        install(tmp_path, 54)
        p = install(tmp_path, 55)
        assert tg.find_release(str(tmp_path), 55) == (str(p), 55)

    def test_newest_earlier(self, tmp_path):
        install(tmp_path, 53)
        p = install(tmp_path, 55)
        install(tmp_path, 57)
        assert tg.find_release(str(tmp_path), 56) == (str(p), 55)

    def test_other_prompt_version_and_uninstalled_ignored(self, tmp_path):
        install(tmp_path, 55, pv=2)
        install(tmp_path, 54, manifest=False)
        (tmp_path / "talk-metadata-generated-sci55-pv1.tmp").mkdir()
        assert tg.find_release(str(tmp_path), 55) is None

    def test_missing_dir(self, tmp_path):
        assert tg.find_release(str(tmp_path / "nope"), 55) is None


# ---------------------------------------------------------------------------
# The step on a fixture db
# ---------------------------------------------------------------------------
def make_core(path):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE talk (ID INTEGER PRIMARY KEY, Title TEXT, Corpus TEXT);
        CREATE TABLE talk_metadata (talk_id INTEGER PRIMARY KEY, kicker TEXT, talk_preview TEXT);
        CREATE TABLE conference_talk (TalkID INTEGER);
        CREATE TABLE conference_topic (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE talk_topic (id INTEGER PRIMARY KEY, topic_id INTEGER, talk_id INTEGER);
        INSERT INTO talk VALUES (1, 'Faith', 'G'), (2, 'Untitled', 'E'), (3, 'Amen', 'G'), (4, 'New', 'G'),
                                (9, 'Journal', 'J');
        INSERT INTO talk_metadata VALUES (1, 'Church quote.', 'Church summary.'), (2, NULL, NULL),
                                         (3, NULL, NULL), (4, NULL, 'Church opening.');
        INSERT INTO conference_talk VALUES (1), (2), (3), (4);
        INSERT INTO conference_topic VALUES (1, 'Faith'), (2, 'Prayer');
        INSERT INTO talk_topic VALUES (1, 2, 1), (2, 1, 1), (3, 1, 1);
        """
    )
    conn.commit()
    conn.close()


RECORDS = [
    record(1, "summary", "quote", topics=["generated faith"]),  # the Church's topics win; both are kept
    record(2, "missing", "missing", content_type="brief_remarks", title="Remarks on the temple",
           topics=["temples"]),
    record(3, "missing", "missing", content_type="prayer", kicker=None, topics=["prayer"]),
]


def church_columns(path):
    conn = sqlite3.connect(path)
    try:
        return [
            conn.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
            for t in ("talk", "talk_metadata", "talk_topic", "conference_topic")
        ]
    finally:
        conn.close()


def table(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return {r["talk_id"]: dict(r) for r in conn.execute("SELECT * FROM talk_generated")}
    finally:
        conn.close()


class TestRun:
    def test_rows_and_report(self, tmp_path):
        core = tmp_path / "core.55.db"
        make_core(core)
        install(tmp_path / "talk-metadata", 55, RECORDS + [record(99)])
        before = church_columns(core)

        report = tg.run(str(core), str(tmp_path / "talk-metadata"), 55)

        assert church_columns(core) == before
        rows = table(core)
        assert sorted(rows) == [1, 2, 3]  # talk 4 has no record, talk 9 isn't a conference talk
        assert rows[1]["title"] == "Faith" and rows[1]["title_generated"] == 0
        assert rows[1]["talk_preview"] == "Church summary." and rows[1]["preview_generated"] == 0
        assert rows[1]["kicker"] == "Church quote." and rows[1]["kicker_generated"] == 0
        assert json.loads(rows[1]["topics"]) == ["Prayer", "Faith"] and rows[1]["topics_generated"] == 0
        assert rows[2]["title"] == "Remarks on the temple" and rows[2]["title_generated"] == 1
        assert rows[2]["church_title"] == "Untitled"
        assert rows[2]["talk_preview"] == "Generated preview." and rows[2]["preview_generated"] == 1
        assert json.loads(rows[2]["topics"]) == ["temples"] and rows[2]["topics_generated"] == 1
        assert rows[3]["kicker"] is None and rows[3]["kicker_generated"] == 0
        assert rows[3]["content_type"] == "prayer"
        assert rows[1]["church_preview"] == "Church summary." and rows[1]["church_kicker"] == "Church quote."
        # Both versions are kept: the Church's as built and the generated one, whether or not it won
        assert json.loads(rows[1]["church_topics"]) == ["Prayer", "Faith"]
        assert json.loads(rows[1]["generated_topics"]) == ["generated faith"]
        assert rows[1]["generated_preview"] is None and rows[1]["generated_kicker"] is None
        assert rows[1]["generated_title"] is None
        assert rows[2]["generated_title"] == "Remarks on the temple"
        assert rows[2]["generated_preview"] == "Generated preview." and rows[2]["generated_kicker"] == "Generated kicker."
        assert json.loads(rows[2]["generated_topics"]) == ["temples"] and json.loads(rows[2]["church_topics"]) == []
        assert rows[3]["generated_kicker"] is None and rows[3]["church_kicker"] is None
        assert json.loads(rows[2]["likely_questions"]) == [{"q": "Why?", "evidence": 2}]
        assert json.loads(rows[2]["stories"])[0]["paragraph"] == 3
        assert json.loads(rows[2]["search_terms"]) == ["term"]
        assert rows[2]["release"] == "talk-metadata-generated-sci55-pv1"

        assert report["release"] == "talk-metadata-generated-sci55-pv1"
        assert report["talks_in_db"] == 4 and report["talks_covered"] == 3
        assert report["generated_used"] == {"title": 1, "preview": 2, "kicker": 1, "topics": 2}
        assert report["talks_without_record"] == 1 and report["talks_without_record_ids"] == [4]
        assert report["records_not_in_db"] == 1
        assert report["summary"] == "sci55-pv1: 3 talks covered, 1 without a record"

    def test_earlier_release_is_reused(self, tmp_path):
        core = tmp_path / "core.56.db"
        make_core(core)
        install(tmp_path / "talk-metadata", 55, RECORDS)
        report = tg.run(str(core), str(tmp_path / "talk-metadata"), 56)
        assert report["summary"] == "sci55-pv1 used for SCI 56: 3 reused, 1 without"
        assert report["release_sci"] == 55
        assert sorted(table(core)) == [1, 2, 3]

    def test_no_release_leaves_empty_table(self, tmp_path):
        core = tmp_path / "core.55.db"
        make_core(core)
        before = church_columns(core)
        report = tg.run(str(core), str(tmp_path / "talk-metadata"), 55)
        assert table(core) == {}
        assert report["release"] is None and "no talk metadata release" in report["summary"]
        assert church_columns(core) == before

    def test_rerun_replaces_table(self, tmp_path):
        core = tmp_path / "core.55.db"
        make_core(core)
        install(tmp_path / "talk-metadata", 55, RECORDS)
        tg.run(str(core), str(tmp_path / "talk-metadata"), 55)
        tg.run(str(core), str(tmp_path / "talk-metadata"), 55)
        assert len(table(core)) == 3


# ---------------------------------------------------------------------------
# Real db: the Church values the rules start from (USE_SPEC §4 counts)
# ---------------------------------------------------------------------------
def test_real_church_values():
    conn = sqlite3.connect(f"file:{need_core_db()}?mode=ro", uri=True)
    try:
        church = tg.church_values(conn)
    finally:
        conn.close()
    assert len(church) == 5911
    assert sum(c["title"] == "Untitled" for c in church.values()) == 188
    assert sum(bool(c["topics"]) for c in church.values()) == 4069
    assert sum(c["kicker"] is not None for c in church.values()) == 2155 + 41  # quote + editorial_note


def test_real_release_counts(tmp_path):
    """The full step on a copy of the real core db, when the sci55 release is installed beside it."""
    from db import CORE_DB_PATH, DB_DIR
    core = need_core_db()
    metadata_dir = os.path.join(DB_DIR, "talk-metadata")
    if tg.find_release(metadata_dir, 55) is None:
        pytest.skip(f"talk metadata release not installed in {metadata_dir}")
    copy = tmp_path / "core.db"
    src = sqlite3.connect(f"file:{core}?mode=ro", uri=True)
    dst = sqlite3.connect(copy)
    src.backup(dst)
    src.close(), dst.close()
    report = tg.run(str(copy), metadata_dir, 55)
    assert report["talks_covered"] == 5911 and report["talks_without_record"] == 0
    assert report["generated_used"] == {"title": 188, "preview": 5005, "kicker": 3739, "topics": 1842}
    # Every generated value is kept, used or not. Measured on the sci55-pv1 release: these are all the
    # non-empty generated values it has, so on SCI 55 each one is also the value used.
    conn = sqlite3.connect(copy)
    try:
        kept = conn.execute(
            "SELECT COUNT(generated_title), COUNT(generated_preview), COUNT(generated_kicker),"
            " SUM(generated_topics != '[]'), SUM(church_topics != '[]') FROM talk_generated"
        ).fetchone()
    finally:
        conn.close()
    assert kept == (188, 5005, 3739, 1842, 4069)
