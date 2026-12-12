"""get_hymn: HymnStore lookups called directly on the built fixture hymns.db, and the record read end to end through
the get_hymn MCP tool.

The fake world (tests/fixtures/hymns/) is fetched, built against a copy of the real scripture.db, and served by the
in-process server on the embedded Weaviate (no Hymns collection needed: get_hymn reads hymns.db)."""
import pytest

from db.hymns import open_hymns_db
from tests.hymns_world import build, fetch_into, hymn_key
from tests.scripture_world import blob, q
from tools.hymn_tools import HymnStore

HFHC, HYMNS, CHILDREN = "hymns-for-home-and-church", "hymns", "childrens-songbook"


@pytest.fixture(scope="module")
def records(hymn_tools, music_world):
    """get_hymn(book, number) through the MCP tool for every song the fixture world lists: {(book, number): result}."""
    keys = [(b, n) for b, n, *_ in music_world.entries()]
    return dict(zip(keys, hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n in keys])))


def _is_message(r):
    return isinstance(r, str) and "TOOL ERROR" not in r and "Traceback" not in r


# ---------------------------------------------------------------------------
# One record per (book, number), counts from the lists
# ---------------------------------------------------------------------------

def test_one_record_per_listed_song(hymns_built, records, music_world):
    rows = q(hymns_built, "SELECT book_slug, number, slug, lang FROM hymn")
    want = [(b, n, s, "eng") for b, n, s, *_ in music_world.entries()]
    assert sorted(rows) == sorted(want), f"hymn rows {sorted(rows)} != one per (book, number) listed {sorted(want)}"
    for b, n, slug, *_ in music_world.entries():
        r = records[(b, n)]
        assert isinstance(r, dict) and "stanzas" in r, f"{b} #{n} ({slug}): {blob(r)[:200]}"
        assert (r["book"], r["number"], r["slug"], r["lang"]) == (b, n, slug, "eng"), blob(r)[:200]


def test_same_slug_in_two_books_is_two_records(records):
    # fact: when-i-am-baptized is HFHC #1054 and Children's Songbook #103 (songBookData, live 2026-12-12)
    a, c = records[(HFHC, "1054")], records[(CHILDREN, "103")]
    assert a["slug"] == c["slug"] == "when-i-am-baptized" and a["title"] == c["title"] == "When I Am Baptized"
    assert a["section"] == "Sabbath and Weekday" and c["section"] == "The Gospel"   # fact: listing bookSectionTitle


def test_counts_come_from_the_lists(tmp_path, music_world, scripture_copy, hymn_tools):
    """A world with one song fewer builds one record fewer: nothing is padded to a hard-coded count, and a song a
    list no longer names is gone after the next fetch and build."""
    from tests.hymns_world import NEW_SONG
    db = tmp_path / "hymns.db"
    code, out, _ = fetch_into(db, music_world)
    assert code == 0, out[-1500:]
    code, out = build(db, scripture_copy)
    assert code == 0, out[-1500:]
    book, slug = NEW_SONG
    number = next(n for n, s in music_world.songs[book] if s == slug)
    (r,) = hymn_tools([("get_hymn", {"book": book, "number": number})], hymns=db)
    assert isinstance(r, dict) and r.get("slug") == slug
    code, out, _ = fetch_into(db, music_world.without(book, slug))
    assert code == 0, out[-1500:]
    code, out = build(db, scripture_copy)
    assert code == 0, out[-1500:]
    (gone,) = hymn_tools([("get_hymn", {"book": book, "number": number})], hymns=db)
    assert _is_message(gone), f"{book} #{number} is no longer listed, yet get_hymn returns {blob(gone)[:200]}"


# ---------------------------------------------------------------------------
# The record, end to end
# ---------------------------------------------------------------------------

def test_the_morning_breaks(records):
    r = records[(HYMNS, "1")]
    assert r["title"] == "The Morning Breaks" and r["section"] == "Restoration" and r["tune"] == "Hudson"
    assert [(s["type"], s.get("number")) for s in r["stanzas"]] == [("Verse", i) for i in range(1, 6)]
    assert r["stanzas"][1]["text"].split("\n") == ["The clouds of error disappear", "Before the rays of truth divine;",
                                                   "The glory bursting from afar,", "The glory bursting from afar",
                                                   "Wide o’er the nations soon will shine."]
    assert r["credits"] == ["Text: Parley P. Pratt, 1807–1857", "Music: George Careless, 1839–1932"]
    assert [(x["reference"], x["link_text"]) for x in r["scriptures"]] == [("Isa. 60:1–3", "Isaiah 60:1–3"),
                                                                           ("3 Ne. 16:7–20", "3 Nephi 16:7–20")]
    assert "notes" not in r, "no Instructions entry, no notes key"
    pdf = [m["url"] for m in r["media"] if m["type"] == "PDF"]
    assert pdf and pdf[0].startswith("https://assets.churchofjesuschrist.org/"), r["media"]


def test_notes_are_the_instructions(records):
    fount = records[(HFHC, "1001")]
    assert [(s["type"], s.get("number")) for s in fount["stanzas"]] == [("Verse", 1), ("Verse", 2), ("Verse", 3)]
    assert fount["notes"] == ["The prophet Samuel set up a great stone as a memorial to remind his people that God "
                              "had saved them in battle. He called the stone “Eben-ezer,” or “stone of help.” (See "
                              "1 Samuel 7:10–12.)\nAbout this hymn"]
    assert records[(CHILDREN, "296")]["notes"] == ["(Piano only)"] and records[(CHILDREN, "296")]["stanzas"] == []


def test_media_are_links_only(hymns_built):
    """No media file is downloaded: hymns.db holds no blob and is small (the fixture world's raw JSON is ~0.5 MB)."""
    assert hymns_built.stat().st_size < 5_000_000, f"hymns.db is {hymns_built.stat().st_size} bytes: media downloaded?"


def test_scripture_references_end_to_end(records):
    the_spirit, ps, first = records[(HYMNS, "2")], records[(HYMNS, "108")], records[(CHILDREN, "122a")]
    by_ref = {x["reference"]: x for x in the_spirit["scriptures"]}
    assert set(by_ref) == {"D&C 109:79–80", "D&C 110"}
    assert by_ref["D&C 110"].get("whole_chapter") is True and by_ref["D&C 110"].get("verse_start") is None
    assert [x["reference"] for x in ps["scriptures"]] == ["Ps. 23", "Isa. 26:3–4"]
    assert [bool(x.get("whole_chapter")) for x in ps["scriptures"]] == [True, False]
    assert {x["reference"] for x in first["scriptures"]} >= {"D&C 76:11–14", "D&C 76:20"}
    matt = [x for x in records[(HYMNS, "217")]["scriptures"] if x["link_url"].startswith("/scriptures/nt/matt/25")]
    assert [x["reference"] for x in matt] == ["Matt. 25:21"], f"main verse only: {matt}"
    follow = records[(CHILDREN, "110")]["scriptures"]
    ranges = [x for x in follow if x["link_url"].rsplit("/", 1)[-1] in ("6-8", "12-50", "1-3")]
    assert [x["reference"] for x in ranges] == (["Gen. 6", "Gen. 7", "Gen. 8"] + [f"Gen. {c}" for c in range(12, 51)]
                                                + ["Jonah 1", "Jonah 2", "Jonah 3"])
    assert all(x.get("whole_chapter") is True for x in ranges)


def test_hymn_links_are_stored_by_book_chapter_verse(records, hymns_built):
    """hymns.db keeps each resolved reference by book, chapter and verses (table hymn_link), not only by a scripture.db
    verse id, so a scripture.db rebuild cannot misalign them."""
    def key(b, c, vs, ve):       # a single verse may carry verse_end = verse_start or none
        return b, c, vs, (ve or vs) if vs is not None else None
    want = {key(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"))
            for r in records.values() for x in r["scriptures"] if x.get("reference")}
    assert want
    got = {key(*row) for row in q(hymns_built, "SELECT book, chapter, verse_start, verse_end FROM hymn_link")}
    assert got == want, f"hymn_link (book, chapter, verse_start, verse_end): missing {sorted(want - got, key=str)[:5]}, " \
                        f"extra {sorted(got - want, key=str)[:5]}"


def test_every_resolved_reference_is_accepted_by_get_verse(records, hymn_tools):
    refs = sorted({(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"), x["reference"])
                   for r in records.values() for x in r["scriptures"] if x.get("reference")}, key=str)
    assert refs, "no resolved scripture reference in the fixture world"
    calls = []
    for book, chapter, vs, ve, _ in refs:
        args = {"book": book, "chapter": chapter}
        if vs is not None:
            args.update(verse_start=vs, verse_end=ve if ve is not None else vs)
        calls.append(("get_verse", args))
    for (book, chapter, vs, ve, ref), out in zip(refs, hymn_tools(calls)):
        assert isinstance(out, dict), f"get_verse rejects {ref} ({book!r}, {chapter}, {vs}, {ve}): {blob(out)[:200]}"
        assert out["reference"] == ref, f"get_verse({book!r}, {chapter}, {vs}, {ve}) is {out['reference']!r}, not {ref!r}"


def test_arrangements_are_linked_both_ways(records):
    # fact: slugs and titles in the fixture listing
    pairs = {("328", "13"), ("316", "108")}
    for arr, cong in pairs:
        a, c = records[(HYMNS, arr)], records[(HYMNS, cong)]
        assert a["arrangement_of"] == {"book": HYMNS, "number": cong, "title": c["title"]}, a.get("arrangement_of")
        assert c["arrangements"] == [{"book": HYMNS, "number": arr, "title": a["title"]}], c.get("arrangements")
    linked = {(HYMNS, n) for pair in pairs for n in pair}
    for k, r in records.items():
        if k not in linked:
            # only the choir arrangements are linked: not alternate tunes (#173/#174), not #327 (no congregational
            # version), not the same song in two books (Hymns #301 / Children's #2, when-i-am-baptized)
            assert "arrangement_of" not in r and "arrangements" not in r, \
                f"{k} is not part of an arrangement pair: {r.get('arrangement_of') or r.get('arrangements')}"


def test_ambiguous_number_through_the_tool(hymn_tools):
    (two,) = hymn_tools([("get_hymn", {"number": "2"})])
    assert two == {"matches": [{"book": HYMNS, "number": "2", "title": "The Spirit of God"},
                               {"book": CHILDREN, "number": "2", "title": "I Am a Child of God"}]}, blob(two)[:300]


# ---------------------------------------------------------------------------
# Lookups (HymnStore.get_hymn)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def store(hymns_built):
    db = open_hymns_db(str(hymns_built))
    assert db is not None
    yield HymnStore(db)
    db.close()


def _found(r):
    """(book, number) of a record, {(book, number)} of a match list, or the message."""
    if isinstance(r, dict) and "matches" in r:
        return {(m["book"], m["number"]) for m in r["matches"]}
    return hymn_key(r) if isinstance(r, dict) else r


@pytest.mark.parametrize("book,number,found", [
    # fact: #2 is "The Spirit of God" in hymns and "I Am a Child of God" in childrens-songbook (songBookData)
    (None, "2", {(HYMNS, "2"), (CHILDREN, "2")}),
    (None, "1054", (HFHC, "1054")),
    (None, " 1054 ", (HFHC, "1054")),
    (CHILDREN, "20a", (CHILDREN, "20a")),
    # a number matches only the identical string: the fixture world has Children's #20a and #122a, no #20 or #122
    (None, "20", "No hymn #20 in any hymnbook."),
    (CHILDREN, "20", "No hymn #20 in childrens-songbook."),
    (None, "122", "No hymn #122 in any hymnbook."),
    (None, "9999", "No hymn #9999 in any hymnbook."),
    (HYMNS, "999", "No hymn #999 in hymns."),
])
def test_lookup_by_number(store, book, number, found):
    assert _found(store.get_hymn(book, number, None)) == found


@pytest.mark.parametrize("book,number,found", [
    ("hymns", "2", (HYMNS, "2")),
    ("Hymns", "2", (HYMNS, "2")),
    ("childrens-songbook", "2", (CHILDREN, "2")),
    ("Children’s Songbook", "2", (CHILDREN, "2")),
    ("Children's Songbook", "2", (CHILDREN, "2")),
    ("children's songbook", "2", (CHILDREN, "2")),
    ("hymns-for-home-and-church", "1001", (HFHC, "1001")),
    ("Hymns for Home and Church", "1001", (HFHC, "1001")),
])
def test_book_by_slug_or_plain_title(store, book, number, found):
    assert _found(store.get_hymn(book, number, None)) == found


@pytest.mark.parametrize("book,title,found", [
    (None, "The Morning Breaks", (HYMNS, "1")),
    (None, "the morning breaks", (HYMNS, "1")),
    (None, "THE MORNING BREAKS", (HYMNS, "1")),
    (None, "The Morning", "No hymn titled 'The Morning' in any hymnbook."),
    (None, "An Angel from on High", {(HYMNS, "13"), (HYMNS, "328")}),
    (None, "I Am a Child of God", {(HYMNS, "301"), (CHILDREN, "2")}),
    ("hymns", "I Am a Child of God", (HYMNS, "301")),
    ("Children's Songbook", "i am a child of god", (CHILDREN, "2")),
    (None, "Hark! The Herald Angels Sing", (HYMNS, "209")),
    (None, "Air from Orpheus", (CHILDREN, "296")),
])
def test_lookup_by_title(store, book, title, found):
    assert _found(store.get_hymn(book, None, title)) == found


def test_title_and_number_together(store):
    assert _found(store.get_hymn(None, "301", "I Am a Child of God")) == (HYMNS, "301")
    assert _found(store.get_hymn(None, "2", "The Morning Breaks")) == "No hymn #2 titled 'The Morning Breaks' in any hymnbook."


def test_ambiguous_lookup_lists_book_number_and_title(store):
    assert store.get_hymn(None, None, "An Angel from on High") == {"matches": [
        {"book": HYMNS, "number": "13", "title": "An Angel from on High"},
        {"book": HYMNS, "number": "328", "title": "An Angel from on High"}]}


@pytest.mark.parametrize("book,number,title,message", [
    ("Psalter", "1", None, "Unknown hymn book 'Psalter'. Use one of: hymns-for-home-and-church (Hymns for Home and "
                           "Church), hymns (Hymns), childrens-songbook (Children’s Songbook)."),
    (None, None, None, "Give a hymn number or title, and optionally the book (e.g. book='hymns', number='1')."),
    ("hymns", None, None, "Give a hymn number or title in hymns (e.g. number='1')."),
])
def test_lookup_messages(store, book, number, title, message):
    assert store.get_hymn(book, number, title) == message
