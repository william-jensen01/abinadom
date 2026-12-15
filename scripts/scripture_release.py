#!/usr/bin/env python3
"""Install a built scripture.db from a GitHub release of this repo, or prepare one for publishing.

    scripture_release.py install [--tag TAG] [--force] [--db PATH] [--base-url URL] [--api-url URL]
    scripture_release.py prepare [--db PATH] [--out DIR] [--api-url URL]

A release is tagged scripture-sci<N>-<YYYYMMDD>-<build_id[:8]>: N is the SCI release whose core.<N>.db the build read
its JST rows from (build_meta.core_db_version), the date is build_meta.built_at. install takes --tag, else the newest
scripture-sci<SCI_DB_VERSION>-* release, and checks that the file's build_meta names the tag's SCI release too. The
rest is db_release.py's install and prepare.

--db defaults to $SCI_DB_DIR/scripture.db, else db/scripture.db; --out to releases/ beside it. SCRIPTURE_RELEASE_BASE_URL
and SCRIPTURE_RELEASE_API_URL override the URLs. Standard library only.
"""
import os
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent))

import db_release  # noqa: E402
from db import SCI_DB_VERSION, SCRIPTURE_DB_PATH  # noqa: E402
from db_release import FetchError, Kind, build_meta, stamp  # noqa: E402,F401
from fetch_talk_metadata import REPO  # noqa: E402

DEFAULT_BASE_URL = os.environ.get("SCRIPTURE_RELEASE_BASE_URL") or f"https://github.com/{REPO}/releases/download"
DEFAULT_API_URL = os.environ.get("SCRIPTURE_RELEASE_API_URL") or f"https://api.github.com/repos/{REPO}/releases"
TAG = re.compile(r"scripture-sci(?P<sci>\d+)-(?P<date>\d{8})-(?P<id>[0-9a-f]{8})")


def build_id_of(conn) -> str:
    from build_scriptures import build_id_of
    return build_id_of(conn)


def pick(tags: list) -> str:
    tag = db_release.newest(KIND, tags, lambda m: m.group("sci") == SCI_DB_VERSION)
    if tag is None:
        raise FetchError(f"no scripture-sci{SCI_DB_VERSION}-* release for SCI_DB_VERSION={SCI_DB_VERSION}"
                         + (f"; there are {', '.join(sorted(tags))} (pass the tag)" if tags else ""))
    return tag


def check_file(m, meta: dict):
    if m.group("sci") != SCI_DB_VERSION:
        print(f"warning: {m.group(0)} was built with the JST rows of SCI {m.group('sci')}; "
              f"SCI_DB_VERSION is {SCI_DB_VERSION}")
    if meta.get("core_db_version") != m.group("sci"):
        raise FetchError(f"{m.group(0)}: the file says SCI {meta.get('core_db_version')}")


def notes(meta: dict) -> str:
    sci = meta["core_db_version"]
    return (f"scripture.db built from {meta.get('raw_pages', '?')} Church scripture pages, with the JST rows of SCI "
            f"release {sci} (core.{sci}.db).\n\nInstall: `scripts/setup_data.py scriptures --from-release`")


KIND = Kind(db_file="scripture.db", tag=TAG,
            tag_of=lambda meta: f"scripture-sci{meta.get('core_db_version')}-{stamp(meta, 'core_db_version')}",
            build_id_of=build_id_of, pick=pick, check_file=check_file, notes=notes,
            title=lambda meta: f"Scriptures: SCI {meta['core_db_version']}, build {meta['build_id'][:8]}")
ASSET = KIND.asset


def main(argv=None) -> int:
    return db_release.main(KIND, __doc__, SCRIPTURE_DB_PATH, DEFAULT_BASE_URL, DEFAULT_API_URL,
                           "the newest for SCI_DB_VERSION", argv)


if __name__ == "__main__":
    sys.exit(main())
