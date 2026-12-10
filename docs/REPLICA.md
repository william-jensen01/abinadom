# Agent Replica

A second Weaviate, separate from production, holding a copy of production's collections (config, objects, vectors,
UUIDs). Agents own it: they may drop, reload and reset it freely. Nothing that runs against it touches production.

- Compose file: `docker-compose.agent.yml`, project `lds-sci-agent`, its own volumes (`agent_weaviate_data`,
  `agent_weaviate_backups`) and network.
- Weaviate 1.37.1, production's settings plus the `backup-filesystem` module.
- Published on this machine's loopback only: HTTP `127.0.0.1:18080`, gRPC `127.0.0.1:50052`.

## Start and stop

```bash
docker compose -p lds-sci-agent -f docker-compose.agent.yml up -d     # restart: unless-stopped, so it comes back after a reboot
docker compose -p lds-sci-agent -f docker-compose.agent.yml down      # stops it; the data and backup volumes stay
docker compose -p lds-sci-agent -f docker-compose.agent.yml down -v   # also deletes the replica's data and its golden backup
```

## Env file

```bash
cp .env.agent.example .env.agent    # gitignored; set EMBEDDING_URL (production's value) and SCI_DB_DIR
```

`.env.agent` names the replica (`WEAVIATE_HOST=localhost`, `WEAVIATE_PORT=18080`, `WEAVIATE_GRPC_PORT=50052`), the
embedding server production uses, and the directory with the SQLite dbs.

## scripts/replica.py

```bash
pipenv run python scripts/replica.py status                 # collections, counts, current golden
pipenv run python scripts/replica.py seed --source HOST:8080:50051 [--replace]
pipenv run python scripts/replica.py snapshot               # back up the replica as the golden copy
pipenv run python scripts/replica.py reset                  # drop every replica collection, restore golden
```

- **seed** copies every collection the source has: its exported config (vectorizer, vector index, inverted index,
  properties), then every object with its properties, vectors (named vectors included) and UUID, in batches with
  progress. It ends by checking each collection's count against the source and comparing a random sample
  (`--sample`, default 50) of objects and vectors exactly. It refuses a replica that already has collections unless
  `--replace`. `--collections A B` copies only those.
- **snapshot** makes a backup `golden-<UTC timestamp>` and, once it has succeeded, removes the previous golden
  (Weaviate has no API to delete a finished filesystem backup, so it removes the directory with
  `docker compose -p lds-sci-agent -f docker-compose.agent.yml exec weaviate rm -rf`).
- **reset** restores the newest golden after dropping every replica collection.

### Seeding from production

Production's Weaviate publishes no host port; it is only on the compose network `lds-sci-mcp_default`. On Linux the
host can reach that network's container addresses directly, so seed reads production at its container IP (no restart,
no port change):

```bash
SRC=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' lds-sci-mcp-weaviate-1)
pipenv run python scripts/replica.py seed --source $SRC:8080:50051 --replace
pipenv run python scripts/replica.py snapshot
```

seed only reads from the source (list collections, export config, iterate objects, aggregate counts, fetch by id).

## Pointing the server or scripts at it

Load `.env.agent` into the environment of whatever runs; the code reads `WEAVIATE_*`, `EMBEDDING_URL` and
`SCI_DB_DIR` from there:

```bash
set -a; . ./.env.agent; set +a
pipenv run python server.py                       # the MCP server, on the replica
pipenv run python scripts/verify_weaviate_pipeline.py ...
```

Never use `.env` (production's) for agent work, and do not add `docker-compose.weaviate-ports.yml` to production for
it: the replica is the place to load and drop data.

## Safety guards

Every `replica.py` command writes only to the replica `.env.agent` names, and refuses to run when:

- `.env.agent` is missing, or its `WEAVIATE_PORT`/`WEAVIATE_GRPC_PORT` are not `18080`/`50052`;
- `--target` is given and names anything other than `.env.agent`'s replica;
- the live target does not run the `backup-filesystem` module (production does not);
- for `seed`: the source resolves to the same host and port as the target, uses the replica's port, or itself runs
  `backup-filesystem` (looks like a replica).
