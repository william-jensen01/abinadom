# Scenario checks

Scenarios call the real MCP tools against real data and check the outcome. They replace unit tests for the
server's behaviour.

**Expected values come from the data, never from what a tool returns today.** `scripts/scenarios_generate.py`
derives each answer from the SQLite dbs (`core`, `content`, `scripture.db`) and the pipeline's own extractors
(paragraphs and their `¶` numbers; citations the talk HTML has no anchor for). The generated talk metadata comes
from `core`'s `talk_generated` table (best title, preview, content_type, flags, stories, likely questions;
`docs/talk-metadata/USE_SPEC.md`), never from the release files or the tools. A db without that table generates
the get_talk header with the Church's values and no metadata scenarios. Taking it from search output would lock in
today's bugs.

## Layout

- `scripts/scenarios_generate.py`: writes `scenarios/generated/<tool>.toml`; holds `KNOWN_FAIL`. Picks are stable
  across releases: candidates are ranked by a hash of their stable id (talk id, book/chapter/verse), so a talk or
  verse picked from release N is picked from N+1 while it still qualifies and no new candidate outranks it.
  Don't edit the generated files; rerun it (`--db-dir <db dir>`, ~3 minutes).
- `scenarios/handwritten.toml` (paraphrases, `looser = true`), `scenarios/from_experience.toml` (your cases).
- `scripts/scenarios.py`: the runner and the check types (`CHECKS`; a new one is a `@check("name")` function).
  `talk_body` reads get_talk's layout (header lines, optional `Stories:` line, `¶n` paragraphs); `where` checks
  which results carry a field such as `preview_generated`. `tests/test_scenarios.py` tests the check types.
- `scenarios/.runs/`: one JSON per full run (gitignored); drift is computed from these.

## Running

```bash
pipenv run python scripts/scenarios.py --target prod            # MCP over HTTP (--url / SCI_SCENARIOS_URL)
pipenv run python scripts/scenarios.py --target replica --env-file /srv/projects/agent-replica/.env.agent
pipenv run python scripts/scenarios.py --target prod --only 'get_verse,search.filter_*'
SCI_SCENARIOS_TARGET=prod pipenv run python -m pytest tests/test_scenarios.py
```

`replica` imports `server.py` in-process with the env file's `WEAVIATE_*`, `EMBEDDING_URL` and `SCI_DB_DIR`
(`--env-file`, or `SCI_REPLICA_ENV`). The path above is this host's agent replica, a separate Weaviate agents may
drop and reload. Exit status is 1 if any scenario fails that isn't known_fail. `--only` runs are not saved.

## Adding one

Add a `[[scenario]]` to `scenarios/from_experience.toml` (its commented example shows the fields: `id`, `tool`,
`source`, `args`, `checks`). Look the expected value up in the db first; write where it came from in `source`.

## Drift

Each full run is compared with the previous one of the same target: rank moves, changed totals, changed output
(scores and tied-group order ignored). Drift is reported, never a failure.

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
`XPASS` once it passes again. Never loosen a check to make it pass.
