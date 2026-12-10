# Scenario checks

Scenarios call the real MCP tools against real data and check the outcome. They replace unit tests for the
server's behaviour.

**Expected values come from the data, never from what a tool returns today.** `scripts/scenarios_generate.py`
derives each answer from the SQLite dbs (`core`, `content`, `scripture.db`) and the pipeline's own extractors
(paragraphs; citations the talk HTML has no anchor for). Taking it from search output would lock in today's bugs.

## Layout

- `scripts/scenarios_generate.py`: writes `scenarios/generated/<tool>.toml` (fixed seed); holds `KNOWN_FAIL`.
  Don't edit the generated files; rerun it (`--db-dir <db dir>`, ~3 minutes).
- `scenarios/handwritten.toml` (paraphrases, `looser = true`), `scenarios/from_experience.toml` (your cases).
- `scripts/scenarios.py`: the runner and the check types (`CHECKS`; a new one is a `@check("name")` function).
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

## known_fail

When a scenario fails and the check is right, keep it: add its id and reason to `KNOWN_FAIL` in the generator (or
`known_fail = "..."` on a hand-written one; `known_fail_targets = ["prod"]` limits it). It reports `known`, and
`XPASS` once it passes again. Never loosen a check to make it pass.
