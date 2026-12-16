-- The raw layer of hymns.db and teachings.db (utils/raw_store.py creates it): one row per distinct response a fetch
-- script stored. A response whose content (as the fetcher compares it, ignoring per-request noise) equals the stored
-- latest is not stored again.
CREATE TABLE IF NOT EXISTS raw_response (
  endpoint      TEXT NOT NULL,        -- what was requested. hymns.db: the music API type, "songBookData",
                                      -- "songsFilteredList", "song". teachings.db: "collection", "page"
  identifier    TEXT NOT NULL,        -- hymns.db: book slug; "<book>@<offset>" for a further listing page; song slug.
                                      -- teachings.db: the study URI without query, "/manual/teachings-john-taylor/chapter-14"
  lang          TEXT NOT NULL,        -- "eng"
  fetched_at    TEXT NOT NULL,        -- ISO-8601 UTC
  content_hash  TEXT NOT NULL,        -- sha256 hex digest of json
  json          TEXT NOT NULL,        -- the response body, unmodified (teachings.db: the RSC flight text, not JSON)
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
