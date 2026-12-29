# Scenario checks

Scenarios call the real MCP tools against real data and check the outcome. They replace unit tests for the
server's behaviour.

**Expected values come from the data, never from what a tool returns today.** `scripts/scenarios_generate.py`
derives each answer from the SQLite dbs (`core`, `content`, `scripture.db`) and the pipeline's own extractors
(paragraphs and their `¶` numbers; citations the talk HTML has no anchor for). The generated talk metadata comes
from `core`'s `talk_generated` table. Taking it from search output would lock in today's bugs.

## Contracts and measures

- **Contracts** (`checks`) ask whether a precise request returns the right thing: get_* output, filters, counts,
  fields and flags, exact lookups (a quote at `alpha = 0`, a unique title, a verse, a `query_properties` lookup), and
  self-retrieval (a record's own embedded text at `alpha = 1` finds it in the top 3: vectors present and made from
  the right text with the right model). They pass or fail.
- **Measures** (`measure = "<set>"`, an `expect` instead of `checks`) are natural samples of fuzzy requests (a story
  label, a likely question, a quote on default search, a paraphrase). Each is called with limit 20 and its expected
  item's rank is recorded; the report shows each set's hit@1/5/10/20 and the change since the previous run, never
  per-item ranks. For a quote, read hit@1: it should come first. A measure never fails the run and has no known_fail.
  Don't tune search to a sample's items.
- Misremembered quotes (`misremembered_short`, 6 to 10 words, and `misremembered_long`, 11 to 30) are talk sentences
  with one word in five replaced by an ordinary word; `source` says which. Read them apart: short ones are much harder
  to find.
- `quote_match` in the report counts a set's queries that got at least one result marked `score_type: "quote_match"`.
  On `question_to_paragraph` it shows how often the quote lookup steps in on ordinary questions; such a match may be
  right or wrong, so look at the results before judging a change.
- Each generated measure set has a holdout, `<set>.holdout` (another sample), run only with `--holdout`: read it only
  when deciding on a search change, to catch overfitting to the main sample.

## Layout

- `scripts/scenarios_generate.py`: writes `scenarios/generated/<tool>.toml`; holds `KNOWN_FAIL`. Picks are stable
  across releases: candidates are ranked by a hash of their stable id (talk id, book/chapter/verse), so a talk or
  verse picked from release N is picked from N+1 while it still qualifies and no new candidate outranks it.
  Don't edit the generated files; rerun it (`--db-dir <db dir>`; ~3 minutes, ~1 when neither the dbs nor the
  extractors changed since a run on this machine, as the slowest part is kept in `~/.cache/lds-sci-mcp/`).
- `scenarios/handwritten.toml` (paraphrases: measure set `paraphrase`), `scenarios/from_experience.toml` (your
  cases), `scenarios/hymns.toml` and `scenarios/teachings.toml` (the hymns and Teachings tools; Teachings search
  scenarios cover the John Taylor and Russell M. Nelson books, measure set `teachings_quote`).
- `scripts/scenarios.py`: the runner and the check types (`CHECKS`; a new one is a `@check("name")` function).
- `scenarios/.runs/`: one JSON per full run (gitignored); drift is computed from these.

## Running

```bash
pipenv run python scripts/scenarios.py --target prod            # MCP over HTTP (--url / SCI_SCENARIOS_URL)
pipenv run python scripts/scenarios.py --target replica --env-file /srv/projects/agent-replica/.env.agent
pipenv run python scripts/scenarios.py --target prod --only 'get_verse,search.filter_*'
pipenv run python scripts/scenarios.py --target replica --holdout   # also the holdout measure sets
SCI_SCENARIOS_TARGET=prod pipenv run python -m pytest tests/test_scenarios.py
```

`replica` imports `server.py` in-process with the env file's `WEAVIATE_*`, `EMBEDDING_URL` and `SCI_DB_DIR`
(`--env-file`, or `SCI_REPLICA_ENV`). The path above is this host's agent replica, a separate Weaviate agents may
drop and reload. Exit status is 1 if any contract fails that isn't known_fail; measures never change it. `--only`
runs are not saved.

## Adding one

Add a `[[scenario]]` to `scenarios/from_experience.toml`; its commented examples show both kinds. An exact lookup is
a contract (`checks`); anything else is a measure (`measure = "experience"`, `expect = { path, key, value }`). Look
the expected value up in the db first; write where it came from in `source`. A generated measure set is a natural,
hash-stable sample: filter only on what makes the answer unambiguous (a unique label, a loaded paragraph), never on
whether it is hard or easy, and give it a holdout.

## Drift

Each full run is compared with the previous one of the same target: changed totals, status changes, and for the
deterministic tools order and output changes (scores and tied-group order ignored); search order is not compared.
Drift is reported, never a failure. When a measure set's hit@20 drops past the noise band (`WARN_REL_DROP` and
`WARN_MIN_DROP` in the runner; identical data moved it by up to 2 of 40), a `WARNING` line opens the report; the exit
status stays 0.

## New SCI release

1. Load the new release into a replica (`/srv/projects/agent-replica`, `replica.py up`).
2. Run the **old** scenarios against it (`--target replica`). Expect only totals to move (`corpus_stats.*`,
   `search.sort.date_desc`, a verse or speaker the new talks cite); any other failure is a release or pipeline change
   to investigate before going on.
3. Regenerate (`scripts/scenarios_generate.py`), rerun on the replica, and review `git diff scenarios/` in the PR:
   changes should be the new talks' and totals'. Checked by regenerating from a db copy without the latest
   conference (37 talks): no pick moved; 10 of 98 scenarios changed, each a total or an expected set holding one of
   those talks.
4. Deploy, then run `--target prod`.

## known_fail

When a scenario fails and the check is right, keep it: add its id and reason to `KNOWN_FAIL` in the generator (or
`known_fail = "..."` on a hand-written one; `known_fail_targets = ["prod"]` limits it). It reports `known`, and
`XPASS` once it passes again. Never loosen a check to make it pass. Measures have no known_fail.
