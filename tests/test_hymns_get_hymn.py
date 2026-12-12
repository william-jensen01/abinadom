"""build_hymns.py output, read through the get_hymn MCP tool (docs/hymns/ACCEPTANCE.md AC7–AC11).

The fake world (tests/fixtures/hymns/) is fetched, built against a copy of the real scripture.db, and served by the
in-process server on the embedded Weaviate (no Hymns collection needed: get_hymn reads hymns.db)."""
import pytest

from tests.hymns_world import (BOOKS, PLAIN_TITLES, arrangement_pairs, build, expected_link_refs, expected_stanzas,
                               fetch_into, hymn_key, lines_of, paragraphs, plain)
from tests.scripture_world import blob


def _record(tools, book, number):
    (r,) = tools([("get_hymn", {"book": book, "number": number})])
    assert isinstance(r, dict) and "stanzas" in r, f"get_hymn({book!r}, {number!r}) must return the full record: {blob(r)[:300]}"
    return r


def _is_message(r):
    return isinstance(r, str) and "TOOL ERROR" not in r and "Traceback" not in r


# ---------------------------------------------------------------------------
# AC7: one record per (book, number), counts from the lists
# ---------------------------------------------------------------------------

def test_hymn_table_has_one_row_per_listed_song(hymns_built, music_world):
    from tests.scripture_world import q
    rows = q(hymns_built, "SELECT book_slug, number, slug, lang FROM hymn")
    want = [(b, n, s, "eng") for b, n, s, *_ in music_world.entries()]
    assert sorted(rows) == sorted(want), f"hymn rows {sorted(rows)} != one per (book, number) listed {sorted(want)}"


def test_every_listed_song_is_a_record(hymn_tools, music_world):
    calls = [("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()]
    results = hymn_tools(calls)
    for (b, n, slug, entry, song), r in zip(music_world.entries(), results):
        assert isinstance(r, dict) and "stanzas" in r, f"{b} #{n} ({slug}): {blob(r)[:200]}"
        assert (r.get("book"), r.get("number")) == (b, n), f"{b} #{n}: record says {hymn_key(r)}"
        assert r.get("slug") == slug and r.get("lang") == "eng", f"{b} #{n}: slug {r.get('slug')!r}, lang {r.get('lang')!r}"


def test_same_slug_in_two_books_is_two_records(hymn_tools):
    # fact: when-i-am-baptized is HFHC #1054 and Children's Songbook #103 (songBookData, live 2026-12-12)
    a, c = hymn_tools([("get_hymn", {"book": "hymns-for-home-and-church", "number": "1054"}),
                       ("get_hymn", {"book": "childrens-songbook", "number": "103"})])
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
# AC8: the record's content
# ---------------------------------------------------------------------------

def test_the_morning_breaks(hymn_tools):
    r = _record(hymn_tools, "hymns", "1")
    # fact: api?type=song&identifier=the-morning-breaks and its songsFilteredList entry, live 2026-12-12
    assert r["title"] == "The Morning Breaks" and r["section"] == "Restoration"
    assert sorted(r["topics"]) == sorted(["Jesus Christ", "Restoration", "Zion", "baptism", "faith", "family",
                                          "gathering of Israel", "missionary work", "priesthood", "scriptures",
                                          "temples", "truth"])
    assert [(s["type"], s.get("number")) for s in r["stanzas"]] == [("Verse", i) for i in range(1, 6)]
    assert lines_of(r["stanzas"][1]["text"]) == ["The clouds of error disappear", "Before the rays of truth divine;",
                                                 "The glory bursting from afar,", "The glory bursting from afar",
                                                 "Wide o’er the nations soon will shine."]
    assert [" ".join(c.split()) for c in r["credits"]] == ["Text: Parley P. Pratt, 1807–1857",
                                                           "Music: George Careless, 1839–1932"]
    assert r["tune"] == "Hudson"
    assert [x["reference"] for x in r["scriptures"]] == ["Isa. 60:1–3", "3 Ne. 16:7–20"]
    pdf = [m["url"] for m in r["media"] if m["type"] == "PDF"]
    assert pdf and pdf[0].startswith("https://assets.churchofjesuschrist.org/"), r["media"]


def test_record_fields_match_the_church_data(hymn_tools, music_world):
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    for (b, n, slug, entry, song), r in zip(music_world.entries(), results):
        where = f"{b} #{n} ({slug})"
        assert r["title"] == plain(song["title"]), f"{where}: title {r['title']!r}"
        assert r["section"] == entry["bookSectionTitle"], f"{where}: section {r['section']!r}"
        assert sorted(r.get("topics") or []) == sorted(entry["tags"]), f"{where}: topics must be the tags as published"
        want = expected_stanzas(song)
        got = r["stanzas"]
        assert [(s["type"], s.get("number")) for s in got] == [(s["type"], s["number"]) for s in want], \
            f"{where}: stanzas {[(s['type'], s.get('number')) for s in got]} != {[(s['type'], s['number']) for s in want]}"
        for g, w in zip(got, want):
            assert lines_of(g["text"]) == [" ".join(x.split()) for x in w["lines"]], f"{where}: stanza text differs"
        assert [" ".join(c.split()) for c in r.get("credits") or []] == paragraphs(song["fullCreditsText"]), \
            f"{where}: credits"
        assert r.get("tune") == (song["tunes"][0]["name"] if song["tunes"] else None), f"{where}: tune"
        assert {(m["type"], m["url"]) for m in r.get("media") or []} == \
            {(a["assetType"], a["distributionUrl"]) for a in song["assets"]}, f"{where}: media links"


def test_instructions_are_not_stanzas(hymn_tools):
    """HFHC #1001 has an "Instructions" verse (a note about Samuel's stone, 1 Samuel 7:10–12); it is not a stanza."""
    r = _record(hymn_tools, "hymns-for-home-and-church", "1001")
    assert not any("Eben-ezer" in s["text"] or "About this hymn" in s["text"] for s in r["stanzas"]), \
        "the Instructions note must not be a stanza"
    assert [(s["type"], s.get("number")) for s in r["stanzas"]] == [("Verse", 1), ("Verse", 2), ("Verse", 3)]


def test_title_markup_and_empty_lists(hymn_tools):
    # fact: Children's Songbook #296 is titled "Air from <i>Orpheus</i>", has no tags and no scripture links
    r = _record(hymn_tools, "childrens-songbook", "296")
    assert r["title"] == "Air from Orpheus"
    assert not r.get("topics") and not r.get("scriptures")


def test_media_are_links_only(hymns_built):
    """No media file is downloaded: hymns.db holds no blob and is small (the fixture world's raw JSON is ~0.5 MB)."""
    assert hymns_built.stat().st_size < 5_000_000, f"hymns.db is {hymns_built.stat().st_size} bytes: media downloaded?"


# ---------------------------------------------------------------------------
# AC9: scripture references in get_verse form
# ---------------------------------------------------------------------------

def test_scripture_links_resolve_to_get_verse_references(hymn_tools, music_world):
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    for (b, n, slug, entry, song), r in zip(music_world.entries(), results):
        refs = r.get("scriptures") or []
        for link in song["scriptures"]:
            mine = [x for x in refs if x.get("link_text") == link["linkText"] or x.get("link_url") == link["linkUrl"]]
            assert mine, f"{b} #{n}: link {link['linkUrl']} is missing from scriptures (never dropped)"
            resolved = [x for x in mine if x.get("reference")]
            unresolved = [x for x in mine if x.get("unresolved")]
            assert resolved or unresolved, f"{b} #{n}: {link['linkUrl']} neither resolved nor reported unresolved"
            want = expected_link_refs(link["linkUrl"])
            if want is not None:
                assert [x["reference"] for x in resolved] == want, \
                    f"{b} #{n}: {link['linkUrl']} must resolve to {want}, got {[x['reference'] for x in resolved]}"
            for x in unresolved:
                assert isinstance(x["unresolved"], str) and x["unresolved"].strip(), "an unresolved link needs a reason"


def test_comma_lists_and_whole_chapters(hymn_tools):
    the_spirit, ps, i_am = hymn_tools([("get_hymn", {"book": "hymns", "number": "2"}),
                                       ("get_hymn", {"book": "hymns", "number": "108"}),
                                       ("get_hymn", {"book": "childrens-songbook", "number": "122a"})])
    # fact: the-spirit-of-god links /scriptures/dc-testament/dc/109?id=p79-p80 and /scriptures/dc-testament/dc/110
    by_ref = {x["reference"]: x for x in the_spirit["scriptures"]}
    assert set(by_ref) == {"D&C 109:79–80", "D&C 110"}
    assert by_ref["D&C 110"].get("whole_chapter") is True and by_ref["D&C 110"].get("verse_start") is None
    assert not by_ref["D&C 109:79–80"].get("whole_chapter")
    assert (by_ref["D&C 109:79–80"]["chapter"], by_ref["D&C 109:79–80"]["verse_start"],
            by_ref["D&C 109:79–80"]["verse_end"]) == (109, 79, 80)
    # fact: the-lord-is-my-shepherd links /scriptures/ot/ps/23 and /scriptures/ot/isa/26?id=p3-p4
    assert [x["reference"] for x in ps["scriptures"]] == ["Ps. 23", "Isa. 26:3–4"]
    assert [bool(x.get("whole_chapter")) for x in ps["scriptures"]] == [True, False]
    # fact: the-first-article-of-faith links dc/76?id=p11-p14,p20: two ranges, each callable with get_verse
    assert {x["reference"] for x in i_am["scriptures"]} >= {"D&C 76:11–14", "D&C 76:20"}


def test_every_resolved_reference_is_accepted_by_get_verse(hymn_tools, music_world):
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    refs = {(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"), x["reference"])
            for r in results for x in r.get("scriptures") or [] if x.get("reference")}
    assert refs, "no resolved scripture reference in the fixture world"
    calls = []
    for book, chapter, vs, ve, _ in sorted(refs, key=str):
        args = {"book": book, "chapter": chapter}
        if vs is not None:
            args.update(verse_start=vs, verse_end=ve if ve is not None else vs)
        calls.append(("get_verse", args))
    for (book, chapter, vs, ve, ref), out in zip(sorted(refs, key=str), hymn_tools(calls)):
        assert isinstance(out, dict), f"get_verse rejects {ref} ({book!r}, {chapter}, {vs}, {ve}): {blob(out)[:200]}"
        assert out["reference"] == ref, f"get_verse({book!r}, {chapter}, {vs}, {ve}) is {out['reference']!r}, not {ref!r}"


# ---------------------------------------------------------------------------
# AC10: congregational <-> arrangement
# ---------------------------------------------------------------------------

def test_arrangements_are_linked_both_ways(hymn_tools, music_world):
    entries = [music_world.listing[("hymns", s)] for _, s in music_world.songs["hymns"]]
    pairs = arrangement_pairs(entries)
    assert pairs == {("328", "13"), ("316", "108")}, pairs     # fact: slugs and titles in the fixture listing
    numbers = [n for n, _ in music_world.songs["hymns"]]
    results = dict(zip(numbers, hymn_tools([("get_hymn", {"book": "hymns", "number": n}) for n in numbers])))
    for arr, cong in pairs:
        a, c = results[arr], results[cong]
        assert (a.get("arrangement_of") or {}).get("number") == cong and a["arrangement_of"].get("book") == "hymns", \
            f"#{arr} must name #{cong} in arrangement_of: {a.get('arrangement_of')}"
        assert a["arrangement_of"].get("title") == c["title"]
        assert [x.get("number") for x in c.get("arrangements") or []] == [arr], \
            f"#{cong} must list #{arr} in arrangements: {c.get('arrangements')}"
    linked = {arr for arr, _ in pairs} | {c for _, c in pairs}
    for n in numbers:
        if n not in linked:
            r = results[n]
            assert not r.get("arrangement_of") and not r.get("arrangements"), \
                f"hymns #{n} is not part of an arrangement pair (#173/#174 are alternate tunes, #327 has no " \
                f"congregational version): {r.get('arrangement_of') or r.get('arrangements')}"


# ---------------------------------------------------------------------------
# AC11: lookups
# ---------------------------------------------------------------------------

def test_number_without_book(hymn_tools):
    two, new, missing = hymn_tools([("get_hymn", {"number": "2"}), ("get_hymn", {"number": "1054"}),
                                    ("get_hymn", {"number": "9999"})])
    # fact: #2 is "The Spirit of God" in hymns and "I Am a Child of God" in childrens-songbook (songBookData)
    assert isinstance(two, dict) and "stanzas" not in two, f"an ambiguous number must list the matches: {blob(two)[:300]}"
    assert {(m["book"], m["number"], m["title"]) for m in two["matches"]} == {
        ("hymns", "2", "The Spirit of God"), ("childrens-songbook", "2", "I Am a Child of God")}
    assert isinstance(new, dict) and new.get("title") == "When I Am Baptized" and new["book"] == "hymns-for-home-and-church"
    assert _is_message(missing), f"an unknown number is a message, not a record: {blob(missing)[:200]}"


@pytest.mark.parametrize("book", ["hymns", "Hymns"])
def test_book_by_slug_or_plain_title_hymns(hymn_tools, book):
    (r,) = hymn_tools([("get_hymn", {"book": book, "number": "2"})])
    assert isinstance(r, dict) and r.get("title") == "The Spirit of God", blob(r)[:200]


@pytest.mark.parametrize("book", ["childrens-songbook", "Children’s Songbook", "Children's Songbook"])
def test_book_by_slug_or_plain_title_children(hymn_tools, book):
    (r,) = hymn_tools([("get_hymn", {"book": book, "number": "2"})])
    assert isinstance(r, dict) and r.get("title") == "I Am a Child of God" and r["book"] == "childrens-songbook", blob(r)[:200]


def test_book_by_plain_title_hfhc(hymn_tools):
    (r,) = hymn_tools([("get_hymn", {"book": PLAIN_TITLES["hymns-for-home-and-church"], "number": "1001"})])
    assert isinstance(r, dict) and r.get("title") == "Come, Thou Fount of Every Blessing", blob(r)[:200]


def test_numbers_are_strings(hymn_tools):
    (r,) = hymn_tools([("get_hymn", {"book": "childrens-songbook", "number": "20a"})])
    assert isinstance(r, dict) and r.get("title") == "A Song of Thanks" and r["number"] == "20a", blob(r)[:200]


def test_title_lookup(hymn_tools):
    one, two, narrowed, both_books = hymn_tools([
        ("get_hymn", {"title": "The Morning Breaks"}),
        ("get_hymn", {"title": "An Angel from on High"}),
        ("get_hymn", {"title": "I Am a Child of God", "book": "hymns"}),
        ("get_hymn", {"title": "I Am a Child of God"}),
    ])
    assert isinstance(one, dict) and (one.get("book"), one.get("number")) == ("hymns", "1"), blob(one)[:200]
    assert {(m["book"], m["number"]) for m in two["matches"]} == {("hymns", "13"), ("hymns", "328")}
    assert isinstance(narrowed, dict) and (narrowed.get("book"), narrowed.get("number")) == ("hymns", "301")
    assert {(m["book"], m["number"]) for m in both_books["matches"]} == {("hymns", "301"), ("childrens-songbook", "2")}


def test_lookup_messages(hymn_tools):
    bad_book, no_such, nothing = hymn_tools([("get_hymn", {"book": "Psalter", "number": "1"}),
                                             ("get_hymn", {"book": "hymns", "number": "999"}),
                                             ("get_hymn", {})])
    for r in (bad_book, no_such, nothing):
        assert _is_message(r), f"expected a plain message, got {blob(r)[:200]}"
    assert all(b in bad_book or PLAIN_TITLES[b] in bad_book for b in BOOKS), \
        f"an unknown book must name the valid books: {bad_book[:300]}"
