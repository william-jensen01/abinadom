"""The real hymns.db (docs/hymns/ACCEPTANCE.md AC21).

build_hymns.py runs on a temp copy of the real hymns.db (SCI_TEST_HYMNS_DB, else the db dir's: DB_DIR or
SCI_TEST_DB_DIR) against a copy of the real scripture.db; a missing hymns.db fails these tests unless
SCI_TEST_SKIP_REAL_DB=1 (tests/scripture_world.py).
Independent reference: the Church responses the fetch stored in hymns.db's raw layer (raw_latest), parsed here.
No count is hard-coded: every expected count is read from the stored songBookData responses."""
import json
import re

import pytest

from config.scripture_books import BOOK_CROSSWALK
from tests.hymns_world import (BOOKS, arrangement_pairs, dbs_at, expected_link_refs, expected_stanzas, lines_of,
                               paragraphs, plain, same_link, stored_listing)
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
        if [(s["type"], s.get("number"), tuple(lines_of(s["text"]))) for s in r["stanzas"]] != \
                [(s["type"], s["number"], tuple(" ".join(x.split()) for x in s["lines"])) for s in want]:
            problems.append("stanzas")
        if [" ".join(c.split()) for c in r.get("credits") or []] != paragraphs(song["fullCreditsText"]):
            problems.append("credits")
        if {(m["type"], m["url"]) for m in r.get("media") or []} != \
                {(a["assetType"], a["distributionUrl"]) for a in song["assets"]}:
            problems.append("media")
        if r.get("lang") != "eng":
            problems.append("lang")
        if problems:
            bad.append(f"{b} #{n}: {', '.join(problems)}")
    assert not bad, f"{len(bad)} records differ from the Church data: {bad[:10]}"


_RANGE = re.compile(r"^/scriptures/(?P<vol>[a-z-]+)/(?P<book>[a-z0-9-]+)/(?P<a>\d+)-(?P<b>\d+)$")


def _chapter_range_refs(url):
    """["Gen. 6", "Gen. 7", "Gen. 8"] for a chapter-range link such as /scriptures/ot/gen/6-8, else None."""
    m = _RANGE.match(url)
    cite = m and (BOOK_CROSSWALK.get((m["vol"], m["book"])) or (None,))[0]
    return [f"{cite} {c}" for c in range(int(m["a"]), int(m["b"]) + 1)] if cite else None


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
            if want is not None and ok != want:
                bad.append(f"{b} #{n} {link['linkUrl']}: {ok} != {want}")
            span = _chapter_range_refs(link["linkUrl"])
            if span is not None and ok and ok != span:   # open question 3: resolved, it is each chapter of the range
                bad.append(f"{b} #{n} {link['linkUrl']}: {ok} != {span}")
    print(f"{total} links, {len(unresolved)} unresolved:", *unresolved[:30], sep="\n  ")
    assert total > 0
    assert not bad, f"{len(bad)} links: {bad[:10]}"


def test_links_work_both_ways(full, records, weaviate_env, scripture_copy):
    """For every resolved reference of every hymn, get_verse on it lists that hymn, and every hymn get_verse lists has
    a resolved reference covering one of the requested verses (or the chapter)."""
    db = full[0]
    _, env = weaviate_env
    by_ref: dict = {}
    for key, r in records.items():
        for x in (r.get("scriptures") or []) if isinstance(r, dict) else []:
            if x.get("reference"):
                by_ref.setdefault((x["book"], x["chapter"], x.get("verse_start"), x.get("verse_end"), x["reference"]),
                                  set()).add(key)
    assert by_ref, "no resolved scripture reference"
    refs = sorted(by_ref, key=str)
    calls = []
    for book, chapter, vs, ve, _ in refs:
        args = {"book": book, "chapter": chapter, "include_footnotes": False}
        if vs is not None:
            args.update(verse_start=vs, verse_end=ve if ve is not None else vs)
        calls.append(("get_verse", args))
    with dbs_at(db, scripture_copy):
        outs = call_tools(env, calls)

    def covers(rec, cite, chapter, verses):
        for x in rec.get("scriptures") or []:
            if not x.get("reference") or x["chapter"] != chapter or not x["reference"].startswith(cite + " "):
                continue
            if x.get("whole_chapter") or x.get("verse_start") is None:
                return True
            lo, hi = x["verse_start"], x.get("verse_end") or x["verse_start"]
            if any(lo <= v <= hi for v in verses):
                return True
        return False

    bad = []
    for (book, chapter, vs, ve, ref), out in zip(refs, outs):
        if not isinstance(out, dict):
            bad.append(f"get_verse rejects {ref}: {blob(out)[:100]}")
            continue
        cite = ref.rsplit(" ", 1)[0]
        listed = {(h["book"], h["number"]): h for h in out.get("hymns", [])}
        for key in by_ref[(book, chapter, vs, ve, ref)]:
            h = listed.get(key)
            if h is None:
                bad.append(f"{ref}: {key} links it but get_verse does not list it")
            elif vs is None:
                if not (h.get("whole_chapter") is True and f"{cite} {chapter}" in h["refs"]):
                    bad.append(f"{ref}: {key} is a whole-chapter link, refs {h['refs']}")
            else:
                need = {f"{cite} {chapter}:{v}" for v in range(vs, (ve or vs) + 1)}
                if not need <= set(h["refs"]):
                    bad.append(f"{ref}: {key} refs {h['refs']} lack {sorted(need - set(h['refs']))[:3]}")
        verses = [v["verse"] for v in out["verses"]]
        for key in listed:
            if key not in records or not covers(records[key], cite, chapter, verses):
                bad.append(f"{ref}: get_verse lists {key}, which has no reference covering it")
    assert not bad, f"{len(bad)} inconsistencies: {bad[:10]}"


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
