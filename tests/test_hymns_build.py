"""The rules of scripts/build_hymns.py, called directly on real examples from the saved Church responses
(tests/fixtures/hymns/). Every expected value is written by hand from those responses.

Scripture links resolve against a copy of the real scripture.db (scripture_copy), and against the fixture scripture
world (built_db) for links whose chapters it lacks."""
import json

import pytest

from scripts.build_hymns import arrangements, hymn_row, note_text, paragraphs, plain
from utils.scripture_links import Scriptures, format_reference
from tests.hymns_world import FIXTURE_DIR


def song(slug):
    return json.loads((FIXTURE_DIR / f"song.{slug}.json").read_text())["data"]


def listing(book):
    return json.loads((FIXTURE_DIR / f"listing.{book}.json").read_text())["data"]


def entry(book, slug):
    return next(e for e in listing(book) if e["slug"] == slug)


def verse_body(slug, index):
    return song(slug)["verses"][index]["verseBody"]


# ---------------------------------------------------------------------------
# HTML to plain text
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fragment,text", [
    ("Air from <i>Orpheus</i>", "Air from Orpheus"),                     # fact: air-from-orpheus title
    ("Isaiah\xa060:1–3", "Isaiah 60:1–3"),                               # fact: the-morning-breaks linkText
    ("3\xa0Nephi\xa01:13–15, 19–21", "3 Nephi 1:13–15, 19–21"),          # a-quiet-night linkText
    ('<i>Text: </i>Tammy Simister Robinson, 2001; inspired by <a href="../../../scriptures/ot/ps/23">Psalm 23'
     '</a>', "Text: Tammy Simister Robinson, 2001; inspired by Psalm 23"),  # jesus-is-my-shepherd credits
    ("<i>Optional descant (with verse 3) for voice or instrument</i><br>I am a child of God,",
     "Optional descant (with verse 3) for voice or instrument I am a child of God,"),  # i-am-a-child-of-god-wolford
    ("", ""),
])
def test_plain(fragment, text):
    assert plain(fragment) == text


@pytest.mark.parametrize("slug,index,lines", [
    ("the-spirit-of-god", 1, ["We’ll sing and we’ll shout with the armies of heaven,",
                              "Hosanna, hosanna to God and the Lamb!",
                              "Let glory to them in the highest be given,",
                              "Henceforth and forever, Amen and amen!"]),
    ("the-morning-breaks", 1, ["The clouds of error disappear", "Before the rays of truth divine;",
                               "The glory bursting from afar,", "The glory bursting from afar",
                               "Wide o’er the nations soon will shine."]),
])
def test_paragraphs_of_a_verse(slug, index, lines):
    assert paragraphs(verse_body(slug, index)) == lines


def test_paragraphs_of_credits():
    # fact: come-thou-fount-of-every-blessing fullCreditsText: three <p> with <i>, <cite> and <small>
    assert paragraphs(song("come-thou-fount-of-every-blessing")["fullCreditsText"]) == [
        "Text: Robert Robinson, 1758; alt.",
        "Music: American folk tune; Wyeth’s Repository of Sacred Music, Part Second, 1813; alt.; arr. 2024 | NETTLETON",
        "Music arr. © 2024 by Intellectual Reserve, Inc. All rights reserved. This song may be copied for incidental, "
        "noncommercial Church or home use."]


@pytest.mark.parametrize("slug,index,text", [
    # fact: HFHC #1001's Instructions entry (song record, live 2026-12-12)
    ("come-thou-fount-of-every-blessing", 3,
     "The prophet Samuel set up a great stone as a memorial to remind his people that God had saved them in battle. "
     "He called the stone “Eben-ezer,” or “stone of help.” (See 1 Samuel 7:10–12.)\nAbout this hymn"),
    ("air-from-orpheus", 0, "(Piano only)"),
    ("a-quiet-night", 8, "People near Bethlehem and people in the ancient Americas saw signs announcing the Savior’s "
                         "birth. The words Gloria in excelsis Deo mean “Glory to God in the highest.”"),
    ("i-am-a-child-of-god-wolford", 8,
     "Optional descant (with verse 3) for voice or instrument\nI am a child of God,\nAnd blessings are in store;\n"
     "If I learn to do his will,\nI’ll live with him once more.\nOh, lead, guide, walk beside,\nHelp me to find the "
     "way.\nTeach me what I must do\nTo live with him someday.\nSee also Hymns, no. 301, for a four-part arrangement "
     "in a higher key."),
])
def test_note_text(slug, index, text):
    assert song(slug)["verses"][index]["verseType"] == "Instructions"
    assert note_text(verse_body(slug, index)) == text


@pytest.mark.parametrize("args,reference", [
    (("Isa.", 60), "Isa. 60"),
    (("Isa.", 60, 1, 3), "Isa. 60:1–3"),
    (("D&C", 76, 20, 20), "D&C 76:20"),
    (("Matt.", 25, 21), "Matt. 25:21"),
])
def test_format_reference(args, reference):
    assert format_reference(*args) == reference


# ---------------------------------------------------------------------------
# Scripture links -> references
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def scriptures(scripture_copy):
    s = Scriptures(str(scripture_copy))
    yield s
    s.close()


def V(reference, book, chapter, first, last):
    return {"reference": reference, "book": book, "chapter": chapter, "verse_start": first, "verse_end": last}


def C(reference, book, chapter):
    return {"reference": reference, "book": book, "chapter": chapter, "whole_chapter": True}


@pytest.mark.parametrize("url,refs", [
    # fact: a-song-of-thanks links dc/59?id=p7
    ("/scriptures/dc-testament/dc/59?id=p7#p7", [V("D&C 59:7", "D&C", 59, 7, 7)]),
    # fact: the-morning-breaks links isa/60?id=p1-p3 and 3-ne/16?id=p7-p20
    ("/scriptures/ot/isa/60?id=p1-p3#p1", [V("Isa. 60:1–3", "Isa.", 60, 1, 3)]),
    ("/scriptures/bofm/3-ne/16?id=p7-p20#p7", [V("3 Ne. 16:7–20", "3 Ne.", 16, 7, 20)]),
    # fact: the-first-article-of-faith links dc/76?id=p11-p14,p20: two ranges, each callable with get_verse
    ("/scriptures/dc-testament/dc/76?id=p11-p14,p20#p11", [V("D&C 76:11–14", "D&C", 76, 11, 14),
                                                           V("D&C 76:20", "D&C", 76, 20, 20)]),
    ("/scriptures/ot/ps/16?id=p9,p11#p9", [V("Ps. 16:9", "Ps.", 16, 9, 9), V("Ps. 16:11", "Ps.", 16, 11, 11)]),
    ("/scriptures/bofm/3-ne/1?id=p13-p15,p19-p21#p13", [V("3 Ne. 1:13–15", "3 Ne.", 1, 13, 15),
                                                        V("3 Ne. 1:19–21", "3 Ne.", 1, 19, 21)]),
    ("/scriptures/pgp/js-h/1?id=p30-p34#p30", [V("JS—H 1:30–34", "JS—H", 1, 30, 34)]),
    # fact: come-let-us-anew links /scriptures/nt/matt/25?id=p21(p14-p30)#p21 (song record, live 2026-12-12)
    ("/scriptures/nt/matt/25?id=p21(p14-p30)#p21", [V("Matt. 25:21", "Matt.", 25, 21, 21)]),
    # fact: the-spirit-of-god links /scriptures/dc-testament/dc/109?id=p79-p80 and /scriptures/dc-testament/dc/110
    ("/scriptures/dc-testament/dc/109?id=p79-p80#p79", [V("D&C 109:79–80", "D&C", 109, 79, 80)]),
    ("/scriptures/dc-testament/dc/110", [C("D&C 110", "D&C", 110)]),
    # fact: the-lord-is-my-shepherd links /scriptures/ot/ps/23 and /scriptures/ot/isa/26?id=p3-p4
    ("/scriptures/ot/ps/23", [C("Ps. 23", "Ps.", 23)]),
    ("/scriptures/ot/isa/26?id=p3-p4#p3", [V("Isa. 26:3–4", "Isa.", 26, 3, 4)]),
    # fact: follow-the-prophet links /scriptures/ot/gen/6-8, /scriptures/ot/gen/12-50 and /scriptures/ot/jonah/1-3
    ("/scriptures/ot/gen/6-8", [C("Gen. 6", "Gen.", 6), C("Gen. 7", "Gen.", 7), C("Gen. 8", "Gen.", 8)]),
    ("/scriptures/ot/jonah/1-3", [C("Jonah 1", "Jonah", 1), C("Jonah 2", "Jonah", 2), C("Jonah 3", "Jonah", 3)]),
    ("/scriptures/ot/gen/12-50", [C(f"Gen. {c}", "Gen.", c) for c in range(12, 51)]),
    ("/scriptures/ot/dan/6", [C("Dan. 6", "Dan.", 6)]),
])
def test_link_resolves(scriptures, url, refs):
    assert scriptures.resolve(url) == refs


def test_relative_link_resolves(scriptures):
    # jesus-is-my-shepherd's credits link Psalm 23 as "../../../scriptures/ot/ps/23": the older relative form, read
    # as /scriptures/ot/ps/23 (the build resolves the song record's scripture links only, not the credits' hrefs)
    assert scriptures.resolve("../../../scriptures/ot/ps/23") == [C("Ps. 23", "Ps.", 23)]
    # leading ../ steps before anything but a scriptures path are no scripture link
    assert scriptures.resolve("../../../music/ot/ps/23") == [
        {"unresolved": "not a scripture chapter link (/scriptures/<volume>/<book>/<chapter>)"}]


@pytest.fixture(scope="module")
def fixture_scriptures(built_db):
    s = Scriptures(str(built_db))
    yield s
    s.close()


@pytest.mark.parametrize("url,refs", [
    ("/scriptures/ot/gen/6-8", [C("Gen. 6", "Gen.", 6), {"unresolved": "Gen. 7 is not in scripture.db"},
                                {"unresolved": "Gen. 8 is not in scripture.db"}]),
    ("/scriptures/nt/matt/25?id=p21(p14-p30)#p21", [{"unresolved": "book /scriptures/nt/matt is not in scripture.db"}]),
    ("/scriptures/ot/isa/60?id=p1-p3#p1", [{"unresolved": "Isa. 60 is not in scripture.db"}]),
    ("/scriptures/ot/ps/23?id=p1-p3#p1", [V("Ps. 23:1–3", "Ps.", 23, 1, 3)]),
])
def test_links_outside_the_fixture_scripture_world_are_reported(fixture_scriptures, url, refs):
    """The fixture scripture world holds Gen. 6, Ps. 23 and Isa. 53, but not Gen. 7, Gen. 8, Isa. 60 or any of
    Matthew (tests/fixtures/scriptures/)."""
    assert fixture_scriptures.resolve(url) == refs


# ---------------------------------------------------------------------------
# Choir arrangements
# ---------------------------------------------------------------------------

def test_arrangements_are_the_same_title_choir_pairs():
    # fact: slugs and titles in the fixture listing: #328 an-angel-from-on-high-mens-choir and #13
    # an-angel-from-on-high, #316 the-lord-is-my-shepherd-women and #108 the-lord-is-my-shepherd. Not paired: #173 and
    # #174 (alternate tunes, no choir suffix), #327 go-ye-messengers-of-heaven-mens-choir (no congregational version).
    assert arrangements(listing("hymns")) == {"328": "13", "316": "108"}


def test_arrangements_ignore_the_other_books():
    # when-i-am-baptized and I Am a Child of God share titles across books; no slug in these lists has a choir suffix
    assert arrangements(listing("childrens-songbook")) == {}
    assert arrangements(listing("hymns-for-home-and-church")) == {}


# ---------------------------------------------------------------------------
# One hymn record
# ---------------------------------------------------------------------------

def row_of(scriptures, book, number, slug):
    row, items = hymn_row(book, number, slug, entry(book, slug), song(slug), scriptures)
    return {k: json.loads(v) if k.endswith("_json") and v else v for k, v in row.items()}, items


def test_the_morning_breaks_row(scriptures):
    r, items = row_of(scriptures, "hymns", "1", "the-morning-breaks")
    # fact: api?type=song&identifier=the-morning-breaks and its songsFilteredList entry, live 2026-12-12
    assert (r["book_slug"], r["number"], r["slug"], r["lang"]) == ("hymns", "1", "the-morning-breaks", "eng")
    assert (r["title"], r["section"], r["tune"]) == ("The Morning Breaks", "Restoration", "Hudson")
    assert r["topics_json"] == ["Jesus Christ", "Restoration", "Zion", "baptism", "faith", "family",
                                "gathering of Israel", "missionary work", "priesthood", "scriptures", "temples",
                                "truth"]
    assert [(s["type"], s.get("number")) for s in r["stanzas_json"]] == [("Verse", i) for i in range(1, 6)]
    assert r["stanzas_json"][1]["text"] == ("The clouds of error disappear\nBefore the rays of truth divine;\n"
                                            "The glory bursting from afar,\nThe glory bursting from afar\n"
                                            "Wide o’er the nations soon will shine.")
    assert r["notes_json"] == []
    assert r["credits_json"] == ["Text: Parley P. Pratt, 1807–1857", "Music: George Careless, 1839–1932"]
    assert r["scriptures_json"] == items == [
        dict(link_url="/scriptures/ot/isa/60?id=p1-p3#p1", link_text="Isaiah 60:1–3", **V("Isa. 60:1–3", "Isa.", 60, 1, 3)),
        dict(link_url="/scriptures/bofm/3-ne/16?id=p7-p20#p7", link_text="3 Nephi 16:7–20",
             **V("3 Ne. 16:7–20", "3 Ne.", 16, 7, 20))]


def test_stanzas_keep_the_church_order_and_number_only_verses(scriptures):
    r, _ = row_of(scriptures, "hymns", "2", "the-spirit-of-god")
    # fact: the-spirit-of-god verses: Verse 1, Chorus, Verse 2, Chorus, Verse 3, Chorus, Verse 4, Chorus
    assert [(s["type"], s.get("number")) for s in r["stanzas_json"]] == [
        ("Verse", 1), ("Chorus", None), ("Verse", 2), ("Chorus", None), ("Verse", 3), ("Chorus", None),
        ("Verse", 4), ("Chorus", None)]
    assert all("number" not in s for s in r["stanzas_json"] if s["type"] == "Chorus")


def test_instructions_are_notes_not_stanzas(scriptures):
    """HFHC #1001 has an "Instructions" verse (a note about Samuel's stone, 1 Samuel 7:10–12); it is a note."""
    r, _ = row_of(scriptures, "hymns-for-home-and-church", "1001", "come-thou-fount-of-every-blessing")
    assert [(s["type"], s.get("number")) for s in r["stanzas_json"]] == [("Verse", 1), ("Verse", 2), ("Verse", 3)]
    assert not any("Eben-ezer" in s["text"] or "About this hymn" in s["text"] for s in r["stanzas_json"])
    assert len(r["notes_json"]) == 1 and r["notes_json"][0].startswith(
        "The prophet Samuel set up a great stone as a memorial")


def test_title_markup_and_empty_lists(scriptures):
    # fact: Children's Songbook #296 is titled "Air from <i>Orpheus</i>", has no tags and no scripture links
    r, items = row_of(scriptures, "childrens-songbook", "296", "air-from-orpheus")
    assert r["title"] == "Air from Orpheus"
    assert r["topics_json"] == [] and r["scriptures_json"] == [] and items == []
    assert r["stanzas_json"] == [] and r["notes_json"] == ["(Piano only)"]
    assert r["credits_json"] == ["Music: Christoph W. von Gluck, 1714–1787. Arr. © 1989 IRI"]


# fact: HFHC 1054, 1057, 1212 and Children's 103 credit a capo sheet (live 2026-12-12)
@pytest.mark.parametrize("book,number,slug,capo", [
    ("hymns-for-home-and-church", "1054", "when-i-am-baptized",
     "https://assets.churchofjesuschrist.org/o0/yk/o0yku3u06y1nex5tvl6zj2gdghrsclimp836078b/when_i_am_baptized.pdf"),
    ("childrens-songbook", "103", "when-i-am-baptized",
     "https://assets.churchofjesuschrist.org/o0/yk/o0yku3u06y1nex5tvl6zj2gdghrsclimp836078b/when_i_am_baptized.pdf"),
    ("hymns-for-home-and-church", "1057", "jesus-is-my-shepherd",
     "https://assets.churchofjesuschrist.org/b6/od/b6odwcxqmz6y7u2kh2qxyi765ldeezq2a8z9p0p5/jesus_is_my_shepherd.pdf"),
    ("hymns-for-home-and-church", "1212", "a-quiet-night",
     "https://assets.churchofjesuschrist.org/tz/ea/tzeaozwr7dbjfnfed2b79kn6cx0140fc3j3q5key/a_quiet_night.pdf"),
])
def test_capo_sheet_music_stays_in_the_credits(scriptures, book, number, slug, capo):
    """The "Guitar Capo Sheet Music" link (only in fullCreditsText) stays credit text; media are assets[] only."""
    assert f'<a href="{capo}">Guitar Capo Sheet Music</a>' in song(slug)["fullCreditsText"]
    r, _ = row_of(scriptures, book, number, slug)
    assert r["credits_json"][-1] == "Guitar Capo Sheet Music"
    assert capo not in {m["url"] for m in r["media_json"]}
    assert len(r["media_json"]) == 7   # AUDIO_ACCOMPANIMENT(_GUITAR), AUDIO_VOCAL_CHILDREN, MIDI, MXL, PDF, MOBILE_PDF


def test_credits_keep_their_lines(scriptures):
    r, _ = row_of(scriptures, "hymns-for-home-and-church", "1057", "jesus-is-my-shepherd")
    assert r["credits_json"] == ["Text: Tammy Simister Robinson, 2001; inspired by Psalm 23",
                                 "Music: Tammy Simister Robinson, 2001; alt.", "© 2001 Tammy Simister Robinson",
                                 "Guitar Capo Sheet Music"]


def test_link_text_is_plain(scriptures):
    """link_text is the linkText as plain text: no-break spaces become spaces (the Church writes 'Isaiah\\xa060:1–3')."""
    assert song("follow-the-prophet")["scriptures"][1]["linkText"] == "Genesis\xa06–8"
    _, items = row_of(scriptures, "childrens-songbook", "110", "follow-the-prophet")
    assert [x["link_text"] for x in items if x["link_url"] == "/scriptures/ot/gen/6-8"] == ["Genesis 6–8"] * 3
    assert sorted({x["link_text"] for x in items}) == ["Daniel 6", "Doctrine and Covenants 21:4–7", "Genesis 12–50",
                                                       "Genesis 6–8", "Jonah 1–3", "Moses 5:4–12, 58–59"]


@pytest.mark.parametrize("before,after,named", [
    (">Principles</h2>", ">Doctrines</h2>", "'Doctrines'"),                  # a section this code does not know
    ('<section id="sec_nerYy">', '<section id="sec_nerYy">Loose words', "outside its paragraphs"),
])
def test_a_study_page_of_another_shape_is_refused(tmp_path, music_world, scripture_copy, before, after, named):
    """The Church changes the page: the build stops and names it, instead of leaving a part of it out."""
    from extractors import rsc
    from tests.hymns_world import build, fetch_into
    uri = next(u for u in music_world.about if "1208" in u)
    table = rsc.rows(music_world.about[uri])
    assert any(before in text for _, text in table.values())
    world = music_world.copy()
    world.about[uri] = rsc.stream({k: (kind, text.replace(before, after)) for k, (kind, text) in table.items()})
    db = tmp_path / "hymns.db"
    code, out, _ = fetch_into(db, world)
    assert code == 0, out[-800:]
    code, out = build(db, scripture_copy)
    assert code != 0 and uri in out and named in out, out[-800:]
