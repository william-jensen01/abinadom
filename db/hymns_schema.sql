-- hymns.db raw layer. Written only by scripts/fetch_hymns.py: one row per distinct response. A response whose
-- content (ignoring the API's per-request correlationToken) equals the stored latest is not stored again.
CREATE TABLE IF NOT EXISTS raw_response (
  endpoint      TEXT NOT NULL,        -- the API type: "songBookData", "songsFilteredList", "song"
  identifier    TEXT NOT NULL,        -- book slug; "<book>@<offset>" for a further listing page; song slug
  lang          TEXT NOT NULL,        -- "eng"
  fetched_at    TEXT NOT NULL,        -- ISO-8601 UTC
  content_hash  TEXT NOT NULL,        -- sha256 hex digest of json
  json          TEXT NOT NULL,        -- the response body, unmodified
  PRIMARY KEY (endpoint, identifier, lang, content_hash)
);

-- newest row per (endpoint, identifier, lang)
CREATE VIEW IF NOT EXISTS raw_latest AS
SELECT r.*
FROM raw_response r
WHERE r.rowid = (
  SELECT r2.rowid FROM raw_response r2
  WHERE r2.endpoint = r.endpoint AND r2.identifier = r.identifier AND r2.lang = r.lang
  ORDER BY r2.fetched_at DESC, r2.rowid DESC
  LIMIT 1
);

-- ==== normalized layer ====
-- hymns.db normalized layer. Written only by scripts/build_hymns.py, which drops and recreates every table below
-- in one transaction. scripts/fetch_hymns.py reads only the raw layer above (everything before the marker line).

-- One row per (book, number) a book's songBookData lists, in book order. The *_json columns hold what get_hymn
-- returns for them.
CREATE TABLE hymn (
  hymn_id               INTEGER PRIMARY KEY,   -- book order, then position in the book
  book_slug             TEXT NOT NULL,         -- "hymns"
  number                TEXT NOT NULL,         -- "1", "20a"
  slug                  TEXT NOT NULL,         -- "the-morning-breaks"
  lang                  TEXT NOT NULL,         -- "eng"
  title                 TEXT NOT NULL,         -- plain text
  section               TEXT,                  -- the listing's bookSectionTitle
  tune                  TEXT,                  -- tunes[0].name
  topics_json           TEXT NOT NULL,         -- the listing's tags, as published
  stanzas_json          TEXT NOT NULL,         -- [{type, number?, text}]
  notes_json            TEXT NOT NULL,         -- [text] of the Instructions entries
  credits_json          TEXT NOT NULL,         -- [text] of each <p> of fullCreditsText
  media_json            TEXT NOT NULL,         -- [{type, url}] from assets[]
  scriptures_json       TEXT NOT NULL,         -- [{link_url, link_text, reference, book, chapter, ...} | {..., unresolved}]
  arrangement_of_book   TEXT,                  -- a choir arrangement: its congregational version
  arrangement_of_number TEXT,
  UNIQUE (book_slug, number)
);

-- One row per resolved scripture reference of a hymn, by book, chapter and verses (verses NULL: the whole chapter).
CREATE TABLE hymn_link (
  hymn_id      INTEGER NOT NULL REFERENCES hymn(hymn_id),
  seq          INTEGER NOT NULL,      -- order within the hymn's scriptures
  book         TEXT NOT NULL,         -- cite abbreviation, "Isa."
  chapter      INTEGER NOT NULL,
  verse_start  INTEGER,
  verse_end    INTEGER,
  PRIMARY KEY (hymn_id, seq)
);
CREATE INDEX hymn_link_chapter ON hymn_link (book, chapter);

CREATE TABLE build_meta (
  key    TEXT PRIMARY KEY,
  value  TEXT
);
