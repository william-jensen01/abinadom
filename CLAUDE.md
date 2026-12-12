## Commands

```bash
pipenv run python -m pytest                                        # all tests
pipenv run python -m pytest tests/test_build.py::TestName::test_x  # one test
SCI_TEST_DB_DIR=<main checkout>/db pipenv run python -m pytest     # in a git worktree (no db/*.db): read the real dbs from there
SCI_TEST_SKIP_REAL_DB=1 pipenv run python -m pytest                # skip the real-db tests on purpose (otherwise a missing db fails them)
SCI_TEST_HYMNS_DB=<path>/hymns.db pipenv run python -m pytest      # real-data hymns tests on that hymns.db (default: the db dir's)
pipenv run python server.py                                        # needs Weaviate + EMBEDDING_URL
```

## Rules

- Docker installs from `requirements.txt`; after dependency changes run `pipenv requirements > requirements.txt`.
- Open database files only through `scripts/db_schema_extractor.py` with specific arguments.
- Scenarios: a change to `server.py`, the pipeline, loaders or data runs `scripts/scenarios.py --target prod` when
  code-only, or `--target replica` against a replica from `/srv/projects/agent-replica` (`replica.py up` … `down`)
  when it changes what's in Weaviate. Prod Weaviate is only read. Never loosen a check; add `known_fail` with the
  reason instead (docs/SCENARIOS.md).
