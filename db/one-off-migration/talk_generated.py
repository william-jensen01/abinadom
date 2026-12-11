#!/usr/bin/env python3
"""
Build step: the generated talk metadata release → table talk_generated in the finished core db.

Reads the installed release folder under $SCI_DB_DIR/talk-metadata/ (written by the download step) and
writes one row per talk that has a record: the best title, preview, kicker and topics with a *_generated
flag each, the content type, both versions of each of those four (the Church's as built, church_*, and the
record's generated one whether or not it won, generated_*), and the record's questions, stories and search
terms as JSON. The Church's columns and the release are only read. Spec:
docs/talk-metadata/USE_SPEC.md §3 (build) and §4 (best value).

Usage:
  pipenv run python db/one-off-migration/talk_generated.py --core-db PATH --db-dir DIR --version N
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sqlite3
import sys
from typing import Dict, List, Optional, Tuple

root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, root_dir)

from config.pipeline_config import TALK_METADATA_PROMPT_VERSION, TALK_METADATA_RELEASE_PREFIX

TABLE_SQL = """
CREATE TABLE talk_generated (
  talk_id            INTEGER PRIMARY KEY,
  title              TEXT,    title_generated   INTEGER NOT NULL,
  talk_preview       TEXT,    preview_generated INTEGER NOT NULL,
  kicker             TEXT,    kicker_generated  INTEGER NOT NULL,
  topics             TEXT,    topics_generated  INTEGER NOT NULL,
  content_type       TEXT NOT NULL,
  church_title       TEXT, church_preview TEXT, church_kicker TEXT,
  church_topics      TEXT NOT NULL,
  generated_title    TEXT, generated_preview TEXT, generated_kicker TEXT,
  generated_topics   TEXT NOT NULL,
  likely_questions   TEXT NOT NULL,
  stories            TEXT NOT NULL,
  search_terms       TEXT NOT NULL,
  release            TEXT NOT NULL
)
"""
FIELDS = ("title", "preview", "kicker", "topics")
UNTITLED = "Untitled"


# ---------------------------------------------------------------------------
# Best value (§4): (value, generated). A missing generated value keeps the Church's.
# ---------------------------------------------------------------------------
def best_preview(record: Dict, church: Optional[str]) -> Tuple[Optional[str], bool]:
    """The Church's preview when it is a summary, else the generated summary."""
    if record["official_preview_kind"] == "summary" or not record.get("preview"):
        return church, False
    return record["preview"], True


def best_kicker(record: Dict, church: Optional[str]) -> Tuple[Optional[str], bool]:
    """The Church's kicker when it is a quote, else the generated kicker. Prayers and sustainings have no
    generated kicker, so they keep the Church's (null unless it is a quote)."""
    if record["official_kicker_kind"] == "quote" or not record.get("kicker"):
        return church, False
    return record["kicker"], True


def best_topics(record: Dict, church: List[str]) -> Tuple[List[str], bool]:
    """The Church's topics when it has any, else the generated ones."""
    if church or not record.get("topics"):
        return list(church), False
    return list(record["topics"]), True


def best_title(record: Dict, church: Optional[str]) -> Tuple[Optional[str], bool]:
    """The generated title only for talks the Church titles "Untitled"."""
    if (church or "").strip() not in ("", UNTITLED) or not record.get("title"):
        return church, False
    return record["title"], True


def best_values(record: Dict, church: Dict) -> Dict:
    """talk_generated's best-value columns for one record and the Church's values
    ({"title", "preview", "kicker", "topics"})."""
    title, title_gen = best_title(record, church["title"])
    preview, preview_gen = best_preview(record, church["preview"])
    kicker, kicker_gen = best_kicker(record, church["kicker"])
    topics, topics_gen = best_topics(record, church["topics"])
    return {
        "title": title, "title_generated": title_gen,
        "talk_preview": preview, "preview_generated": preview_gen,
        "kicker": kicker, "kicker_generated": kicker_gen,
        "topics": topics, "topics_generated": topics_gen,
    }


# ---------------------------------------------------------------------------
# Release folder
# ---------------------------------------------------------------------------
def release_name(sci_release: int, prompt_version: int = TALK_METADATA_PROMPT_VERSION) -> str:
    return f"{TALK_METADATA_RELEASE_PREFIX}-sci{sci_release}-pv{prompt_version}"


def short_name(name: str) -> str:
    """talk-metadata-generated-sci55-pv1 → sci55-pv1"""
    return name[len(TALK_METADATA_RELEASE_PREFIX) + 1:] if name.startswith(TALK_METADATA_RELEASE_PREFIX) else name


def find_release(
    metadata_dir: str, version: int, prompt_version: int = TALK_METADATA_PROMPT_VERSION
) -> Optional[Tuple[str, int]]:
    """(folder, its SCI release) to use for SCI `version`: the installed folder for it, else the newest
    installed one below it with the same prompt version, else None. Installed = has manifest.json."""
    pattern = re.compile(rf"^{re.escape(TALK_METADATA_RELEASE_PREFIX)}-sci(\d+)-pv{prompt_version}$")
    best = None
    for path in glob.glob(os.path.join(metadata_dir, "*")):
        m = pattern.match(os.path.basename(path))
        if not m or not os.path.isfile(os.path.join(path, "manifest.json")):
            continue
        n = int(m.group(1))
        if n <= version and (best is None or n > best[1]):
            best = (path, n)
    return best


def read_records(release_dir: str) -> Dict[int, Dict]:
    records = {}
    for path in glob.glob(os.path.join(release_dir, "talks", "*.json")):
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        records[record["talk_id"]] = record
    return records


# ---------------------------------------------------------------------------
# Church values as built (the talks the pipeline loads: conference_talk)
# ---------------------------------------------------------------------------
def church_values(conn: sqlite3.Connection) -> Dict[int, Dict]:
    talks = {
        talk_id: {"title": title, "preview": preview, "kicker": kicker, "topics": []}
        for talk_id, title, preview, kicker in conn.execute(
            """
            SELECT t.ID, t.Title, tm.talk_preview, tm.kicker
              FROM talk t
              LEFT JOIN talk_metadata tm ON tm.talk_id = t.ID
             WHERE t.ID IN (SELECT TalkID FROM conference_talk)
            """
        )
    }
    for talk_id, name in conn.execute(
        """
        SELECT tt.talk_id, ct.name
          FROM talk_topic tt
          JOIN conference_topic ct ON ct.id = tt.topic_id
         ORDER BY tt.id
        """
    ):
        topics = talks.get(talk_id, {}).get("topics")
        if topics is not None and name not in topics:
            topics.append(name)
    return talks


# ---------------------------------------------------------------------------
# Step
# ---------------------------------------------------------------------------
def row(record: Dict, church: Dict, release: str) -> Tuple:
    best = best_values(record, church)
    dump = lambda v: json.dumps(v, ensure_ascii=False)
    return (
        record["talk_id"],
        best["title"], int(best["title_generated"]),
        best["talk_preview"], int(best["preview_generated"]),
        best["kicker"], int(best["kicker_generated"]),
        dump(best["topics"]), int(best["topics_generated"]),
        record["content_type"],
        church["title"], church["preview"], church["kicker"],
        dump(church["topics"]),
        record.get("title") or None, record.get("preview") or None, record.get("kicker") or None,
        dump(record.get("topics") or []),
        dump(record.get("likely_questions") or []),
        dump(record.get("stories") or []),
        dump(record.get("search_terms") or []),
        release,
    )


def run(core_db_path: str, metadata_dir: str, version: int) -> Dict:
    """Write talk_generated into core_db_path from the release chosen for `version`; return the report."""
    version = int(version)
    found = find_release(metadata_dir, version)
    conn = sqlite3.connect(core_db_path)
    try:
        conn.execute("DROP TABLE IF EXISTS talk_generated")
        conn.execute(TABLE_SQL)
        if not found:
            conn.commit()
            summary = (
                f"no talk metadata release installed for SCI {version} (prompt v{TALK_METADATA_PROMPT_VERSION}) "
                f"in {metadata_dir}; talk_generated is empty"
            )
            print(f"  {summary}")
            return {"release": None, "summary": summary}

        release_dir, release_sci = found
        name = os.path.basename(release_dir)
        records = read_records(release_dir)
        church = church_values(conn)
        rows = [row(records[i], church[i], name) for i in sorted(church) if i in records]
        conn.executemany(f"INSERT INTO talk_generated VALUES ({', '.join('?' * 22)})", rows)
        conn.commit()
    finally:
        conn.close()

    flags = {"title": 2, "preview": 4, "kicker": 6, "topics": 8}
    generated = {f: sum(r[i] for r in rows) for f, i in flags.items()}
    without = sorted(set(church) - set(records))
    report = {
        "release": name,
        "release_sci": release_sci,
        "talks_in_db": len(church),
        "talks_covered": len(rows),
        "generated_used": generated,
        "talks_without_record": len(without),
        "talks_without_record_ids": without,
        "records_not_in_db": len(set(records) - set(church)),
    }
    if release_sci == version:
        report["summary"] = (
            f"{short_name(name)}: {len(rows):,} talks covered, {len(without):,} without a record"
        )
    else:
        report["summary"] = (
            f"{short_name(name)} used for SCI {version}: {len(rows):,} reused, {len(without):,} without"
        )
    print(f"  {report['summary']}")
    print("  generated values used: " + ", ".join(f"{f} {n:,}" for f, n in generated.items()))
    if report["records_not_in_db"]:
        print(f"  records for talks not in this db: {report['records_not_in_db']:,}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--core-db", required=True)
    parser.add_argument("--db-dir", required=True, help="the SCI_DB_DIR holding talk-metadata/")
    parser.add_argument("--version", required=True, type=int)
    args = parser.parse_args()
    run(args.core_db, os.path.join(args.db_dir, "talk-metadata"), args.version)


if __name__ == "__main__":
    main()
