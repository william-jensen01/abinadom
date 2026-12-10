"""Run every scenario (docs/SCENARIOS.md) against SCI_SCENARIOS_TARGET ("prod" or "replica"); skipped when unset.
The replica target reads its env file from SCI_REPLICA_ENV."""
import os

import pytest

import scripts.scenarios as scn


@pytest.mark.skipif(not os.environ.get("SCI_SCENARIOS_TARGET"), reason="SCI_SCENARIOS_TARGET is not set")
def test_scenarios_against_target():
    doc = scn.run(os.environ["SCI_SCENARIOS_TARGET"], save=False)
    failed = [r for r in doc["rows"] if r["status"] == "fail"]
    assert not failed, "\n".join(f"{r['id']}: {r['failures']}" for r in failed)
