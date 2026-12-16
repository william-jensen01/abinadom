#!/usr/bin/env python3
"""Prepare one category of data per run. Never loads or verifies Weaviate; that is a separate step.

    setup_data.py talks [--version N|latest] [--base-url URL] [--force]
    setup_data.py scriptures [--from-release [TAG]] [--force]
    setup_data.py hymns [--from-release [TAG]] [--force]
    setup_data.py teachings [--from-release [TAG]] [--force]

talks       fetch_sci.py --version <N>, fetch_talk_metadata.py --version <N>, then build.py --version <N>, then prints
            the .env line SCI_DB_VERSION=<N>.
            N is --version, `latest` (the newest release on the site, found as fetch_sci.py finds it) or, without
            --version, SCI_DB_VERSION (else 55). --force goes to build.py only, to overwrite an existing build; it
            does not download either release again (that is fetch_sci.py / fetch_talk_metadata.py --force).
            fetch_talk_metadata.py installs the generated talk metadata for N, else the newest earlier release, else
            nothing (the build then runs without it); TALK_METADATA_BASE_URL / TALK_METADATA_API_URL override its URLs.
            After the build, warns when the build report lists SCI talks that have no Church data.
scriptures  fetch_scriptures.py, then build_scriptures.py. With --from-release, scripture_release.py install instead:
            the built scripture.db from the newest scripture-sci<SCI_DB_VERSION>-* GitHub release (or TAG), no
            Church API requests. --force (with --from-release only) replaces a scripture.db with another build_id.
hymns       fetch_hymns.py, then build_hymns.py (links are resolved against scripture.db, so build that first). With
            --from-release, hymns_release.py install instead: the built hymns.db from the newest hymns-* GitHub
            release (or TAG), no Church API requests; run plain `hymns` after it to add songs published since.
            --force (with --from-release only) replaces a hymns.db with another build_id.
teachings   fetch_teachings.py, then build_teachings.py (footnotes are matched to core.<N>.db's talks and scripture
            links resolved against scripture.db, so set those up first). With --from-release, teachings_release.py
            install instead: the built teachings.db from the newest teachings-* GitHub release (or TAG), no Church
            requests. --force (with --from-release only) replaces a teachings.db with another build_id.

Each step runs as its own script with this process's environment; a failed step stops the run with its exit code.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import fetch_sci  # noqa: E402

LATEST = "latest"


def step(script: str, *args) -> int:
    args = [str(a) for a in args]
    print(f"\n==> {' '.join([script, *args])}", flush=True)
    return subprocess.call([sys.executable, str(SCRIPTS / script), *args])


def stale_church_hint(n: int):
    """Warn when the build report lists SCI talks with no Church data. A missing or unreadable report says nothing."""
    db_dir = Path(os.environ.get("SCI_DB_DIR") or SCRIPTS.parent / "db")
    try:
        report = json.loads((db_dir / f"build_report.{n}.json").read_text())
        unexpected = report["sci_talks_without_church_data"]["unexpected"]
    except (OSError, ValueError, KeyError, TypeError):
        return
    if not unexpected:
        return
    print(f"\nWarning: {len(unexpected)} SCI talks in release {n} are missing Church data "
          "(the Church JSON is older than this release). To fix it, refresh the Church JSON:")
    print("  in Docker:        git pull, then docker compose build tools")
    print("  on a dev machine: scripts/fetch.py --conference YYYY-MM, then commit the JSON")
    print(f"then run the same setup_data.py talks --version {n} command again, with --force")


def talks(args) -> int:
    try:
        n = fetch_sci.resolve_version(args.version, args.base_url, fetch_sci.sci_dir())
    except fetch_sci.FetchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    code = step("fetch_sci.py", "--version", n, "--base-url", args.base_url)
    if code:
        return code
    code = step("fetch_talk_metadata.py", "--version", n)
    if code:
        return code
    code = step("build.py", "--version", n, *(["--force"] if args.force else []))
    if code:
        return code
    stale_church_hint(n)
    print(f"\nSet this in .env:\nSCI_DB_VERSION={n}")
    return 0


def release_or_build(release: str, steps: tuple):
    """--from-release runs `release` install alone; otherwise each of `steps` (fetch, build) in turn."""
    def run(args) -> int:
        if args.from_release is not None:
            tag = [] if args.from_release == LATEST else ["--tag", args.from_release]
            return step(release, "install", *tag, *(["--force"] if args.force else []))
        if args.force:
            print("error: --force goes with --from-release", file=sys.stderr)
            return 2
        for script in steps:
            if not (SCRIPTS / script).exists():
                print(f"error: scripts/{script} does not exist yet; stopped before it", file=sys.stderr)
                return 1
            code = step(script)
            if code:
                return code
        return 0
    return run


scriptures = release_or_build("scripture_release.py", ("fetch_scriptures.py", "build_scriptures.py"))
hymns = release_or_build("hymns_release.py", ("fetch_hymns.py", "build_hymns.py"))
teachings = release_or_build("teachings_release.py", ("fetch_teachings.py", "build_teachings.py"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Prepare one category of data per run (never loads Weaviate).")
    sub = ap.add_subparsers(dest="category", required=True)
    t = sub.add_parser("talks", help="fetch an SCI release and its talk metadata, and build the talk dbs from them")
    t.add_argument("--version", type=fetch_sci.version_arg,
                   help="release number, or 'latest' to find the newest (default: SCI_DB_VERSION, else 55)")
    t.add_argument("--base-url", default=fetch_sci.DEFAULT_BASE_URL,
                   help=f"release site (default {fetch_sci.DEFAULT_BASE_URL})")
    t.add_argument("--force", action="store_true", help="overwrite an existing build (does not re-download)")
    t.set_defaults(run=talks)
    s = sub.add_parser("scriptures", help="fetch the scriptures and build scripture.db, or install a release of it")
    s.add_argument("--from-release", nargs="?", const=LATEST, metavar="TAG",
                   help="install the built scripture.db from a GitHub release (default: newest for SCI_DB_VERSION)")
    s.add_argument("--force", action="store_true", help="with --from-release: replace a scripture.db of another build")
    s.set_defaults(run=scriptures)
    h = sub.add_parser("hymns", help="fetch the hymnbooks and build hymns.db, or install a release of it")
    h.add_argument("--from-release", nargs="?", const=LATEST, metavar="TAG",
                   help="install the built hymns.db from a GitHub release (default: the newest)")
    h.add_argument("--force", action="store_true", help="with --from-release: replace a hymns.db of another build")
    h.set_defaults(run=hymns)
    te = sub.add_parser("teachings", help="fetch the Teachings of Presidents manuals and build teachings.db, or install "
                                          "a release of it")
    te.add_argument("--from-release", nargs="?", const=LATEST, metavar="TAG",
                    help="install the built teachings.db from a GitHub release (default: the newest)")
    te.add_argument("--force", action="store_true",
                    help="with --from-release: replace a teachings.db of another build")
    te.set_defaults(run=teachings)
    args = ap.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
