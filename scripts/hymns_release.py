#!/usr/bin/env python3
"""Install a built hymns.db from a GitHub release of this repo, or prepare one for publishing.

    hymns_release.py install [--tag TAG] [--force] [--db PATH] [--base-url URL] [--api-url URL]
    hymns_release.py prepare [--db PATH] [--out DIR] [--api-url URL]

A release is tagged hymns-<YYYYMMDD>-<build_id[:8]>, the date being build_meta.built_at. It is the whole hymns.db, raw
layer included, so fetch_hymns.py run after an install fetches only the songs published since. install takes --tag,
else the hymns-* release with the newest date. The rest is db_release.py's install and prepare.

--db defaults to $SCI_DB_DIR/hymns.db, else db/hymns.db; --out to releases/ beside it. HYMNS_RELEASE_BASE_URL and
HYMNS_RELEASE_API_URL override the URLs. Standard library only.
"""
import os
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent))

import db_release  # noqa: E402
from db import HYMNS_DB_PATH  # noqa: E402
from db_release import FetchError, Kind, build_meta, stamp  # noqa: E402,F401
from fetch_talk_metadata import REPO  # noqa: E402

DEFAULT_BASE_URL = os.environ.get("HYMNS_RELEASE_BASE_URL") or f"https://github.com/{REPO}/releases/download"
DEFAULT_API_URL = os.environ.get("HYMNS_RELEASE_API_URL") or f"https://api.github.com/repos/{REPO}/releases"
TAG = re.compile(r"hymns-(?P<date>\d{8})-(?P<id>[0-9a-f]{8})")


def build_id_of(conn) -> str:
    from build_hymns import build_id_of
    return build_id_of(conn)


def pick(tags: list) -> str:
    tag = db_release.newest(KIND, tags)
    if tag is None:
        raise FetchError("no hymns-* release is published")
    return tag


KIND = Kind(db_file="hymns.db", tag=TAG, tag_of=lambda meta: f"hymns-{stamp(meta)}", build_id_of=build_id_of,
            pick=pick,
            notes=lambda meta: ("hymns.db: Hymns for Home and Church, Hymns (1985) and the Children's Songbook from "
                                "the Church music API, raw layer included.\n\n"
                                "Install: `scripts/setup_data.py hymns --from-release`, then "
                                "`scripts/setup_data.py hymns` to add songs published since."),
            title=lambda meta: f"Hymns: {meta['built_at'][:10]}, build {meta['build_id'][:8]}")
ASSET = KIND.asset


def main(argv=None) -> int:
    return db_release.main(KIND, __doc__, HYMNS_DB_PATH, DEFAULT_BASE_URL, DEFAULT_API_URL, "the newest", argv)


if __name__ == "__main__":
    sys.exit(main())
