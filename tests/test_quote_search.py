"""search() on paragraphs finds a quote by its words (issue #59), through the MCP server on an embedded Weaviate with a
fake embedder. tests/fixtures/talks/paragraphs.json holds real conference paragraphs: the two that the issue quotes and
the ones that live search ranked beside them."""
import json
from pathlib import Path

import pytest

from tests.scripture_world import call_tools, fake_vector, free_port

PARAGRAPHS = json.loads((Path(__file__).parent / "fixtures" / "talks" / "paragraphs.json").read_text())

BARNS = "Are there old dilapidated barns and outbuildings, or are the properties neatly maintained and fenced?"


@pytest.fixture(scope="module")
def env(weaviate_env):
    client, env = weaviate_env
    col = client.collections.use("ConferenceTalkParagraphs")
    ids = [col.data.insert(p, vector=fake_vector(p["text"])) for p in PARAGRAPHS]
    yield env
    for i in ids:
        col.data.delete_by_id(i)


def _search(env, *calls):
    return [r["results"] for r in call_tools(env, [("search", {"collection": "paragraphs", **c}) for c in calls])]


@pytest.mark.parametrize("embedder", ["up", "down"])
@pytest.mark.parametrize("quote, talk, wording", [
    (BARNS, "talk_3456", BARNS),
    # words changed, dropped and swapped
    ("Are there any old dilapidated barns or outbuildings, or are properties maintained neatly and fenced?",
     "talk_3456", BARNS),
    ("Though this story is just a fantasy, it contains the start of a great possibility.", "talk_1317",
     "While this story is only a fantasy, it contains the germ of a great possibility."),
])
def test_quote_ranks_first(env, quote, talk, wording, embedder):
    if embedder == "down":
        env = {**env, "EMBEDDING_URL": f"http://127.0.0.1:{free_port()}"}
    (r,) = _search(env, {"query": quote})
    assert r[0]["talk_id"] == talk and wording in r[0]["snippet"], [(x["talk_id"], x["snippet"][:60]) for x in r]
    assert r[0]["score_type"] == "quote_match"


def test_paging_past_a_quote_neither_repeats_nor_skips(env):
    whole, *pages = _search(env, {"query": BARNS, "limit": 12},
                            *({"query": BARNS, "limit": 3, "offset": o} for o in (0, 3, 6, 9)))
    assert [x["snippet"] for page in pages for x in page] == [x["snippet"] for x in whole]
    assert len({x["snippet"] for x in whole}) == 12


def test_quote_outside_the_filters_stays_out(env):
    (r,) = _search(env, {"query": BARNS, "year_from": 1981, "limit": 20})
    assert r and all(x["conference_year"] >= 1981 for x in r)


@pytest.mark.parametrize("ask", [
    {"query": "Why do some people keep their homes and yards neat and others not?"},       # a question, not a quote
    {"query": BARNS, "query_properties": ["likely_questions"]},                            # another field was named
    {"query": BARNS, "alpha": 1.0},                                                        # by meaning alone
])
def test_other_searches_keep_their_ranking(env, ask):
    (r,) = _search(env, ask)
    assert r and "quote_match" not in {x["score_type"] for x in r}
