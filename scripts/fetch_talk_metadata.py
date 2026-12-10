#!/usr/bin/env python3
"""Download and install the generated talk metadata release for an SCI release.

    fetch_talk_metadata.py [--version N] [--force] [--base-url URL] [--api-url URL]

The release is talk-metadata-generated-sci<N>-pv<V>, where V is TALK_METADATA_PROMPT_VERSION in
config/pipeline_config.py. It is fetched from the public GitHub release download URLs (no token)

    <base>/<name>/<name>.tar.gz   <base>/<name>/SHA256SUMS

and installed in $SCI_DB_DIR/talk-metadata/<name>/ (the checkout's db/ when SCI_DB_DIR is unset or empty):
manifest.json, README.md and talks/<talk_id>.json. Other releases there are never touched.

--version defaults to SCI_DB_VERSION (else 55). When there is no release for N yet (normal right after a new
SCI release), the newest release with a lower N and the same prompt version, found in GitHub's public release
list (<api-url>, no token), is installed instead and the output says so. When there is none at all, the step
says the build will run without generated metadata and exits 0.

A published release is never replaced, so an installed folder (one with manifest.json) is not downloaded
again; --force downloads it anyway.

The tarball's sha256 must match SHA256SUMS and its manifest must name the same sci_release and prompt_version.
It is unpacked beside the installed folders, refused whole if an entry is absolute, climbs out with `..`, is a
link or anything but a file or directory, or lies outside <name>/. Only then is the folder moved into place. A
failed or interrupted run leaves talk-metadata/ as it was. Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import zlib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent))

from config.pipeline_config import TALK_METADATA_PROMPT_VERSION, TALK_METADATA_RELEASE_PREFIX  # noqa: E402
from fetch_sci import NET_ERRORS, FetchError, env_version, open_url  # noqa: E402

REPO = "william-jensen01/abinadom"
DEFAULT_BASE_URL = os.environ.get("TALK_METADATA_BASE_URL") or f"https://github.com/{REPO}/releases/download"
DEFAULT_API_URL = os.environ.get("TALK_METADATA_API_URL") or f"https://api.github.com/repos/{REPO}/releases"
PER_PAGE = 100


def metadata_dir() -> Path:
    base = os.environ.get("SCI_DB_DIR")
    return (Path(base) if base else SCRIPTS.parent / "db") / "talk-metadata"


def release_name(n: int, pv: int = TALK_METADATA_PROMPT_VERSION) -> str:
    return f"{TALK_METADATA_RELEASE_PREFIX}-sci{n}-pv{pv}"


def installed(dest: Path) -> bool:
    return (dest / "manifest.json").is_file()


def installed_earlier(root: Path, n: int, pv: int):
    """The name of the newest installed release for an SCI version below n with prompt version pv, or None."""
    pattern = re.compile(rf"{re.escape(TALK_METADATA_RELEASE_PREFIX)}-sci(\d+)-pv{pv}")
    found = [(int(m.group(1)), d.name) for d in root.glob("*") if (m := pattern.fullmatch(d.name)) and installed(d)]
    found = [f for f in found if f[0] < n]
    return max(found)[1] if found else None


def get(url: str):
    """The body of url, or None on a 404. Any other answer or a network error is a FetchError."""
    try:
        with open_url(url) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise FetchError(f"{url} answered {e.code}")
    except NET_ERRORS as e:
        raise FetchError(f"could not reach {url}: {e}")


def asset_url(base: str, name: str, asset: str) -> str:
    return f"{base.rstrip('/')}/{name}/{asset}"


def earlier_release(api: str, n: int, pv: int):
    """The newest published release N' < n with prompt version pv, from GitHub's release list: (N', name) or None."""
    pattern = re.compile(rf"{re.escape(TALK_METADATA_RELEASE_PREFIX)}-sci(\d+)-pv{pv}")
    found = []
    page = 1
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
        for r in releases:
            m = pattern.fullmatch(str(r.get("tag_name", "")))
            if m and not r.get("draft") and int(m.group(1)) < n:
                found.append(int(m.group(1)))
        if not releases:
            break
        page += 1
    if not found:
        return None
    best = max(found)
    return best, release_name(best, pv)


def expected_sha(sums: bytes, filename: str) -> str:
    for line in sums.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename:
            return parts[0].lower()
    raise FetchError(f"SHA256SUMS has no line for {filename}")


def unsafe(member: tarfile.TarInfo, name: str):
    path = member.name.replace("\\", "/")
    if path.startswith("/") or re.match(r"[A-Za-z]:", path):
        return "is an absolute path"
    if ".." in path.split("/"):
        return "climbs out with '..'"
    if member.issym() or member.islnk():
        return "is a link"
    if not (member.isfile() or member.isdir()):
        return "is not a file or directory"
    if path.rstrip("/") != name and not path.startswith(name + "/"):
        return f"is outside {name}/"
    return None


def unpack(tar_path: Path, name: str, n: int, pv: int, stage: Path) -> Path:
    """Check the tarball, write its <name>/ folder into stage and return it."""
    try:
        tf = tarfile.open(tar_path, "r:gz")
    except (tarfile.TarError, OSError) as e:
        raise FetchError(f"{name}.tar.gz is not a valid tarball: {e}")
    with tf:
        try:
            members = tf.getmembers()
        except (tarfile.TarError, OSError, EOFError) as e:
            raise FetchError(f"{name}.tar.gz is corrupt: {e}")
        for m in members:
            why = unsafe(m, name)
            if why:
                raise FetchError(f"refusing {name}.tar.gz: entry {m.name!r} {why}")
        root = stage / name
        root.mkdir()
        for m in members:
            target = stage / m.name
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with tf.extractfile(m) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
            except (tarfile.TarError, OSError, EOFError, zlib.error) as e:
                raise FetchError(f"{name}.tar.gz could not be unpacked at {m.name!r}: {e}")
    try:
        manifest = json.loads((root / "manifest.json").read_text())
    except FileNotFoundError:
        raise FetchError(f"{name}.tar.gz has no {name}/manifest.json")
    except (OSError, ValueError) as e:
        raise FetchError(f"{name}/manifest.json is unreadable: {e}")
    if not isinstance(manifest, dict):
        raise FetchError(f"{name}/manifest.json is not an object")
    if manifest.get("sci_release") != n:
        raise FetchError(f"{name}/manifest.json says sci_release {manifest.get('sci_release')!r}, expected {n}")
    if manifest.get("prompt_version") != pv:
        raise FetchError(f"{name}/manifest.json says prompt_version {manifest.get('prompt_version')!r}, expected {pv}")
    return root


def install(folder: Path, dest: Path, backup: Path):
    """Move the staged folder to dest. If anything fails or is interrupted, put dest back as it was."""
    had_old = os.path.lexists(dest)
    if had_old:
        os.rename(dest, backup)
    try:
        os.rename(folder, dest)
    except BaseException as e:
        if had_old:
            os.rename(backup, dest)
        if isinstance(e, OSError):
            raise FetchError(f"could not install {dest.name} in {dest.parent}: {e}")
        raise


def fetch_release(base: str, root: Path, n: int, pv: int, name: str, sums: bytes):
    """Download, check and install release `name` (SCI n, prompt pv) whose SHA256SUMS is `sums`."""
    tar_name = f"{name}.tar.gz"
    want = expected_sha(sums, tar_name)
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".fetch-{name}-", dir=root))
    try:
        url = asset_url(base, name, tar_name)
        print(f"Downloading {url}", flush=True)
        body = get(url)
        if body is None:
            raise FetchError(f"{url} not found (404), though its SHA256SUMS exists")
        got = hashlib.sha256(body).hexdigest()
        if got != want:
            raise FetchError(f"{tar_name} sha256 is {got}, SHA256SUMS says {want}")
        tar_path = work / tar_name
        tar_path.write_bytes(body)
        stage = work / "stage"
        stage.mkdir()
        folder = unpack(tar_path, name, n, pv, stage)
        install(folder, root / name, work / "old")
        talks = sum(1 for _ in (root / name / "talks").glob("*.json"))
        print(f"Installed {name} in {root} ({talks} talks)")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run(base: str, api: str, root: Path, n: int, force: bool, pv: int = TALK_METADATA_PROMPT_VERSION):
    name = release_name(n, pv)
    if not force and installed(root / name):
        print(f"{name} is already installed in {root}; nothing downloaded.")
        return
    try:
        sums = get(asset_url(base, name, "SHA256SUMS"))
        if sums is None:
            print(f"No release {name} yet; looking for the newest earlier one with prompt version {pv}.")
            earlier = earlier_release(api, n, pv)
    except FetchError as e:
        fallback = installed_earlier(root, n, pv)
        if fallback is None:
            raise
        print(f"Warning: {e}\nCould not check GitHub for {name} or a newer earlier release; "
              f"the build will use the installed {fallback}.", file=sys.stderr)
        return
    if sums is not None:
        fetch_release(base, root, n, pv, name, sums)
        return
    if earlier is None:
        print(f"No talk metadata release with prompt version {pv} for SCI {n} or earlier; "
              "the build will run without generated metadata.")
        return
    n2, name2 = earlier
    print(f"Using {name2} (SCI {n2}) for SCI {n}.")
    if not force and installed(root / name2):
        print(f"{name2} is already installed in {root}; nothing downloaded.")
        return
    sums2 = get(asset_url(base, name2, "SHA256SUMS"))
    if sums2 is None:
        raise FetchError(f"{name2} is listed but its SHA256SUMS is not found (404)")
    fetch_release(base, root, n2, pv, name2, sums2)


def version_arg(text: str) -> int:
    if not text.isdigit():
        raise argparse.ArgumentTypeError("must be a release number")
    return int(text)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Download and install the generated talk metadata for an SCI release.")
    ap.add_argument("--version", type=version_arg, help="SCI release number (default: SCI_DB_VERSION, else 55)")
    ap.add_argument("--force", action="store_true", help="download again even if the release is installed")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL,
                    help=f"release download base (default {DEFAULT_BASE_URL}; env TALK_METADATA_BASE_URL)")
    ap.add_argument("--api-url", default=DEFAULT_API_URL,
                    help=f"release list (default {DEFAULT_API_URL}; env TALK_METADATA_API_URL)")
    args = ap.parse_args(argv)
    try:
        n = args.version if args.version is not None else env_version()
        run(args.base_url, args.api_url, metadata_dir(), n, args.force)
    except FetchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
