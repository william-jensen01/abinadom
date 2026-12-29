## Commands

```bash
pipenv run python -m pytest                                        # all tests
pipenv run python -m pytest tests/test_build.py::TestName::test_x  # one test
SCI_TEST_DB_DIR=<main checkout>/db pipenv run python -m pytest     # in a git worktree (no db/*.db): read the real dbs from there
SCI_TEST_SKIP_REAL_DB=1 pipenv run python -m pytest                # skip the real-db tests on purpose (otherwise a missing db fails them)
SCI_TEST_TEACHINGS_DB=<path>/teachings.db pipenv run python -m pytest tests/test_teachings_full.py   # build all 17 books
SCI_TEST_HYMNS_DB=<path>/hymns.db pipenv run python -m pytest      # real-data hymns tests on that hymns.db (default: the db dir's)
SCI_TEST_DEPLOY=1 pipenv run python -m pytest                      # also the ~2 min of Docker-image, compose and setup-script tests: after changing the Dockerfile, requirements, setup_data.py or a script's paths
pipenv run python server.py                                        # needs Weaviate + EMBEDDING_URL
```

## Rules

- Never wait with a fixed `sleep`: it runs on after the work is done. Start long work in the background, which reports
  when it ends, and do something else. For work you can't start that way, loop on its end with a time limit:
  `timeout 580 bash -c 'until grep -q "^exit" run.log; do sleep 2; done'`.
- Docker installs from `requirements.txt`; after dependency changes run `pipenv requirements > requirements.txt`.
- Open database files only through `scripts/db_schema_extractor.py` with specific arguments.
- Scenarios: a change to `server.py`, the pipeline, loaders or data runs `scripts/scenarios.py --target prod` when
  code-only, or `--target replica` against a replica from `/srv/projects/agent-replica` (`replica.py up` … `down`)
  when it changes what's in Weaviate. Prod Weaviate is only read. Never loosen a check; add `known_fail` with the
  reason instead (docs/SCENARIOS.md).

## Tests

- Each test names a break a user would notice; if none, don't write it. Prove each fact once, in the cheapest place that
  catches it: wrong data is refused by the build, wrong code fails a test, a wrong live system fails a scenario.
- Expected values come from the source (the Church's page, its printed references), never from our code or its output.
- Test through the tools, scripts and built databases, so a rename fails nothing. Call a function directly only when its
  rules are too intricate to reach from there.
- Use real parts on small recorded fixtures (`tests/teachings_world.py` is the pattern); fake only the Church site and
  the embedder. No private database where a fixture will do; a skip says what it left unproved.
- Before relying on a new test, break the code and watch it fail. For a bug, cover its whole class.
