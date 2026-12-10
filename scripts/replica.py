"""Manage the agent replica: the second Weaviate from docker-compose.agent.yml (see docs/REPLICA.md).

    replica.py seed --source HOST:HTTP[:GRPC] [--replace]   copy every collection (config, objects, vectors, UUIDs)
    replica.py snapshot                                     back the replica up as `golden` (replacing the old one)
    replica.py reset                                        drop every replica collection and restore `golden`
    replica.py status                                       replica collections and object counts

The target is always the replica named in .env.agent (WEAVIATE_HOST/WEAVIATE_PORT/WEAVIATE_GRPC_PORT). A --target,
if given, must name that same address. Every command refuses a target that is not the replica: its ports must be the
replica's published ports and the live server must run the backup-filesystem module (production does not).
seed also refuses a source that resolves to the target or is itself a replica. The source is only read.
"""
from __future__ import annotations

import argparse
import json
import random
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ENV_FILE = REPO / ".env.agent"
COMPOSE_FILE = REPO / "docker-compose.agent.yml"
REPLICA_HTTP_PORT = 18080        # docker-compose.agent.yml publishes 127.0.0.1:18080 -> 8080
REPLICA_GRPC_PORT = 50052        # and 127.0.0.1:50052 -> 50051
REPLICA_MODULE = "backup-filesystem"
GOLDEN = "golden"
BACKUPS_PATH = "/var/lib/weaviate-backups"   # BACKUP_FILESYSTEM_PATH in docker-compose.agent.yml


class GuardError(SystemExit):
    """A safety guard refused the command."""

    def __init__(self, msg: str):
        super().__init__(f"REFUSED: {msg}")


# --------------------------------------------------------------------------- addresses and guards

def parse_addr(spec: str, default_grpc: int = 50051) -> tuple[str, int, int]:
    """'host:http[:grpc]' -> (host, http, grpc)."""
    parts = spec.strip().split(":")
    if len(parts) not in (2, 3) or not parts[0]:
        raise SystemExit(f"bad address {spec!r}: want HOST:HTTP_PORT[:GRPC_PORT]")
    try:
        http = int(parts[1])
        grpc = int(parts[2]) if len(parts) == 3 else default_grpc
    except ValueError:
        raise SystemExit(f"bad address {spec!r}: ports must be numbers")
    return parts[0], http, grpc


def read_env_file(path: Path) -> dict:
    """KEY=VALUE lines (no shell expansion); missing file -> GuardError."""
    if not path.is_file():
        raise GuardError(f"{path} not found; copy .env.agent.example to .env.agent (docs/REPLICA.md)")
    env = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def replica_addr(env: dict) -> tuple[str, int, int]:
    """The replica address .env.agent names; refuses one that is not on the replica's published ports."""
    try:
        addr = (env["WEAVIATE_HOST"], int(env["WEAVIATE_PORT"]), int(env["WEAVIATE_GRPC_PORT"]))
    except (KeyError, ValueError):
        raise GuardError(".env.agent must set WEAVIATE_HOST, WEAVIATE_PORT and WEAVIATE_GRPC_PORT")
    if addr[1:] != (REPLICA_HTTP_PORT, REPLICA_GRPC_PORT):
        raise GuardError(f".env.agent names ports {addr[1]}/{addr[2]}; the replica is on "
                         f"{REPLICA_HTTP_PORT}/{REPLICA_GRPC_PORT} (docker-compose.agent.yml)")
    return addr


def _ips(host: str) -> set[str]:
    try:
        ips = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        ips = {host}
    # 0.0.0.0, every loopback address and this machine's own names are the same place.
    local = {"127.0.0.1", "::1", "0.0.0.0", "::"}
    if ips & local or any(ip.startswith("127.") for ip in ips):
        ips |= local
    return ips


def same_endpoint(a: tuple[str, int, int], b: tuple[str, int, int]) -> bool:
    """True when two addresses share an HTTP or gRPC port on hosts that resolve to a common IP."""
    if not (_ips(a[0]) & _ips(b[0])):
        return False
    return bool({a[1], a[2]} & {b[1], b[2]})


def check_target(target: tuple[str, int, int] | None, env: dict) -> tuple[str, int, int]:
    """The address to write to: .env.agent's replica; an explicit --target must name the same one."""
    replica = replica_addr(env)
    if target is not None and (target[1:] != replica[1:] or not (_ips(target[0]) & _ips(replica[0]))):
        raise GuardError(f"--target {target[0]}:{target[1]}:{target[2]} is not the replica in .env.agent "
                         f"({replica[0]}:{replica[1]}:{replica[2]})")
    return replica


def check_source(source: tuple[str, int, int], target: tuple[str, int, int]) -> None:
    if same_endpoint(source, target):
        raise GuardError(f"source {source[0]}:{source[1]} and target {target[0]}:{target[1]} are the same Weaviate")
    if source[1:] == (REPLICA_HTTP_PORT, REPLICA_GRPC_PORT) or REPLICA_HTTP_PORT in source[1:]:
        raise GuardError(f"source {source[0]}:{source[1]} uses the replica's port; the source must be another Weaviate")


def modules(addr: tuple[str, int, int]) -> set[str]:
    url = f"http://{addr[0]}:{addr[1]}/v1/meta"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return set((json.load(r).get("modules") or {}).keys())
    except (urllib.error.URLError, OSError) as e:
        raise SystemExit(f"cannot reach Weaviate at {url}: {e}")


def check_live_replica(addr: tuple[str, int, int]) -> None:
    if REPLICA_MODULE not in modules(addr):
        raise GuardError(f"{addr[0]}:{addr[1]} does not run {REPLICA_MODULE}; it is not the agent replica")


def check_live_source(addr: tuple[str, int, int]) -> None:
    if REPLICA_MODULE in modules(addr):
        raise GuardError(f"source {addr[0]}:{addr[1]} runs {REPLICA_MODULE}: it looks like a replica, not production")


def connect(addr: tuple[str, int, int]):
    import weaviate
    from weaviate.classes.init import AdditionalConfig, Timeout
    return weaviate.connect_to_local(host=addr[0], port=addr[1], grpc_port=addr[2],
                                     additional_config=AdditionalConfig(timeout=Timeout(init=30, query=120, insert=300)))


def resolve_target(args) -> tuple[str, int, int]:
    env = read_env_file(Path(args.env_file))
    target = check_target(parse_addr(args.target) if args.target else None, env)
    check_live_replica(target)
    return target


# --------------------------------------------------------------------------- helpers

def counts(client) -> dict[str, int]:
    return {name: client.collections.use(name).aggregate.over_all(total_count=True).total_count
            for name in sorted(client.collections.list_all(simple=True))}


def _comparable_config(cfg: dict) -> str:
    return json.dumps(cfg, sort_keys=True, default=str)


def _props(p: dict) -> dict:
    return {k: v for k, v in p.items() if v is not None}


def _fmt_rate(n: int, t0: float) -> str:
    dt = max(time.time() - t0, 1e-6)
    return f"{n / dt:,.0f}/s"


# --------------------------------------------------------------------------- seed

def copy_collection(src, tgt, name: str, total: int, batch_size: int) -> list:
    """Copy one collection's objects with their vectors and UUIDs; return the copied UUIDs."""
    src_col, tgt_col = src.collections.use(name), tgt.collections.use(name)
    uuids, t0, last = [], time.time(), 0.0
    with tgt_col.batch.fixed_size(batch_size=batch_size, concurrent_requests=4) as batch:
        for obj in src_col.iterator(include_vector=True, cache_size=1000):
            batch.add_object(properties=_props(obj.properties), uuid=obj.uuid, vector=obj.vector or None)
            uuids.append(obj.uuid)
            if time.time() - last > 5 or len(uuids) == total:
                last = time.time()
                print(f"  {name}: {len(uuids):,}/{total:,} ({_fmt_rate(len(uuids), t0)})", flush=True)
            if batch.number_errors > 0:
                break
    failed = tgt_col.batch.failed_objects
    if failed:
        raise SystemExit(f"{name}: {len(failed)} objects failed to insert; first: {failed[0].message}")
    print(f"  {name}: copied {len(uuids):,} in {time.time() - t0:,.0f}s", flush=True)
    return uuids


def verify_sample(src, tgt, name: str, uuids: list, k: int) -> int:
    """Fetch k random objects from both sides; properties and every vector must be identical."""
    src_col, tgt_col = src.collections.use(name), tgt.collections.use(name)
    sample = random.sample(uuids, min(k, len(uuids)))
    for u in sample:
        a = src_col.query.fetch_object_by_id(u, include_vector=True)
        b = tgt_col.query.fetch_object_by_id(u, include_vector=True)
        if b is None:
            raise SystemExit(f"{name}: {u} missing on the replica")
        if _props(a.properties) != _props(b.properties):
            raise SystemExit(f"{name}: {u} properties differ")
        if (a.vector or {}) != (b.vector or {}):
            raise SystemExit(f"{name}: {u} vectors differ")
    return len(sample)


def cmd_seed(args) -> None:
    env = read_env_file(Path(args.env_file))
    target = check_target(parse_addr(args.target) if args.target else None, env)
    source = parse_addr(args.source)
    check_source(source, target)
    check_live_replica(target)
    check_live_source(source)
    print(f"source {source[0]}:{source[1]}/{source[2]} (read only) -> replica {target[0]}:{target[1]}/{target[2]}")
    src, tgt = connect(source), connect(target)
    try:
        names = sorted(src.collections.list_all(simple=True))
        if args.collections:
            missing = set(args.collections) - set(names)
            if missing:
                raise SystemExit(f"source has no collection(s) {sorted(missing)}")
            names = [n for n in names if n in args.collections]
        src_counts = {n: src.collections.use(n).aggregate.over_all(total_count=True).total_count for n in names}
        existing = sorted(tgt.collections.list_all(simple=True))
        if existing:
            if not args.replace:
                raise SystemExit(f"replica already has {existing}; pass --replace to drop them first")
            print(f"dropping replica collections {existing}")
            for n in existing:
                tgt.collections.delete(n)
        configs = {n: src.collections.export_config(n).to_dict() for n in names}
        for n in names:
            tgt.collections.create_from_dict(configs[n])
            got = tgt.collections.export_config(n).to_dict()
            if _comparable_config(got) != _comparable_config(configs[n]):
                raise SystemExit(f"{n}: replica config differs from source after create")
        print(f"created {len(names)} collections with the source's config: {names}")
        uuids = {}
        for n in names:
            uuids[n] = copy_collection(src, tgt, n, src_counts[n], args.batch_size)
        print("verifying")
        bad = False
        for n in names:
            want = src.collections.use(n).aggregate.over_all(total_count=True).total_count
            got = tgt.collections.use(n).aggregate.over_all(total_count=True).total_count
            checked = verify_sample(src, tgt, n, uuids[n], args.sample) if want == got else 0
            ok = want == got == len(uuids[n])
            bad |= not ok
            print(f"  {'ok ' if ok else 'BAD'} {n}: source {want:,}  replica {got:,}  copied {len(uuids[n]):,}  "
                  f"sampled {checked}")
        if bad:
            raise SystemExit("seed verification FAILED")
        print("seed complete; run `replica.py snapshot` to make it the golden copy")
    finally:
        src.close()
        tgt.close()


# --------------------------------------------------------------------------- snapshot / reset / status

def _filesystem():
    from weaviate.backup.backup import BackupStorage
    return BackupStorage.FILESYSTEM


COMPOSE_PROJECT = "lds-sci-agent"   # explicit: COMPOSE_PROJECT_NAME in the environment would otherwise win over the file's `name:`


def _drop_backup_dir(backup_id: str) -> None:
    """The filesystem backend keeps each backup in BACKUPS_PATH/<id>; Weaviate has no API to delete a finished one."""
    r = subprocess.run(["docker", "compose", "-p", COMPOSE_PROJECT, "-f", str(COMPOSE_FILE), "exec", "-T", "weaviate",
                        "rm", "-rf", f"{BACKUPS_PATH}/{backup_id}"], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"could not remove old backup {backup_id}: {r.stderr.strip()}")


def _golden_ids(client) -> list[str]:
    """Finished golden backups on the replica, oldest first."""
    ids = []
    for b in client.backup.list_backups(backend=_filesystem()) or []:
        bid = getattr(b, "backup_id", None) or getattr(b, "id", None)
        status = str(getattr(b, "status", ""))
        if bid and (bid == GOLDEN or bid.startswith(GOLDEN + "-")) and status.endswith("SUCCESS"):
            ids.append(bid)
    return sorted(ids)


def cmd_snapshot(args) -> None:
    target = resolve_target(args)
    client = connect(target)
    try:
        names = sorted(client.collections.list_all(simple=True))
        if not names:
            raise SystemExit("replica has no collections; nothing to snapshot")
        old = _golden_ids(client)
        new_id = f"{GOLDEN}-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"
        print(f"backing up {len(names)} collections as {new_id}")
        res = client.backup.create(backup_id=new_id, backend=_filesystem(), wait_for_completion=True)
        if not str(res.status).endswith("SUCCESS"):
            raise SystemExit(f"backup {new_id} failed: {res.status} {getattr(res, 'error', '')}")
        for bid in old:                      # only once the new golden exists
            _drop_backup_dir(bid)
            print(f"removed previous golden {bid}")
        print(f"golden is {new_id}: " + ", ".join(f"{n} {c:,}" for n, c in counts(client).items()))
    finally:
        client.close()


def cmd_reset(args) -> None:
    target = resolve_target(args)
    client = connect(target)
    try:
        ids = _golden_ids(client)
        if not ids:
            raise SystemExit("no golden backup on the replica; run `replica.py snapshot` first")
        golden = ids[-1]
        names = sorted(client.collections.list_all(simple=True))
        print(f"dropping {len(names)} replica collections; restoring {golden}")
        client.collections.delete_all()
        res = client.backup.restore(backup_id=golden, backend=_filesystem(), wait_for_completion=True)
        if not str(res.status).endswith("SUCCESS"):
            raise SystemExit(f"restore of {golden} failed: {res.status} {getattr(res, 'error', '')}")
        for n, c in counts(client).items():
            print(f"  {n}: {c:,}")
    finally:
        client.close()


def cmd_status(args) -> None:
    target = resolve_target(args)
    client = connect(target)
    try:
        print(f"replica {target[0]}:{target[1]}/{target[2]}")
        for n, c in counts(client).items():
            print(f"  {n}: {c:,}")
        print(f"golden: {(_golden_ids(client) or ['none'])[-1]}")
    finally:
        client.close()


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--env-file", default=str(ENV_FILE), help="replica env file (default .env.agent)")
    p.add_argument("--target", help="HOST:HTTP:GRPC; must be the replica .env.agent names")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="copy every collection from a source Weaviate to the replica")
    s.add_argument("--source", required=True, help="HOST:HTTP[:GRPC] of the Weaviate to copy (read only)")
    s.add_argument("--replace", action="store_true", help="drop the replica's existing collections first")
    s.add_argument("--collections", nargs="+", help="only these collections (default: all)")
    s.add_argument("--batch-size", type=int, default=200)
    s.add_argument("--sample", type=int, default=50, help="objects per collection compared after the copy")
    sub.add_parser("snapshot", help="back the replica up as the golden copy")
    sub.add_parser("reset", help="drop every replica collection and restore the golden copy")
    sub.add_parser("status", help="replica collections and counts")
    args = p.parse_args(argv)
    {"seed": cmd_seed, "snapshot": cmd_snapshot, "reset": cmd_reset, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    main()
