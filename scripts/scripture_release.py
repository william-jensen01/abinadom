#!/usr/bin/env python3
"""Install a built scripture.db from a GitHub release of this repo, or prepare one for publishing.

    scripture_release.py install [--tag TAG] [--force] [--db PATH] [--base-url URL] [--api-url URL]
    scripture_release.py prepare [--db PATH] [--out DIR] [--api-url URL]

A release is tagged scripture-sci<N>-<YYYYMMDD>-<build_id[:8]>: N is the SCI release whose core.<N>.db the build read
its JST rows from (build_meta.core_db_version), the date is build_meta.built_at. Its files are fetched from the
public GitHub release download URLs (no token), as fetch_talk_metadata.py fetches the talk metadata:

    <base>/<tag>/scripture.db.gz   <base>/<tag>/SHA256SUMS

install   takes --tag, else the newest scripture-sci<SCI_DB_VERSION>-* release in GitHub's public release list
          (<api-url>, newest date in the tag). A scripture.db with the tag's build_id is kept without downloading;
          one with another build is replaced only with --force. The download's sha256 must match SHA256SUMS, it must
          unpack to a SQLite file whose build_meta names the tag's build and SCI release, and its tables must hash to
          that build_id. Only then is it moved over the db, so a failed run leaves the db as it was.
prepare   checks that the db's tables hash to its build_id, snapshots it (SQLite backup), and writes
          <out>/<tag>/scripture.db.gz, SHA256SUMS and NOTES.md, then prints the `gh release create` command that
          publishes them (gh is not in the image; run it on the host). A tag already in the release list is left alone.

--db defaults to $SCI_DB_DIR/scripture.db, else db/scripture.db; --out to releases/ beside it. SCRIPTURE_RELEASE_BASE_URL
and SCRIPTURE_RELEASE_API_URL override the URLs. Standard library only.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent))

from db import SCI_DB_VERSION, SCRIPTURE_DB_PATH  # noqa: E402
from fetch_sci import FetchError, download  # noqa: E402
from fetch_talk_metadata import REPO, expected_sha, get  # noqa: E402

DEFAULT_BASE_URL = os.environ.get("SCRIPTURE_RELEASE_BASE_URL") or f"https://github.com/{REPO}/releases/download"
DEFAULT_API_URL = os.environ.get("SCRIPTURE_RELEASE_API_URL") or f"https://api.github.com/repos/{REPO}/releases"
ASSET = "scripture.db.gz"
TAG = re.compile(r"scripture-sci(\d+)-(\d{8})-([0-9a-f]{8})")
SQLITE_HEADER = b"SQLite format 3\x00"
PER_PAGE = 100


def build_meta(path) -> dict:
    """build_meta of a scripture.db, opened read-only. {} when the file has none."""
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        return dict(conn.execute("SELECT key, value FROM build_meta"))
    except sqlite3.DatabaseError:
        return {}
    finally:
        conn.close()


def check_build_id(path, meta: dict):
    """The build_id recomputed from the normalized tables must equal build_meta's."""
    from build_scriptures import build_id_of
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        actual = build_id_of(conn)
    finally:
        conn.close()
    if actual != meta.get("build_id"):
        raise FetchError(f"{path}: build_meta says build_id {meta.get('build_id')}, its tables hash to {actual}")


def tag_of(meta: dict) -> str:
    missing = [k for k in ("build_id", "core_db_version", "built_at") if not meta.get(k)]
    if missing:
        raise FetchError(f"build_meta lacks {', '.join(missing)}: run build_scriptures.py first")
    return f"scripture-sci{meta['core_db_version']}-{meta['built_at'][:10].replace('-', '')}-{meta['build_id'][:8]}"


def listed_tags(api: str) -> list:
    """Every non-draft scripture release tag in GitHub's public release list, in list order (newest first)."""
    tags, page = [], 1
    while True:
        url = f"{api}{'&' if '?' in api else '?'}per_page={PER_PAGE}&page={page}"
        body = get(url)
        if body is None:
            raise FetchError(f"{url} not found (404): cannot list releases")
        try:
            releases = json.loads(body)
        except ValueError as e:
            raise FetchError(f"{url} did not return JSON: {e}")
        if not isinstance(releases, list):
            raise FetchError(f"{url} did not return a list of releases")
        tags += [str(r.get("tag_name")) for r in releases if TAG.fullmatch(str(r.get("tag_name"))) and not r.get("draft")]
        if not releases:
            return tags
        page += 1


def newest(tags: list, sci: str):
    """The tag for SCI release `sci` with the newest date; on a tie, the one listed first (GitHub lists newest first)."""
    ours = [(TAG.fullmatch(t).group(2), -i, t) for i, t in enumerate(tags) if TAG.fullmatch(t).group(1) == sci]
    return max(ours)[2] if ours else None


# ----------------------------------------------------------------------------- install
def install(db: str, tag, force: bool, base: str, api: str) -> int:
    if tag is None:
        tags = listed_tags(api)
        tag = newest(tags, SCI_DB_VERSION)
        if tag is None:
            raise FetchError(f"no scripture-sci{SCI_DB_VERSION}-* release for SCI_DB_VERSION={SCI_DB_VERSION}"
                             + (f"; there are {', '.join(sorted(tags))} (pass the tag)" if tags else ""))
    m = TAG.fullmatch(tag)
    if not m:
        raise FetchError(f"{tag} is not a scripture-sci<N>-<YYYYMMDD>-<build id> tag")
    sci, short_id = m.group(1), m.group(3)
    if sci != SCI_DB_VERSION:
        print(f"warning: {tag} was built with the JST rows of SCI {sci}; SCI_DB_VERSION is {SCI_DB_VERSION}")

    if os.path.exists(db):
        have = build_meta(db).get("build_id") or ""
        if have.startswith(short_id):
            print(f"{db} already holds build {have[:8]} ({tag}); nothing downloaded.")
            return 0
        if not force:
            raise FetchError(f"{db} holds build {have[:8] or '(none)'}, {tag} is build {short_id}; "
                             "pass --force to replace it")

    url = f"{base.rstrip('/')}/{tag}"
    sums = get(f"{url}/SHA256SUMS")
    if sums is None:
        raise FetchError(f"{url}/SHA256SUMS not found (404): there is no release {tag}")
    want = expected_sha(sums, ASSET)
    parent = os.path.dirname(os.path.abspath(db))
    os.makedirs(parent, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".scripture-release.", dir=parent))
    try:
        gz, new = stage / ASSET, stage / "scripture.db"
        download(f"{url}/{ASSET}", gz)
        h = hashlib.sha256()
        with open(gz, "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        if h.hexdigest() != want:
            raise FetchError(f"{ASSET} sha256 is {h.hexdigest()}, SHA256SUMS says {want}")
        try:
            with gzip.open(gz, "rb") as f, open(new, "wb") as out:
                shutil.copyfileobj(f, out, 1 << 20)
        except (OSError, EOFError) as e:
            raise FetchError(f"{ASSET} does not unpack: {e}")
        with open(new, "rb") as f:
            if f.read(16) != SQLITE_HEADER:
                raise FetchError(f"{ASSET} is not a SQLite file")
        meta = build_meta(new)
        if not meta.get("build_id", "").startswith(short_id) or meta.get("core_db_version") != sci:
            raise FetchError(f"{tag}: the file says build {meta.get('build_id', '')[:8]}, "
                             f"SCI {meta.get('core_db_version')}")
        check_build_id(new, meta)
        os.replace(new, db)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(f"Installed {tag} as {db} (build_id {meta['build_id']})")
    return 0


# ----------------------------------------------------------------------------- prepare
def prepare(db: str, out: str, api: str) -> int:
    if not os.path.exists(db):
        raise FetchError(f"{db} does not exist")
    meta = build_meta(db)
    tag = tag_of(meta)
    if tag in listed_tags(api):
        print(f"Release {tag} is already published; nothing prepared.")
        return 0
    check_build_id(db, meta)
    dest = Path(out) / tag
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".scripture-release.", dir=dest.parent) as tmp:
        snap = os.path.join(tmp, "scripture.db")
        src, dst = sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro", uri=True), sqlite3.connect(snap)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        if build_meta(snap).get("build_id") != meta["build_id"]:
            raise FetchError(f"{db} changed while it was copied; prepare again")
        with open(snap, "rb") as f, gzip.GzipFile(dest / ASSET, "wb", compresslevel=9, mtime=0) as gz:
            shutil.copyfileobj(f, gz, 1 << 20)
    h = hashlib.sha256()
    with open(dest / ASSET, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    (dest / "SHA256SUMS").write_text(f"{h.hexdigest()}  {ASSET}\n", encoding="utf-8")
    sci = meta["core_db_version"]
    (dest / "NOTES.md").write_text("\n".join([
        f"scripture.db built from {meta.get('raw_pages', '?')} Church scripture pages, with the JST rows of SCI "
        f"release {sci} (core.{sci}.db).", "",
        *(f"- `{k}`: `{v}`" for k, v in sorted(meta.items())), "",
        "Install: `scripts/setup_data.py scriptures --from-release`", ""]), encoding="utf-8")
    title = f"Scriptures: SCI {sci}, build {meta['build_id'][:8]}"
    host = " (/data is db/ on the host)" if str(dest).startswith("/data/") else ""
    print(f"Prepared {dest}{host}. Publish it from the host with:\n\n"
          f"  gh release create {tag} {dest}/{ASSET} {dest}/SHA256SUMS --repo {REPO} \\\n"
          f"    --title '{title}' --notes-file {dest}/NOTES.md --latest=false")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("install", "prepare"):
        p = sub.add_parser(name)
        p.add_argument("--db", default=SCRIPTURE_DB_PATH,
                       help="scripture.db (default $SCI_DB_DIR/scripture.db, else db/scripture.db)")
        p.add_argument("--api-url", default=DEFAULT_API_URL, help=f"release list (default {DEFAULT_API_URL})")
        if name == "install":
            p.add_argument("--tag", help="a release tag (default: the newest for SCI_DB_VERSION)")
            p.add_argument("--force", action="store_true", help="replace a scripture.db with another build_id")
            p.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"downloads (default {DEFAULT_BASE_URL})")
        else:
            p.add_argument("--out", help="where <tag>/ goes (default: releases/ beside the db)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "install":
            return install(args.db, args.tag, args.force, args.base_url, args.api_url)
        out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.db)), "releases")
        return prepare(args.db, out, args.api_url)
    except FetchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
