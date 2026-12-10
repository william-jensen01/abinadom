"""A local stand-in for GitHub's public release download URLs and release list, for the talk metadata fetch tests.

    <url>/download/<name>/<name>.tar.gz   <url>/download/<name>/SHA256SUMS   (--base-url <url>/download)
    <url>/api/releases?per_page=..&page=..                                     (--api-url <url>/api/releases)

The fake tarballs copy the real talk-metadata-generated-sci55-pv1.tar.gz's layout: a top-level <name>/ directory
holding manifest.json, README.md and talks/<talk_id>.json.
"""
import hashlib
import io
import json
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PREFIX = "talk-metadata-generated"


def name_for(n, pv=1):
    return f"{PREFIX}-sci{n}-pv{pv}"


def release_files(n, pv=1, talks=(1, 2, 3), tag="", **manifest):
    """{path inside the tarball: bytes} for a well-formed release (`manifest` overrides manifest fields)."""
    name = name_for(n, pv)
    m = {"name": PREFIX, "sci_release": n, "prompt_version": pv, "talks": len(talks), "layout": "talks/<talk_id>.json"}
    m.update(manifest)
    files = {f"{name}/manifest.json": json.dumps(m).encode(), f"{name}/README.md": f"release {name}{tag}\n".encode()}
    for t in talks:
        files[f"{name}/talks/{t}.json"] = json.dumps({"talk_id": t, "tag": tag}).encode()
    return files


def make_tar(files, dirs=(), symlinks=(), hardlinks=()):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for d in dirs:
            ti = tarfile.TarInfo(d)
            ti.type = tarfile.DIRTYPE
            ti.mode = 0o755
            tf.addfile(ti)
        for path, data in files.items():
            ti = tarfile.TarInfo(path)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
        for path, target in dict(symlinks).items():
            ti = tarfile.TarInfo(path)
            ti.type = tarfile.SYMTYPE
            ti.linkname = target
            tf.addfile(ti)
        for path, target in dict(hardlinks).items():
            ti = tarfile.TarInfo(path)
            ti.type = tarfile.LNKTYPE
            ti.linkname = target
            tf.addfile(ti)
    return buf.getvalue()


def release_tar(n, pv=1, **kw):
    name = name_for(n, pv)
    return make_tar(release_files(n, pv, **kw), dirs=(f"{name}/", f"{name}/talks/"))


def sums_for(name, tar):
    return f"{hashlib.sha256(tar).hexdigest()}  {name}.tar.gz\n".encode()


class TalkMetaServer:
    """releases: {release name: tarball bytes}. sums: {release name: SHA256SUMS bytes} overriding the right ones.
    listed: extra tag names that appear in the release list only. per_page caps the list page size (to test paging).
    Every request is logged as (path, status)."""

    def __init__(self, releases=None, sums=None, listed=(), per_page=None, drafts=()):
        self.releases = dict(releases or {})
        self.sums = {k: sums_for(k, v) for k, v in self.releases.items()}
        self.sums.update(sums or {})
        self.listed = list(listed)
        self.drafts = set(drafts)
        self.per_page = per_page
        self.log = []
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, status, body=b"", ctype="application/octet-stream"):
                outer.log.append((self.path, status))
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlparse(self.path)
                parts = u.path.strip("/").split("/")
                if parts[:2] == ["api", "releases"] and len(parts) == 2:
                    q = parse_qs(u.query)
                    per = min(int(q.get("per_page", ["30"])[0]), outer.per_page or 100)
                    page = int(q.get("page", ["1"])[0])
                    tags = list(outer.releases) + outer.listed
                    rows = [{"tag_name": t, "name": t, "draft": t in outer.drafts, "prerelease": False}
                            for t in tags]
                    body = json.dumps(rows[(page - 1) * per: page * per]).encode()
                    return self._send(200, body, "application/json")
                if len(parts) == 3 and parts[0] == "download":
                    name, asset = parts[1], parts[2]
                    if asset == "SHA256SUMS" and name in outer.sums:
                        return self._send(200, outer.sums[name], "text/plain")
                    if asset == f"{name}.tar.gz" and name in outer.releases:
                        return self._send(200, outer.releases[name])
                return self._send(404, b"Not Found", "text/plain")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.base = self.url + "/download"
        self.api = self.url + "/api/releases"
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    def tar_downloads(self, name=None):
        return [p for p, s in self.log if s == 200 and p.endswith(".tar.gz") and (name is None or f"/{name}/" in p)]

    def list_pages(self):
        return [p for p, _s in self.log if p.startswith("/api/releases")]

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()
