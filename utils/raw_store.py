"""The raw layer the fetch scripts share (db/raw_schema.sql): every distinct response, stored unmodified.

    conn = raw_store.connect(path)            # opens the db, creating the raw layer if it is missing
    raw = raw_store.RawStore(conn, "eng", content_of)
    raw.store(endpoint, identifier, text)     # True when a row was added; the caller commits
    raw.latest(endpoint, identifier)          # the newest stored body, or None
    raw.stored(endpoint)                      # the identifiers with a stored body

content_of(endpoint, text) is what two responses are compared by: a response whose content equals the stored
latest's is not stored again, so per-request noise (the music API's correlationToken, say) adds no row. Without it the
body text itself is compared.
"""
import hashlib
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Callable, Optional

SCHEMA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "db", "raw_schema.sql")


def connect(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    with open(SCHEMA, encoding="utf-8") as fh:
        conn.executescript(fh.read())
    return conn


class RawStore:
    def __init__(self, conn: sqlite3.Connection, lang: str,
                 content_of: Callable[[str, str], Any] = lambda endpoint, text: text):
        self.conn, self.lang, self.content_of = conn, lang, content_of

    def latest(self, endpoint: str, identifier: str) -> Optional[str]:
        row = self.conn.execute("SELECT json FROM raw_latest WHERE endpoint = ? AND identifier = ? AND lang = ?",
                                (endpoint, identifier, self.lang)).fetchone()
        return row[0] if row else None

    def store(self, endpoint: str, identifier: str, text: str) -> bool:
        """Store a response unless the stored latest has the same content. Returns whether a row was added."""
        latest = self.latest(endpoint, identifier)
        if latest is not None and self.content_of(endpoint, latest) == self.content_of(endpoint, text):
            return False
        # REPLACE re-inserts an earlier row with a new rowid and fetched_at, so it wins raw_latest
        self.conn.execute(
            "INSERT OR REPLACE INTO raw_response (endpoint, identifier, lang, fetched_at, content_hash, json) "
            "VALUES (?,?,?,?,?,?)",
            (endpoint, identifier, self.lang, datetime.now(timezone.utc).isoformat(timespec="seconds"),
             hashlib.sha256(text.encode("utf-8")).hexdigest(), text))
        return True

    def stored(self, endpoint: str) -> set:
        return {i for i, in self.conn.execute("SELECT identifier FROM raw_latest WHERE endpoint = ? AND lang = ?",
                                              (endpoint, self.lang))}
