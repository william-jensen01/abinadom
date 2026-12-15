"""A local stand-in for this repo's public GitHub release download URLs and release list, for the db release tests:

    <url>/download/<tag>/<asset>   <url>/download/<tag>/SHA256SUMS   <url>/api/releases?per_page=..&page=..
"""
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class ReleaseServer:
    """asset: the db file's name in a release. releases: [(tag, <asset> bytes or None)], newest first as GitHub lists them. sums: {tag: SHA256SUMS}
    overriding the right one. per_page caps the list page size (to test paging). Every GET is logged as its path."""

    def __init__(self, asset, releases=(), sums=None, per_page=None):
        self.asset = asset
        self.assets = {t: d for t, d in releases if d is not None}
        self.tags = [t for t, _ in releases]
        self.sums = {t: f"{hashlib.sha256(d).hexdigest()}  {asset}\n".encode() for t, d in self.assets.items()}
        self.sums.update(sums or {})
        self.per_page, self.log = per_page, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, status, body=b"Not Found"):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlparse(self.path)
                outer.log.append(u.path)
                parts = u.path.strip("/").split("/")
                if parts == ["api", "releases"]:
                    q = parse_qs(u.query)
                    per = min(int(q["per_page"][0]), outer.per_page or 100)
                    page = int(q["page"][0])
                    rows = [{"tag_name": t, "draft": False} for t in outer.tags][(page - 1) * per: page * per]
                    return self.send(200, json.dumps(rows).encode())
                if len(parts) == 3 and parts[0] == "download":
                    t, asset = parts[1], parts[2]
                    if asset == "SHA256SUMS" and t in outer.sums:
                        return self.send(200, outer.sums[t])
                    if asset == outer.asset and t in outer.assets:
                        return self.send(200, outer.assets[t])
                self.send(404)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.urls = ["--base-url", url + "/download", "--api-url", url + "/api/releases"]

    def downloads(self):
        return [p for p in self.log if p.endswith(self.asset)]

    def __enter__(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()
