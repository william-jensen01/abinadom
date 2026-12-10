# Scenario checks

Scenario checks call the real MCP tools against real data and check the outcome. They replace large numbers of
unit tests for the server's behaviour.

## The principle

**Expected values come from the data, never from what a tool returns today.** A generated check takes its answer
from the SQLite dbs (`core.55.db`, `content.55.db`, `scripture.db`). If it took the answer from a search result, it
would lock in today's behaviour, bugs included. Examples:

- **Phrase lookup:** a sentence from a real paragraph, found in no other talk body and containing rare words, must
  bring back its talk (and that paragraph's text) in the top 3.
- **Filters:** every result satisfies the filter, and `total` equals the db count.
- **Text:** get_talk's header, paragraph count and first and last paragraph equal the data. Verse text, footnote
  markers, chapter summaries and cross-references equal scripture.db.
- **Citations:** the talk sets and counts must match core.db's `citation` and `citation_verse` rows. Some core.db
  citations have no anchor in the talk HTML, so the pipeline loads no record for them. The generator works out which
  ones by running the pipeline's own citation step (`extractors/citations.process_talk_citations` over the
  extractor's paragraphs; `Data.citation_gap`). Scenarios whose expected values come from Weaviate's citation records
  (find_by_scripture, get_talk_citations, search `cites_scripture`) skip any verse, chapter or talk that one of these
  citations touches. Only `corpus_stats.citations_total` and `get_talk_citations.unloaded` test the gap itself.
  get_citing_talks and get_verse's citing counts read core.db, so they keep every citation.
- **Refusals:** a bad id, an unknown book or an out-of-range verse gets a clean message, never a traceback.

The dbs store no paragraphs. "The data" for paragraphs is what the pipeline's extractor
(`extractors/paragraphs.process_talk_paragraphs`) makes of `talkbody.TextRaw`, minus annotation paragraphs, which is
also what the loader loads.

Hand-written paraphrases (`looser = true`) are the exception. They test meaning-based search with a top-10 cutoff,
and their expected talk ids were looked up in core.db.

## Files

| Path | What |
|---|---|
| `scripts/scenarios_generate.py` | Derives scenarios from the dbs (fixed seed, sampled across decades, speakers and books) and writes `scenarios/generated/<tool>.toml`. It also holds `KNOWN_FAIL`. |
| `scenarios/generated/*.toml` | Generated. Don't edit these; rerun the generator instead. |
| `scenarios/handwritten.toml` | Paraphrase scenarios, written by hand. |
| `scenarios/from_experience.toml` | Your own cases from real use (it starts with one commented example). |
| `scripts/scenarios.py` | The runner and the check-type registry (`CHECKS`). |
| `scenarios/.runs/` | One JSON file per full run (gitignored). Drift is computed from these. |
| `tests/test_scenarios.py` | Unit tests for the check types, plus one run against `SCI_SCENARIOS_TARGET` (skipped when it is unset). |

## Running

```bash
pipenv run python scripts/scenarios.py --target prod                              # http://127.0.0.1:7363/mcp
pipenv run python scripts/scenarios.py --target replica --env-file .env.agent     # server.py in-process
pipenv run python scripts/scenarios.py --target prod --only 'get_verse,search.filter_*' --json /tmp/run.json
SCI_SCENARIOS_TARGET=prod pipenv run python -m pytest tests/test_scenarios.py
SCI_DB_DIR=/srv/projects/lds-sci-mcp/db pipenv run python scripts/scenarios_generate.py --db-dir /srv/projects/lds-sci-mcp/db
```

The generator takes about 3 minutes. Most of that is the citation gap: it runs the pipeline's paragraph and citation
extractors over every conference talk that has citations.

- **`prod`** talks MCP over HTTP to the running server. Set `--url` or `SCI_SCENARIOS_URL` to use another address.
- **`replica`** imports `server.py` into the runner's own process and talks to it through fastmcp's in-memory
  client. Before the import, it sets the env file's `WEAVIATE_HOST`, `WEAVIATE_PORT`, `WEAVIATE_GRPC_PORT`,
  `EMBEDDING_URL` and `SCI_DB_DIR`. This tests the code in your checkout against the agents' replica Weaviate.
- The runner prints one line per scenario (`ok`, `FAIL`, `known`, `XPASS`), then drift, then a summary. It exits
  with 1 if any scenario fails and isn't `known_fail`, and 0 otherwise.
- `--only` takes globs and matches them against both scenario ids and tool names. A filtered run is not saved as
  the baseline for drift.

## Drift

Every full run is saved, and the next run of the same target is compared with it. Drift covers a talk moving rank
in search results, a total or count changing, or the output changing in any other way (relevance scores and the
order of tied groups are ignored). **Drift never fails a run.** It is reported so you notice a reload, a ranking
change or a data change. A check failing is a separate matter.

## Adding a scenario

```toml
[[scenario]]
id = "experience.quote_check_fourth_floor"      # unique; --only matches it
tool = "search"
source = "core talk 8188; the sentence is in content talkbody 8188"   # where the expected value came from
args = { query = "Sisters, don't give up. Seek God with all your heart.", collection = "paragraphs", alpha = 0.0 }
checks = [
  { type = "in_top", path = "results", key = "talk_id", value = "talk_8188", k = 3 },
]
# known_fail = "why it fails today"      # reported as `known`; doesn't fail the run
# known_fail_targets = ["prod"]          # only on these targets
# looser = true                          # a meaning-based check (paraphrase)
```

Put your own cases in `scenarios/from_experience.toml`. Look up the expected value in the db first; don't copy it
from what the tool returned.

Check types: `eq`, `eq_null`, `set_eq`, `subset`, `within`, `len`, `num`, `all`, `in_top`, `sorted`,
`error_message`, `text_startswith`, `text_contains` and `talk_body`. `path` is a small path language, e.g.
`results[].talk_id`, `verses[0].text` or `""` for the whole result. A new check type is one function in
`scripts/scenarios.py`, decorated with `@check("name")`, that raises `CheckFailed`.

When a scenario fails, look into it. If the check is wrong, fix the check, and never loosen it just to make it
pass. If the server or the data is wrong, keep the check and add the id to `KNOWN_FAIL` in the generator (or set
`known_fail` on a hand-written scenario) with the reason.

## Known fails (prod, 2026-12-09)

| Scenario | Reason |
|---|---|
| `find_by_scripture.unnamed_verse_in_span` | find_by_scripture matches on a citation's verse_start..verse_end (MinVerse..MaxVerse) span. For D&C 138:19 it therefore adds talks 7725 (cites 18,31,42), 3523 (11-12,14,18,20,30-32) and 7616 (1,6,11,29). The citation's own verse list should decide. Main has the same logic. |
| `corpus_stats.citations_total` | 71 core.db citations across 35 conference talks have no anchor in the talk HTML, so no citation record is loaded for them (the pipeline warns "citation IDs in DB but not in HTML"). For example, talk 2723 has 13 citations in core.db and get_talk_citations returns none. find_by_scripture misses these talks; get_citing_talks has them. |
| `get_talk_citations.unloaded` | Same data gap, seen through the tool. The generator picks the gap talk with the most citations where none of them is loaded. Today that is talk 2723: core.db has 13 citations for it, and get_talk_citations returns "No citations found". |
| `search.phrase_hybrid.talk_2921` | Default hybrid search (alpha 0.7) misses an exact sentence that sits in a long paragraph. Keyword search ranks it first, but the vector side ranks unrelated paragraphs higher. The server's instructions tell agents to check quotes with this default. |
| `search.phrase_grouped.talk_451` | `group_by_talk` is vector-only, so an exact sentence inside a long paragraph doesn't reach the top 5 talks. |
| `find_by_scripture.abbreviation` (prod only) | The prod image was built 2026-11-16, before 8b17a11 (2026-11-19) made "D&C" and "1 Ne." resolve. On prod those return "No talks found". |
