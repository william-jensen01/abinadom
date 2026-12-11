"""
Integration tests for loaders/weaviate_loader.py.

Requires Weaviate running at localhost:8080 (HTTP) and localhost:50051 (gRPC).
Tests auto-skip when Docker is not running (D-08).
"""
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

import os
import pytest

_WEAVIATE_HOST = os.environ.get("BENCHMARK_WEAVIATE_HOST", "10.0.0.231")
_WEAVIATE_PORT = int(os.environ.get("BENCHMARK_WEAVIATE_PORT", "8051"))


class TestWeaviateLoader:
    def setup_method(self, method):
        self.loader = None

    def teardown_method(self, method):
        if self.loader is not None:
            self.loader.close()

    def test_round_trip_paragraph(self, weaviate_available, talk_bundle):
        """Insert a talk bundle then near-vector query Paragraph class; expect the inserted object."""
        from loaders.weaviate_loader import WeaviateLoader
        from weaviate.classes.query import MetadataQuery

        def _mock_embed(texts: list[str]) -> list[list[float]]:
            return [[0.1] * 768 for _ in texts]

        self.loader = WeaviateLoader(_WEAVIATE_HOST, _WEAVIATE_PORT, embed_fn=_mock_embed, batch_size=10)
        self.loader.load(talk_bundle)

        col = self.loader._client.collections.use("Paragraph")
        results = col.query.near_vector(
            near_vector=[0.1] * 768,
            limit=1,
            return_metadata=MetadataQuery(distance=True),
        )
        assert len(results.objects) >= 1
        props = results.objects[0].properties
        assert props.get("talk_id") == 9999


# --- Schema (no Weaviate needed) ---------------------------------------------

from types import SimpleNamespace
from unittest.mock import MagicMock


def _client(existing: dict[str, list[str]]):
    """Fake client: `existing` maps collection name -> its property names."""
    client = MagicMock()
    client.collections.exists.side_effect = lambda name: name in existing
    cols: dict = {}

    def use(name):
        col = cols.setdefault(name, MagicMock())
        col.config.get.return_value = SimpleNamespace(
            properties=[SimpleNamespace(name=n) for n in existing.get(name, [])]
        )
        return col

    client.collections.use.side_effect = use
    return client, cols


def _props(loader_props):
    return {p.name: p for p in loader_props}


class TestWeaviateSchema:
    def test_new_talk_properties_have_contract_index_settings(self):
        from loaders.weaviate_loader import WeaviateLoader
        from weaviate.classes.config import DataType, Tokenization

        client, _ = _client({})
        loader = WeaviateLoader(client=client, embed_fn=lambda t: [[0.0]] * len(t))
        talk = _props(loader._talk_properties())
        for flag in ("title_generated", "preview_generated", "kicker_generated", "topics_generated"):
            assert talk[flag].dataType == DataType.BOOL
        ct = talk["content_type"]
        assert (ct.dataType, ct.tokenization, ct.indexFilterable, ct.indexSearchable) == (
            DataType.TEXT, Tokenization.FIELD, True, False)
        for name in ("likely_questions", "stories", "search_terms"):
            assert talk[name].dataType == DataType.TEXT_ARRAY
            assert talk[name].indexSearchable is not False
        sp = talk["story_paragraphs"]
        assert (sp.dataType, sp.indexFilterable) == (DataType.INT_ARRAY, False)
        for name in ("church_title", "church_preview", "church_kicker", "generated_title", "generated_preview",
                     "generated_kicker"):
            assert (talk[name].dataType, talk[name].indexFilterable, talk[name].indexSearchable) == (
                DataType.TEXT, False, False)
        for name in ("church_topics", "generated_topics"):
            assert (talk[name].dataType, talk[name].indexFilterable, talk[name].indexSearchable) == (
                DataType.TEXT_ARRAY, False, False)
        para = _props(loader._paragraph_properties())
        assert para["title_generated"].dataType == DataType.BOOL
        assert para["stories"].dataType == DataType.TEXT_ARRAY
        assert para["likely_questions"].dataType == DataType.TEXT_ARRAY

    def test_fresh_collections_are_created_with_all_properties(self):
        from loaders.weaviate_loader import WeaviateLoader

        client, _ = _client({})
        WeaviateLoader(client=client, embed_fn=lambda t: [[0.0]] * len(t))
        created = {c.kwargs["name"]: c.kwargs["properties"] for c in client.collections.create.call_args_list}
        assert "content_type" in {p.name for p in created["ConferenceTalks"]}

    def test_existing_collection_gets_missing_properties_only(self):
        from loaders.weaviate_loader import WeaviateLoader
        from config.pipeline_config import WEAVIATE_COLLECTION_NAMES

        probe, _ = _client({})
        full = WeaviateLoader(client=probe, embed_fn=lambda t: [[0.0]] * len(t))
        props = {
            "talks": [p.name for p in full._talk_properties()],
            "paragraphs": [p.name for p in full._paragraph_properties()],
            "citations": [p.name for p in full._citation_properties()],
            "footnotes": [p.name for p in full._footnote_properties()],
        }
        new_talk = {"content_type", "stories", "church_title"}
        existing = {WEAVIATE_COLLECTION_NAMES[k]: [n for n in v if not (k == "talks" and n in new_talk)]
                    for k, v in props.items()}
        client, cols = _client(existing)
        WeaviateLoader(client=client, embed_fn=lambda t: [[0.0]] * len(t))
        client.collections.create.assert_not_called()
        added = [c.args[0].name for c in cols["ConferenceTalks"].config.add_property.call_args_list]
        assert sorted(added) == sorted(new_talk)
        cols["ConferenceTalkParagraphs"].config.add_property.assert_not_called()
