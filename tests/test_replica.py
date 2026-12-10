"""The agent replica: its compose file renders on its own, and scripts/replica.py's guards refuse to write anywhere
but the replica .env.agent names (no Weaviate or network needed for the guards)."""
import json
import shutil
import subprocess

import pytest

from scripts import replica
from tests.deploy_helpers import CODE_DIR

ENV = {"WEAVIATE_HOST": "localhost", "WEAVIATE_PORT": "18080", "WEAVIATE_GRPC_PORT": "50052"}


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI not installed")
def test_agent_compose_renders_standalone():
    r = subprocess.run(["docker", "compose", "-f", str(CODE_DIR / "docker-compose.agent.yml"), "config",
                        "--format", "json"], cwd=CODE_DIR, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    cfg = json.loads(r.stdout)
    assert cfg["name"] == "lds-sci-agent"
    assert set(cfg["services"]) == {"weaviate"}
    w = cfg["services"]["weaviate"]
    assert w["image"] == "cr.weaviate.io/semitechnologies/weaviate:1.37.1"
    assert w["environment"]["ENABLE_MODULES"] == "backup-filesystem"
    assert {(p["host_ip"], p["published"], p["target"]) for p in w["ports"]} == {
        ("127.0.0.1", "18080", 8080), ("127.0.0.1", "50052", 50051)}
    mounts = {v["target"]: v["source"] for v in w["volumes"]}
    assert mounts[w["environment"]["BACKUP_FILESYSTEM_PATH"]] != mounts["/var/lib/weaviate"]
    assert all(v["type"] == "volume" for v in w["volumes"])


def test_target_must_be_the_replica_in_env_agent():
    assert replica.check_target(None, ENV) == ("localhost", 18080, 50052)
    assert replica.check_target(("127.0.0.1", 18080, 50052), ENV) == ("localhost", 18080, 50052)
    for bad in [("localhost", 8080, 50051), ("172.18.0.2", 8080, 50051), ("localhost", 18080, 50051),
                ("weaviate", 18080, 50052)]:
        with pytest.raises(replica.GuardError):
            replica.check_target(bad, ENV)


def test_env_agent_must_name_the_replica_ports():
    with pytest.raises(replica.GuardError):
        replica.check_target(None, {**ENV, "WEAVIATE_PORT": "8080", "WEAVIATE_GRPC_PORT": "50051"})
    with pytest.raises(replica.GuardError):
        replica.check_target(None, {"WEAVIATE_HOST": "localhost"})


def test_seed_refuses_source_that_is_the_target():
    target = ("localhost", 18080, 50052)
    for same in [("localhost", 18080, 50052), ("127.0.0.1", 18080, 50051), ("localhost", 9000, 50052)]:
        with pytest.raises(replica.GuardError):
            replica.check_source(same, target)
    replica.check_source(("172.18.0.2", 8080, 50051), target)   # production, reached on its own address
