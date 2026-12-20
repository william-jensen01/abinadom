-- teachings.db raw layer: db/raw_schema.sql, written only by scripts/fetch_teachings.py (through utils/raw_store.py).
-- endpoint "collection": the Teachings of Presidents collection page, identifier
--   "/books-and-lessons/teachings-of-presidents" (extractors/rsc.py collection() reads its book entries).
-- endpoint "page": every page of a book, identifier its study URI without query: the table of contents
--   "/manual/<slug>", then "/manual/<slug>/title-page" and each page its nextUri leads to, to the book's end
--   (extractors/rsc.py page() reads one). json is the RSC flight text, unmodified.

-- ==== normalized layer ====
-- teachings.db normalized layer. Written only by scripts/build_teachings.py, which drops and recreates every table
-- below in one transaction, from extractors/teachings_content.py (pages, blocks, footnotes), db/teachings_sources.py
-- (source talks, read from core.<N>.db) and utils/scripture_links.py (scripture links, read from scripture.db).
-- scripts/fetch_teachings.py reads and writes only the raw layer. Links: https://www.churchofjesuschrist.org/study
-- + uri + "?lang=eng", and + "#" + html_id for a block.

-- One row per book (17), in the order of the presidents.
CREATE TABLE book (
  book_id     INTEGER PRIMARY KEY,           -- 1 (Joseph Smith) ... 17 (Russell M. Nelson)
  slug        TEXT NOT NULL UNIQUE,          -- "teachings-john-taylor"
  president   TEXT NOT NULL,                 -- "John Taylor", as the book names him (its title page's h1)
  title       TEXT NOT NULL,                 -- "Teachings of Presidents of the Church: John Taylor"
  toc_uri     TEXT NOT NULL,                 -- "/manual/teachings-john-taylor"
  link        TEXT NOT NULL                  -- the table of contents on the Church site
);

-- One row per page, in the book's nextUri order from its title page.
CREATE TABLE page (
  page_id         INTEGER PRIMARY KEY,       -- book order, then seq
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
  seo_title       TEXT,                      -- meta.seoTitle: "Chapter 14: The Responsibilities and ..."
  link            TEXT NOT NULL,
  UNIQUE (book_id, seq),
  UNIQUE (book_id, slug)
);
CREATE INDEX page_chapter ON page (book_id, chapter_number);

-- One row per text block of a page: every element with a data-aid (paragraph, poetry line, heading, table cell,
-- index entry, citation line), in page order, whatever its decision. Skipped media text (image captions and
-- credits, video titles, map labels, the Videos / Related Talks sections) is kept with decision 'skip'.
CREATE TABLE block (
  block_id           INTEGER PRIMARY KEY,    -- page order across the db
  page_id            INTEGER NOT NULL REFERENCES page(page_id),
  seq                INTEGER NOT NULL,       -- order on the page
  para               INTEGER,                -- ¶ number on the page: prose units that are not skipped, from 1 (a
                                             -- poem's lines, a table row's cells share one); NULL: heading,
                                             -- citation line, skipped
  data_aid           TEXT NOT NULL,          -- the site's paragraph id (unique on a page but for one source slip)
  html_id            TEXT NOT NULL,          -- the element id, unique on the page: "p12", "title1"
  element            TEXT NOT NULL,          -- "p", "p.line", "p.intro", "h3", ...
  role               TEXT NOT NULL,          -- prose | heading | citation
  region             TEXT NOT NULL,          -- citation | header | body
  section            TEXT,                   -- the page's own h2 heading, verbatim
  section_key        TEXT,                   -- teachings | life | study | introduction | invitations | testimonies |
                                             -- media | ... (extractors/teachings_content.py SECTIONS)
  subsection         TEXT,                   -- the h3 heading around it
  subsection_number  TEXT,                   -- the h3's title number: "1", "2", ...
  minor_heading      TEXT,                   -- the h4 heading around it
  container          TEXT NOT NULL,          -- "" | list | poetry | table | fig:table | fig:for-teacher | fig:image |
                                             -- fig:video | fig:map | ...
  unit_aid           TEXT NOT NULL,          -- the paragraph-level unit: own data_aid, or a poem's / table row's first;
                                             -- "<data_aid>#<html_id>" where another block repeats its data_aid
  decision           TEXT NOT NULL,          -- embed (searchable) | store (kept, not embedded) | skip (media)
  text               TEXT NOT NULL,          -- plain, verbatim ("\n" for <br>)
  link               TEXT NOT NULL,          -- page link + "#" + html_id
  UNIQUE (page_id, seq),
  UNIQUE (page_id, html_id)
);
CREATE INDEX block_aid ON block (page_id, data_aid);
CREATE INDEX block_unit ON block (page_id, unit_aid);

-- One row per footnote of a page.
CREATE TABLE note (
  note_id              INTEGER PRIMARY KEY,
  page_id              INTEGER NOT NULL REFERENCES page(page_id),
  seq                  INTEGER NOT NULL,     -- footnote order on the page (note1, note2, ..., others last)
  key                  TEXT NOT NULL,        -- "note3", "note_asterisk"
  marker               TEXT NOT NULL,        -- "3.", "*"
  block_id             INTEGER NOT NULL REFERENCES block(block_id),  -- the block it hangs on (its pid)
  data_aid             TEXT,                 -- the note paragraph's own data-aid
  text                 TEXT NOT NULL,        -- plain text
  html                 TEXT NOT NULL,        -- as served
  reference_uris_json  TEXT NOT NULL,        -- referenceUris as served ([{type, href, text}]), [] when none
  links_json           TEXT NOT NULL,        -- every href in the note
  source_talk_id       INTEGER REFERENCES talk(talk_id),  -- the talk it resolves to (rules 1–5), NULL: none
  source_method        TEXT,                 -- gc_link | conference_report | ensign | repeat_title | title_match,
                                             -- "+"-joined when several ("a+b"); "+see_also": named only after
                                             -- "see also"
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

-- The conference talks (core.<N>.db, E/G corpus) some note or block is from, copied so the server needs no core.db.
CREATE TABLE talk (
  talk_id  INTEGER PRIMARY KEY,              -- core.<N>.db talk.ID
  title    TEXT NOT NULL,
  date     TEXT NOT NULL,                    -- "1969-04-06"
  speaker  TEXT NOT NULL,                    -- "David O. McKay"
  uri      TEXT                              -- talk_metadata.uri_gc ("/general-conference/..."), NULL: none
);

-- The conference talk a block is from (facts only: db/teachings_sources.py's rules). At most one per block.
CREATE TABLE block_source (
  block_id  INTEGER PRIMARY KEY REFERENCES block(block_id),
  talk_id   INTEGER NOT NULL REFERENCES talk(talk_id),
  method    TEXT NOT NULL,                   -- the note's source_method
  note_id   INTEGER NOT NULL REFERENCES note(note_id),
  via       TEXT NOT NULL                    -- note (its own last marker) | next_note (next footnote in the subsection)
);
CREATE INDEX block_source_talk ON block_source (talk_id);

-- Scripture links of a block: its own a.scripture-ref links, then those of the footnotes hanging on it (note_id set).
-- One row per reference a link names (a chapter range or a verse list gives several), resolved against scripture.db;
-- one that is not resolved keeps the reason (book, chapter NULL).
CREATE TABLE block_scripture (
  block_id       INTEGER NOT NULL REFERENCES block(block_id),
  seq            INTEGER NOT NULL,           -- order within the block
  note_id        INTEGER REFERENCES note(note_id),  -- the footnote the link is in; NULL: the block's own text
  href           TEXT NOT NULL,              -- as served
  link_text      TEXT NOT NULL,              -- the link's text as the page shows it ("Alma 32:21", "verse 18")
  reference      TEXT,                       -- get_verse's form: "Isa. 60:1–3", "D&C 121"
  book           TEXT,                       -- scripture.db cite abbreviation, "Isa."
  chapter        INTEGER,
  verse_start    INTEGER,                    -- NULL with a chapter: the whole chapter
  verse_end      INTEGER,
  unresolved     TEXT,                       -- why it names no reference, else NULL
  PRIMARY KEY (block_id, seq)
);
CREATE INDEX block_scripture_chapter ON block_scripture (book, chapter);

-- The embedded paragraphs (decision embed), one per unit: what the loader embeds and search returns.
CREATE TABLE embed_unit (
  unit_id     INTEGER PRIMARY KEY,           -- page order across the db
  unit_key    TEXT NOT NULL UNIQUE,          -- "<book slug>/<page slug>/<unit data-aid>": the object's identity
  page_id     INTEGER NOT NULL REFERENCES page(page_id),
  block_id    INTEGER NOT NULL REFERENCES block(block_id),  -- its first block (section, headings, link, ¶ from it)
  para        INTEGER NOT NULL,              -- its ¶ number on the page
  text        TEXT NOT NULL,                 -- its blocks' text; a poem's lines joined by "\n" (stanzas by "\n\n"),
                                             -- a table row's cells by "\n"
  embed_text  TEXT NOT NULL,                 -- what is embedded: "<president>: <page title>", the subsection heading
                                             -- (when there is one) and text, joined by "\n"
  words       INTEGER NOT NULL
);

-- The blocks of each embed unit, in page order.
CREATE TABLE unit_block (
  unit_id   INTEGER NOT NULL REFERENCES embed_unit(unit_id),
  seq       INTEGER NOT NULL,
  block_id  INTEGER NOT NULL UNIQUE REFERENCES block(block_id),
  PRIMARY KEY (unit_id, seq)
);

CREATE TABLE build_meta (
  key    TEXT PRIMARY KEY,                   -- build_id, built_at, core_db, scripture_build_id
  value  TEXT
);
