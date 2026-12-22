"""search(group_by_talk=True) on the embedded Weaviate. Each paragraph's vector is set by hand, so what the words match
and what the meaning matches are known apart."""
import math

import pytest

from tests.scripture_world import DIM, call_tools, fake_vector, free_port

# talk 1317 (1964), the quote of issue #60
QUOTE = "While this story is only a fantasy, it contains the germ of a great possibility."
# its words, too few for the quote lookup: only the ranking itself can find the talk
WORDS = "a story only a fantasy"
QUOTED_TALK = 1317
CROWDING_TALK = 1      # its four paragraphs are the four closest to the query in meaning
OTHER_TALKS = range(2, 9)


def _at(cosine: float) -> list[float]:
    """A unit vector at this cosine to the query's (server.py embeds a query as "search_query: <query>")."""
    q = fake_vector(f"search_query: {WORDS}")
    axis = min(range(DIM), key=lambda i: abs(q[i]))
    rest = [(i == axis) - q[axis] * x for i, x in enumerate(q)]
    norm = math.sqrt(sum(x * x for x in rest))
    return [cosine * a + math.sqrt(1 - cosine ** 2) * b / norm for a, b in zip(q, rest)]


@pytest.fixture(scope="module")
def grouped(weaviate_env):
    """Returns search(**args) -> result. By meaning the talks rank 1, 2, ... 8, then 1317; only 1317 has the quote, the
    others share its word "story"."""
    from config.pipeline_config import WEAVIATE_COLLECTION_NAMES
    from loaders.weaviate_loader import WeaviateLoader

    client, env = weaviate_env
    WeaviateLoader(client=client, embed_fn=lambda texts: [fake_vector(t) for t in texts])      # adds the properties
    col = client.collections.use(WEAVIATE_COLLECTION_NAMES["paragraphs"])
    rows = [(CROWDING_TALK, f"Passage {n} of the story.", 0.98 - n / 100) for n in range(4)]
    rows += [(talk, f"Story {talk}.", 0.92 - talk / 100) for talk in OTHER_TALKS]
    rows += [(QUOTED_TALK, f"We read of a man who found a lamp. {QUOTE}", 0.80), (99, "Unrelated.", -0.9)]
    ids = [col.data.insert({"talk_id": talk, "text": text, "conference_year": 1964 if talk == QUOTED_TALK else 2000 + talk},
                           vector={"default": _at(cosine)}) for talk, text, cosine in rows]

    def search(unreachable_embedder=False, **args):
        e = {**env, "EMBEDDING_URL": f"http://127.0.0.1:{free_port()}"} if unreachable_embedder else env
        # year_from leaves out weaviate_env's own seed paragraph, which has no talk
        return call_tools(e, [("search", {"query": WORDS, "group_by_talk": True, "year_from": 1964, **args})])[0]

    yield search
    for i in ids:
        col.data.delete_by_id(i)


def _talks(result) -> list[int]:
    assert isinstance(result, dict), result
    return [int(g["talk_id"].removeprefix("talk_")) for g in result["groups"]]


@pytest.mark.parametrize("args,mode,score_type", [
    ({}, "hybrid_grouped", "hybrid_fusion"),
    ({"alpha": 0.0}, "keyword_grouped", "bm25"),
    ({"unreachable_embedder": True}, "keyword_only_embedding_unavailable_grouped", "bm25"),
])
def test_the_talk_holding_the_words_comes_first(grouped, args, mode, score_type):
    result = grouped(**args)
    assert _talks(result)[0] == QUOTED_TALK
    best = result["groups"][0]["paragraphs"][0]
    assert QUOTE in best["snippet"]
    assert (result["search_mode"], best["score_type"]) == (mode, score_type)


@pytest.mark.parametrize("unreachable_embedder", [False, True])
def test_a_quote_puts_its_talk_first_and_shows_the_passage_once(grouped, unreachable_embedder):
    first, *rest = (grouped(query=QUOTE, limit=4, offset=offset, unreachable_embedder=unreachable_embedder)
                    for offset in (0, 4, 8))
    assert [(p["score_type"], QUOTE in p["snippet"]) for p in first["groups"][0]["paragraphs"]] == [("quote_match", True)]
    talks = _talks(first) + [t for page in rest if isinstance(page, dict) for t in _talks(page)]
    assert talks[0] == QUOTED_TALK and len(talks) == len(set(talks)) >= 9


def test_alpha_1_ranks_talks_by_meaning_and_one_talk_does_not_crowd_out_the_rest(grouped):
    result = grouped(alpha=1.0, limit=3, results_per_talk=2)
    assert _talks(result) == [1, 2, 3]
    assert [p["snippet"] for p in result["groups"][0]["paragraphs"]] == ["Passage 0 of the story.", "Passage 1 of the story."]
    assert result["search_mode"] == "vector_grouped"


def test_pages_continue_the_ranking_and_has_more_ends_with_the_talks(grouped):
    pages = [grouped(alpha=1.0, limit=4, offset=offset) for offset in (0, 4, 8)]
    assert [_talks(p) for p in pages] == [[1, 2, 3, 4], [5, 6, 7, 8], [QUOTED_TALK, 99]]
    assert [p["has_more"] for p in pages] == [True, True, False]


@pytest.mark.parametrize("alpha", [0.0, 0.7, 1.0])
def test_filters_apply_and_total_counts_the_paragraphs_they_keep(grouped, alpha):
    result = grouped(alpha=alpha, year_from=2001, year_to=2003)
    assert sorted(_talks(result)) == [1, 2, 3]
    assert result["total"] == 6     # talk 1 has four paragraphs, talks 2 and 3 one each
