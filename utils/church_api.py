"""
Church API access shared by the fetch scripts.

Sessions are created by the caller and passed in. Nothing here installs a
global cache: talk pages may come from the cache, but topic pages and the
named conference's contents page must always be fresh, since they are what
change.

Politeness: requests are sequential, network requests start at least
MIN_INTERVAL seconds apart (cache hits aren't throttled), retries wait
RETRY_DELAY seconds, and sessions send a User-Agent naming the project.

Cache keys: the API answers with "Vary: Accept-Encoding", and requests_cache
honours it, so sessions pin Accept-Encoding. Otherwise the cache only works in
environments whose urllib3 offers the same encodings (a March cache built with
"gzip, deflate, zstd" was entirely missed by "gzip, deflate").
"""

import os
import threading
import time
from typing import Any, Dict
from urllib.parse import quote, urlencode

import requests
import requests_cache

API_BASE_URL = "https://www.churchofjesuschrist.org/study/api/v3/language-pages/type/dynamic?lang=eng&uri="
REQUEST_TIMEOUT = (5, 30)  # (connect, read): a dead address (e.g. broken IPv6) costs 5s, not 30s
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_PATH = os.path.join(ROOT_DIR, "http_cache")  # requests_cache adds .sqlite
MIN_INTERVAL = 0.5  # seconds between network requests (≤ 2/s)
RETRY_DELAY = 5.0  # seconds before retrying a failed request
USER_AGENT = "lds-sci-mcp-fetch/1.0 (conference metadata sync; sequential, max 2 req/s)"
HEADERS = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"}

_throttle_lock = threading.Lock()
_last_network_request = 0.0


def cached_session(cache_path: str | None = None) -> requests.Session:
    """Session whose responses are cached on disk forever (talk pages).

    The cache file is cache_path if given, else the path in the SCI_HTTP_CACHE
    environment variable (when set and non-empty), else CACHE_PATH.
    """
    if cache_path is None:
        cache_path = os.environ.get("SCI_HTTP_CACHE") or CACHE_PATH
    parent = os.path.dirname(os.path.abspath(cache_path))
    os.makedirs(parent, exist_ok=True)
    session = requests_cache.CachedSession(
        cache_path, backend="sqlite", expire_after=requests_cache.NEVER_EXPIRE
    )
    session.headers.update(HEADERS)
    return session


def fresh_session() -> requests.Session:
    """Plain, uncached session (topics, the named conference's contents page)."""
    session = requests.Session()
    session.headers.update(HEADERS)
    return session


def _get(session: requests.Session, url: str, headers: Dict[str, str] | None = None) -> requests.Response:
    """session.get, so network requests start at least MIN_INTERVAL apart."""
    global _last_network_request
    with _throttle_lock:
        wait = MIN_INTERVAL - (time.monotonic() - _last_network_request)
        if wait > 0:
            time.sleep(wait)
        started = time.monotonic()
        response = session.get(url, timeout=REQUEST_TIMEOUT, **({"headers": headers} if headers else {}))
        if not getattr(response, "from_cache", False):
            _last_network_request = started
        return response


def get_json(session: requests.Session, uri: str, retries: int = 1) -> Dict[str, Any]:
    """GET an API page by Church URI. Retries, then raises on failure."""
    url = f"{API_BASE_URL}{uri}"
    for attempt in range(retries + 1):
        try:
            response = _get(session, url)
            response.raise_for_status()
            return response.json()
        except (requests.exceptions.RequestException, ValueError):
            if attempt == retries:
                raise
            time.sleep(RETRY_DELAY)


CONTENT_URL = "https://www.churchofjesuschrist.org/study/api/v3/language-pages/type/content?lang=eng&uri="


def get_content(session: requests.Session, uri: str, retries: int = 1) -> requests.Response:
    """GET a page from the `type/content` endpoint (scripture pages), throttled like get_json.

    Returns the Response, so callers can store the body unmodified. Network errors and 5xx answers are
    retried; after the last try a network error is raised and a 5xx response is returned.
    """
    for attempt in range(retries + 1):
        try:
            response = _get(session, f"{CONTENT_URL}{uri}")
            if response.status_code < 500 or attempt == retries:
                return response
        except requests.exceptions.RequestException:
            if attempt == retries:
                raise
        time.sleep(RETRY_DELAY)


MUSIC_API_URL = "https://www.churchofjesuschrist.org/media/music/api"


def get_music(session: requests.Session, typ: str, identifier: str, lang: str = "eng",
              retries: int = 1) -> requests.Response:
    """GET the Church music API (`api?type=<typ>&lang=<lang>&identifier=<identifier>`), throttled like get_json.

    The identifier is URL-encoded (CloudFront answers 400 to raw JSON braces, brackets and quotes). Returns the
    Response, so callers can store the body unmodified. Network errors and 5xx answers are retried; after the last
    try a network error is raised and a 5xx response is returned.
    """
    url = f"{MUSIC_API_URL}?{urlencode({'type': typ, 'lang': lang, 'identifier': identifier}, quote_via=quote)}"
    for attempt in range(retries + 1):
        try:
            response = _get(session, url)
            if response.status_code < 500 or attempt == retries:
                return response
        except requests.exceptions.RequestException:
            if attempt == retries:
                raise
        time.sleep(RETRY_DELAY)


STUDY_URL = "https://www.churchofjesuschrist.org/study"


def get_page_data(session: requests.Session, uri: str, lang: str = "eng", retries: int = 1) -> requests.Response:
    """GET a study page's data, as the site's own browser code does: `/study<uri>?lang=<lang>` with the header
    `RSC: 1`, which answers 307 to `…&_rsc=…` and then 200 `text/x-component` (a React Server Components flight
    stream; extractors/rsc.py reads it). Throttled like get_json.

    Returns the Response, so callers can store the body unmodified. Network errors and 5xx answers are retried;
    after the last try a network error is raised and a 5xx response is returned.
    """
    url = f"{STUDY_URL}{uri}?{urlencode({'lang': lang})}"
    for attempt in range(retries + 1):
        try:
            response = _get(session, url, headers={"RSC": "1"})
            if response.status_code < 500 or attempt == retries:
                return response
        except requests.exceptions.RequestException:
            if attempt == retries:
                raise
        time.sleep(RETRY_DELAY)
