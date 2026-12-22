"""One page of the Church study site, fetched and checked: what the fetch scripts share.

    text = get(session, uri, lang)     # the response body as served, to store unmodified
    page = read(uri, text)             # its page object (extractors/rsc.py)

Both raise PageError naming `uri` and what is wrong, so a malformed response is never stored or built from.
"""
import requests

from extractors import rsc
from utils import church_api

RSC_TYPE = "text/x-component"


class PageError(Exception):
    pass


def bare(uri: str) -> str:
    """A study URI without query or fragment: how pages are stored and compared."""
    return uri.split("#")[0].split("?")[0]


def get(session: requests.Session, uri: str, lang: str) -> str:
    try:
        resp = church_api.get_page_data(session, uri, lang)
    except requests.exceptions.RequestException as e:
        raise PageError(f"{uri}: {type(e).__name__}: {e}")
    if resp.status_code != 200:
        raise PageError(f"{uri}: HTTP {resp.status_code}")
    if not resp.headers.get("Content-Type", "").startswith(RSC_TYPE):
        raise PageError(f"{uri}: Content-Type {resp.headers.get('Content-Type')!r}, not {RSC_TYPE}")
    try:
        return resp.content.decode("utf-8")   # the flight stream is UTF-8; its text rows count UTF-8 bytes
    except UnicodeDecodeError:
        raise PageError(f"{uri}: the response is not UTF-8")


def read(uri: str, text: str) -> dict:
    try:
        page = rsc.page(text)
    except rsc.RscError as e:
        raise PageError(f"{uri}: {e}")
    if page["uri"] != uri:
        raise PageError(f"{uri}: the response is the page {page['uri']}")
    return page
