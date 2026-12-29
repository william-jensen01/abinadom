"""Shared pytest setup and fixtures."""
import os
import socket
import sys

# The path variables the server and scripts read at import time. A developer's shell may point them
# at real data, which would make tests read it, skip, or write into it. Drop them before anything
# imports `db` or a script, so every test starts from the repo-relative defaults; a test that wants
# a value sets it itself (monkeypatch).
for _var in ("SCI_DB_DIR", "SCI_REPORT_DIR"):
    os.environ.pop(_var, None)
# Document embedders cache vectors in a file by default (config/embedding.py); tests that want one make it in tmp_path.
os.environ["EMBEDDING_CACHE"] = "off"
from pathlib import Path
from urllib.parse import urlparse

sys.path.append(str(Path(__file__).parent.parent))

# SCI_TEST_DB_DIR is the deliberate, test-only way to run the real-db tests against dbs kept elsewhere (a git
# worktree has no db/*.db). `db` computes its paths from it once, here; SCI_DB_DIR is dropped again right after,
# so scripts and subprocesses that read it themselves never default to that (real) directory.
if os.environ.get("SCI_TEST_DB_DIR"):
    os.environ["SCI_DB_DIR"] = os.environ["SCI_TEST_DB_DIR"]
    import db  # noqa: E402,F401
    os.environ.pop("SCI_DB_DIR")

import pytest
from config.embedding import resolve_embedding_url

EMBEDDING_URL = resolve_embedding_url()
EMBEDDING_HOST = urlparse(EMBEDDING_URL).hostname
EMBEDDING_PORT = urlparse(EMBEDDING_URL).port or 80


def _is_port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def pytest_configure(config):
    config.addinivalue_line("markers", "xdist_group(name): tests that run in the same worker under pytest -n")


def pytest_collection_modifyitems(config, items):
    """For `pytest -n auto --dist loadgroup`: a file's tests stay in one worker, in order, as they share module fixtures
    and databases. The files that use the full scripture build (95 s) share one worker too, so it is made once."""
    for item in items:
        if not item.get_closest_marker("xdist_group"):
            full = {"full_built", "full_store"} & set(getattr(item, "fixturenames", ()))
            item.add_marker(pytest.mark.xdist_group("full_scripture_build" if full else item.nodeid.split("::")[0]))


@pytest.fixture(scope="session")
def embedding_available():
    """Skip test if the llama-server embedding endpoint is not reachable."""
    if not _is_port_open(EMBEDDING_HOST, EMBEDDING_PORT):
        pytest.skip(f"Embedding server not reachable at {EMBEDDING_HOST}:{EMBEDDING_PORT}")


# Scripture tests: fake Church API world and fetched/built scripture.db fixtures
from tests.scripture_world import world, fetched_db, built_db, full_store, full_built, weaviate_env, loaded  # noqa: E402,F401
# Hymns tests: fake Church music API and fetched/built hymns.db fixtures
from tests.hymns_world import (music_world, scripture_copy, hymns_fetched, hymns_built, hymn_tools,  # noqa: E402,F401
                               hymns_loaded, full_hymns_built)
# Teachings tests: the test world fetched, built against recorded extracts, and loaded
from tests.teachings_world import sources, teachings_built, teachings_fetched, teachings_loaded  # noqa: E402,F401
