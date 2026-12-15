"""Publish a built SQLite db as a GitHub release of this repo, and install one: what scripture_release.py and
hymns_release.py share. A Kind says which db, how its tags read and how its build_id is computed.

A release holds <db>.gz and SHA256SUMS, fetched from the public GitHub release download URLs (no token):

    <base>/<tag>/<db>.gz   <base>/<tag>/SHA256SUMS

install   takes the tag given, else the one Kind.pick chooses from GitHub's public release list. A db with the tag's
          build_id is kept without downloading; one with another build is replaced only with --force. The download's
          sha256 must match SHA256SUMS, it must unpack to a SQLite file whose build_meta names the tag's build (and
          whatever else Kind.check_file asks), and its tables must hash to that build_id. Only then is it moved over
          the db, so a failed run leaves the db as it was.
prepare   checks that the db's tables hash to its build_id, snapshots it (SQLite backup), and writes
          <out>/<tag>/<db>.gz, SHA256SUMS and NOTES.md, then prints the `gh release create` command that publishes
          them (gh is not in the image; run it on the host). A tag already in the release list is left alone.
Standard library only.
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
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

from fetch_sci import FetchError, download  # noqa: E402
from fetch_talk_metadata import REPO, expected_sha, get  # noqa: E402

SQLITE_HEADER = b"SQLite format 3\x00"
PER_PAGE = 100


@dataclass(frozen=True)
class Kind:
    """db_file: the db's file name. tag: the tag pattern, with named groups `date` (YYYYMMDD) and `id` (build_id[:8]).
    tag_of(meta): the tag of a db with this build_meta. build_id_of(conn): the build_id its tables hash to.
    pick(tags): the tag install takes when none is given (raises FetchError when there is none).
    check_file(match, meta): raises FetchError when the downloaded file's build_meta disagrees with its tag beyond the
    build_id. notes(meta) and title(meta): the release's notes and title."""
    db_file: str
    tag: re.Pattern
    tag_of: Callable[[dict], str]
    build_id_of: Callable
    pick: Callable[[list], str]
    notes: Callable[[dict], str]
    title: Callable[[dict], str]
    check_file: Callable[[re.Match, dict], None] = lambda match, meta: None

    @property
    def asset(self) -> str:
        return f"{self.db_file}.gz"


def build_meta(path) -> dict:
    """build_meta of a db, opened read-only. {} when the file has none."""
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        return dict(conn.execute("SELECT key, value FROM build_meta"))
    except sqlite3.DatabaseError:
        return {}
    finally:
        conn.close()


def stamp(meta: dict, *required) -> str:
    """<YYYYMMDD of built_at>-<build_id[:8]>, the end of every tag; FetchError naming any of build_id, built_at and
    `required` that build_meta lacks."""
    missing = [k for k in ("build_id", "built_at", *required) if not meta.get(k)]
    if missing:
        raise FetchError(f"build_meta lacks {', '.join(missing)}: build the db first")
    return f"{meta['built_at'][:10].replace('-', '')}-{meta['build_id'][:8]}"


def newest(kind: Kind, tags: list, keep=lambda match: True):
    """The kept tag with the newest date; on a tie, the one listed first (GitHub lists newest first). None if none."""
    ours = [(m.group("date"), -i, t) for i, t in enumerate(tags) if (m := kind.tag.fullmatch(t)) and keep(m)]
    return max(ours)[2] if ours else None


def check_build_id(kind: Kind, path, meta: dict):
    """The build_id recomputed from the normalized tables must equal build_meta's."""
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        actual = kind.build_id_of(conn)
    finally:
        conn.close()
    if actual != meta.get("build_id"):
        raise FetchError(f"{path}: build_meta says build_id {meta.get('build_id')}, its tables hash to {actual}")


def listed_tags(kind: Kind, api: str) -> list:
    """Every non-draft tag of this kind in GitHub's public release list, in list order (newest first)."""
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
        tags += [str(r.get("tag_name")) for r in releases
                 if kind.tag.fullmatch(str(r.get("tag_name"))) and not r.get("draft")]
        if not releases:
            return tags
        page += 1


def sha256_of(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# ----------------------------------------------------------------------------- install
def install(kind: Kind, db: str, tag, force: bool, base: str, api: str) -> int:
    if tag is None:
        tag = kind.pick(listed_tags(kind, api))
    m = kind.tag.fullmatch(tag)
    if not m:
        raise FetchError(f"{tag} is not a {kind.db_file} release tag")
    short_id = m.group("id")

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
    want = expected_sha(sums, kind.asset)
    parent = os.path.dirname(os.path.abspath(db))
    os.makedirs(parent, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{kind.db_file}-release.", dir=parent))
    try:
        gz, new = stage / kind.asset, stage / kind.db_file
        download(f"{url}/{kind.asset}", gz)
        got = sha256_of(gz)
        if got != want:
            raise FetchError(f"{kind.asset} sha256 is {got}, SHA256SUMS says {want}")
        try:
            with gzip.open(gz, "rb") as f, open(new, "wb") as out:
                shutil.copyfileobj(f, out, 1 << 20)
        except (OSError, EOFError) as e:
            raise FetchError(f"{kind.asset} does not unpack: {e}")
        with open(new, "rb") as f:
            if f.read(16) != SQLITE_HEADER:
                raise FetchError(f"{kind.asset} is not a SQLite file")
        meta = build_meta(new)
        if not meta.get("build_id", "").startswith(short_id):
            raise FetchError(f"{tag}: the file says build {meta.get('build_id', '')[:8]}")
        kind.check_file(m, meta)
        check_build_id(kind, new, meta)
        os.replace(new, db)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(f"Installed {tag} as {db} (build_id {meta['build_id']})")
    return 0


# ----------------------------------------------------------------------------- prepare
def prepare(kind: Kind, db: str, out: str, api: str) -> int:
    if not os.path.exists(db):
        raise FetchError(f"{db} does not exist")
    meta = build_meta(db)
    tag = kind.tag_of(meta)
    if tag in listed_tags(kind, api):
        print(f"Release {tag} is already published; nothing prepared.")
        return 0
    check_build_id(kind, db, meta)
    dest = Path(out) / tag
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{kind.db_file}-release.", dir=dest.parent) as tmp:
        snap = os.path.join(tmp, kind.db_file)
        src, dst = sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro", uri=True), sqlite3.connect(snap)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        if build_meta(snap).get("build_id") != meta["build_id"]:
            raise FetchError(f"{db} changed while it was copied; prepare again")
        with open(snap, "rb") as f, gzip.GzipFile(dest / kind.asset, "wb", compresslevel=9, mtime=0) as gz:
            shutil.copyfileobj(f, gz, 1 << 20)
    (dest / "SHA256SUMS").write_text(f"{sha256_of(dest / kind.asset)}  {kind.asset}\n", encoding="utf-8")
    (dest / "NOTES.md").write_text(kind.notes(meta) + "\n\n" + "\n".join(
        f"- `{k}`: `{v}`" for k, v in sorted(meta.items())) + "\n", encoding="utf-8")
    host = " (/data is db/ on the host)" if str(dest).startswith("/data/") else ""
    print(f"Prepared {dest}{host}. Publish it from the host with:\n\n"
          f"  gh release create {tag} {dest}/{kind.asset} {dest}/SHA256SUMS --repo {REPO} \\\n"
          f"    --title '{kind.title(meta)}' --notes-file {dest}/NOTES.md --latest=false")
    return 0


def main(kind: Kind, doc: str, default_db: str, base_url: str, api_url: str, tag_help: str, argv=None) -> int:
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("install", "prepare"):
        p = sub.add_parser(name)
        p.add_argument("--db", default=default_db,
                       help=f"{kind.db_file} (default $SCI_DB_DIR/{kind.db_file}, else db/{kind.db_file})")
        p.add_argument("--api-url", default=api_url, help=f"release list (default {api_url})")
        if name == "install":
            p.add_argument("--tag", help=f"a release tag (default: {tag_help})")
            p.add_argument("--force", action="store_true", help=f"replace a {kind.db_file} with another build_id")
            p.add_argument("--base-url", default=base_url, help=f"downloads (default {base_url})")
        else:
            p.add_argument("--out", help="where <tag>/ goes (default: releases/ beside the db)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "install":
            return install(kind, args.db, args.tag, args.force, args.base_url, args.api_url)
        out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.db)), "releases")
        return prepare(kind, args.db, out, args.api_url)
    except FetchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
