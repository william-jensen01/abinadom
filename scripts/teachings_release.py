#!/usr/bin/env python3
"""Install a built teachings.db from a GitHub release of this repo, or prepare one for publishing.

    teachings_release.py install [--tag TAG] [--force] [--db PATH] [--base-url URL] [--api-url URL]
    teachings_release.py prepare [--db PATH] [--out DIR] [--api-url URL]

A release is tagged teachings-<YYYYMMDD>-<build_id[:8]>, the date being build_meta.built_at. It is the whole
teachings.db, raw layer included, so fetch_teachings.py run after an install fetches only the pages published since.
install takes --tag, else the teachings-* release with the newest date. The rest is db_release.py's install and
prepare; build_id comes from scripts/build_teachings.py.

--db defaults to $SCI_DB_DIR/teachings.db, else db/teachings.db; --out to releases/ beside it.
TEACHINGS_RELEASE_BASE_URL and TEACHINGS_RELEASE_API_URL override the URLs. Standard library only.
"""
import os
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent))

import db_release  # noqa: E402
from db import TEACHINGS_DB_PATH  # noqa: E402
from db_release import FetchError, Kind, build_meta, stamp  # noqa: E402,F401
from fetch_talk_metadata import REPO  # noqa: E402

DEFAULT_BASE_URL = os.environ.get("TEACHINGS_RELEASE_BASE_URL") or f"https://github.com/{REPO}/releases/download"
DEFAULT_API_URL = os.environ.get("TEACHINGS_RELEASE_API_URL") or f"https://api.github.com/repos/{REPO}/releases"
TAG = re.compile(r"teachings-(?P<date>\d{8})-(?P<id>[0-9a-f]{8})")


def build_id_of(conn) -> str:
    try:
        from build_teachings import build_id_of
    except ImportError:
        raise FetchError("scripts/build_teachings.py does not exist yet: teachings.db cannot be built or checked")
    return build_id_of(conn)


def pick(tags: list) -> str:
    tag = db_release.newest(KIND, tags)
    if tag is None:
        raise FetchError("no teachings-* release is published")
    return tag


KIND = Kind(db_file="teachings.db", tag=TAG, tag_of=lambda meta: f"teachings-{stamp(meta)}", build_id_of=build_id_of,
            pick=pick,
            notes=lambda meta: ("teachings.db: the 17 Teachings of Presidents of the Church manuals from the Church "
                                "study site, raw layer included.\n\n"
                                "Install: `scripts/setup_data.py teachings --from-release`."),
            title=lambda meta: f"Teachings of Presidents: {meta['built_at'][:10]}, build {meta['build_id'][:8]}")
ASSET = KIND.asset


def main(argv=None) -> int:
    return db_release.main(KIND, __doc__, TEACHINGS_DB_PATH, DEFAULT_BASE_URL, DEFAULT_API_URL, "the newest", argv)


if __name__ == "__main__":
    sys.exit(main())
