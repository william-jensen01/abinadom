#!/usr/bin/env python3
"""Re-record tests/fixtures/hymns/ from the live Church music API.

For every song the manifest.json in --dir names, this saves the song record (song.<slug>.json), and for each
book the whole song list (songBookData.<book>.json) and the book's listing cut to the manifest's songs
(listing.<book>.json). Song records and song lists are saved exactly as the API sent them. The "About the Hymns" page
a song links is saved as about/<page>.rsc, cut to the rows extractors/rsc.py reads. It does not check their
shape: run the hymns tests afterwards, which put the new files through fetch_hymns.py's checks and the build, and
review the diff. The tests' "fact:" comments may then need updating.

  --dir PATH   where to write (default tests/fixtures/hymns)

Exits non-zero, naming the request, when a request fails or a manifest song is no longer listed.
"""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config.hymn_books import BOOKS, LANG  # noqa: E402
from extractors import hymn_about, rsc  # noqa: E402
from scripts.fetch_hymns import PAGE_SIZE  # noqa: E402
from scripts.record_teachings_fixtures import cut as cut_to_rows  # noqa: E402
from utils import church_api, study_pages  # noqa: E402

FIXTURE_DIR = Path(ROOT) / "tests" / "fixtures" / "hymns"


class RecordError(Exception):
    pass


def get(session, typ: str, identifier: str) -> str:
    resp = church_api.get_music(session, typ, identifier, LANG)
    if resp.status_code != 200:
        raise RecordError(f"{typ} {identifier}: HTTP {resp.status_code}")
    return resp.text


def listing(session, book: str, slugs: set) -> dict:
    """The book's songsFilteredList, every page read, with data cut to `slugs` (API order kept)."""
    first, entries = None, []
    while first is None or len(entries) < first["total"]:
        query = {"lang": LANG, "limit": PAGE_SIZE, "offset": len(entries), "orderByKey": ["bookSongPosition"],
                 "bookQueryList": [book]}
        page = json.loads(get(session, "songsFilteredList", json.dumps(query, separators=(",", ":"))))
        first = first or page
        if not page.get("data"):
            break
        entries += page["data"]
    kept = [e for e in entries if e.get("slug") in slugs]
    missing = slugs - {e.get("slug") for e in kept}
    if missing:
        raise RecordError(f"songsFilteredList {book} no longer lists {', '.join(sorted(missing))}")
    return dict(first, data=kept)


def record(out: Path) -> None:
    manifest = json.loads((out / "manifest.json").read_text())
    session = church_api.fresh_session()
    for book in BOOKS:
        songs = manifest["books"][book]
        listed = json.loads(text := get(session, "songBookData", book))["data"][0]["songList"]
        gone = [f"{s['slug']} #{s['number']}" for s in songs
                if not any((x.get("slug"), x.get("songNumber")) == (s["slug"], s["number"]) for x in listed)]
        if gone:
            raise RecordError(f"songBookData {book} no longer lists {', '.join(gone)}: update manifest.json")
        (out / f"songBookData.{book}.json").write_text(text, encoding="utf-8")
        cut = listing(session, book, {s["slug"] for s in songs})
        (out / f"listing.{book}.json").write_text(json.dumps(cut, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        for s in songs:
            song = get(session, "song", s["slug"])
            (out / f"song.{s['slug']}.json").write_text(song, encoding="utf-8")
            if uri := hymn_about.page_uri(json.loads(song)["data"]):
                path = out / "about" / f"{uri.rsplit('/', 1)[1]}.rsc"
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(cut_to_rows(study_pages.get(session, uri, LANG), rsc.PAGE_KEYS).encode("utf-8"))
        print(f"{book}: {len(songs)} songs recorded")
    manifest["captured"] = date.today().isoformat()
    manifest["source"] = f"{church_api.MUSIC_API_URL} (live)"
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=FIXTURE_DIR, help="where to write (default tests/fixtures/hymns)")
    args = ap.parse_args(argv)
    try:
        record(args.dir)
    except (RecordError, study_pages.PageError, OSError, ValueError, KeyError, IndexError) as e:
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print("done: now run the hymns tests (pipenv run python -m pytest tests/test_hymns_*.py) and review the diff")
    return 0


if __name__ == "__main__":
    sys.exit(main())
