"""The real hymns.db.

build_hymns.py runs on a temp copy of the real hymns.db (SCI_TEST_HYMNS_DB, else the db dir's: DB_DIR or
SCI_TEST_DB_DIR) against a copy of the real scripture.db; a missing hymns.db fails these tests unless
SCI_TEST_SKIP_REAL_DB=1 (tests/scripture_world.py).
Properties across every song, checked against the Church responses the fetch stored in hymns.db's raw layer
(raw_latest). No count is hard-coded: every expected count is read from the stored songBookData responses. The rules
themselves (text, links, arrangements) are tested on real examples in test_hymns_build.py."""
import json
import re

import pytest

from tests.hymns_world import BOOKS, dbs_at, stored_listing
from tests.scripture_world import blob, call_tools, q

ARRANGEMENT_SUFFIXES = ("-mens-choir", "-women", "-men")   # fact: slugs of the choir arrangements in hymns, live


@pytest.fixture(scope="module")
def full(full_hymns_built):
    db = full_hymns_built

    def raw(endpoint, identifier):
        rows = q(db, "SELECT json FROM raw_latest WHERE endpoint=? AND identifier=? AND lang='eng'",
                 (endpoint, identifier))
        assert rows, f"raw_latest has no {endpoint} response for {identifier}"
        return json.loads(rows[0][0])

    lists = {b: raw("songBookData", b)["data"][0]["songList"] for b in BOOKS}
    listing = {b: stored_listing(db, b) for b in BOOKS}
    assert all(listing.values()), f"raw_latest has no songsFilteredList for {[b for b in BOOKS if not listing[b]]}"
    entries = {(b, e["songNumber"]): e for b in BOOKS for e in listing[b]["data"]}
    songs = {s["slug"]: raw("song", s["slug"])["data"] for b in BOOKS for s in lists[b]}
    return db, lists, listing, entries, songs


@pytest.fixture(scope="module")
def records(full, weaviate_env, scripture_copy):
    """get_hymn for every listed (book, number): {(book, number): result}."""
    db, lists, *_ = full
    _, env = weaviate_env
    keys = [(b, s["songNumber"]) for b in BOOKS for s in lists[b]]
    with dbs_at(db, scripture_copy):
        out = call_tools(env, [("get_hymn", {"book": b, "number": n}) for b, n in keys])
    return dict(zip(keys, out))


def test_stored_lists_are_complete(full):
    _, lists, listing, entries, songs = full
    for b in BOOKS:
        sl = lists[b]
        assert sl, f"{b}: empty song list"
        assert listing[b]["total"] == len(listing[b]["data"]) == len(sl), \
            f"{b}: songsFilteredList total {listing[b]['total']}, {len(listing[b]['data'])} entries, songBookData {len(sl)}"
        assert {(s["slug"], s["songNumber"]) for s in sl} == {(e["slug"], e["songNumber"]) for e in listing[b]["data"]}
    print({b: len(lists[b]) for b in BOOKS})


def test_one_record_per_listed_song(full, records):
    db, lists, *_ = full
    rows = q(db, "SELECT book_slug, number, slug, lang FROM hymn")
    want = {(b, s["songNumber"], s["slug"], "eng") for b in BOOKS for s in lists[b]}
    got = set(rows)
    assert len(rows) == len(got), "duplicate hymn rows"
    assert got == want, f"hymn rows vs the stored book lists: missing {sorted(want - got)[:5]}, extra {sorted(got - want)[:5]}"
    # fact: the slug when-i-am-baptized is HFHC #1054 and Children's Songbook #103 (live 2026-12-12)
    assert {(b, n) for b, n, s, _ in rows if s == "when-i-am-baptized"} >= {("hymns-for-home-and-church", "1054"),
                                                                            ("childrens-songbook", "103")}
    bad = [f"{b} #{n}: {blob(r)[:120]}" for (b, n), r in records.items()
           if not (isinstance(r, dict) and "stanzas" in r and (r["book"], r["number"], r["lang"]) == (b, n, "eng"))]
    assert not bad, f"{len(bad)} listed songs are not one get_hymn record: {bad[:10]}"


def test_every_record_holds_what_the_church_published(full, records):
    """Per record: stanzas are the non-Instructions verses, notes the Instructions ones that hold more than the
    "About this hymn" link, in the Church's order; about is the page that link leads to; media
    are the assets; topics the tags as published; section and tune as published; the title has no markup."""
    _, lists, listing, entries, songs = full
    bad = []
    for (b, n), r in records.items():
        e = entries[(b, n)]
        song = songs[e["slug"]]
        verses = [v["verseType"] for v in song["verses"]]
        problems = []
        if [s["type"] for s in r["stanzas"]] != [t for t in verses if t != "Instructions"]:
            problems.append("stanzas")
        instructions = [re.sub(r"<[^>]+>|\s", "", v["verseBody"]) for v in song["verses"]
                        if v["verseType"] == "Instructions"]
        if len(r.get("notes") or []) != sum(t != "Aboutthishymn" for t in instructions) \
                or any("About this hymn" in t for t in r.get("notes") or []):
            problems.append("notes")
        page = re.search(r'/study(/manual/[^"?]+)[^"]*"[^>]*>About this hymn<', json.dumps(song).replace('\\"', '"'))
        if (r.get("about") or {}).get("url") != (
                page and f"https://www.churchofjesuschrist.org/study{page[1]}?lang=eng"):
            problems.append("about")
        if {(m["type"], m["url"]) for m in r["media"]} != {(a["assetType"], a["distributionUrl"]) for a in song["assets"]} \
                or len(r["media"]) != len(song["assets"]):
            problems.append("media")
        if r["topics"] != e["tags"]:
            problems.append("topics")
        if r["section"] != e["bookSectionTitle"]:
            problems.append("section")
        if r["tune"] != (song["tunes"][0]["name"] if song["tunes"] else None):
            problems.append("tune")
        if not r["title"] or re.search(r"[<>]", r["title"]):
            problems.append("title")
        if problems:
            bad.append(f"{b} #{n}: {', '.join(problems)}")
    assert not bad, f"{len(bad)} records differ from the Church data: {bad[:10]}"


def test_every_scripture_link_is_resolved_or_reported(full, records):
    _, lists, listing, entries, songs = full
    bad, unresolved, total = [], [], 0
    for (b, n), r in records.items():
        for link in songs[entries[(b, n)]["slug"]]["scriptures"]:
            total += 1
            mine = [x for x in r["scriptures"] if x["link_url"] == link["linkUrl"]]
            ok = [x for x in mine if x.get("reference")]
            why = [x["unresolved"] for x in mine if "unresolved" in x]
            if not mine or any(not (isinstance(w, str) and w.strip()) for w in why):
                bad.append(f"{b} #{n} {link['linkUrl']}: dropped, or unresolved without a reason")
            unresolved += [f"{b} #{n} {link['linkUrl']}: {w}" for w in why]
            for x in ok:
                whole = ":" not in x["reference"]
                if whole != (x.get("whole_chapter") is True) or whole != (x.get("verse_start") is None):
                    bad.append(f"{b} #{n} {link['linkUrl']}: {x['reference']} whole_chapter {x.get('whole_chapter')}, "
                               f"verse_start {x.get('verse_start')}")
    print(f"{total} links, {len(unresolved)} unresolved:", *unresolved[:30], sep="\n  ")
    assert total > 0
    assert not bad, f"{len(bad)} links: {bad[:10]}"


def _spans_of_link_text(text: str):
    """(book name, [(chapter, first verse or None, last verse or None)]) of the Church's printed reference, e.g.
    "3 Nephi 1:13–15, 19–21", "Matthew 25:21 (14–30)" (the parenthesised part is context), "Genesis 12–50"; None
    when the text has another form."""
    text = re.sub(r"\s*\([^)]*\)\s*$", "", " ".join(text.replace("\xa0", " ").split()))
    m = re.fullmatch(r"(.+?) (\d+)(?:–(\d+))?(?::(.+))?", text)
    if not m:
        return None
    book, chapter, last_chapter, verses = m.group(1), int(m.group(2)), m.group(3), m.group(4)
    if verses is None:
        return book, [(c, None, None) for c in range(chapter, int(last_chapter or chapter) + 1)]
    if last_chapter:
        return None
    spans = []
    for part in verses.split(", "):
        v = re.fullmatch(r"(\d+)(?:–(\d+))?", part)
        if not v:
            return None
        spans.append((chapter, int(v.group(1)), int(v.group(2) or v.group(1))))
    return book, spans


def _page_links(record: dict) -> list:
    """The links only the hymn's "About the Hymns" page lists, in the song record's form."""
    return [dict(linkText=t, linkUrl=u) for t, u in dict.fromkeys(
        (x["link_text"], x["link_url"]) for x in record["scriptures"] if x.get("from_about"))]


def test_every_link_matches_the_churchs_printed_reference(full, records, scripture_copy):
    """Each link carries the Church's printed reference (linkText) beside its URL: two sources. The references built
    from the URL must name the same book, chapters and verses as the printed one, for every link. Of a study page's
    link, the spans the song record lists itself are not repeated."""
    from db.scripture import open_scripture_db
    from tools.scripture_tools import ScriptureStore
    resolver = ScriptureStore.open(open_scripture_db(str(scripture_copy))).resolver
    _, lists, listing, entries, songs = full
    unparsed, wrong, total = [], [], 0
    for (b, n), r in records.items():
        own = {(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end")) for x in r["scriptures"]
               if x.get("reference") and not x.get("from_about")}
        page_links = _page_links(r)
        for link in songs[entries[(b, n)]["slug"]]["scriptures"] + page_links:
            total += 1
            where = f"{b} #{n} {link['linkText']!r} {link['linkUrl']}"
            words = link["linkText"].removeprefix("Joseph Smith Translation, ")
            jst = "" if words == link["linkText"] else "JST "
            printed = _spans_of_link_text(words)
            found = printed and resolver.resolve(printed[0])
            if not printed or not found or found[1]:
                unparsed.append(where)
                continue
            want = sorted(ref for span in printed[1] if (ref := (jst + found[0]["cite_abbr"], *span)) not in own
                          or link not in page_links)
            got = sorted((x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end") or x.get("verse_start"))
                         for x in r["scriptures"] if x["link_url"] == link["linkUrl"] and x.get("reference"))
            if got != want:
                wrong.append(f"{where}: printed {want}, built {got}")
    print(f"{total} links, {len(unparsed)} printed references in another form:", *unparsed, sep="\n  ")
    assert total > 0
    assert not wrong, f"{len(wrong)} of {total} links disagree with the Church's printed reference:\n" + "\n".join(wrong[:20])
    assert not unparsed, f"{len(unparsed)} printed references this test cannot read:\n" + "\n".join(unparsed[:20])


def test_links_work_both_ways(full, records, weaviate_env, scripture_copy):
    """get_verse on each resolved reference accepts it under the same reference and lists every hymn with a link to
    exactly that span (with that reference in its refs, or its chapter with whole_chapter when the hymn links the
    whole chapter), and lists only hymns that link some verse of the request."""
    db = full[0]
    links = {}                       # (book, chapter) -> {(hymn book, number): [(first, last) or None]}
    chapter_ref = {}                 # (book, chapter) -> the chapter's reference, from a whole-chapter link
    for k, r in records.items():
        for x in r["scriptures"]:
            if x.get("reference"):
                links.setdefault((x["book"], x["chapter"]), {}).setdefault(k, []).append(
                    None if x.get("whole_chapter") else (x["verse_start"], x["verse_end"]))
                if x.get("whole_chapter"):
                    chapter_ref[(x["book"], x["chapter"])] = x["reference"]
    asks = sorted({(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"), x["reference"])
                   for r in records.values() for x in r["scriptures"] if x.get("reference")}, key=str)
    assert asks, "no scripture link"
    calls = []
    for cite, chapter, lo, hi, _ in asks:
        args = {"book": cite, "chapter": chapter, "include_footnotes": False}
        if lo is not None:
            args.update(verse_start=lo, verse_end=hi)
        calls.append(("get_verse", args))
    _, env = weaviate_env
    with dbs_at(db, scripture_copy):
        outs = call_tools(env, calls)
    bad = []
    for (cite, chapter, lo, hi, ref), out in zip(asks, outs):
        if not isinstance(out, dict) or out.get("reference") != ref:
            bad.append(f"get_verse rejects {ref} or names it otherwise: {blob(out)[:100]}")
            continue
        listed = {(h["book"], h["number"]): h for h in out.get("hymns", [])}
        bad += [f"{ref}: {k} names a verse twice: {h['refs']}" for k, h in listed.items()
                if len(set(h["refs"])) != len(h["refs"])]
        span = (lo, hi) if lo is not None else None
        for k, spans in links[(cite, chapter)].items():
            whole = None in spans
            if span in spans or whole:
                h = listed.get(k)
                if h is None:
                    bad.append(f"{ref}: {k} links it but is not listed")
                elif whole and (h["refs"] != [chapter_ref[(cite, chapter)]] or h.get("whole_chapter") is not True):
                    bad.append(f"{ref}: {k} links the whole chapter, listed as {h}")
                elif not whole and (ref not in h["refs"] or h.get("whole_chapter")):
                    bad.append(f"{ref}: {k} listed as {h}")
        for k in listed:
            spans = links[(cite, chapter)].get(k, [])
            if not any(s is None or span is None or (s[0] <= hi and s[1] >= lo) for s in spans):
                bad.append(f"{ref}: {k} is listed but links no verse of it")
    print(f"{len(asks)} references checked")
    assert not bad, f"{len(bad)} inconsistencies: {bad[:10]}"


def test_hymn_links_are_stored_by_book_chapter_verse(full, records):
    """hymn_link holds every resolved reference by book, chapter and verses."""
    db = full[0]

    def key(b, c, vs, ve):
        return b, c, vs, (ve or vs) if vs is not None else None
    want = {key(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"))
            for r in records.values() if isinstance(r, dict) for x in r.get("scriptures") or [] if x.get("reference")}
    got = {key(*row) for row in q(db, "SELECT book, chapter, verse_start, verse_end FROM hymn_link")}
    assert want and got == want, f"missing {sorted(want - got, key=str)[:5]}, extra {sorted(got - want, key=str)[:5]}"


def test_arrangement_pairs(full, records):
    """arrangement_of and arrangements agree, both in Hymns (1985), and each pair is a choir-suffix slug and a slug
    without one sharing the title."""
    _, lists, listing, entries, songs = full
    got = set()
    for (b, n), r in records.items():
        if r.get("arrangement_of"):
            assert b == "hymns" and r["arrangement_of"]["book"] == "hymns", f"{b} #{n}: {r['arrangement_of']}"
            got.add((n, r["arrangement_of"]["number"]))
    back = {(a["number"], n) for (b, n), r in records.items() for a in r.get("arrangements") or []}
    assert back == got, f"arrangements (the congregational side): missing {sorted(got - back)}, extra {sorted(back - got)}"
    assert {("328", "13"), ("312", "23"), ("316", "108"), ("323", "324")} <= got     # fact: listing slugs and titles
    assert ("174", "173") not in got and ("173", "174") not in got                   # alternate tunes, no suffix
    for arr, cong in got:
        a, c = entries[("hymns", arr)], entries[("hymns", cong)]
        assert a["slug"].endswith(ARRANGEMENT_SUFFIXES) and not c["slug"].endswith(ARRANGEMENT_SUFFIXES), (a, c)
        assert a["title"] == c["title"], (a["title"], c["title"])
    print(f"{len(got)} arrangement pairs")


def test_colliding_numbers(full, weaviate_env, scripture_copy):
    db = full[0]
    _, env = weaviate_env
    with dbs_at(db, scripture_copy):
        (two,) = call_tools(env, [("get_hymn", {"number": "2"})])
    # fact: #2 is "The Spirit of God" in Hymns and "I Am a Child of God" in the Children's Songbook; HFHC numbers
    # start at 1001 (songBookData, live 2026-12-12)
    assert {(m["book"], m["number"], m["title"]) for m in two["matches"]} == {
        ("hymns", "2", "The Spirit of God"), ("childrens-songbook", "2", "I Am a Child of God")}


def test_numbers_match_exactly(full, weaviate_env, scripture_copy):
    """Every number, and every lettered number's bare prefix, looked up without a book: the books with that exact
    number string, never a lettered one. Hymns has #20; the Children's Songbook only #20a/#20b."""
    db, lists, *_ = full
    books_of = {}
    for b in BOOKS:
        for s in lists[b]:
            books_of.setdefault(s["songNumber"], set()).add(b)
    asks = sorted(set(books_of) | {re.sub(r"[a-z]+$", "", n) for n in books_of})
    _, env = weaviate_env
    with dbs_at(db, scripture_copy):
        outs = call_tools(env, [("get_hymn", {"number": n}) for n in asks])
    bad = []
    for n, r in zip(asks, outs):
        want = {(b, n) for b in books_of.get(n, ())}
        got = {(m["book"], m["number"]) for m in r["matches"]} if isinstance(r, dict) and "matches" in r else \
            ({(r.get("book"), r.get("number"))} if isinstance(r, dict) else set())
        if got != want:
            bad.append(f"number {n!r}: {sorted(got)} != {sorted(want)}")
    # fact: Hymns #20 is god-of-power-god-of-right; the Children's Songbook has #20a and #20b, no #20 (live 2026-12-12)
    assert books_of.get("20") == {"hymns"} and {"20a", "20b"} <= set(books_of)
    assert not bad, f"{len(bad)} numbers: {bad[:10]}"


def test_title_lookup_ignores_case_and_apostrophe_style(full, weaviate_env, scripture_copy):
    """Every title with an apostrophe, typed with the other apostrophe and in lower case, finds its hymn."""
    db = full[0]
    titled = [((b, n), t) for b, n, t in q(db, "SELECT book_slug, number, title FROM hymn") if re.search(r"[’']", t)]
    assert titled, "fact: titles such as “God’s Daily Care” carry an apostrophe"
    swap = {ord("’"): "'", ord("'"): "’"}
    _, env = weaviate_env
    with dbs_at(db, scripture_copy):
        outs = call_tools(env, [("get_hymn", {"title": t.translate(swap).lower()}) for _, t in titled])
    bad = []
    for (k, title), r in zip(titled, outs):
        got = {(m["book"], m["number"]) for m in r["matches"]} if isinstance(r, dict) and "matches" in r else \
            ({(r.get("book"), r.get("number"))} if isinstance(r, dict) else set())
        if k not in got:
            bad.append(f"{title!r} as {title.translate(swap).lower()!r}: {blob(r)[:80]}")
    print(f"{len(titled)} titles with an apostrophe")
    assert not bad, f"{len(bad)} titles: {bad[:10]}"
