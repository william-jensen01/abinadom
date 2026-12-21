"""get_verse's `hymns` field.

The hymns lists use the fixture hymns built against a copy of the real scripture.db. When no hymn applies,
get_verse's raw output is compared with tests/fixtures/hymns/get_verse_golden.json, recorded from main @ 59c3e9a
(before hymns) on the fixture scripture world (tests/scripture_world.py built_db)."""
import json
import shutil

import pytest

from tests.hymns_world import FIXTURE_DIR, GOLDEN_CALLS, HYMNS_COLLECTION, build, call_tools_raw, hymns_db_at
from tests.scripture_world import blob, scripture_db_at


def _hymns(result):
    assert isinstance(result, dict), f"get_verse must return JSON: {blob(result)[:200]}"
    return {(h["book"], h["number"]): h for h in result.get("hymns", [])}


# ---------------------------------------------------------------------------
# Which hymns, and which of the requested verses they link to
# ---------------------------------------------------------------------------

def test_isaiah_60_1_lists_its_hymns(hymn_tools):
    one, span, chapter, four = hymn_tools([
        ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1}),
        ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1, "verse_end": 3}),
        ("get_verse", {"book": "Isaiah", "chapter": 60}),
        ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 4}),
    ])
    # fact: hymns #1 and #265 link /scriptures/ot/isa/60?id=p1-p3, #227 links ?id=p19 (song records, live 2026-12-12)
    h = _hymns(one)
    assert set(h) == {("hymns", "1"), ("hymns", "265")}, f"Isa. 60:1 hymns: {sorted(h)}"
    assert h[("hymns", "1")]["title"] == "The Morning Breaks" and h[("hymns", "265")]["title"] == "Arise, O God, and Shine"
    assert all(x["refs"] == ["Isa. 60:1"] and not x.get("whole_chapter") for x in h.values()), blob(one["hymns"])
    h = _hymns(span)
    assert set(h) == {("hymns", "1"), ("hymns", "265")}
    assert all(x["refs"] == ["Isa. 60:1–3"] for x in h.values()), f"refs are compact ranges: {blob(span['hymns'])}"
    h = _hymns(chapter)
    assert set(h) == {("hymns", "1"), ("hymns", "265"), ("hymns", "227")}, f"Isa. 60 hymns: {sorted(h)}"
    assert h[("hymns", "227")]["refs"] == ["Isa. 60:19"] and h[("hymns", "1")]["refs"] == ["Isa. 60:1–3"], blob(chapter["hymns"])
    assert "hymns" not in four, f"no hymn links Isa. 60:4, so the field must be absent: {blob(four.get('hymns'))}"


def test_a_scripture_only_the_study_page_lists(hymn_tools):
    # fact: "About the Hymns" #1208 lists Romans 10:15; no song record of the fixture world does
    (r,) = hymn_tools([("get_verse", {"book": "Romans", "chapter": 10, "verse_start": 15})])
    assert {k: h["refs"] for k, h in _hymns(r).items()} == {("hymns-for-home-and-church", "1208"): ["Rom. 10:15"]}


def test_whole_chapter_links_are_marked(hymn_tools):
    one, six = hymn_tools([("get_verse", {"book": "Psalms", "chapter": 23, "verse_start": 1}),
                           ("get_verse", {"book": "Psalms", "chapter": 23, "verse_start": 6})])
    # fact: hymns #108 and #316 link /scriptures/ot/ps/23 (whole chapter); HFHC #1057 links ?id=p1-p3
    h = _hymns(one)
    assert set(h) == {("hymns", "108"), ("hymns", "316"), ("hymns-for-home-and-church", "1057")}, sorted(h)
    for k in (("hymns", "108"), ("hymns", "316")):
        assert h[k].get("whole_chapter") is True and h[k]["refs"] == ["Ps. 23"], blob(h[k])
    jesus = h[("hymns-for-home-and-church", "1057")]
    assert jesus["refs"] == ["Ps. 23:1"] and not jesus.get("whole_chapter"), blob(jesus)
    assert set(_hymns(six)) == {("hymns", "108"), ("hymns", "316")}, "Ps. 23:6 is covered only by the chapter links"


def test_refs_are_compact_ranges(hymn_tools):
    """refs: each linked range's overlap with the requested verses, in get_verse's reference form; a hymn with two
    separate ranges overlapping the request lists each."""
    two, part, middle, chapter = hymn_tools([
        ("get_verse", {"book": "D&C", "chapter": 76, "verse_start": 11, "verse_end": 20}),
        ("get_verse", {"book": "D&C", "chapter": 76, "verse_start": 13, "verse_end": 25}),
        ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 2}),
        ("get_verse", {"book": "Psalms", "chapter": 23}),
    ])
    # fact: the-first-article-of-faith (Children's #122a) links dc/76?id=p11-p14,p20 (song record, live 2026-12-12)
    first = ("childrens-songbook", "122a")
    assert _hymns(two)[first]["refs"] == ["D&C 76:11–14", "D&C 76:20"], blob(two.get("hymns"))
    assert _hymns(part)[first]["refs"] == ["D&C 76:13–14", "D&C 76:20"], blob(part.get("hymns"))
    assert _hymns(middle)[("hymns", "1")]["refs"] == ["Isa. 60:2"], blob(middle.get("hymns"))
    h = _hymns(chapter)          # fact: HFHC #1057 links ps/23?id=p1-p3; #108 and #316 the whole chapter
    assert h[("hymns-for-home-and-church", "1057")]["refs"] == ["Ps. 23:1–3"]
    assert not h[("hymns-for-home-and-church", "1057")].get("whole_chapter")
    assert h[("hymns", "108")]["refs"] == ["Ps. 23"] and h[("hymns", "108")].get("whole_chapter") is True


def test_parenthesised_link_counts_only_its_main_verse(hymn_tools):
    """/scriptures/nt/matt/25?id=p21(p14-p30) is Matthew 25:21, both ways."""
    main, context = hymn_tools([("get_verse", {"book": "Matthew", "chapter": 25, "verse_start": 21}),
                                ("get_verse", {"book": "Matthew", "chapter": 25, "verse_start": 14, "verse_end": 20})])
    anew = ("hymns", "217")      # fact: come-let-us-anew's only Matthew link (song record, live 2026-12-12)
    assert _hymns(main).get(anew, {}).get("refs") == ["Matt. 25:21"], blob(main.get("hymns"))
    assert anew not in _hymns(context), f"verses 14–20 are context only: {blob(context.get('hymns'))}"


def test_chapter_range_link_counts_each_chapter(hymn_tools):
    """/scriptures/ot/gen/6-8 is Genesis 6, 7 and 8, each a whole-chapter link, both ways."""
    seven, thirty, jonah, eleven = hymn_tools([
        ("get_verse", {"book": "Genesis", "chapter": 7, "verse_start": 1}),
        ("get_verse", {"book": "Genesis", "chapter": 30, "verse_start": 5}),
        ("get_verse", {"book": "Jonah", "chapter": 2, "verse_start": 1}),
        ("get_verse", {"book": "Genesis", "chapter": 11, "verse_start": 1}),
    ])
    # fact: follow-the-prophet (Children's #110) links ot/gen/6-8, ot/gen/12-50 and ot/jonah/1-3 (live 2026-12-12)
    follow = ("childrens-songbook", "110")
    for r, ref in ((seven, "Gen. 7"), (thirty, "Gen. 30"), (jonah, "Jonah 2")):
        h = _hymns(r).get(follow)
        assert h and h["refs"] == [ref] and h.get("whole_chapter") is True, f"{ref}: {blob(r.get('hymns'))}"
    assert follow not in _hymns(eleven), "Genesis 11 is in neither 6–8 nor 12–50"


def test_jst_requests_never_list_the_standard_verses_hymns(hymn_tools):
    """A hymn linking Genesis 9:8 does not link JST Genesis 9:8, a different verse."""
    standard, jst_book, jst_numbering = hymn_tools([
        ("get_verse", {"book": "Genesis", "chapter": 9, "verse_start": 8}),
        ("get_verse", {"book": "JST Genesis", "chapter": 9, "verse_start": 8}),
        ("get_verse", {"book": "Genesis", "chapter": 9, "verse_start": 8, "numbering": "jst"}),
    ])
    assert ("hymns-for-home-and-church", "1054") in _hymns(standard), "control: standard Gen. 9:8 lists its hymns"
    for r in (jst_book, jst_numbering):
        assert isinstance(r, dict) and r.get("verses"), f"control: JST Genesis 9:8 must be readable: {blob(r)[:200]}"
        assert "hymns" not in r, f"JST Genesis 9:8 must not list the hymns of Genesis 9:8: {blob(r.get('hymns'))}"


def test_one_slug_in_two_books_is_listed_per_book(hymn_tools):
    (r,) = hymn_tools([("get_verse", {"book": "Genesis", "chapter": 9, "verse_start": 8})])
    # fact: when-i-am-baptized links /scriptures/ot/gen/9?id=p8-p17; it is HFHC #1054 and Children's Songbook #103
    h = _hymns(r)
    assert set(h) == {("hymns-for-home-and-church", "1054"), ("childrens-songbook", "103")}, sorted(h)
    assert all(x["refs"] == ["Gen. 9:8"] for x in h.values())


def test_hymns_are_listed_whatever_the_flags(hymn_tools):
    plain_call, bare = hymn_tools([
        ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1}),
        ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1, "include_footnotes": False}),
    ])
    assert set(_hymns(bare)) == set(_hymns(plain_call)) == {("hymns", "1"), ("hymns", "265")}


def test_the_rest_of_get_verse_is_unchanged(hymn_tools, tmp_path):
    calls = [("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1, "verse_end": 3}),
             ("get_verse", {"book": "Psalms", "chapter": 23}),
             ("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1, "include_jst": True,
                            "include_citing_talks": True})]
    with_hymns = hymn_tools(calls)
    without = hymn_tools(calls, hymns=tmp_path / "absent" / "hymns.db")
    for c, a, b in zip(calls, with_hymns, without):
        assert "hymns" in a and "hymns" not in b, f"{c}: hymns present only with hymns.db"
        assert {k: v for k, v in a.items() if k != "hymns"} == b, f"{c}: get_verse changed beyond the hymns field"


# ---------------------------------------------------------------------------
# SQLite only
# ---------------------------------------------------------------------------

def test_get_verse_hymns_need_no_embedder_or_hymns_collection(hymn_tools, weaviate_env):
    client, _ = weaviate_env
    if client.collections.exists(HYMNS_COLLECTION):
        client.collections.delete(HYMNS_COLLECTION)
    (r,) = hymn_tools([("get_verse", {"book": "Isaiah", "chapter": 60, "verse_start": 1})],
                      env_over={"EMBEDDING_URL": "http://127.0.0.1:9"})
    assert set(_hymns(r)) == {("hymns", "1"), ("hymns", "265")}, \
        f"get_verse reads hymns.db; it must not need Weaviate's Hymns collection or the embedder: {blob(r)[:300]}"


# ---------------------------------------------------------------------------
# Byte-for-byte the same as main when no hymn applies
# ---------------------------------------------------------------------------

GOLDEN = json.loads((FIXTURE_DIR / "get_verse_golden.json").read_text())["calls"]
# The golden calls whose verses no fixture hymn links (built against the fixture scripture world: hymns link Ps. 23 and
# Gen. 9:8 there; Gen. 1 is linked only by Children's Songbook songs outside the fixture world).
UNLINKED = [g for g in GOLDEN if (g["args"]["book"], g["args"]["chapter"]) not in {("Psalms", 23), ("Genesis", 9)}]


def test_golden_covers_the_calls():
    assert [g["args"] for g in GOLDEN] == GOLDEN_CALLS


def test_get_verse_is_byte_identical_without_hymns_db(built_db, weaviate_env, tmp_path):
    _, env = weaviate_env
    with scripture_db_at(built_db), hymns_db_at(tmp_path / "absent" / "hymns.db"):
        outs = call_tools_raw(env, [("get_verse", g["args"]) for g in GOLDEN])
    for g, out in zip(GOLDEN, outs):
        assert out == g["output"], f"get_verse{g['args']} changed with no hymns data:\nwas {g['output'][:300]}\nnow {out[:300]}"


@pytest.fixture(scope="module")
def hymns_on_fixture_scripture(tmp_path_factory, hymns_fetched, built_db):
    """The fixture hymns built against the fixture scripture world (links outside its chapters are unresolved)."""
    db = tmp_path_factory.mktemp("hymns-on-built") / "hymns.db"
    shutil.copy(hymns_fetched, db)
    code, out = build(db, built_db)
    assert code == 0, f"build_hymns.py against the fixture scripture world failed ({code}):\n{out[-2000:]}"
    return db


def test_get_verse_is_byte_identical_when_no_hymn_links_the_verses(built_db, weaviate_env, hymns_on_fixture_scripture):
    _, env = weaviate_env
    with scripture_db_at(built_db), hymns_db_at(hymns_on_fixture_scripture):
        outs = call_tools_raw(env, [("get_verse", g["args"]) for g in UNLINKED]
                              + [("get_verse", {"book": "Psalms", "chapter": 23, "verse_start": 1})])
    for g, out in zip(UNLINKED, outs):
        assert out == g["output"], f"get_verse{g['args']} changed though no hymn links it:\nwas {g['output'][:300]}\nnow {out[:300]}"
    control = json.loads(outs[-1])
    assert {(h["book"], h["number"]) for h in control.get("hymns", [])} >= {("hymns", "108"), ("hymns", "316")}, \
        f"control: with hymns.db present, Ps. 23:1 must list its hymns (else this test proves nothing): {outs[-1][:300]}"
