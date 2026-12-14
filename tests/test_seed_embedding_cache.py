"""scripts/seed_embedding_cache.py: every collection's stored vectors are filed under the text they were made from."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from config.embedding import CachedEmbedder, LlamaCppEmbedder
from scripts import seed_embedding_cache as seed_script


def _client(collections):
    client = MagicMock()
    client.collections.exists.side_effect = lambda name: name in collections
    client.collections.use.side_effect = lambda name: SimpleNamespace(
        iterator=lambda include_vector, return_properties: [
            SimpleNamespace(properties=props, vector={"default": vec}) for props, vec in collections[name]
        ])
    return client


def test_seeds_every_collection_present_and_skips_the_rest(tmp_path):
    cache = CachedEmbedder(LlamaCppEmbedder("http://x:1"), str(tmp_path / "c.db"), model_id="m")
    client = _client({
        "ConferenceTalkParagraphs": [({"text": "Para one."}, [1.0, 0.0]), ({"text": None}, [9.0, 9.0])],
        "ScriptureVerses": [({"context_window": "Alma 32:21\nfaith"}, [0.0, 1.0])],
        "Hymns": [({"title": "T", "lyrics": "L", "topics": ["Joy"]}, [0.5, 0.5])],
    })
    counts = seed_script.seed(client, cache)
    assert counts == {"paragraphs": 1, "verses": 1, "hymns": 1}
    cache.inner = None  # any embedding attempt now fails: every vector must come from the cache
    assert cache(["Para one.", "Alma 32:21\nfaith", "T\n\nL\n\nTopics: Joy"]) == [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]]


def test_every_collection_has_properties_to_rebuild_from():
    assert set(seed_script.COLLECTIONS) == set(seed_script.PROPERTIES)
