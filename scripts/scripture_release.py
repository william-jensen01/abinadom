#!/usr/bin/env python3
"""Publish a built scripture.db as a GitHub release, or install one from a release.

    scripture_release.py publish [--db PATH] [--repo OWNER/NAME]
    scripture_release.py install [--tag TAG] [--force] [--db PATH] [--repo OWNER/NAME]

The release tag is scripture-sci<N>-<YYYYMMDD>-<build_id[:8]>: N is the SCI release whose core.<N>.db the build read
its JST rows from (build_meta.core_db_version), the date is build_meta.built_at. Its one file is scripture.db.gz.

publish   checks that the file's build_id matches its content, snapshots it (SQLite backup), gzips it, creates the
          release (never marked Latest) and uploads the file; a failed upload deletes the release and its tag again.
          A tag that already exists is left alone.
install   picks the newest scripture-sci<SCI_DB_VERSION>-* release (or --tag), downloads it beside the db, checks
          the file's sha256 against GitHub's digest, recomputes the build_id, and moves it into place. A file with
          the same build_id is kept; a different one is replaced only with --force.

Standard library only, so both run in the tools container. install needs no token from a public repo; from a private
one (abinadom, until it is made public) it does, and a token also lifts GitHub's anonymous limit of 60 API requests an
hour. publish always needs one with write access. The token comes from GITHUB_TOKEN or GH_TOKEN, else from
`gh auth token` when gh is installed; without one, requests go out anonymously.

--db defaults to $SCI_DB_DIR/scripture.db, else db/scripture.db. --repo defaults to SCI_RELEASE_REPO, else
william-jensen01/abinadom. SCI_GITHUB_API overrides https://api.github.com (tests).
"""
import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db import SCI_DB_VERSION, SCRIPTURE_DB_PATH  # noqa: E402

DEFAULT_REPO = os.environ.get("SCI_RELEASE_REPO") or "william-jensen01/abinadom"
API = (os.environ.get("SCI_GITHUB_API") or "https://api.github.com").rstrip("/")
ASSET = "scripture.db.gz"
TAG_PREFIX = "scripture-sci"
SQLITE_HEADER = b"SQLite format 3\x00"
TIMEOUT = 60


class ReleaseError(Exception):
    pass


def build_meta(path) -> dict:
    """build_meta of a scripture.db, opened read-only. {} when the file has none."""
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        return dict(conn.execute("SELECT key, value FROM build_meta"))
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()


def check_build_id(path, meta: dict):
    """The build_id recomputed from the normalized tables must equal build_meta's."""
    from build_scriptures import build_id_of   # parses nothing; only hashes the tables
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        actual = build_id_of(conn)
    finally:
        conn.close()
    if actual != meta.get("build_id"):
        raise ReleaseError(f"{path}: build_meta says build_id {meta.get('build_id')}, its tables hash to {actual}")


def tag_of(meta: dict) -> str:
    missing = [k for k in ("build_id", "core_db_version", "built_at") if not meta.get(k)]
    if missing:
        raise ReleaseError(f"build_meta lacks {', '.join(missing)}: run build_scriptures.py first")
    return f"{TAG_PREFIX}{meta['core_db_version']}-{meta['built_at'][:10].replace('-', '')}-{meta['build_id'][:8]}"


# ----------------------------------------------------------------------------- GitHub API (stdlib)
def token():
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(var):
            return os.environ[var]
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
        return (r.stdout.strip() or None) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


class HTTPStatus(ReleaseError):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub sends asset downloads to signed storage URLs, which refuse an Authorization header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


_opener = urllib.request.build_opener(_DropAuthOnRedirect)


def api(url: str, auth, method="GET", body=None, accept="application/vnd.github+json", ctype=None, length=None):
    """Open a GitHub API request. body: a dict (sent as JSON) or a binary file (sent with `ctype` and `length`)."""
    headers = {"Accept": accept, "User-Agent": "lds-sci-mcp-scripture-release/1.0",
               "X-GitHub-Api-Version": "2022-11-28"}
    if auth:
        headers["Authorization"] = f"Bearer {auth}"
    if isinstance(body, dict):
        body = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif body is not None:
        headers["Content-Type"], headers["Content-Length"] = ctype, str(length)
    try:
        return _opener.open(urllib.request.Request(url, data=body, headers=headers, method=method), timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        hint = ""
        if not auth and e.code == 404:
            hint = " (no token was sent: if the repo is private, set GITHUB_TOKEN or GH_TOKEN, or log in with gh)"
        elif not auth and e.code in (403, 429):
            hint = " (anonymous GitHub API limit, 60 requests an hour: wait, or set GITHUB_TOKEN or GH_TOKEN)"
        raise HTTPStatus(f"{method} {url} answered {e.code}{hint}", e.code)
    except OSError as e:
        raise ReleaseError(f"could not reach {url}: {e}")


def api_json(url, auth, method="GET", body=None):
    with api(url, auth, method, body) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


# ----------------------------------------------------------------------------- publish
def publish(db: str, repo: str) -> int:
    if not os.path.exists(db):
        raise ReleaseError(f"{db} does not exist")
    meta = build_meta(db)
    tag = tag_of(meta)
    auth = token()
    if not auth:
        raise ReleaseError("publishing needs a token: set GITHUB_TOKEN or GH_TOKEN, or log in with gh")
    try:
        api_json(f"{API}/repos/{repo}/releases/tags/{urllib.parse.quote(tag)}", auth)
        print(f"{repo} already has release {tag}; nothing published.")
        return 0
    except HTTPStatus as e:
        if e.code != 404:
            raise
    check_build_id(db, meta)
    parent = os.path.dirname(os.path.abspath(db))
    with tempfile.TemporaryDirectory(prefix=".scripture-release.", dir=parent) as tmp:
        snap = os.path.join(tmp, "scripture.db")
        src, dst = sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro", uri=True), sqlite3.connect(snap)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        if build_meta(snap).get("build_id") != meta["build_id"]:
            raise ReleaseError(f"{db} changed while it was copied; publish again")
        asset = os.path.join(tmp, ASSET)
        with open(snap, "rb") as f, gzip.open(asset, "wb", compresslevel=9) as out:
            shutil.copyfileobj(f, out, 1 << 20)
        sci = meta["core_db_version"]
        notes = "\n".join([
            f"scripture.db built from {meta.get('raw_pages', '?')} Church scripture pages, with the JST rows of "
            f"SCI release {sci} (core.{sci}.db).", "",
            *(f"- `{k}`: `{v}`" for k, v in sorted(meta.items())), "",
            "Install: `scripts/setup_data.py scriptures --from-release`",
        ])
        release = api_json(f"{API}/repos/{repo}/releases", auth, "POST", {
            "tag_name": tag, "name": f"Scriptures: SCI {sci}, build {meta['build_id'][:8]}", "body": notes,
            "make_latest": "false"})
        upload = release["upload_url"].split("{", 1)[0] + "?" + urllib.parse.urlencode({"name": ASSET})
        try:
            with open(asset, "rb") as f:
                print(f"Uploading {ASSET} ({os.path.getsize(asset) / 1e6:.0f} MB) to {tag}", flush=True)
                api(upload, auth, "POST", f, ctype="application/gzip", length=os.path.getsize(asset)).close()
        except ReleaseError:
            # no release without its file: an install would find the tag and fail on the missing asset
            for url in (f"{API}/repos/{repo}/releases/{release['id']}", f"{API}/repos/{repo}/git/refs/tags/{tag}"):
                try:
                    api(url, auth, "DELETE").close()
                except ReleaseError as e:
                    print(f"warning: cleanup failed: {e}", file=sys.stderr)
            raise
    print(f"Published {tag} to {repo}")
    return 0


# ----------------------------------------------------------------------------- install
def choose_release(repo: str, auth, tag, sci: str) -> dict:
    if tag:
        with api(f"{API}/repos/{repo}/releases/tags/{urllib.parse.quote(tag)}", auth) as r:
            return json.load(r)
    prefix = f"{TAG_PREFIX}{sci}-"
    releases, page = [], 1
    while True:
        with api(f"{API}/repos/{repo}/releases?per_page=100&page={page}", auth) as r:
            batch = json.load(r)
        releases += batch
        if len(batch) < 100:
            break
        page += 1
    ours = [r for r in releases if r["tag_name"].startswith(prefix) and not r.get("draft")]
    if not ours:
        others = sorted(r["tag_name"] for r in releases if r["tag_name"].startswith(TAG_PREFIX))
        raise ReleaseError(f"{repo} has no {prefix}* release for SCI_DB_VERSION={sci}"
                           + (f"; it has {', '.join(others)} (pass --tag)" if others else ""))
    return max(ours, key=lambda r: r.get("published_at") or r.get("created_at") or "")


def install(db: str, repo: str, tag, force: bool) -> int:
    auth = token()
    release = choose_release(repo, auth, tag, SCI_DB_VERSION)
    tag = release["tag_name"]
    try:
        sci, _, short_id = tag[len(TAG_PREFIX):].split("-")
    except ValueError:
        raise ReleaseError(f"{tag} is not a scripture-sci<N>-<date>-<build id> tag")
    asset = next((a for a in release.get("assets", []) if a["name"] == ASSET), None)
    if asset is None:
        raise ReleaseError(f"release {tag} has no {ASSET}")
    if sci != SCI_DB_VERSION:
        print(f"warning: {tag} was built with the JST rows of SCI {sci}; SCI_DB_VERSION is {SCI_DB_VERSION}")

    if os.path.exists(db):
        have = build_meta(db).get("build_id") or ""
        if have.startswith(short_id):
            print(f"{db} already holds build {have[:8]} ({tag}); nothing downloaded.")
            return 0
        if not force:
            raise ReleaseError(f"{db} holds build {have[:8] or '(none)'}, {tag} is build {short_id}; "
                               "pass --force to replace it")

    parent = os.path.dirname(os.path.abspath(db))
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".scripture-release.", dir=parent)
    try:
        new = os.path.join(stage, "scripture.db")
        digest = hashlib.sha256()
        print(f"Downloading {tag}/{ASSET} ({asset.get('size', 0) / 1e6:.0f} MB)", flush=True)
        with api(asset["url"], auth, accept="application/octet-stream") as resp:
            gz = os.path.join(stage, ASSET)
            with open(gz, "wb") as out:
                while chunk := resp.read(1 << 20):
                    digest.update(chunk)
                    out.write(chunk)
        expected = (asset.get("digest") or "").removeprefix("sha256:")
        if expected and digest.hexdigest() != expected:
            raise ReleaseError(f"{ASSET} sha256 {digest.hexdigest()} != GitHub's {expected}")
        try:
            with gzip.open(gz, "rb") as f, open(new, "wb") as out:
                shutil.copyfileobj(f, out, 1 << 20)
        except (OSError, EOFError) as e:
            raise ReleaseError(f"{ASSET} does not unpack: {e}")
        with open(new, "rb") as f:
            if f.read(16) != SQLITE_HEADER:
                raise ReleaseError(f"{ASSET} is not a SQLite file")
        meta = build_meta(new)
        if not meta.get("build_id", "").startswith(short_id) or meta.get("core_db_version") != sci:
            raise ReleaseError(f"{tag}: the file says build {meta.get('build_id', '')[:8]}, "
                               f"SCI {meta.get('core_db_version')}")
        check_build_id(new, meta)
        os.replace(new, db)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(f"Installed {tag} as {db} (build_id {meta['build_id']})")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("publish", "install"):
        p = sub.add_parser(name)
        p.add_argument("--db", default=SCRIPTURE_DB_PATH,
                       help="scripture.db (default $SCI_DB_DIR/scripture.db, else db/scripture.db)")
        p.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub repo (default {DEFAULT_REPO})")
        if name == "install":
            p.add_argument("--tag", help="a release tag (default: the newest for SCI_DB_VERSION)")
            p.add_argument("--force", action="store_true", help="replace a scripture.db with another build_id")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "publish":
            return publish(args.db, args.repo)
        return install(args.db, args.repo, args.tag, args.force)
    except ReleaseError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
