"""Read-only access to hymns.db for the MCP server.

The same `db.Database` as scripture.db: a read-only connection, the 5s query timeout, and a slow query returns `[]`.
The file is `db.HYMNS_DB_PATH` (hymns.db beside the talk dbs, in `SCI_DB_DIR`), looked up when `open_hymns_db` is
called (server startup).
"""
import logging
import os
from typing import Optional

import db
from db import DEFAULT_TIMEOUT, Database

log = logging.getLogger("sci-db")

# Tables and key columns the server reads (normalized layer)
EXPECTED_HYMNS_TABLES = {
    "hymn": ["hymn_id", "book_slug", "number", "slug", "lang", "title", "section", "tune", "topics_json",
             "stanzas_json", "notes_json", "credits_json", "media_json", "scriptures_json", "arrangement_of_book",
             "arrangement_of_number"],
    "hymn_link": ["hymn_id", "book", "chapter", "verse_start", "verse_end"],
    "build_meta": ["key", "value"],
}


def open_hymns_db(path: Optional[str] = None, timeout: int = DEFAULT_TIMEOUT) -> Optional[Database]:
    """A read-only Database on hymns.db (default: `db.HYMNS_DB_PATH`), or None when it is missing, empty, or not a
    built store. Never raises: hymns are optional and the other tools must not depend on them."""
    path = path or db.HYMNS_DB_PATH
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        log.warning("hymns.db not found or empty at %s", path)
        return None
    database = Database(path, timeout=timeout)
    database.set_expected_schema(EXPECTED_HYMNS_TABLES, os.path.basename(path))
    try:
        database.select("SELECT 1 FROM build_meta LIMIT 1")  # opens the connection and checks the schema
    except Exception as e:  # noqa: BLE001 — SchemaError, sqlite3.DatabaseError, ...
        log.warning("hymns.db at %s is not usable: %s", path, e)
        database.close()
        return None
    return database
