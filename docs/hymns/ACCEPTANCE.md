# Hymns: acceptance criteria

What "done" means for the hymns goal. The tests named here define correct; implement to them. Decisions D1–D8 are
the user's (the hymns brief, 2026-12-12); data facts come from the live Church music API, fetched 2026-12-12 (site
build `701210730b`, Brightspot flag `MusicContentEnableBSPService` still off). Research: `HANDOFF.md`.

```bash
SCI_TEST_DB_DIR=/srv/projects/lds-sci-mcp/db pipenv run python -m pytest tests/test_hymns_*.py   # in a worktree
SCI_TEST_HYMNS_DB=/path/to/hymns.db pipenv run python -m pytest tests/test_hymns_full.py         # real data, any hymns.db
pipenv run python scripts/scenarios.py --target replica --env-file /srv/projects/agent-replica/.env.agent --only 'hymns.*'
```

Real-data tests (`test_hymns_full.py`) read a temp copy of `SCI_TEST_HYMNS_DB` (a hymns.db made by
`fetch_hymns.py`, built or not), else of `<db dir>/hymns.db` (`db/`, or `SCI_TEST_DB_DIR`'s). Never put a hymns.db into
the production checkout to run them; set `SCI_TEST_HYMNS_DB`. A missing one fails them; `SCI_TEST_SKIP_REAL_DB=1`
skips them, as for the other real-db tests.

## Interfaces

Fixed so the tests can call them; chosen to mirror how scriptures were added. Anything not listed is free.

**Files and scripts**

- `db.HYMNS_DB_PATH` = `<DB_DIR>/hymns.db` (beside `scripture.db`). The server reads it at startup, the way it reads
  `db.SCRIPTURE_DB_PATH`; the tests point it elsewhere by setting `db.HYMNS_DB_PATH`.
- `scripts/fetch_hymns.py --db PATH [--refresh]`: stores API responses in hymns.db's raw layer. Without `--refresh`
  it re-reads the three book lists and fetches only songs it has no stored record for; `--refresh` re-fetches every
  song. Exit 0 on success, non-zero on any failure.
- `scripts/build_hymns.py --db PATH [--scripture-db PATH]` (default `db.SCRIPTURE_DB_PATH`): builds the records and
  the hymn↔verse links from the raw layer. Rebuilds from scratch each run.
- `scripts/run_hymns_pipeline.py --db PATH`: loads the built records into the Weaviate collection **`Hymns`**
  (needs `EMBEDDING_URL`, `WEAVIATE_*`). Re-running updates in place: one object per record, never duplicates.
- HTTP goes through `requests` with the `utils.church_api` session and throttle (User-Agent containing
  `lds-sci-mcp`). Requests are `GET https://www.churchofjesuschrist.org/media/music/api?type=<type>&lang=eng&identifier=<id>`,
  JSON identifiers URL-encoded (CloudFront answers 400 to raw `{}[]"`).
- `songsFilteredList` filters must carry `limit` and `orderByKey` (e.g.
  `{"lang":"eng","limit":500,"offset":0,"orderByKey":["bookSongPosition"],"bookQueryList":["hymns"]}`): without
  either the live API answers HTTP 500 `{"data":[]}` (checked 2026-12-12). A response may hold fewer entries than
  `total`: the fetcher pages with `offset` until it has `total` entries.

**hymns.db** (only what the tests read)

- Raw layer: `raw_latest(endpoint, identifier, lang, content_hash, json)`, a table or view holding the newest response
  per endpoint, identifier, lang (how history is kept is free; scripture.db's `raw_page`/`raw_latest` is the model). `endpoint` is the API `type`: `songBookData` and
  `songsFilteredList` (identifier = the book slug for the page at offset 0, `<book>@<offset>` for each further page,
  e.g. `hymns@500`; never the JSON filter) and `song` (identifier = the song slug). `json` is the response body,
  unmodified (a page as served, not pages merged); `content_hash` its sha256 hex digest.
- Table `hymn`: one row per record, with at least `book_slug`, `number` (text), `slug`, `lang` (`"eng"`).
- Table `hymn_link`: one row per resolved reference, with at least `book` (the cite abbreviation, as in get_hymn's
  `scriptures[].book`), `chapter`, `verse_start`, `verse_end` (both NULL for a whole chapter), besides whatever names
  the hymn. Links are kept by book, chapter and verses, not only by a scripture.db verse id.

**MCP outputs** (JSON unless a message)

- `get_hymn(book=None, number=None, title=None)` → one record:
  `{book, number, title, slug, lang, section, topics, stanzas, notes?, credits, tune, scriptures, media, arrangement_of?, arrangements?}`
  - `book`: slug. `number`: string. `title`: plain text. `section`: the listing's `bookSectionTitle`.
    `topics`: the listing's `tags`, as published. `tune`: `tunes[0].name` (every song has exactly one).
  - `stanzas`: `[{type, number?, text}]`, one per `verses[]` entry whose `verseType` is not `Instructions`, in the
    Church's order (repeated choruses stay repeated). `type` is the `verseType` (`Verse`, `Chorus`, `Bridge`);
    `number` (the `verseNumber`) required on `Verse` (other keys allowed; a number elsewhere is not compared).
    `text`: the stanza's lines (each `<p>`) joined by `\n`.
  - `notes`: the plain text of each `Instructions` entry, in the Church's order; absent or empty when there is none.
  - `credits`: the plain text of each `<p>` of `fullCreditsText`, in order (e.g.
    `["Text: Parley P. Pratt, 1807–1857", "Music: George Careless, 1839–1932"]`); a "Guitar Capo Sheet Music" link
    there stays credit text.
  - `scriptures`: one item per verse range or chapter a link names, each with the link's `link_url` (the Church's
    `linkUrl`, verbatim) and `link_text` (its `linkText`; tests compare it after the normalisation below). Resolved: `reference` (get_verse's form: `"Isa. 60:1–3"`, `"D&C 76:20"`, `"Ps. 23"`), `book` (the
    cite abbreviation, e.g. `"Isa."`), `chapter`, `verse_start`, `verse_end`; a whole-chapter link has
    `whole_chapter: true` and no verses. A parenthesised part (`?id=p21(p14-p30)`) is context: only the main verses
    count (`"Matt. 25:21"`). A chapter range (`/scriptures/ot/gen/6-8`) is one whole-chapter item per chapter (`"Gen. 6"`,
    `"Gen. 7"`, `"Gen. 8"`). Unresolved: `unresolved` (a non-empty reason) instead of `reference`.
  - `media`: `[{type, url}]`: the song record's `assets[]` (`assetType`, `distributionUrl`), exactly.
  - `arrangement_of: {book, number, title}` on a choir arrangement; `arrangements: [{book, number, title}]` on its
    congregational version. Absent otherwise: no other links (not alternate tunes, not the same song in two books).
  - `number` matches only the identical string (`"20"` is Hymns #20, never Children's #20a/#20b). `title` matches the
    whole title, ignoring case and treating ’ and ' alike.
  - Several matches → `{"matches": [{book, number, title}]}`. Not found, unknown book, no arguments → a plain
    message (an unknown book's message names the three books).
- `get_verse(...)` adds `hymns: [{book, number, title, refs, whole_chapter?}]` when any hymn links the requested
  verses. `refs`, in verse order: the overlap of each of the hymn's linked ranges with the requested verses, in
  get_verse's reference form (60:1–3 requested, link 60:1–3 → `"Isa. 60:1–3"`; only 60:2 requested → `"Isa. 60:2"`;
  link `p11-p14,p20` and 76:11–20 requested → `"D&C 76:11–14"`, `"D&C 76:20"`); a whole-chapter link gives the chapter
  reference (`"Ps. 23"`) and `whole_chapter: true`. A JST-numbered request (`"JST Genesis"`, `numbering="jst"`) has
  no `hymns`. No hymn → no `hymns` key, output byte-identical to before.
- `search(collection="hymns", query, book?, topic?, section?, alpha?, limit?, offset?)` → the usual envelope
  `{search_mode, results, total, has_more}`; each result `{book, number, title, section, topics, snippet, stanza, relevance, score_type?}`
  (`relevance` on query results, as in the other collections) with `snippet` the text of the best-matching stanza
  and `stanza` its `{type, number?}` (same key rule as `stanzas`); a hymn with no stanzas (only an `Instructions`
  note, e.g. a piano piece) has `snippet` `""` and no `stanza` key (user, 2026-12-12). Default `alpha` 0.4. Title, stanzas and tags are
  searched; notes are not. `topic` and `section` ignore case and match whole words, in sequence. Browse (empty query plus a
  filter) works as for the other collections, `total` counting the filtered hymns.
- Hymns absent (no hymns.db, or no `Hymns` collection for search): `get_hymn`/`search` return a message containing
  "hymn" and "not available".

Text normalisation used by the tests: tags removed, entities decoded, whitespace runs (incl. no-break spaces) as one
space; characters otherwise as published (curly quotes stay).

## Criteria

| AC | Behaviour | Source | Tests (`tests/…`) |
|---|---|---|---|
| AC1 | Every fetch reads all three book lists (`songBookData` and `songsFilteredList` for `hymns-for-home-and-church`, `hymns`, `childrens-songbook`) from the API, with `lang=eng`; listing filters carry `limit` and `orderByKey`; a listing longer than one response is paged to its `total`. | D1, D5, D8; live API | `test_hymns_fetch.py::test_first_fetch_reads_the_three_lists_and_every_song`, `::test_listing_requests_carry_limit_and_order`, `::test_listing_is_paged_until_total` |
| AC2 | A fetch stores each listed song's record once; a re-run fetches no stored song again, and fetches a song newly added to a list. The raw layer holds the responses unmodified. | D8 | `test_hymns_fetch.py::test_second_run_fetches_only_new_songs`, `::test_raw_layer_holds_the_responses_unmodified` |
| AC3 | `--refresh` re-fetches every song and stores changes. | D8 | `test_hymns_fetch.py::test_refresh_refetches_every_song` |
| AC4 | A changed response shape (`songBookData` without `data[0].songList`, a listing entry without `songNumber`, a song without `verses`) fails the run, naming the endpoint (or song) and the key; a malformed response never becomes the stored latest; a build never leaves out a listed song (it fails naming it). | D5 | `test_hymns_fetch.py::test_song_book_list_shape_change_fails_loudly`, `::test_listing_shape_change_fails_loudly`, `::test_song_shape_change_fails_loudly_and_build_refuses_partial_data` |
| AC5 | An HTTP error, or a listing that lacks a song the book list names, fails the run naming the song. | D5 | `test_hymns_fetch.py::test_http_error_fails_loudly`, `::test_listing_missing_a_listed_song_fails_loudly` |
| AC6 | Requests are sequential, ≥0.2 s apart, with the project User-Agent; English only. | D1; `utils/church_api.py` | `test_hymns_fetch.py::test_first_fetch_reads_the_three_lists_and_every_song` |
| AC7 | One record per (book, number) the lists name, and no other: counts come from the lists (never hard-coded); `when-i-am-baptized` is two records (HFHC #1054, Children's #103); a song a list drops is gone after the next fetch and build. `lang` is `eng` on every record. | D1, D4, D8; songBookData | `test_hymns_get_hymn.py::test_hymn_table_has_one_row_per_listed_song`, `::test_every_listed_song_is_a_record`, `::test_same_slug_in_two_books_is_two_records`, `::test_counts_come_from_the_lists`, `test_hymns_update.py::test_dropped_song_leaves_hymns_db_and_weaviate` |
| AC8 | Record content as in Interfaces: plain title (Children's #296 "Air from <i>Orpheus</i>" → "Air from Orpheus"), section, topics exactly the tags, stanzas (no `Instructions`; `type`, and `number` on a Verse, extra keys allowed), `notes` from the `Instructions` entries, credits (capo sheet links stay credit text), tune, media exactly `assets[]` (links only, nothing downloaded). | D2, D6, D7; user, 2026-12-12; song records | `test_hymns_get_hymn.py::test_the_morning_breaks`, `::test_record_fields_match_the_church_data`, `::test_instructions_are_not_stanzas`, `::test_notes_are_the_instructions`, `::test_title_markup_and_empty_lists`, `::test_media_are_links_only`, `::test_capo_sheet_music_stays_in_the_credits` |
| AC9 | Each `scriptures[].linkUrl` becomes references in get_verse's form: `?id=p1-p3` a range, `?id=p11-p14,p20` two references, no `?id=` the whole chapter (marked), `?id=p21(p14-p30)` the main verse only (21), a chapter range `gen/6-8` each chapter (each marked); a link that cannot be resolved is kept with a reason, never dropped; every resolved reference is accepted by get_verse and gives the same reference back; hymns.db keeps them by book, chapter and verses (`hymn_link`). | D3; user, 2026-12-12 | `test_hymns_get_hymn.py::test_scripture_links_resolve_to_get_verse_references`, `::test_comma_lists_and_whole_chapters`, `::test_parenthesised_and_chapter_range_links`, `::test_every_resolved_reference_is_accepted_by_get_verse`, `::test_hymn_links_are_stored_by_book_chapter_verse` |
| AC10 | Choir arrangements are separate records linked both ways to their congregational version. Rule (from the data): in Hymns (1985), a song whose slug ends in `-mens-choir`, `-women` or `-men` is an arrangement of the song with the same title whose slug has no such suffix. Nothing else is linked: not same-title alternate tunes (#173/#174, #176/#177), not choir pieces without a congregational version (#327, #330, #335), not the same song in two books (Hymns #301 / Children's #2). | D4; user, 2026-12-12; songsFilteredList hymns | `test_hymns_get_hymn.py::test_arrangements_are_linked_both_ways` |
| AC11 | `get_hymn`: book+number; a number alone returns the record when unique and every match when not (`"2"` → Hymns #2 "The Spirit of God" and Children's #2 "I Am a Child of God"); `book` takes the slug or the plain title ("Hymns for Home and Church", "Hymns", "Children’s Songbook", also with a straight apostrophe); numbers are strings (`"20a"`) and match only identical strings (`"20"` without a book is Hymns #20 alone); title lookup of the whole title, ignoring case and ’ vs ' (several matches listed: "An Angel from on High" is #13 and #328; `book` narrows); messages for not found, unknown book, no arguments. | D6; user, 2026-12-12 | `test_hymns_get_hymn.py::test_number_without_book`, `::test_numbers_match_exactly`, `::test_book_by_*`, `::test_numbers_are_strings`, `::test_title_lookup`, `::test_title_lookup_ignores_case_and_apostrophe_style`, `::test_lookup_messages`; `test_hymns_full.py::test_numbers_match_exactly`, `::test_title_lookup_ignores_case_and_apostrophe_style` |
| AC12 | `get_verse` lists the hymns linking the requested verses, with compact `refs` (Interfaces); a whole-chapter link counts for every verse of the chapter and is marked; a parenthesised link counts only its main verses, a chapter range each of its chapters; one slug in two books is listed per book; listed whatever the flags, but never on a JST-numbered request; the rest of the output is unchanged. Isaiah 60:1 → Hymns #1 "The Morning Breaks" and #265 "Arise, O God, and Shine" (#227 links 60:19 only). | D3, D6; user, 2026-12-12; song records | `test_hymns_get_verse.py::test_isaiah_60_1_lists_its_hymns`, `::test_whole_chapter_links_are_marked`, `::test_refs_are_compact_ranges`, `::test_parenthesised_link_counts_only_its_main_verse`, `::test_chapter_range_link_counts_each_chapter`, `::test_one_slug_in_two_books_is_listed_per_book`, `::test_hymns_are_listed_whatever_the_flags`, `::test_jst_requests_list_no_hymns`, `::test_the_rest_of_get_verse_is_unchanged` |
| AC13 | `get_verse`'s hymns need neither the embedder nor the `Hymns` collection. | D6 | `test_hymns_get_verse.py::test_get_verse_hymns_need_no_embedder_or_hymns_collection` |
| AC14 | Byte-identical to before (recorded from main @ 59c3e9a in `tests/fixtures/hymns/get_verse_golden.json`) when hymns.db is absent, and when it is present but no hymn links the verses. | D6, storage | `test_hymns_get_verse.py::test_get_verse_is_byte_identical_without_hymns_db`, `::test_get_verse_is_byte_identical_when_no_hymn_links_the_verses` |
| AC15 | Hymns are optional: without hymns.db or the collection the server starts and existing tools work; `get_hymn` works from hymns.db alone; hymn search without the collection says "not available". | storage | `test_hymns_optional.py` |
| AC16 | `Hymns` holds one object per record; reloading does not duplicate; an update that finds a new song fetches, builds and loads it so search finds it; a song a list drops leaves `Hymns` (no object, no search hit) and hymns.db. | D6, D8 | `test_hymns_search.py::test_one_object_per_record`, `test_hymns_update.py::test_new_song_is_fetched_built_and_loaded`, `::test_dropped_song_leaves_hymns_db_and_weaviate` |
| AC17 | Hymn search returns one result per hymn, showing the best-matching stanza; title, stanzas and tags are searched, notes are not; default alpha 0.4. | D6; user, 2026-12-12 | `test_hymns_search.py::test_lyric_line_finds_its_hymn_and_stanza`, `::test_one_result_per_hymn`, `::test_tags_are_searched`, `::test_notes_are_not_searched`, `::test_default_alpha_is_0_4`, `::test_hybrid_search_runs` |
| AC18 | Filters `book` (slug or plain title), `topic` (ignores capitals, whole words: "faith" matches "Articles of Faith"; "christ" does not match "Christmas"; multi-word topics match in sequence), `section` (the same rule: "Easter" matches "Easter" and "Easter and Christmas", "Christ" neither); they combine; an unknown book is refused naming the books. | D6, D7; user, 2026-12-12 | `test_hymns_search.py::test_book_filter*`, `::test_topic_filter_*`, `::test_section_filter`, `::test_section_filter_matches_whole_words`, `::test_filters_combine`, `::test_unknown_book_is_a_message` |
| AC19 | Talk-only and scripture-only parameters with `collection="hymns"` are refused by name; `topic`/`section` on other collections are refused by name. | D6 | `test_hymns_search.py::test_other_collections_parameters_are_refused`, `::test_hymn_filters_are_refused_elsewhere` |
| AC20 | For a query matching both, the congregational version ranks above its arrangement (their stanzas are identical, so this needs an explicit rule). | D4 | `test_hymns_search.py::test_congregational_ranks_above_its_arrangement` |
| AC21 | On the real hymns.db: per-book counts equal the stored `songBookData` lists, which match `songsFilteredList`; every listed song is a record matching the Church data (title, section, topics, stanzas, notes, credits, media, lang); every link is resolved as AC9 says, or reported with a reason; for every span a link names, get_verse lists exactly the hymns linking it, with their compact refs; `hymn_link` holds every resolved reference; the arrangement pairs equal the AC10 rule and nothing else is linked; every number matches exactly; every title with an apostrophe is found with the other one, in lower case; #2 is ambiguous. | D1–D8; user, 2026-12-12 | `test_hymns_full.py` |
| AC22 | Scenarios for the MCP tools (book+number → title; a hymn's references; verse → hymns; a lyric line → its hymn at alpha 0.3; ambiguous number; congregational above arrangement), expected values from the Church data, known_fail on prod until deployed. get_verse scenarios check their hymns with `subset` (a later batch may link the same verses); exactness is AC21. New check types `in_top_where`, `ranks_above`. | brief; user, 2026-12-12 | `scenarios/hymns.toml`, `test_hymns_scenarios.py` |

Existing suites keep passing (AC14 covers get_verse; the rest of the server is untouched by the tests).

## Fixtures

`tests/fixtures/hymns/`: real responses from 2026-12-12, unmodified (listing files keep only the fixture songs;
`songBookData.*.json` are whole and the fake API filters them). `manifest.json` lists the 24 fixture songs and what
each exercises. `get_verse_golden.json`: see AC14; never regenerate it with hymns code in place.
`tests/hymns_world.py`: the fake API (500 to a listing filter without `limit`/`orderByKey`, as live; `page_cap` to
force paging), fixtures, and the reference helpers that derive expected values from the
responses alone.

## Data facts that differ from the brief or the handoff

1. **Arrangements (D4 said "about #309–341"):** #309–337 are the "For Women" and "For Men" sections, #338–341
   "Patriotic". 15 pairs: #312–318 (women) with #23, #87, #125, #141, #108, #147, #294; #323 with #324; #326, #328,
   #329, #331–334 with #30, #13, #261, #272, #59, #5, #98. #309–311, #319–322, #325, #336–337 have no other version;
   #327, #330, #335 are men's-choir pieces whose congregational version is not in the book. An arrangement can link
   different scriptures than its congregational version (#108: Ps 23, Isa 26:3–4; #316: Ps 23, Isa 40:11).
2. **VIDEO (D2):** no song has a VIDEO asset or `videoAvailable: true`. Listing `assets` carry only the audio; the song
   record also has the sheet music, so media come from the song record (PDF, MOBILE_PDF, MIDI, MXL and six `AUDIO_*`
   types, at most one asset per type).
3. **Credits (D6 "text/music"):** credit lines vary ("Text:", "Words:", "Words and music:", "Text and music:",
   "Music:", "Tune name:", copyright lines, and in 42 songs a "Guitar Capo Sheet Music" PDF link that is not an
   asset). Hence `credits` as lines.
4. **Scripture links (D3):** 1,198 links over the 699 records (1,196 over the 698 slugs), all `/scriptures/<volume>/…`
   paths into the five volumes. Besides ranges and 23 whole chapters: comma lists (`?id=p15,p24`, `?id=p7-p8,p36-p37`), 5 parenthesised context links (`?id=p21(p14-p30)`, Hymns #46,
   #157, #165, #217, #292) and 3 chapter-range links (`/scriptures/ot/gen/6-8`, `gen/12-50`, `jonah/1-3`, Children's
   #110). A throwaway prototype resolved all 1,198 against the real scripture.db.
5. **No links:** 81 songs, all in the Children's Songbook. **No tags:** 17 Children's songs (the handoff said every
   hymn has a tag; true of both hymnbooks). 163 distinct tags in the three books.
6. **Numbers:** 54 Children's Songbook numbers carry a letter (`20a`, `20b`, …). 214 numbers occur in two books.
7. **Markup:** no `<ruby>` in English lyrics or titles (only in two asset thumbnail descriptions, which `media`
   does not keep). `<i>` in 61 lyric lines of 15 songs and in one title. 195 `Instructions` entries (notes, some
   with links) in 183 song records.

## Decisions (user, 2026-12-12)

The open questions of the first draft, all decided as recommended and encoded above: parenthesised links count their
main verses (AC9, AC12); chapter ranges are each chapter (AC9, AC12); `section` matches whole words, ignoring case
(AC18); title lookup ignores case and ’ vs ' (AC11); numbers match exactly (AC11); `Instructions` entries are
`notes`, not searched (AC8, AC17); default alpha 0.4 (AC17); only the AC10 arrangements are linked (AC10); JST requests
list no hymns (AC12); capo sheets stay in credits, media are `assets[]` (AC8); links kept by book, chapter, verses
(AC9); get_verse scenarios use `subset` (AC22). Kept as drafted: tags are searched (AC17), `stanza` needs `type` and a
Verse's `number` with extra keys allowed (AC8, AC17), "An Angel from on High" lists #13 and #328 (AC11), `refs` are
compact ranges (AC12).
