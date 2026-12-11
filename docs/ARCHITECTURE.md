# Architecture

## Data flow

```
 Church API ──fetch──▶ JSON files (committed) ──────┐
 BYU SCI release ──▶ db/sci/core.N.db (raw) ────────┼──build──▶ db/core.N.db
 GitHub release ──▶ db/talk-metadata/<name>/ ───────┘           db/content.N.db
 (generated talk metadata)                                          │
                                                    run_pipeline ──▶ Weaviate ◀── server.py
```

- **`scripts/fetch.py`**, **`fetch_sci.py`** and **`fetch_talk_metadata.py`** are the only steps that use the network. `fetch.py` saves Church data (titles, callings, previews, topics) as JSON in the repo; the other two download the SCI release and the generated talk metadata release.
- **`scripts/build.py`** runs offline and can be repeated safely. It copies the raw SCI release, works out each talk's Church URI, merges in the JSON, adds the `talk_generated` table and writes `db/core.N.db` / `content.N.db`. `SCI_DB_VERSION` selects which release the code reads (`db/__init__.py`).
- **`scripts/run_pipeline.py`** takes each talk through the extractors and the loader. It resumes by skipping talks already in Weaviate; `--force` reprocesses them.
- **`server.py`** answers MCP tool calls (`search`, `get_talk`, `find_by_scripture`, `corpus_stats`, `get_talk_citations`) against Weaviate. Query embeddings come from the same llama-server as the load step.

See `docs/update/HOW_UPDATES_WORK.md` for when to run each step.

## Generated talk metadata

`scripts/talk_metadata/driver.py` runs Haiku agents over every GC talk to fill in metadata the Church doesn't supply (`docs/talk-metadata/GENERATION_SPEC.md`). The results are published as GitHub releases on this repo, not committed:

- **Name:** `talk-metadata-generated-sci<N>-pv<V>`, for SCI release N and prompt version V. A new SCI release or prompt version means a new release; a published one is never replaced.
- **Assets:** `<name>.tar.gz` and `SHA256SUMS`. The tarball holds one folder `<name>/` with `talks/<talk_id>.json` (each a copy of the work folder's final, provenance included), `manifest.json` (release, prompt, schema, checks hash, model, dates, source commit) and `README.md`.
- **Built by** `driver.py export --out DIR --sci-release N` from a finished work folder. The same folder gives the same tarball bytes. Publishing the release is a manual step.
- **Source commit:** every final records the sha256 of the `checks.py` that validated it (`checks_sha256`). Export takes the commit from its own checkout's `HEAD`, and only when its `checks.py` and prompt match what the finals record and `HEAD` is pushed. So the manifest's commit always has the rules the data passed, and nobody picks it by hand. Talks checked under older checks are re-stamped with `driver.py recheck`, which changes nothing else.
- It is generated data, shipped beside the Church's data, never in place of it: the Church's columns are never changed, and where the Church supplies a summary preview or a quote kicker, the Church's value stands.

How it is used (`docs/talk-metadata/USE_SPEC.md`):

- **Download:** `scripts/fetch_talk_metadata.py --version N` installs the release for SCI N under `$SCI_DB_DIR/talk-metadata/<name>/` (prompt version from `TALK_METADATA_PROMPT_VERSION` in `config/pipeline_config.py`). Right after a new SCI release there is none for N yet, so it installs the newest earlier one; talk IDs and text are stable between SCI releases. `setup_data.py talks` runs it between `fetch_sci` and `build`.
- **Build:** `db/one-off-migration/talk_generated.py` (build step 11) writes the table `talk_generated` into `core.N.db`: one row per talk with a record, holding the best `title`, `talk_preview`, `kicker` and `topics`, a `*_generated` flag for each, `content_type`, both versions of the four values (the Church's own title, preview, kicker and topics as `church_*`, and the record's generated ones, used or not, as `generated_*`), and `likely_questions`, `stories` and `search_terms` as JSON. Talks without a record keep the Church's values. With no release installed, the table is empty. The build report's `talk_metadata` section names the release used and the counts.
- **Best value:** the Church's preview when its kind is a summary, its kicker when it is a quote, its topics when it has any, its title unless it is "Untitled"; otherwise the generated value, and the flag (`title_generated`, `preview_generated`, `kicker_generated`, `topics_generated`) is true.
- **Load:** `extractors/talk_metadata.py` joins `talk_generated` when the table exists. Talk records get the best values, the flags, `content_type` (filterable), `likely_questions` (question text), `stories` (labels), `search_terms` (keyword-matched), `story_paragraphs` (a story's paragraph number, or 0 when its quote wasn't found in that paragraph) and the stored-only `church_*` and `generated_*` values (not searched, filtered, embedded or returned). The talk vector is built from title, preview, kicker and topics (`loaders/shared_transforms.talk_vector_text`). A paragraph record gets `title_generated` from its talk and the story labels and questions that point to it (`attach_talk_pointers`); a story attaches only when its quote is in that paragraph's text. `run_pipeline.py` prints how many attached.
- **Schema changes:** the loader adds missing properties to existing collections, but objects get values only when written again, so a schema change needs `run_pipeline.py --force`.
- **Server:** see the `search` and `get_talk` docstrings and the README.

## Pipeline steps

| Step (in order) | Code | Output model |
|---|---|---|
| Talk metadata | `extractors/talk_metadata.py` | `models/talk_metadata.py` |
| Paragraphs | `extractors/paragraphs.py` | `models/paragraph_data.py` |
| Citations | `extractors/citations.py` | `models/citation_data.py` |
| Footnotes | `extractors/footnotes.py` | `models/footnote_data.py` |
| Validation | `extractors/validation.py` | `models/validation_report.py` |
| Load | `loaders/` | Weaviate collections |

- `extractors/pipeline.py` runs paragraphs → citations → footnotes for one talk, parsing each paragraph's HTML once and sharing it through `ParagraphHTMLContext`.
- `loaders/shared_transforms.prepare_talk_bundle` turns a talk's step outputs into records and embeds them per talk in batches. The embedder (`config/embedding.py`) is injected into the loader. When diagnosing embedding behaviour, check what `run_pipeline.py` / `server.py` pass in.
- Collection names live in `config/pipeline_config.WEAVIATE_COLLECTION_NAMES`: `ConferenceTalks`, `ConferenceTalkParagraphs`, `ConferenceTalkCitations` and `ConferenceTalkFootnotes`.
- Weaviate UUIDs are `generate_uuid5(doc_id)`. The `doc_id` formats are `talk_{id}`, `para_{id}`, `cite_{citation_id}_{paragraph_id}` and `fn_{id}` (`loaders/shared_transforms.py`). That makes reloads overwrite instead of duplicating, and `server.py` looks talks up by the same IDs. Changing a format breaks both.

## SQLite layer

`db/__init__.py` gives every query a 5-second limit (`DEFAULT_TIMEOUT`). When a query hits the limit, `select` logs a warning and returns `[]`; it does not raise. An empty result can therefore mean the query was too slow.

## Embeddings

`config/embedding.py` calls llama-server (`nomic-embed-text`) at `EMBEDDING_URL`. nomic needs a task prefix:
- Loading embeds with `task="document"`, which is the default.
- The server embeds queries with `task="query"`.

Using the wrong one raises no error; search results just get worse.

## Server

- **Transport:** HTTP on `FASTMCP_HOST:FASTMCP_PORT` (default port 7363), with a `/health` route.
- **Auth:** ScaleKit OAuth is enabled only when `SCALEKIT_ENVIRONMENT_URL`, `SCALEKIT_RESOURCE_ID` and `MCP_BASE_URL` are all set. Otherwise the server runs in local mode with no auth.
- **Startup:** the server checks the embedding server and that every Weaviate collection exists and isn't empty.

