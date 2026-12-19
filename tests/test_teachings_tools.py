"""What someone asking the server about the Teachings gets: search_teachings, get_teachings_chapter and get_verse's
teachings, called as MCP tools of server.py on the loaded test world (tests/teachings_world.py).

The deterministic scenarios (scenarios/teachings.toml) run here too: what a scenario expects of a page is not written
again below. Keyword queries (alpha 0) rank by the words alone; the fake embedder only knows shared words, so how well
real vectors rank is for the scenarios against a real load.
"""
import json
import sqlite3

import pytest
from weaviate.util import generate_uuid5

import scripts.scenarios as scn
from tests.hymns_world import call_tools_raw
from tests.scripture_world import DIM, EmbedHandler, call_tools, scripture_db_at
from tests.teachings_world import FIELDING_SMITH, FIXTURE_DIR, NELSON, TAYLOR, copy_db, teachings_db_at

SITE = "https://www.churchofjesuschrist.org/study"
BENSON = "teachings-of-presidents-of-the-church-ezra-taft-benson"

# scenarios about pages, totals or conference talks the test world does not have; they run on a full load
NOT_IN_TEST_WORLD = {"teachings.chapter.contents_taylor", "teachings.get_talk.source_6801",
                     "teachings.search.filter_section_invitations", "teachings.get_verse.philip_2_15",
                     "teachings.get_verse.mosiah_3_7", "teachings.get_verse.capped_dc_121_45"}


def ask(env, *calls) -> list:
    """The results of (tool, args) calls."""
    return call_tools(env, list(calls))


def search(env, *queries) -> list:
    """search_teachings results, by keyword unless a query says otherwise."""
    return ask(env, *(("search_teachings", {"alpha": 0.0, **q}) for q in queries))


def verse(book, chapter, start, end=None) -> tuple:
    return "get_verse", {"book": book, "chapter": chapter, "verse_start": start, **({"verse_end": end} if end else {})}


def test_scenarios_hold_on_the_test_world(teachings_loaded):
    scenarios = [s for s in scn.load_scenarios([scn.SCENARIO_DIR / "teachings.toml"])
                 if "measure" not in s and s["id"] not in NOT_IN_TEST_WORLD]
    assert len(scenarios) >= 14
    outs = call_tools_raw(teachings_loaded, [(s["tool"], s["args"]) for s in scenarios])
    failed = {s["id"]: f for s, o in zip(scenarios, outs) if (f := scn.run_checks(s, scn.Result.from_text(o)))}
    assert not failed, json.dumps(failed, indent=1, ensure_ascii=False)[:3000]


# ---------------------------------------------------------------------------
# search_teachings
# ---------------------------------------------------------------------------

def test_a_result_says_where_it_is_from(teachings_loaded):
    [r] = search(teachings_loaded, {"query": "this priesthood presides over all presidents, all bishops", "limit": 1})
    [found] = r["results"]
    assert found.pop("relevance") > 0 and found.pop("score_type") == "bm25"
    assert found.pop("text").startswith("It is thus evident that this priesthood presides over all presidents")
    assert found == {
        "president": "John Taylor", "book": TAYLOR, "book_title": "Teachings of Presidents of the Church: John Taylor",
        "page": "chapter-14", "kind": "chapter", "chapter": 14,
        "title": "The Responsibilities and Order of the Priesthood", "section": "Teachings of John Taylor",
        "subsection": "There are two priesthoods, namely the Melchizedek and Aaronic.", "para": 10,
        "link": f"{SITE}/manual/{TAYLOR}/chapter-14?lang=eng#p9"}


def test_words_of_a_heading_or_title_find_its_paragraphs(teachings_loaded):
    """“uplift” is in one subsection's heading, “historical summary” in one page's title; no paragraph has them."""
    by_heading, by_title = search(teachings_loaded, {"query": "uplift"}, {"query": "historical summary", "limit": 3})
    assert by_heading["results"] and all("uplift" in r["subsection"] for r in by_heading["results"])
    assert by_title["results"] and {r["title"] for r in by_title["results"]} == {"Historical Summary"}


def test_each_filter_keeps_only_its_paragraphs(teachings_loaded):
    book, surname, section, older, chapter, kind, both = search(
        teachings_loaded, {"query": "God", "book": "Russell M. Nelson"}, {"query": "God", "book": "Taylor"},
        {"query": "priesthood", "section": "study", "limit": 20}, {"query": "priesthood", "section": "study",
                                                                   "book": "Joseph Smith"},
        {"query": "priesthood", "chapter": 14, "limit": 20},
        {"query": "he", "kind": "life-and-ministry", "limit": 20}, {"query": "God", "book": "Taylor", "chapter": 5})

    def values(r, key):
        return {x.get(key) for x in r["results"]}
    assert values(book, "book") == {NELSON} and values(surname, "book") == {TAYLOR}
    # its heading is not the same in every book
    assert all(r["section"].startswith("Suggestions for Study") for r in section["results"])
    assert values(older, "section") == {"Suggestions for Study and Teaching"}
    # 33 paragraphs in John Taylor's chapter 14, 39 in Brigham Young's
    assert values(chapter, "chapter") == {14} and chapter["total"] == 72
    assert (values(both, "book"), values(both, "chapter")) == ({TAYLOR}, {5})
    # 41 paragraphs on John Taylor's life and ministry page, 41 on Harold B. Lee's, which is only called his ministry
    assert kind["total"] == 82 and "the-ministry-of-harold-b-lee" in values(kind, "page")


def test_a_filter_it_does_not_know_lists_those_it_does(teachings_loaded):
    book, smith, kind, empty = search(
        teachings_loaded, {"query": "peace", "book": "Nobody"}, {"query": "peace", "book": "Smith"},
        {"query": "peace", "kind": "index"}, {"query": " "})
    assert "Unknown Teachings book 'Nobody'" in book and "Russell M. Nelson" in book
    assert "Unknown Teachings book 'Smith'" in smith, "three presidents are named Smith: never a guess"
    assert "Unknown kind 'index'" in kind and "life-and-ministry" in kind
    assert "Give a query" in empty


def test_the_number_of_results_is_what_was_asked(teachings_loaded):
    """Nelson's Invitations repeat paragraphs of the chapter word for word: shown once, and not at another's expense.
    The limit is at most 20."""
    repeated = "Your Heavenly Father has known you for a very long time"
    two, capped = search(teachings_loaded, {"query": repeated, "limit": 2}, {"query": "God", "limit": 50})
    assert len(two["results"]) == 2 and len({r["text"] for r in two["results"]}) == 2
    assert two["results"][0]["text"].startswith(repeated) and len(two["results"][0]["also_in"]) == 1
    assert "the same paragraph" in two["also_in_note"] and "get_talk" in two["source_talk_note"]
    assert len(capped["results"]) == 20


def test_merged_repeats_show_the_best_copy():
    """The copy with a source talk, else the Teachings section's, at the best copy's rank and score. On made-up results:
    the real copies of a paragraph score almost alike."""
    from tools.teachings_tools import merge_repeats

    def found(section, para, text, score, talk=None):
        return dict(president="Russell M. Nelson", book="b", book_title="t", page="p", kind="chapter", title="c",
                    section=section.title(), section_key=section, para=para, text=text, link=f"l#{para}",
                    source_talk_id=talk, source_talk_title="T", source_talk_date="2020-04-04",
                    source_talk_speaker="Russell M. Nelson"), (score, "bm25")
    rows = merge_repeats([found("invitations", 62, "Same words.", 0.9), found("teachings", 7, "Other.", 0.8),
                          found("teachings", 26, "Same  words.", 0.7, talk=8568), found("study", 70, "Third.", 0.6)], 2)
    assert [(r["para"], r["relevance"]) for r in rows] == [(26, 0.9), (7, 0.8)]
    assert rows[0]["also_in"] == [{"section": "Invitations", "para": 62, "link": "l#62"}] and "also_in" not in rows[1]
    rows = merge_repeats([found("invitations", 62, "Same.", 0.9), found("teachings", 26, "Same.", 0.7)], 10)
    assert [r["para"] for r in rows] == [26]


def test_the_ways_to_search(teachings_loaded):
    """By words and meaning (the default), by meaning alone, and by words when the embedding server is down."""
    query = "how should we treat those who disagree with us"
    EmbedHandler.texts = []
    try:
        hybrid, vector = search(teachings_loaded, {"query": query, "alpha": None}, {"query": query, "alpha": 1.0})
        assert EmbedHandler.texts.count(f"search_query: {query}") == 2, "marked as a question for the model"
        EmbedHandler.fail_after = EmbedHandler.calls
        [down] = search(teachings_loaded, {"query": "wars and rumors of wars", "alpha": None, "limit": 1})
    finally:
        EmbedHandler.texts = EmbedHandler.fail_after = None
    assert hybrid["search_mode"] == "hybrid" and hybrid["results"]
    assert vector["search_mode"] == "vector" and vector["results"]
    assert down["search_mode"] == "keyword_only_embedding_unavailable" and down["results"][0]["para"] == 10


# ---------------------------------------------------------------------------
# get_teachings_chapter
# ---------------------------------------------------------------------------

def test_the_books_a_books_contents_and_a_page(teachings_loaded):
    books, contents, by_number, by_title, intro = ask(
        teachings_loaded, ("get_teachings_chapter", {}), ("get_teachings_chapter", {"book": "Taylor"}),
        ("get_teachings_chapter", {"book": "John Taylor", "chapter": 14}),
        ("get_teachings_chapter", {"book": TAYLOR, "page": "The Responsibilities and Order of the Priesthood"}),
        ("get_teachings_chapter", {"book": "john-taylor", "page": "introduction"}))
    assert books["books"][2] == {
        "book": TAYLOR, "president": "John Taylor", "title": "Teachings of Presidents of the Church: John Taylor",
        "link": f"{SITE}/manual/{TAYLOR}?lang=eng", "chapters": 2, "pages": 6}
    # their title pages carry the series' name another way
    assert books["books"][15]["title"] == "Teachings of Presidents of the Church: Thomas S. Monson"
    assert [(p["page"], p["kind"], p.get("chapter")) for p in contents["pages"]] == [
        ("title-page", "title-page", None), ("introduction", "introduction", None),
        ("the-life-and-ministry-of-john-taylor", "life-and-ministry", None), ("chapter-5", "chapter", 5),
        ("chapter-14", "chapter", 14), ("list-of-paintings", "list-of-visuals", None)], "in the book's order"
    assert by_number == by_title
    assert by_number["link"] == f"{SITE}/manual/{TAYLOR}/chapter-14?lang=eng"
    assert (by_number["previous"]["page"], by_number["next"]["page"]) == ("chapter-5", "list-of-paintings")
    assert intro["kind"] == "introduction" and "previous" in intro


def test_a_chapter_reads_as_on_the_page(teachings_loaded):
    [taylor, nelson] = ask(teachings_loaded, ("get_teachings_chapter", {"book": "Taylor", "chapter": 14}),
                           ("get_teachings_chapter", {"book": "Nelson", "chapter": 1}))

    def read(page):
        """{¶: (its headings, block)}, the headings as the last block that names them leaves them."""
        here, out = {}, {}
        for b in page["blocks"]:
            here |= {k: b[k] for k in ("section", "subsection", "minor_heading") if k in b}
            if "para" in b:
                out[b["para"]] = (here.get("section"), here.get("subsection"), here.get("minor_heading")), b
        return out
    ch14, ch1 = read(taylor), read(nelson)
    assert list(ch14) == list(range(1, 34))
    assert ch14[1][0] == (None, None, None) and ch14[1][1]["element"] == "p.intro"
    assert ch14[26][0] == ("Teachings of John Taylor",
                           "Priesthood should be exercised in kindness, with fidelity to God.", None)
    assert ch14[27][0] == ("Suggestions for Study and Discussion", None, None), "the subsection has ended"
    assert ch14[33][1]["text"].startswith("Related Scriptures: Ephesians 4:11–15"), "to the page's last paragraph"
    assert [ch1[n][0][2] for n in (6, 7, 11, 14, 19)] == [None, "The Creation", "The Fall", "The Atonement", None]

    b = ch14[11][1]
    assert b["text"].startswith("That the bishopric is the presidency of the Aaronic priesthood")
    assert b["link"] == f"{SITE}/manual/{TAYLOR}/chapter-14?lang=eng#p10"
    assert b["scriptures"] == ["D&C 107:14", "D&C 107:17"] and b["notes"] == ["4"]
    assert [f["marker"] for f in taylor["footnotes"]] == [str(n) for n in range(1, 16)]
    assert taylor["footnotes"][0] == {"marker": "1", "text": "The Gospel Kingdom, sel. G. Homer Durham (1943), 159."}


@pytest.fixture
def nelsons_talks(weaviate_env):
    """Russell M. Nelson's talks that the footnotes cite, loaded as the talks pipeline files them (by talk id)."""
    from config.pipeline_config import WEAVIATE_COLLECTION_NAMES
    tables = json.loads((FIXTURE_DIR / "core.json").read_text())
    speakers = {i: f"{given} {last}" for i, given, last in tables["speaker"]["rows"]}
    client, _ = weaviate_env
    talks, paragraphs = (client.collections.use(WEAVIATE_COLLECTION_NAMES[k]) for k in ("talks", "paragraphs"))
    added = []
    for talk, _, title, _, speaker in tables["talk"]["rows"]:
        if speakers[speaker] == "Russell M. Nelson":
            added += [(talks, talks.data.insert({"title": title, "speaker_name": speakers[speaker]}, vector=[0.1] * DIM,
                                                uuid=generate_uuid5(f"talk_{talk}"))),
                      (paragraphs, paragraphs.data.insert({"talk_id": talk, "paragraph_number": 1, "text": title},
                                                          vector=[0.1] * DIM))]
    assert len(added) > 20
    yield
    for collection, uuid in added:
        collection.data.delete_by_id(uuid)


def test_footnotes_link_what_they_cite_and_name_the_talk(teachings_loaded, nelsons_talks):
    [page] = ask(teachings_loaded, ("get_teachings_chapter", {"book": "Nelson", "chapter": 28}))
    blocks = {b["para"]: b for b in page["blocks"] if "para" in b}
    note = page["footnotes"][2]
    talk = note["talk_id"]
    assert note["marker"] == "3" and note["text"] == "“Preaching the Gospel of Peace,” Liahona, May 2022, 6."
    assert note["links"] == ["/general-conference/2022/04/11nelson?lang=eng"]
    assert page["talks"][talk] == {"title": "Preaching the Gospel of Peace", "date": "2022-04-02",
                                   "speaker": "Russell M. Nelson",
                                   "link": f"{SITE}/general-conference/2022/04/11nelson?lang=eng"}
    # ¶10 has the footnote; ¶11 has none and belongs to the next one, on ¶17
    assert blocks[10]["notes"] == ["3"]
    assert blocks[10]["source"] == {"talk_id": talk, "via": "note", "method": "ensign+gc_link"}
    assert blocks[17]["notes"] == ["4"] and "notes" not in blocks[11]
    assert blocks[11]["source"] == {**blocks[17]["source"], "via": "next_note"}
    named = {b["source"]["talk_id"] for b in page["blocks"] if "source" in b}
    assert named <= set(page["talks"])
    [opened] = call_tools_raw(teachings_loaded, [("get_talk", {"talk_id": talk})])
    assert "Title: Preaching the Gospel of Peace\n" in opened and "Speaker: Russell M. Nelson\n" in opened


def test_a_footnotes_scriptures_are_not_the_paragraphs_own(teachings_loaded):
    """John Taylor's life ¶19 links no scripture; its footnote 19, “D&C 135:3.”, does."""
    [page] = ask(teachings_loaded, ("get_teachings_chapter", {"book": "Taylor",
                                                              "page": "the-life-and-ministry-of-john-taylor"}))
    [block] = [b for b in page["blocks"] if b.get("para") == 19]
    [note] = [f for f in page["footnotes"] if f["marker"] in block["notes"]]
    assert any("/dc/135?" in link for link in note["links"]) and "scriptures" not in block


def test_a_book_goes_by_the_names_people_use(teachings_loaded):
    names = {TAYLOR: ["Taylor", "john taylor", "john-taylor", TAYLOR, "Teachings of John Taylor",
                      "Teachings of Presidents of the Church: John Taylor"],
             "teachings-joseph-f-smith": ["Joseph F Smith", "Joseph F. Smith"],
             "teachings-joseph-smith": ["joseph smith"]}
    asked = [(slug, name) for slug, some in names.items() for name in some]
    found = ask(teachings_loaded, *(("get_teachings_chapter", {"book": name}) for _, name in asked))
    assert [r["book"] if isinstance(r, dict) else r for r in found] == [slug for slug, _ in asked]


def test_pictures_and_videos_are_shown_on_request(teachings_loaded):
    plain, media = ask(teachings_loaded, ("get_teachings_chapter", {"book": "Taylor", "chapter": 14}),
                       ("get_teachings_chapter", {"book": "Taylor", "chapter": 14, "include_media": True}))
    caption = "The First Presidency of the Church from 1880 to 1887"
    assert not any(b["text"].startswith(caption) for b in plain["blocks"])
    assert any(b["text"].startswith(caption) and b["decision"] == "skip" for b in media["blocks"])


def test_a_page_it_cannot_find(teachings_loaded):
    no_book, unknown, both, missing = ask(
        teachings_loaded, ("get_teachings_chapter", {"chapter": 14}), ("get_teachings_chapter", {"book": "Nobody"}),
        ("get_teachings_chapter", {"book": "Taylor", "chapter": 14, "page": "introduction"}),
        ("get_teachings_chapter", {"book": "Taylor", "chapter": 99}))
    assert "Give the book too" in no_book and "Unknown Teachings book 'Nobody'" in unknown
    assert "either a chapter number or a page" in both and "No chapter 99" in missing


# ---------------------------------------------------------------------------
# get_verse
# ---------------------------------------------------------------------------

def places(result) -> list:
    return [(t["book"], t.get("chapter") or t["page"], t["para"]) for t in result.get("teachings", [])]


def test_a_verse_lists_the_passages_that_link_it(teachings_loaded):
    first, last, none, whole, life, own = ask(
        teachings_loaded, verse("Ephesians", 4, 9, 11), verse("Ephesians", 4, 12, 13), verse("Ephesians", 4, 9, 10),
        verse("D&C", 107, 99), verse("D&C", 135, 3), verse("Articles of Faith", 1, 5))
    # three paragraphs print Ephesians 4:11–12, two 4:11–15: found by the first verse alone and by the last
    linked = [("teachings-joseph-smith", 8, 36), ("teachings-brigham-young", 14, 16), (TAYLOR, 14, 13),
              (TAYLOR, 14, 28), (TAYLOR, 14, 33)]
    assert places(first) == places(last) == linked and first["teachings_total"] == 5 and "teachings" not in none
    assert [t["refs"] for t in first["teachings"]] == [["Eph. 4:11"]] * 5
    short, long = ["Eph. 4:12"], ["Eph. 4:12–13"]
    assert [t["refs"] for t in last["teachings"]] == [short, long, short, short, long]
    # one prints “107”, the whole section, the other “107:99–100”
    assert [(t["para"], t["refs"], t.get("whole_chapter")) for t in whole["teachings"]] == [
        (33, ["D&C 107"], True), (54, ["D&C 107:99"], None)]
    # a life and ministry page, not a chapter, with the link in its footnote only; and a chapter's “135”
    assert [(t["page"], t["para"], t.get("via_note")) for t in life["teachings"]] == [
        ("the-life-and-ministry-of-john-taylor", 19, True), ("chapter-10", 61, None)]
    # Joseph Smith chapter 8 ¶34 links it in its text and in its footnote
    assert places(own) == [("teachings-joseph-smith", 8, 34), (FIELDING_SMITH, 12, 54)]
    assert not any("via_note" in t for t in own["teachings"])
    assert set(first["teachings"][2]) == {"book", "president", "page", "chapter", "title", "para", "section", "text",
                                          "link", "refs"}


@pytest.fixture
def linked_often(teachings_built, tmp_path):
    """The built test world with D&C 4:1 and D&C 4:2, which no passage links, linked by chosen real passages."""
    db = copy_db(teachings_built, tmp_path / "teachings.db")
    conn = sqlite3.connect(db)

    def link(verse, book, page, *where, note=False):
        for w in where:
            [(block, note_id)] = conn.execute(
                "SELECT k.block_id, (SELECT note_id FROM block_note n WHERE n.block_id = k.block_id) FROM block k JOIN "
                f"page p USING (page_id) WHERE p.uri = ? AND k.{'para' if isinstance(w, int) else 'html_id'} = ?",
                (f"/manual/{book}/{page}", w)).fetchall()
            assert note_id or not note
            conn.execute("INSERT INTO block_scripture (block_id, seq, note_id, href, link_text, reference, book, "
                         "chapter, verse_start, verse_end) VALUES (?, ?, ?, '', '', '', 'D&C', 4, ?, ?)",
                         (block, 98 + verse, note_id if note else None, verse, verse))
    peace, power = "28-becoming-peacemakers", "chapter-8-the-power-of-the-word"
    link(1, TAYLOR, "chapter-14", 13, 14, 15)
    link(1, "teachings-david-o-mckay", "chapter-10", 17, 18)
    link(1, BENSON, power, 28, 29, 30)
    link(1, NELSON, peace, 42, 43, 44)
    link(1, NELSON, peace, 10, note=True)
    link(1, TAYLOR, "chapter-14", "title4", "figure1_p1")                   # a heading and a picture's caption
    link(1, TAYLOR, "title-page", "title1")
    link(2, TAYLOR, "chapter-14", 13, 27, 28, 29, 30, 33)                   # own words, study questions, Related ...
    link(2, TAYLOR, "chapter-14", 11, note=True)
    link(2, TAYLOR, "the-life-and-ministry-of-john-taylor", 5)
    link(2, "teachings-harold-b-lee", "the-ministry-of-harold-b-lee", 1)
    link(2, NELSON, peace, 2, 3)
    link(2, "teachings-joseph-smith", "chapter-8", 45, 46)                  # a study question, Related Scriptures
    conn.commit()
    conn.close()
    return db


def test_a_verse_linked_often_lists_ten_and_says_where_the_rest_are(teachings_loaded, linked_often):
    """The tool's promise: the president's own words first (the verse in the paragraph, then in its footnote), then life
    stories, study questions and Related Scriptures lists; one per book within each, newest book first. Never a
    heading, a caption or a title page."""
    with teachings_db_at(linked_often):
        one, two = ask(teachings_loaded, verse("D&C", 4, 1), verse("D&C", 4, 2))
    # 11 in the president's own words: two rounds of the four books are 8, the third gives Nelson's and Benson's
    assert places(one) == [(TAYLOR, 14, 13), (TAYLOR, 14, 14), ("teachings-david-o-mckay", 10, 17),
                           ("teachings-david-o-mckay", 10, 18), (BENSON, 8, 28), (BENSON, 8, 29), (BENSON, 8, 30),
                           (NELSON, 28, 42), (NELSON, 28, 43), (NELSON, 28, 44)]
    assert one["teachings_total"] == 12
    assert [(b["president"], b["count"]) for b in one["teachings_by_book"]] == [
        ("John Taylor", 3), ("David O. McKay", 2), ("Ezra Taft Benson", 3), ("Russell M. Nelson", 4)]
    # 2 of his own words, 4 life stories, then 4 of the 5 study questions (Taylor's last is left out), no Related
    # Scriptures
    assert places(two) == [
        ("teachings-joseph-smith", 8, 45), (TAYLOR, "the-life-and-ministry-of-john-taylor", 5), (TAYLOR, 14, 11),
        (TAYLOR, 14, 13), (TAYLOR, 14, 27), (TAYLOR, 14, 28), (TAYLOR, 14, 29),
        ("teachings-harold-b-lee", "the-ministry-of-harold-b-lee", 1), (NELSON, 28, 2), (NELSON, 28, 3)]
    assert two["teachings_total"] == 13


def test_hymns_are_never_listed_under_a_jst_verse(sources):
    """A hymn's link names the Bible's verse. (That the Teachings passages are those of the numbering asked for: the
    scenarios jst_matt_3_24, jst_heb_7_3 and heb_7_3_not_jst.)"""
    from db import Database
    from tools.scripture_tools import ScriptureStore, get_verse
    store = ScriptureStore.open(Database(str(sources["scripture"])))

    def hymns(*_):
        return ["a hymn"]
    assert get_verse(store, "Matthew", 3, 4, hymns=hymns)["hymns"] == ["a hymn"]
    for asked in [("JST Matthew", 3, 24), ("Matthew", 3, 24)]:
        assert "hymns" not in get_verse(store, *asked, numbering="jst", hymns=hymns)


# ---------------------------------------------------------------------------
# A server without the Teachings
# ---------------------------------------------------------------------------

def test_search_works_without_teachings_db(teachings_loaded, tmp_path):
    """Search needs the collection only: book names still resolve."""
    with teachings_db_at(tmp_path / "absent.db"):
        named, unknown = search(teachings_loaded, {"query": "God", "book": "Nelson"}, {"query": "God", "book": "Nobody"})
    assert {r["book"] for r in named["results"]} == {NELSON} and "Unknown Teachings book 'Nobody'" in unknown
