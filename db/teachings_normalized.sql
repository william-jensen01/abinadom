-- DRAFT: teachings.db normalized layer (to be merged into db/teachings_schema.sql after its "==== normalized layer"
-- marker). Written only by the teachings build, which drops and recreates every table below in one transaction, from
-- extractors/teachings_content.py (pages, blocks, footnotes) and db/teachings_sources.py (source talks).

-- One row per book (17).
CREATE TABLE book (
  book_id     INTEGER PRIMARY KEY,           -- series order (Joseph Smith = 1 ... Russell M. Nelson = 17)
  slug        TEXT NOT NULL UNIQUE,          -- "teachings-john-taylor"
  president   TEXT NOT NULL,                 -- "John Taylor", as the book names him
  title       TEXT NOT NULL,                 -- "Teachings of Presidents of the Church: John Taylor"
  toc_uri     TEXT NOT NULL                  -- "/manual/teachings-john-taylor"
);

-- One row per page, in the book's nextUri order.
CREATE TABLE page (
  page_id         INTEGER PRIMARY KEY,
  book_id         INTEGER NOT NULL REFERENCES book(book_id),
  seq             INTEGER NOT NULL,          -- position in the book (title page = 1)
  uri             TEXT NOT NULL UNIQUE,      -- "/manual/teachings-john-taylor/chapter-14"
  slug            TEXT NOT NULL,             -- "chapter-14"
  kind            TEXT NOT NULL,             -- chapter | introduction | life-and-ministry | ministry |
                                             -- historical-summary | appendix | title-page | index | list-of-visuals |
                                             -- works-cited | notes
  chapter_number  INTEGER,                   -- chapters only
  title           TEXT NOT NULL,             -- the h1 text
  title_number    TEXT,                      -- "Chapter 14", "Appendix:"
  previous_uri    TEXT,
  next_uri        TEXT,
  UNIQUE (book_id, seq)
);

-- One row per text block of a page (every element with a data-aid: paragraph, poetry line, heading, table cell, index
-- entry, citation line), in page order, embedded or not. Skipped media (images with captions, videos, maps, the
-- Videos / Related Talks sections) have no row.
CREATE TABLE block (
  block_id           INTEGER PRIMARY KEY,
  page_id            INTEGER NOT NULL REFERENCES page(page_id),
  seq                INTEGER NOT NULL,       -- order on the page
  data_aid           TEXT NOT NULL,          -- the site's paragraph id (stable across languages and versions)
  html_id            TEXT NOT NULL,          -- the element id: "p12", "intro1"; link = page uri + "?id=" + html_id
  element            TEXT NOT NULL,          -- "p", "p.line", "p.intro", "h3", ...
  role               TEXT NOT NULL,          -- prose | heading | citation
  region             TEXT NOT NULL,          -- citation | header | body
  section            TEXT,                   -- the page's own h2 heading, verbatim
  section_key        TEXT,                   -- teachings | life | study | introduction | invitations | testimonies | ...
  subsection         TEXT,                   -- the h3 heading around it
  subsection_number  TEXT,                   -- the h3's title number: "1", "2", ...
  minor_heading      TEXT,                   -- the h4 heading around it
  container          TEXT NOT NULL,          -- "" | list | poetry | table | fig:table | fig:for-teacher | ...
  unit_aid           TEXT NOT NULL,          -- the paragraph-level unit: own data_aid, or a poem's / table row's first
  text               TEXT NOT NULL,          -- plain, verbatim ("\n" for <br>)
  embedded           INTEGER NOT NULL,       -- 1: searchable (decision embed), 0: stored only
  UNIQUE (page_id, seq),
  UNIQUE (page_id, data_aid)
);
CREATE INDEX block_unit ON block (page_id, unit_aid);

-- One row per footnote of a page.
CREATE TABLE note (
  note_id              INTEGER PRIMARY KEY,
  page_id              INTEGER NOT NULL REFERENCES page(page_id),
  key                  TEXT NOT NULL,        -- "note3", "note_asterisk"
  marker               TEXT NOT NULL,        -- "3.", "*"
  pid                  TEXT NOT NULL,        -- data-aid of the block it hangs on
  data_aid             TEXT,                 -- the note paragraph's own data-aid
  text                 TEXT NOT NULL,        -- plain text
  html                 TEXT NOT NULL,        -- as served
  reference_uris_json  TEXT NOT NULL,        -- referenceUris as served ([{type, href, text}]), [] when none
  links_json           TEXT NOT NULL,        -- every href in the note
  source_talk_id       INTEGER,              -- core.<N>.db talk.ID the note resolves to (rules 1–4), NULL: none
  source_method        TEXT,                 -- gc_link | conference_report | ensign | repeat_title (several: "a+b")
  source_reason        TEXT,                 -- NULL when matched; none | ambiguous
  UNIQUE (page_id, key)
);

-- Which notes each block's markers name, in marker order.
CREATE TABLE block_note (
  block_id  INTEGER NOT NULL REFERENCES block(block_id),
  seq       INTEGER NOT NULL,                -- marker order within the block
  note_id   INTEGER NOT NULL REFERENCES note(note_id),
  PRIMARY KEY (block_id, seq)
);
CREATE INDEX block_note_note ON block_note (note_id);

-- The conference talk a block is from (facts only: db/teachings_sources.py's rules). At most one per block.
CREATE TABLE block_source (
  block_id        INTEGER PRIMARY KEY REFERENCES block(block_id),
  source_talk_id  INTEGER NOT NULL,          -- core.<N>.db talk.ID
  method          TEXT NOT NULL,             -- the note's source_method
  note_id         INTEGER NOT NULL REFERENCES note(note_id),
  via             TEXT NOT NULL              -- note (its own last marker) | next_note (next footnote in the subsection)
);
CREATE INDEX block_source_talk ON block_source (source_talk_id);

-- Scripture links of a block, raw for now; resolved later with the shared scripture-link resolver (book, chapter,
-- verses filled then; NULL until resolved or when the link names no verse range).
CREATE TABLE block_scripture (
  block_id     INTEGER NOT NULL REFERENCES block(block_id),
  seq          INTEGER NOT NULL,             -- order within the block
  href         TEXT NOT NULL,                -- a.scripture-ref href as served
  book         TEXT,
  chapter      INTEGER,
  verse_start  INTEGER,
  verse_end    INTEGER,
  PRIMARY KEY (block_id, seq)
);
CREATE INDEX block_scripture_chapter ON block_scripture (book, chapter);

CREATE TABLE build_meta (
  key    TEXT PRIMARY KEY,                   -- build_id, built_at, core_db (version used for sources), ...
  value  TEXT
);
