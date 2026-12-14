"""
Unit tests for config/embedding.py (llama-server embedding client).

All HTTP is mocked except test_embed_live, which hits the real embedding
server and auto-skips when it is unreachable.
"""
from unittest.mock import MagicMock

import pytest
import requests

from config.embedding import (
    LlamaCppEmbedder,
    get_embedding_function,
    resolve_embedding_url,
)
from tests.conftest import EMBEDDING_URL


def _response(indices_and_vectors):
    resp = MagicMock()
    resp.json.return_value = {
        "data": [{"index": i, "embedding": vec} for i, vec in indices_and_vectors]
    }
    resp.raise_for_status.return_value = None
    return resp


def _embedder(task="document", batch_size=64, responses=None):
    ef = LlamaCppEmbedder("http://x:1", task=task, batch_size=batch_size, concurrency=1)
    ef._session = MagicMock()
    if responses is not None:
        ef._session.post.side_effect = responses
    return ef


def _posted_inputs(ef):
    return [c.kwargs["json"]["input"] for c in ef._session.post.call_args_list]


def test_document_task_prefixes_input():
    ef = _embedder(responses=[_response([(0, [0.1]), (1, [0.2])])])
    out = ef(["a", "b"])
    assert out == [[0.1], [0.2]]
    assert ef._session.post.call_count == 1
    args, kwargs = ef._session.post.call_args
    assert args[0].endswith("/v1/embeddings")
    assert kwargs["json"]["input"] == ["search_document: a", "search_document: b"]


def test_query_task_prefixes_input():
    ef = _embedder(task="query", responses=[_response([(0, [0.3])])])
    ef(["q"])
    assert _posted_inputs(ef) == [["search_query: q"]]


def test_results_reordered_by_index():
    ef = _embedder(responses=[_response([(1, [2.0]), (0, [1.0])])])
    assert ef(["a", "b"]) == [[1.0], [2.0]]


def test_sub_batching():
    responses = [
        _response([(0, [1.0]), (1, [2.0])]),
        _response([(0, [3.0]), (1, [4.0])]),
        _response([(0, [5.0])]),
    ]
    ef = _embedder(batch_size=2, responses=responses)
    out = ef(["t1", "t2", "t3", "t4", "t5"])
    assert [len(i) for i in _posted_inputs(ef)] == [2, 2, 1]
    assert out == [[1.0], [2.0], [3.0], [4.0], [5.0]]


def test_empty_input_makes_no_request():
    ef = _embedder()
    assert ef([]) == []
    ef._session.post.assert_not_called()


def test_http_error_propagates():
    resp = MagicMock()
    resp.raise_for_status.side_effect = requests.HTTPError("500")
    ef = _embedder(responses=[resp])
    with pytest.raises(requests.HTTPError):
        ef(["a"])


def test_count_mismatch_raises():
    ef = _embedder(responses=[_response([(0, [1.0])])])
    with pytest.raises(ValueError):
        ef(["a", "b"])


def test_unknown_task_rejected():
    with pytest.raises(ValueError):
        LlamaCppEmbedder("http://x", task="bogus")


def test_resolve_embedding_url_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_URL", "http://h:9")
    assert resolve_embedding_url() == "http://h:9"
    monkeypatch.delenv("EMBEDDING_URL", raising=False)
    assert resolve_embedding_url() == "http://localhost:8080"


def test_get_embedding_function_trailing_slash():
    ef = get_embedding_function(url="http://h:9/", task="query")
    assert ef.base_url == "http://h:9"
    assert ef.prefix == "search_query: "


def test_embed_live(embedding_available):
    vectors = get_embedding_function(url=EMBEDDING_URL)(["hello"])
    assert len(vectors) == 1
    assert len(vectors[0]) == 768


# =============================================================================
# Concurrency and the embedding cache
# =============================================================================

import threading
import time
from array import array

from config.embedding import CachedEmbedder, resolve_embedding_cache_path


def _echo_embedder(concurrency=4, batch_size=2, delay=0.0):
    """An embedder whose server answers each input with [len(text)], tracking requests in flight."""
    ef = LlamaCppEmbedder("http://x:1", batch_size=batch_size, concurrency=concurrency)
    state = {"now": 0, "peak": 0, "calls": 0}
    lock = threading.Lock()

    def post(url, json, timeout):
        with lock:
            state["now"] += 1
            state["calls"] += 1
            state["peak"] = max(state["peak"], state["now"])
        time.sleep(delay)
        with lock:
            state["now"] -= 1
        return _response([(i, [float(len(t))]) for i, t in enumerate(json["input"])])

    ef._session = MagicMock()
    ef._session.post.side_effect = post
    return ef, state


def test_chunks_of_one_call_go_out_concurrently_in_order():
    ef, state = _echo_embedder(concurrency=4, batch_size=2, delay=0.05)
    texts = [str(i) * (i + 1) for i in range(16)]
    out = ef(texts)
    prefix = len("search_document: ")
    assert out == [[float(prefix + len(t))] for t in texts]
    assert state["calls"] == 8
    assert state["peak"] > 1


def test_concurrency_caps_requests_across_threads():
    ef, state = _echo_embedder(concurrency=3, batch_size=1, delay=0.02)
    threads = [threading.Thread(target=ef, args=([f"t{i}", f"u{i}"],)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert state["calls"] == 20
    assert state["peak"] <= 3


def _cached(tmp_path, inner=None, model_id="m1"):
    inner = inner or _echo_embedder()[0]
    return CachedEmbedder(inner, str(tmp_path / "cache.db"), model_id=model_id)


def test_cache_embeds_each_text_once(tmp_path):
    inner, state = _echo_embedder()
    ef = _cached(tmp_path, inner)
    first = ef(["a", "bb", "a"])
    assert state["calls"] == 1 and _posted_inputs(inner) == [["search_document: a", "search_document: bb"]]
    assert (ef.hits, ef.misses) == (1, 2)
    assert ef(["bb", "a"]) == [first[1], first[0]]
    assert state["calls"] == 1
    assert (ef.hits, ef.misses) == (3, 2)


def test_cache_persists_and_is_keyed_by_model(tmp_path):
    inner, state = _echo_embedder()
    _cached(tmp_path, inner, "m1")(["a"])
    _cached(tmp_path, inner, "m1")(["a"])
    assert state["calls"] == 1
    _cached(tmp_path, inner, "m2")(["a"])
    assert state["calls"] == 2


def test_cache_is_keyed_by_task_prefix(tmp_path):
    ef = _cached(tmp_path)
    query = CachedEmbedder(LlamaCppEmbedder("http://x:1", task="query"), str(tmp_path / "cache.db"), model_id="m1")
    assert ef.key("a") != query.key("a")


def test_fresh_and_cached_vectors_are_the_same_float32(tmp_path):
    inner = _embedder(responses=[_response([(0, [0.1, 1 / 3])])])
    ef = _cached(tmp_path, inner)
    fresh = ef(["a"])
    assert fresh == [array("f", [0.1, 1 / 3]).tolist()]
    assert ef(["a"]) == fresh


def test_cache_misses_go_to_the_server_concurrently(tmp_path):
    inner, state = _echo_embedder(concurrency=4, batch_size=1, delay=0.02)
    ef = _cached(tmp_path, inner)
    threads = [threading.Thread(target=ef, args=([f"t{i}"],)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert state["peak"] > 1
    assert ef.misses == 8


def test_cache_path_from_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_CACHE", "/x/y.db")
    assert resolve_embedding_cache_path() == "/x/y.db"
    for off in ("off", "0", "", "none"):
        monkeypatch.setenv("EMBEDDING_CACHE", off)
        assert resolve_embedding_cache_path() is None
    monkeypatch.delenv("EMBEDDING_CACHE")
    assert resolve_embedding_cache_path().endswith("embedding_cache.db")


def test_get_embedding_function_wraps_in_cache(tmp_path):
    ef = get_embedding_function(url="http://x:1", cache_path=str(tmp_path / "c.db"))
    assert isinstance(ef, CachedEmbedder) and isinstance(ef.inner, LlamaCppEmbedder)
    assert isinstance(get_embedding_function(url="http://x:1", cache_path=None), LlamaCppEmbedder)


def test_document_embedders_cache_by_default_and_queries_never(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDING_CACHE", str(tmp_path / "default.db"))
    ef = get_embedding_function(url="http://x:1")
    assert isinstance(ef, CachedEmbedder) and ef.path == str(tmp_path / "default.db")
    assert isinstance(get_embedding_function(url="http://x:1", task="query"), LlamaCppEmbedder)
    monkeypatch.setenv("EMBEDDING_CACHE", "off")
    assert isinstance(get_embedding_function(url="http://x:1"), LlamaCppEmbedder)


def test_model_id_comes_from_server():
    ef = LlamaCppEmbedder("http://x:1")
    ef._session = MagicMock()
    ef._session.get.return_value.json.return_value = {"data": [{"id": "/models/nomic.Q8_0.gguf"}]}
    assert ef.model_id() == "/models/nomic.Q8_0.gguf"
    ef._session.get.side_effect = requests.ConnectionError()
    assert ef.model_id() == "nomic-embed-text"


def test_cache_lookup_reads_what_the_embedder_stored(tmp_path):
    ef = _cached(tmp_path)
    vec = ef(["a"])[0]
    lookup = ef.lookup()
    blobs = lookup(["a", "b", "a"])
    assert blobs[1] is None and blobs[0] == blobs[2]
    assert array("f", blobs[0]).tolist() == vec
