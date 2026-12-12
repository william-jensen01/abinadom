"""The real hymns.db (docs/hymns/ACCEPTANCE.md AC21).

build_hymns.py runs on a temp copy of the real hymns.db (SCI_TEST_HYMNS_DB, else the db dir's: DB_DIR or
SCI_TEST_DB_DIR) against a copy of the real scripture.db; a missing hymns.db fails these tests unless
SCI_TEST_SKIP_REAL_DB=1 (tests/scripture_world.py).
Independent reference: the Church responses the fetch stored in hymns.db's raw layer (raw_latest), parsed here.
No count is hard-coded: every expected count is read from the stored songBookData responses."""
import json
import re

import pytest

from tests.hymns_world import (BOOKS, arrangement_pairs, dbs_at, expected_link_refs, expected_link_spans,
                               expected_notes, expected_stanzas, expected_verse_hymn, lines_of, norm_ws, paragraphs,
                               plain, same_link, stanza_key, stored_listing)
from tests.scripture_world import blob, call_tools, q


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


def test_one_record_per_listed_song(full):
    db, lists, *_ = full
    rows = q(db, "SELECT book_slug, number, slug, lang FROM hymn")
    want = {(b, s["songNumber"], s["slug"], "eng") for b in BOOKS for s in lists[b]}
    got = set(rows)
    assert len(rows) == len(got), "duplicate hymn rows"
    assert got == want, f"hymn rows vs the stored book lists: missing {sorted(want - got)[:5]}, extra {sorted(got - want)[:5]}"
    # fact: the slug when-i-am-baptized is HFHC #1054 and Children's Songbook #103 (live 2026-12-12)
    assert {(b, n) for b, n, s, _ in rows if s == "when-i-am-baptized"} >= {("hymns-for-home-and-church", "1054"),
                                                                            ("childrens-songbook", "103")}


def test_every_record_matches_the_church_data(full, records):
    _, lists, listing, entries, songs = full
    bad = []
    for (b, n), r in records.items():
        e, song = entries[(b, n)], songs[entries[(b, n)]["slug"]]
        if not (isinstance(r, dict) and "stanzas" in r):
            bad.append(f"{b} #{n}: {blob(r)[:120]}")
            continue
        problems = []
        if r["title"] != plain(song["title"]):
            problems.append("title")
        if r["section"] != e["bookSectionTitle"]:
            problems.append("section")
        if sorted(r.get("topics") or []) != sorted(e["tags"]):
            problems.append("topics")
        want = expected_stanzas(song)
        if [stanza_key(s) + (tuple(lines_of(s["text"])),) for s in r["stanzas"]] != \
                [(s["type"], s["number"], tuple(" ".join(x.split()) for x in s["lines"])) for s in want]:
            problems.append("stanzas")
        if [" ".join(c.split()) for c in r.get("credits") or []] != paragraphs(song["fullCreditsText"]):
            problems.append("credits")
        if {(m["type"], m["url"]) for m in r.get("media") or []} != \
                {(a["assetType"], a["distributionUrl"]) for a in song["assets"]}:
            problems.append("media")
        if r.get("lang") != "eng":
            problems.append("lang")
        if [norm_ws(x) for x in r.get("notes") or []] != [norm_ws(x) for x in expected_notes(song)]:
            problems.append("notes")
        if problems:
            bad.append(f"{b} #{n}: {', '.join(problems)}")
    assert not bad, f"{len(bad)} records differ from the Church data: {bad[:10]}"


def test_every_scripture_link_is_resolved_or_reported(full, records):
    _, lists, listing, entries, songs = full
    bad, unresolved, total = [], [], 0
    for (b, n), r in records.items():
        refs = r.get("scriptures") or [] if isinstance(r, dict) else []
        for link in songs[entries[(b, n)]["slug"]]["scriptures"]:
            total += 1
            mine = [x for x in refs if same_link(x, link)]
            ok = [x["reference"] for x in mine if x.get("reference")]
            why = [x["unresolved"] for x in mine if x.get("unresolved")]
            if not ok and not (why and all(isinstance(w, str) and w.strip() for w in why)):
                bad.append(f"{b} #{n} {link['linkUrl']}: dropped, or unresolved without a reason")
                continue
            if why:
                unresolved.append(f"{b} #{n} {link['linkUrl']}: {why[0]}")
            want = expected_link_refs(link["linkUrl"])
            if want is not None and ok != want:          # parenthesised: main verses; chapter range: each chapter
                bad.append(f"{b} #{n} {link['linkUrl']}: {ok} != {want}")
            for x in mine:
                if x.get("reference") and ":" not in x["reference"] and x.get("whole_chapter") is not True:
                    bad.append(f"{b} #{n} {link['linkUrl']}: {x['reference']} is a chapter, not marked whole_chapter")
    print(f"{total} links, {len(unresolved)} unresolved:", *unresolved[:30], sep="\n  ")
    assert total > 0
    assert not bad, f"{len(bad)} links: {bad[:10]}"


def test_links_work_both_ways(full, records, weaviate_env, scripture_copy):
    """For every span any link resolves to (from the stored Church data), get_verse on it lists exactly the hymns whose
    links overlap it, each with its compact refs (user, 2026-12-12): the overlap of each linked range with the request,
    or the chapter reference with whole_chapter for a whole-chapter link."""
    db, lists, listing, entries, songs = full
    spans = {}                      # (book, number) -> [(cite, chapter, first, last)]
    for (b, n), e in entries.items():
        spans[(b, n)] = [s for link in songs[e["slug"]]["scriptures"] for s in (expected_link_spans(link["linkUrl"]) or [])]
    asks = sorted({s for v in spans.values() for s in v}, key=str)
    assert asks, "no scripture link"
    calls = []
    for cite, chapter, lo, hi in asks:
        args = {"book": cite, "chapter": chapter, "include_footnotes": False}
        if lo is not None:
            args.update(verse_start=lo, verse_end=hi)
        calls.append(("get_verse", args))
    _, env = weaviate_env
    with dbs_at(db, scripture_copy):
        outs = call_tools(env, calls)
    bad = []
    for (cite, chapter, lo, hi), out in zip(asks, outs):
        where = f"{cite} {chapter}" + (f":{lo}-{hi}" if lo is not None else "")
        if not isinstance(out, dict):
            bad.append(f"get_verse rejects {where}: {blob(out)[:100]}")
            continue
        verses = [v["verse"] for v in out["verses"]]
        rlo, rhi = (lo, hi) if lo is not None else (min(verses), max(verses))
        want = {k: w for k, v in spans.items() if (w := expected_verse_hymn(v, cite, chapter, rlo, rhi))}
        listed = {(h["book"], h["number"]): h for h in out.get("hymns", [])}
        if set(listed) != set(want):
            bad.append(f"{where}: lists {sorted(set(listed) - set(want))[:3]} extra, {sorted(set(want) - set(listed))[:3]} missing")
        for k in set(listed) & set(want):
            refs, whole = want[k]
            h = listed[k]
            if h["refs"] != refs or bool(h.get("whole_chapter")) != whole:
                bad.append(f"{where}: {k} refs {h['refs']} whole_chapter {h.get('whole_chapter')}, want {refs} {whole}")
    print(f"{len(asks)} spans checked")
    assert not bad, f"{len(bad)} inconsistencies: {bad[:10]}"


def test_hymn_links_are_stored_by_book_chapter_verse(full, records):
    """hymn_link holds every resolved reference by book, chapter and verses (user, 2026-12-12)."""
    db = full[0]

    def key(b, c, vs, ve):
        return b, c, vs, (ve or vs) if vs is not None else None
    want = {key(x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"))
            for r in records.values() if isinstance(r, dict) for x in r.get("scriptures") or [] if x.get("reference")}
    got = {key(*row) for row in q(db, "SELECT book, chapter, verse_start, verse_end FROM hymn_link")}
    assert want and got == want, f"missing {sorted(want - got, key=str)[:5]}, extra {sorted(got - want, key=str)[:5]}"


def test_arrangement_pairs(full, records):
    _, lists, listing, entries, songs = full
    pairs = arrangement_pairs(listing["hymns"]["data"])
    assert {("328", "13"), ("312", "23"), ("316", "108"), ("323", "324")} <= pairs   # fact: listing slugs and titles
    assert ("174", "173") not in pairs and ("173", "174") not in pairs               # alternate tunes, no suffix
    got = set()
    for (b, n), r in records.items():
        if isinstance(r, dict) and r.get("arrangement_of"):
            assert b == "hymns" and r["arrangement_of"]["book"] == "hymns", f"{b} #{n}: {r['arrangement_of']}"
            got.add((n, r["arrangement_of"]["number"]))
    assert got == pairs, f"arrangement_of pairs: missing {sorted(pairs - got)}, extra {sorted(got - pairs)}"
    back = {(a["number"], n) for (b, n), r in records.items() if isinstance(r, dict)
            for a in r.get("arrangements") or []}
    assert back == pairs, f"arrangements (the congregational side): missing {sorted(pairs - back)}, extra {sorted(back - pairs)}"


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
    number string, never a lettered one (user, 2026-12-12). Hymns has #20; the Children's Songbook only #20a/#20b."""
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
    """Every title with an apostrophe, typed with the other apostrophe and in lower case, finds its hymn (user,
    2026-12-12)."""
    db, lists, listing, entries, songs = full
    titled = [(k, plain(songs[e["slug"]]["title"])) for k, e in entries.items()
              if re.search(r"[’']", plain(songs[e["slug"]]["title"]))]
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
