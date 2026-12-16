-- teachings.db raw layer: db/raw_schema.sql, written only by scripts/fetch_teachings.py (through utils/raw_store.py).
-- endpoint "collection": the Teachings of Presidents collection page, identifier
--   "/books-and-lessons/teachings-of-presidents" (extractors/rsc.py collection() reads its book entries).
-- endpoint "page": every page of a book, identifier its study URI without query: the table of contents
--   "/manual/<slug>", then "/manual/<slug>/title-page" and each page its nextUri leads to, to the book's end
--   (extractors/rsc.py page() reads one). json is the RSC flight text, unmodified.

-- ==== normalized layer ====
-- teachings.db normalized layer: written only by scripts/build_teachings.py (not written yet).
