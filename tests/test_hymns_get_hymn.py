"""build_hymns.py output, read through the get_hymn MCP tool.

The fake world (tests/fixtures/hymns/) is fetched, built against a copy of the real scripture.db, and served by the
in-process server on the embedded Weaviate (no Hymns collection needed: get_hymn reads hymns.db)."""
import pytest

from tests.hymns_world import (BOOKS, PLAIN_TITLES, arrangement_pairs, build, expected_link_refs, expected_notes,
                               expected_stanzas, fetch_into, hymn_key, lines_of, norm_ws, paragraphs, plain, same_link,
                               stanza_key)
from tests.scripture_world import blob


def _record(tools, book, number):
    (r,) = tools([("get_hymn", {"book": book, "number": number})])
    assert isinstance(r, dict) and "stanzas" in r, f"get_hymn({book!r}, {number!r}) must return the full record: {blob(r)[:300]}"
    return r


def _is_message(r):
    return isinstance(r, str) and "TOOL ERROR" not in r and "Traceback" not in r


def _keys_of(r):
    """{(book, number)} a lookup returned: one record, or its matches; empty for a message."""
    if isinstance(r, dict) and "matches" in r:
        return {(m["book"], m["number"]) for m in r["matches"]}
    return {hymn_key(r)} if isinstance(r, dict) else set()


# ---------------------------------------------------------------------------
# One record per (book, number), counts from the lists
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
# The record's content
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
        assert [stanza_key(s) for s in got] == [(s["type"], s["number"]) for s in want], \
            f"{where}: stanzas {[stanza_key(s) for s in got]} != {[(s['type'], s['number']) for s in want]}"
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
    assert [stanza_key(s) for s in r["stanzas"]] == [("Verse", 1), ("Verse", 2), ("Verse", 3)]


def test_notes_are_the_instructions(hymn_tools, music_world):
    """`notes`: the plain text of each Instructions entry, in the Church's order; absent or empty when there is none
   ."""
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    with_notes = 0
    for (b, n, slug, entry, song), r in zip(music_world.entries(), results):
        want = expected_notes(song)
        got = r.get("notes")
        if not want:
            assert not got, f"{b} #{n}: no Instructions entry, yet notes {got!r}"
            continue
        with_notes += 1
        assert isinstance(got, list) and all(isinstance(x, str) for x in got), f"{b} #{n}: notes must be strings: {got!r}"
        assert [norm_ws(x) for x in got] == [norm_ws(x) for x in want], f"{b} #{n}: notes {got!r} != {want!r}"
    assert with_notes >= 5, "the fixture world has Instructions entries in 8 songs"
    (fount,) = hymn_tools([("get_hymn", {"book": "hymns-for-home-and-church", "number": "1001"})])
    # fact: HFHC #1001's Instructions entry (song record, live 2026-12-12)
    assert norm_ws(fount["notes"][0]).startswith("The prophet Samuel set up a great stone as a memorial"), fount["notes"]


def test_title_markup_and_empty_lists(hymn_tools):
    # fact: Children's Songbook #296 is titled "Air from <i>Orpheus</i>", has no tags and no scripture links
    r = _record(hymn_tools, "childrens-songbook", "296")
    assert r["title"] == "Air from Orpheus"
    assert not r.get("topics") and not r.get("scriptures")


def test_media_are_links_only(hymns_built):
    """No media file is downloaded: hymns.db holds no blob and is small (the fixture world's raw JSON is ~0.5 MB)."""
    assert hymns_built.stat().st_size < 5_000_000, f"hymns.db is {hymns_built.stat().st_size} bytes: media downloaded?"


# ---------------------------------------------------------------------------
# Scripture references in get_verse form
# ---------------------------------------------------------------------------

def test_scripture_links_resolve_to_get_verse_references(hymn_tools, music_world):
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    for (b, n, slug, entry, song), r in zip(music_world.entries(), results):
        refs = r.get("scriptures") or []
        for link in song["scriptures"]:
            mine = [x for x in refs if same_link(x, link)]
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


def test_parenthesised_and_chapter_range_links(hymn_tools):
    """A parenthesised part is context: only the main verses count. A chapter range is one whole-chapter reference per
    chapter, each marked."""
    anew, follow = hymn_tools([("get_hymn", {"book": "hymns", "number": "217"}),
                               ("get_hymn", {"book": "childrens-songbook", "number": "110"})])
    # fact: come-let-us-anew links /scriptures/nt/matt/25?id=p21(p14-p30)#p21 (song record, live 2026-12-12)
    matt = [x for x in anew["scriptures"] if (x.get("link_url") or "").startswith("/scriptures/nt/matt/25")]
    assert [x.get("reference") for x in matt] == ["Matt. 25:21"], f"main verse only: {matt}"
    assert (matt[0]["chapter"], matt[0]["verse_start"], matt[0].get("verse_end")) in ((25, 21, 21), (25, 21, None))
    assert not matt[0].get("whole_chapter")
    # fact: follow-the-prophet links /scriptures/ot/gen/6-8, /scriptures/ot/gen/12-50 and /scriptures/ot/jonah/1-3
    want = [f"Gen. {c}" for c in (6, 7, 8)] + [f"Gen. {c}" for c in range(12, 51)] + [f"Jonah {c}" for c in (1, 2, 3)]
    ranges = [x for x in follow["scriptures"] if x.get("link_url", "").rsplit("/", 1)[-1] in ("6-8", "12-50", "1-3")]
    assert [x.get("reference") for x in ranges] == want, f"one reference per chapter: {[x.get('reference') for x in ranges]}"
    assert all(x.get("whole_chapter") is True and x.get("verse_start") is None for x in ranges), \
        "each chapter of a chapter range is a whole-chapter reference"
    assert [x["chapter"] for x in ranges[:3]] == [6, 7, 8]


def test_hymn_links_are_stored_by_book_chapter_verse(hymn_tools, hymns_built, music_world):
    """hymns.db keeps each resolved reference by book, chapter and verses (table hymn_link), not only by a scripture.db
    verse id, so a scripture.db rebuild cannot misalign them."""
    from tests.scripture_world import q
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    def key(b, c, vs, ve):       # a single verse may carry verse_end = verse_start or none
        return b, c, vs, (ve or vs) if vs is not None else None
    want = {key(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"))
            for r in results for x in r.get("scriptures") or [] if x.get("reference")}
    assert want
    rows = q(hymns_built, "SELECT book, chapter, verse_start, verse_end FROM hymn_link")
    got = {key(*row) for row in rows}
    assert got == want, f"hymn_link (book, chapter, verse_start, verse_end): missing {sorted(want - got, key=str)[:5]}, " \
                        f"extra {sorted(got - want, key=str)[:5]}"


def test_capo_sheet_music_stays_in_the_credits(hymn_tools, music_world):
    """The "Guitar Capo Sheet Music" link (only in fullCreditsText) stays credit text; media are assets[] exactly
   ."""
    import re
    capo = [(b, n, song) for b, n, s, e, song in music_world.entries() if "Capo" in song["fullCreditsText"]]
    assert len(capo) >= 3, "fact: HFHC 1054, 1057, 1212 and Children's 103 credit a capo sheet (live 2026-12-12)"
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, _ in capo])
    for (b, n, song), r in zip(capo, results):
        assert any("Guitar Capo Sheet Music" in c for c in r["credits"]), f"{b} #{n}: credits {r['credits']}"
        hrefs = set(re.findall(r'href="([^"]+)"', song["fullCreditsText"]))
        assert hrefs and not hrefs & {m["url"] for m in r["media"]}, f"{b} #{n}: the capo sheet is not a media link"
        assert {(m["type"], m["url"]) for m in r["media"]} == {(a["assetType"], a["distributionUrl"]) for a in song["assets"]}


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
# Congregational <-> arrangement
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
    linked = {("hymns", arr) for arr, _ in pairs} | {("hymns", c) for _, c in pairs}
    everything = list(music_world.entries())
    others = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in everything])
    for (b, n, *_), r in zip(everything, others):
        if (b, n) not in linked:
            # only the choir arrangements are linked: not alternate tunes (#173/#174), not #327 (no congregational
            # version), not the same song in two books (Hymns #301 / Children's #2, when-i-am-baptized)
            assert not r.get("arrangement_of") and not r.get("arrangements"), \
                f"{b} #{n} is not part of an arrangement pair: {r.get('arrangement_of') or r.get('arrangements')}"


# ---------------------------------------------------------------------------
# Lookups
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


def test_numbers_match_exactly(hymn_tools):
    """A number matches only the identical string: "20" is not "20a". The fixture world has
    Children's #20a and #122a, and no #20 or #122 in any book."""
    no_book, children, prefix = hymn_tools([("get_hymn", {"number": "20"}),
                                            ("get_hymn", {"book": "childrens-songbook", "number": "20"}),
                                            ("get_hymn", {"number": "122"})])
    for r in (no_book, children, prefix):
        assert _is_message(r), f"a number matches only identical strings, never a lettered one: {blob(r)[:200]}"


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


def test_title_lookup_ignores_case_and_apostrophe_style(hymn_tools):
    """Title lookup ignores case and treats ’ and ' alike; otherwise the title must be exact."""
    lower, upper, partial, children = hymn_tools([
        ("get_hymn", {"title": "the morning breaks"}),
        ("get_hymn", {"title": "THE MORNING BREAKS"}),
        ("get_hymn", {"title": "The Morning"}),
        ("get_hymn", {"title": "i am a child of god", "book": "Children's Songbook"}),
    ])
    assert _keys_of(lower) == _keys_of(upper) == {("hymns", "1")}, f"{blob(lower)[:200]} / {blob(upper)[:200]}"
    assert _is_message(partial), f"a partial title is not a match: {blob(partial)[:200]}"
    assert _keys_of(children) == {("childrens-songbook", "2")}, blob(children)[:200]


def test_lookup_messages(hymn_tools):
    bad_book, no_such, nothing = hymn_tools([("get_hymn", {"book": "Psalter", "number": "1"}),
                                             ("get_hymn", {"book": "hymns", "number": "999"}),
                                             ("get_hymn", {})])
    for r in (bad_book, no_such, nothing):
        assert _is_message(r), f"expected a plain message, got {blob(r)[:200]}"
    assert all(b in bad_book or PLAIN_TITLES[b] in bad_book for b in BOOKS), \
        f"an unknown book must name the valid books: {bad_book[:300]}"


def test_link_text_is_plain(hymn_tools, music_world):
    """link_text is the linkText as plain text: no-break spaces become spaces (the Church writes 'Isaiah\\xa060:1–3')."""
    assert music_world.song["the-morning-breaks"]["data"]["scriptures"][0]["linkText"] == "Isaiah\xa060:1–3"
    results = hymn_tools([("get_hymn", {"book": b, "number": n}) for b, n, *_ in music_world.entries()])
    (morning,) = hymn_tools([("get_hymn", {"book": "hymns", "number": "1"})])
    assert [x["link_text"] for x in morning["scriptures"]] == ["Isaiah 60:1–3", "3 Nephi 16:7–20"]
    assert not [x["link_text"] for r in results for x in r["scriptures"] if "\xa0" in x["link_text"]]
