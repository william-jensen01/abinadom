"""
MCP Server — LDS Scripture Citation Index

Exposes the Weaviate vector collections via FastMCP with native MCP protocol handling and ScaleKit-based OAuth 2.1 authentication.

Phase 9 builds startup validation; Phase 10 adds search and get_talk tools.
Phase 13 swaps to HTTP transport with configurable host/port.
Phase 16.1 adds OAuth 2.1 via JWT verification (Auth0 JWKS +PyJWT).
Phase 16.2 replaces FastMCP + BaseHTTPMiddleware with a FastAPI app and per-method auth routing (eliminates anyio task group errors).
Phase 19 replaces the FastAPI + manual JSON-RPC server with FastMCP and built-in ScaleKit authentication (ScalekitProvider).
Phase 24 migrates the vector store to Weaviate.

Architecture (Phase 19):
  - FastMCP is the canonical server framework (no FastAPI, no manual JSON-RPC).
  - MCP protocol (initialize, tools/list, tools/call) is handled natively.
  - Authentication is delegated to FastMCP's ScalekitProvider.
  - OAuth discovery endpoints are served automatically by FastMCP.
  - No custom JWT verification or middleware is used.

Startup sequence:
  1. Connect to Weaviate via get_weaviate_client() (WEAVIATE_HOST/WEAVIATE_PORT env vars) (CORE-01)
  2. Validate all 4 PascalCase collections are present and non-empty (CORE-01/CORE-03)
  3. Embedding server reachability check via embedding call (non-fatal) (CORE-02)
  4. Yield AppContext (Weaviate client) via FastMCP lifespan context (ctx.lifespan_context["app"])

MCP tools (Phase 10):
  - search: semantic search across 4 collections with optional speaker/year/season filters
  - get_talk: retrieve full ordered text of a conference talk by ID

Auth (Phase 19 — ScaleKit via FastMCP):
  - Local mode (SCALEKIT_ENVIRONMENT_URL, SCALEKIT_RESOURCE_ID, or MCP_BASE_URL unset):
    No authentication (auth=None). All MCP endpoints are publicly accessible.
    Intended for localhost and development.
  - Remote/hosted mode (all three env vars set):
    Authentication enforced via ScalekitProvider.
    - initialize: unauthenticated (per MCP spec)
    - tools/list and tools/call: require valid ScaleKit JWT
    - JWT validation is handled internally via JWKS (no custom verifier)
  - OAuth discovery endpoints:
    - /.well-known/oauth-protected-resource
    - /.well-known/oauth-authorization-server
    are automatically served by FastMCP/ScalekitProvider.

Removed in Phase 19:
  - FastAPI app and routing layer
  - Manual JSON-RPC dispatcher
  - BaseHTTPMiddleware (source of anyio task group failures)
  - Auth0 JWKSVerifier (auth/oauth.py)
  - scalekit-sdk-python dependency

All logging goes to stderr only.
"""
import json
import logging
import os
import sys
import uuid
from contextlib import asynccontextmanager
from functools import partial
from dataclasses import dataclass
from pathlib import Path

import weaviate
import requests as http_requests
from fastmcp import FastMCP, Context
from fastmcp.skills.provider import SkillsDirectoryProvider
from starlette.requests import Request
from starlette.responses import JSONResponse
from weaviate.classes.query import Filter, MetadataQuery, GroupBy, Sort
from weaviate.classes.aggregate import GroupByAggregate
from weaviate.util import generate_uuid5

from config.weaviate_client import get_weaviate_client
from config.pipeline_config import (
    WEAVIATE_COLLECTION_NAMES,
    WEAVIATE_SCRIPTURE_COLLECTION_NAMES,
    WEAVIATE_SCRIPTURE_META_COLLECTION,
    WEAVIATE_HYMNS_COLLECTION,
    WEAVIATE_TEACHINGS_COLLECTION,
)
from config.embedding import resolve_embedding_url, get_embedding_function
from db.hymns import open_hymns_db
from db.scripture import open_scripture_db
from db.teachings import TeachingsStore, open_teachings_db
from config.pipeline_config import UNCHECKED_STORY_PARAGRAPH
from tools import hymn_tools, scripture_tools, teachings_tools
from tools.hymn_tools import HymnStore
from tools.quote_lookup import find_quotes
from tools.scripture_tools import NOT_AVAILABLE as SCRIPTURE_NOT_AVAILABLE, ScriptureStore

# ---------------------------------------------------------------------------
# Logging — must be configured before anything else writes to stderr (INTG-01)
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Context dataclass — carries live resources for tool calls
# ---------------------------------------------------------------------------


@dataclass
class AppContext:
    client: weaviate.WeaviateClient
    scripture: ScriptureStore | None = None   # None: scripture.db is not available (talk tools are unaffected)
    scripture_loaded: bool = True             # the three Scripture* collections exist in Weaviate
    hymns: HymnStore | None = None            # None: hymns.db is not available
    hymns_loaded: bool = False                # the Hymns collection exists in Weaviate
    teachings: TeachingsStore | None = None   # None: teachings.db is not available
    teachings_loaded: bool = False            # the PresidentsTeachings collection exists in Weaviate


# Per-collection property extractor: maps collection key -> text snippet from Weaviate properties.
# Talk results have no snippet (their preview, kicker and topics are separate fields).
_SNIPPET_PROP = {
    "paragraphs": lambda p: p.get("text", ""),
    "citations": lambda p: p.get("context_window", "") or p.get("citation_text_raw", ""),
    "footnotes": lambda p: p.get("context_window", "") or p.get("footnote_text_raw", ""),
}

# Per-collection chronological sort property for the browse path (sort_by).
# talks carry a fine-grained ISO talk_date; paragraphs only carry conference_year
# (year granularity). citations and footnotes have no chronological field, so
# sort_by is unsupported there (search returns a clear message rather than erroring).
_SORT_PROP = {
    "talks": "talk_date",
    "paragraphs": "conference_year",
}

CONTENT_TYPES = ("sermon", "brief_remarks", "report", "read_for_speaker", "prayer", "sustaining", "other")


# ---------------------------------------------------------------------------
# Startup helpers — each raises SystemExit(1) on failure
# ---------------------------------------------------------------------------


def _check_embedding() -> None:
    """
    Log embedding server (llama-server) reachability at startup — non-fatal.

    The embedding server is a separate service accessed by URL; the server starts regardless
    of its availability. Search calls will fail gracefully if it is down.
    The /health endpoint reports live embedding server status on demand.
    """
    try:
        embedding_url = resolve_embedding_url()
        ef = get_embedding_function(url=embedding_url, task="query")
        ef(["health check"])
        logger.info("Embedding server reachable at startup (nomic-embed-text ready)")
    except Exception:
        logger.warning(
            "Embedding server unreachable at startup — search will be unavailable until it is running"
        )


def _validate_collections(client: weaviate.WeaviateClient) -> None:
    """Validate all 4 Weaviate collections are present and non-empty. Calls sys.exit(1) on any failure."""
    for name in WEAVIATE_COLLECTION_NAMES.values():
        if not client.collections.exists(name):
            print(
                f"ERROR: Weaviate collection '{name}' not found. Run the pipeline first.",
                file=sys.stderr,
            )
            sys.exit(1)
        result = client.collections.use(name).aggregate.over_all(total_count=True)
        if result.total_count == 0:
            print(
                f"ERROR: Collection '{name}' has 0 records. Re-run the pipeline.",
                file=sys.stderr,
            )
            sys.exit(1)
        logger.info("Validated collection '%s' (%d records)", name, result.total_count)


def _startup() -> AppContext:
    """
    Run all startup validation checks and return an initialized AppContext.

    Called from lifespan before the first tool call is accepted.
    Any failure raises SystemExit(1) with a message to stderr.
    """
    client = get_weaviate_client()
    try:
        client.is_ready()
    except Exception as exc:
        logger.warning("Weaviate unreachable: %s", exc)
        sys.exit(1)
    _check_embedding()
    _validate_collections(client)
    try:
        database = open_scripture_db()      # scripture.db in SCI_DB_DIR, if it is there
        scripture = ScriptureStore.open(database) if database is not None else None
    except Exception as exc:  # noqa: BLE001 — scripture is optional; never block the talk tools
        logger.warning("scripture.db unavailable: %s", exc)
        scripture = None
    loaded, _scripture_report["scripture"] = _scripture_status(client, scripture)
    database = open_hymns_db()              # hymns.db in SCI_DB_DIR, if it is there
    hymns = HymnStore(database) if database is not None else None
    try:
        hymns_loaded = client.collections.exists(WEAVIATE_HYMNS_COLLECTION)
    except Exception as exc:  # noqa: BLE001 — hymns are optional
        logger.warning("Hymns collection check failed: %s", exc)
        hymns_loaded = False
    teachings, teachings_loaded = _teachings(client)
    return AppContext(client=client, scripture=scripture, scripture_loaded=loaded, hymns=hymns,
                      hymns_loaded=hymns_loaded, teachings=teachings, teachings_loaded=teachings_loaded)


def _teachings(client) -> tuple[TeachingsStore | None, bool]:
    """(store on teachings.db or None, PresidentsTeachings collection present). Never raises: teachings are
    optional."""
    store = None
    try:
        database = open_teachings_db()      # teachings.db in SCI_DB_DIR, if it is there
        store = TeachingsStore(database) if database is not None else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("teachings.db unavailable: %s", exc)
    try:
        loaded = client.collections.exists(WEAVIATE_TEACHINGS_COLLECTION)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PresidentsTeachings collection check failed: %s", exc)
        loaded = False
    return store, loaded


_scripture_report: dict = {}    # {"scripture": status} after startup; /health reports it


def _scripture_status(client, scripture: ScriptureStore | None) -> tuple[bool, dict]:
    """(collections present, /health report). Compares the file's build_id with ScriptureMeta's; never raises.

    A mismatch only logs a warning. A ScriptureMeta with `loading_build_id` and no `build_id` (a `--book` slice)
    is "no finished load": loaded_build_id is None, which is not a mismatch.
    """
    status: dict = {"db": scripture is not None, "collections": False,
                    "file_build_id": None, "loaded_build_id": None, "mismatch": False}
    try:
        if scripture is not None:
            status["file_build_id"] = scripture.db.scalar("SELECT value FROM build_meta WHERE key = 'build_id'")
        names = (*WEAVIATE_SCRIPTURE_COLLECTION_NAMES.values(), WEAVIATE_SCRIPTURE_META_COLLECTION)
        status["collections"] = all(client.collections.exists(n) for n in names)
        if status["collections"]:
            for obj in client.collections.use(WEAVIATE_SCRIPTURE_META_COLLECTION).iterator():
                status["loaded_build_id"] = obj.properties.get("build_id") or None
                if not status["loaded_build_id"]:
                    status["loading_build_id"] = obj.properties.get("loading_build_id") or None
                break
    except Exception as exc:  # noqa: BLE001 — scripture is optional
        logger.warning("scripture status check failed: %s", exc)
    file_id, loaded_id = status["file_build_id"], status["loaded_build_id"]
    if file_id and loaded_id and file_id != loaded_id:
        status["mismatch"] = True
        status["hint"] = "re-run `run_scripture_pipeline.py` to reload Weaviate from scripture.db"
        logger.warning("scripture build mismatch: scripture.db build_id %s, Weaviate ScriptureMeta build_id %s; "
                       "re-run `run_scripture_pipeline.py`", file_id, loaded_id)
    return status["collections"], status


# ---------------------------------------------------------------------------
# Pure helper functions — business logic for search and get_talk tools
# ---------------------------------------------------------------------------


def _build_weaviate_filters(year, season, speaker, *, session=None, cites_scripture=None, year_from=None, year_to=None,
                            content_type=None):
    """
    Build a combined Weaviate Filter from optional year, season, speaker, session,
    cites_scripture, year_from, year_to and content_type (talks only) params.

    Returns None when no filters are provided. All filters use native
    Weaviate property filters — no post-filter workaround needed.
    """
    conditions = []
    if year:
        conditions.append(Filter.by_property("conference_year").equal(year))
    if season:
        conditions.append(Filter.by_property("conference_month").equal(season))
    if speaker:
        conditions.append(Filter.by_property("speaker_name").like(f"*{speaker}*"))
    if session:
        conditions.append(Filter.by_property("session_abbr").equal(session))
    if cites_scripture is not None:
        conditions.append(Filter.by_property("has_scripture_citation").equal(cites_scripture))
    if year_from:
        conditions.append(Filter.by_property("conference_year").greater_or_equal(year_from))
    if year_to:
        conditions.append(Filter.by_property("conference_year").less_or_equal(year_to))
    if content_type:
        conditions.append(Filter.by_property("content_type").equal(content_type))
    if not conditions:
        return None
    result = conditions[0]
    for c in conditions[1:]:
        result = result & c
    return result


def _format_search_result(
    document: str,
    meta: dict,
    *,
    relevance=None,
    score_type=None,
    distance=None,
    talk=False,
) -> dict:
    """
    Build the public result dict from a document snippet + Weaviate properties.

    Paragraph, citation and footnote results: snippet (the document; the title when it is empty), speaker_name,
    title, conference_year, conference_month, talk_id.
    Talk results (talk=True) have no snippet: title, speaker_name, conference fields, talk_id, then content_type,
    preview, kicker, topics and stories, each only when present.
    A generated value carries its flag right after it, only when true: title_generated, preview_generated,
    kicker_generated, topics_generated. Story labels are always generated: stories (talk results: the talk's
    labels; paragraph results: the labels pointing at that paragraph) comes with stories_generated: true.
    Optional fields (present only when passed): relevance, score_type, distance. citation_count when not None.
    Questions, search terms and the church_*/generated_* values are never returned.

    D-04: NO pipeline-internal fields (paragraph_id, word_count, text, text_raw,
    source_type, speaker_id, conference_id, etc.).
    """
    result = {}
    if not talk:
        result["snippet"] = document if (document and document.strip()) else meta.get("title", "")
    result["title"] = meta.get("title", "")
    if meta.get("title_generated") is True:
        result["title_generated"] = True
    result.update({
        "speaker_name": meta.get("speaker_name", ""),
        "conference_year": int(meta.get("conference_year", 0)),
        "conference_month": meta.get("conference_month", ""),
        "talk_id": f"talk_{int(meta.get('talk_id', 0))}",
    })
    if relevance is not None:
        result["relevance"] = relevance
    if score_type is not None:
        result["score_type"] = score_type
    if distance is not None:
        result["distance"] = distance
    if talk and meta.get("content_type"):
        result["content_type"] = meta["content_type"]
    fields = [("preview", "talk_preview", "preview_generated"), ("kicker", "kicker", "kicker_generated")] if talk else []
    for out_key, prop, flag in fields:
        if meta.get(prop):
            result[out_key] = meta[prop]
            if meta.get(flag) is True:
                result[flag] = True
    if meta.get("topics") and isinstance(meta["topics"], list):
        result["topics"] = list(meta["topics"])
        if talk and meta.get("topics_generated") is True:
            result["topics_generated"] = True
    if meta.get("stories") and isinstance(meta["stories"], list):
        result["stories"] = [" ".join(label.split()) for label in meta["stories"]]
        result["stories_generated"] = True
    if "citation_count" in meta and meta["citation_count"] is not None:
        result["citation_count"] = int(meta["citation_count"])
    return result


def _parse_talk_id(talk_id: str) -> int | None:
    """
    Parse a talk_id string to an integer, accepting both "talk_8820" and "8820".

    Returns None for strings that cannot be parsed (D-12 / TOOL-04).
    Defensive: strips whitespace and lowercases before parsing.
    """
    normalized = talk_id.strip().lower().replace("talk_", "")
    try:
        return int(normalized)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Module-level constants and auth initialization
# ---------------------------------------------------------------------------

FASTMCP_HOST = os.environ.get("FASTMCP_HOST", "0.0.0.0")
FASTMCP_PORT = int(os.environ.get("FASTMCP_PORT", "7363"))
SCALEKIT_ENVIRONMENT_URL = os.environ.get("SCALEKIT_ENVIRONMENT_URL", "")
SCALEKIT_RESOURCE_ID = os.environ.get("SCALEKIT_RESOURCE_ID", "")
MCP_BASE_URL = os.environ.get("MCP_BASE_URL", "")

# Two-mode auth detection (D-04): ALL THREE must be set for remote mode
_auth = None
if SCALEKIT_ENVIRONMENT_URL and SCALEKIT_RESOURCE_ID and MCP_BASE_URL:
    from fastmcp.server.auth.providers.scalekit import ScalekitProvider
    _auth = ScalekitProvider(
        environment_url=SCALEKIT_ENVIRONMENT_URL,
        resource_id=SCALEKIT_RESOURCE_ID,
        base_url=MCP_BASE_URL,
    )
    logger.info("ScaleKit auth enabled (remote mode)")
else:
    logger.info("Auth disabled (local mode — SCALEKIT env vars not fully set)")

MCP_INSTRUCTIONS = (
    "General Conference talks since 1942, the standard works (verses, chapter summaries, footnotes, the JST), the "
    "hymnbooks and the Teachings of Presidents of the Church. Look in the database before answering from training "
    "data; if you add something from your own knowledge, say so. Put quotation marks only around text a tool "
    "returned, and give the speaker, talk title, month and year with every quote from a talk (manual: president, "
    "book, chapter). Values flagged *_generated (story labels always; titles marked \"(descriptive title)\" or a "
    "\"generated summary\" preview) were written by a model to help search: present them as summaries, never as the "
    "Church's words. Tools: search (semantic + keyword over talks, talk paragraphs, citations, footnotes, scripture "
    "verses, chapters, hymns; talk wording is in paragraphs), get_talk (full text of a talk), get_talk_citations "
    "(scriptures one talk cites), find_by_scripture (conference citations of a verse, with the words around each), "
    "get_citing_talks (every talk citing a verse, with a count; also talks from outside conference, which get_talk "
    "cannot open), get_verse (verse text, footnotes, JST: quote a verse from here, not memory), get_chapter_overview "
    "(what a chapter is about), find_cross_references (verses linked by footnotes), corpus_stats (counts), get_hymn "
    "(a hymn's words, topics, references), search_teachings and get_teachings_chapter (lesson manuals: excerpts of "
    "each president's sermons and writings, chosen and edited by curriculum staff; teaching material, not scripture "
    "or official doctrine). To check a quote, search paragraphs for its wording (search_teachings too for a "
    "president, esp. before 1942), then read the source with get_talk: the speaker may be quoting someone else, so "
    "say whose words they are. If nothing matches, say the wording was not found in these sources; never call a "
    "quote fake. Read a talk before saying what it teaches. MCP skills (not tools): gospel-research, "
    "study-scripture-passage, prepare-talk-or-lesson."
)

@asynccontextmanager
async def _lifespan(server: FastMCP):
    app_ctx: AppContext | None = None     # initialize before try — prevents NameError
    try:
        app_ctx = _startup()
    except SystemExit:
        raise
    except Exception as e:
        print(f"ERROR: Unexpected startup failure: {e}", file=sys.stderr)
        sys.exit(1)
    try:
        yield {"app": app_ctx}
    finally:
        if app_ctx is not None:           # guard — app_ctx may be None if startup failed
            app_ctx.client.close()


mcp = FastMCP("abinadom", instructions=MCP_INSTRUCTIONS, auth=_auth, lifespan=_lifespan)

# Agent Skills live in skills/ next to this file, so the path holds from any cwd and in the image.
SKILLS_DIR = Path(__file__).resolve().parent / "skills"
mcp.add_provider(SkillsDirectoryProvider(SKILLS_DIR))

@mcp.custom_route("/health", methods=["GET"])
async def health_handler(request: Request) -> JSONResponse:
    """Return server health with live embedding server and Weaviate reachability checks."""
    status = {"embedding": "reachable", "weaviate": "reachable"}
    http_status = 200

    # Embedding server check: live embedding call (per D-09 — same approach as _check_embedding but without sys.exit on failure)
    try:
        embedding_url = resolve_embedding_url()
        ef = get_embedding_function(url=embedding_url, task="query")
        ef(["health"])
    except Exception:
        status["embedding"] = "unreachable"
        http_status = 503

    # Weaviate check: HTTP GET with 2s timeout (D-19 — no gRPC client per health poll)
    try:
        host = os.environ.get("WEAVIATE_HOST", "localhost")
        port = os.environ.get("WEAVIATE_PORT", "8080")
        resp = http_requests.get(
            f"http://{host}:{port}/v1/.well-known/ready", timeout=2
        )
        if not resp.ok:
            raise RuntimeError(f"HTTP {resp.status_code}")
    except Exception:
        status["weaviate"] = "unreachable"
        http_status = 503

    payload = {"status": "ok" if http_status == 200 else "degraded", **status, **_scripture_report}
    return JSONResponse(payload, status_code=http_status)


# ---------------------------------------------------------------------------
# MCP tool functions — Phase 10 (search and get_talk)
# ---------------------------------------------------------------------------

@mcp.tool()
async def search(
    query: str,
    speaker: str | None = None,
    year: int | None = None,
    season: str | None = None,
    collection: str = "paragraphs",
    limit: int = 5,
    alpha: float | None = None,
    group_by_talk: bool = False,
    session: str | None = None,
    cites_scripture: bool | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    query_properties: list[str] | None = None,
    offset: int = 0,
    sort_by: str | None = None,
    results_per_talk: int = 3,
    book: str | None = None,
    volume: str | None = None,
    chapter: int | None = None,
    variant: str | None = None,
    topic: str | None = None,
    section: str | None = None,
    content_type: str | None = None,
    ctx: Context = None,
) -> str:
    """Search LDS General Conference content by meaning.

    Use collection='paragraphs' for passage text, 'talks' for talk discovery,
    'citations' for scripture references, 'footnotes' for footnote content.
    Use collection='scripture_verses' to search the scripture text itself (KJV wording
    matters, so alpha=0.0 gives exact-phrase keyword search) and 'scripture_chapters'
    to find which chapter is about a topic.
    Use collection='hymns' to find a hymn by a line of its words, its title or a topic
    (Hymns for Home and Church, Hymns, Children's Songbook); each result shows the best-matching stanza.
    To find a hymn by its story, author or meaning ("written by a blind woman"), add query_properties=["about"].

    Talk results carry title, preview, kicker, topics, stories and content_type (each when known), no snippet.
    The title, preview, kicker and topics may be generated (written by a model, not the Church): each is then
    followed by title_generated, preview_generated, kicker_generated or topics_generated (present only when true).
    stories are short labels of the stories the talk tells, always generated (stories_generated: true).
    Paragraph results carry the paragraph text as snippet, their talk's title (title_generated: true when it is
    a descriptive title for a talk the Church calls "Untitled"), and the generated labels of any story told in
    that paragraph (stories, stories_generated: true). Present generated values as summaries, never as the
    Church's words; quote only snippets.

    Args:
        query: Natural language search query.
        speaker: Optional speaker name filter (substring match, e.g. "Holland").
        year: Optional conference year filter (e.g. 2020).
        season: Optional conference season filter ("April" or "October").
        collection: Collection to search - "talks", "paragraphs" (default), "citations", "footnotes",
            "scripture_verses", "scripture_chapters" or "hymns".
        limit: Number of results to return (default 5, max 20).
        alpha: Blend of vector (1.0) and keyword/BM25 (0.0). Default 0.7 (hybrid); 0.4 for
            scripture_verses and hymns, where people remember the wording and keyword matches should weigh more.
            Between the two, paragraphs holding a query of 6 or more words nearly word for word come first
            (score_type "quote_match"; relevance is then the share of the query's words found in order), unless
            it is a stock phrase that many paragraphs hold. Even 1.0 does not prove the exact wording: the paragraph
            may have other words in between, and below 1.0 a missing word may be a "not". Compare the snippet.
        group_by_talk: If True (paragraphs only), cluster results by talk_id.
            Grouped results are always vector-ranked (search_mode "vector_grouped")
            regardless of alpha, and require the embedding service; alpha applies
            only to the flat, non-grouped path.
        session: Optional session abbreviation filter (exact match, e.g. "Sun AM").
        cites_scripture: Optional bool; True/False keeps only passages that do/don't cite scripture.
        year_from: Optional inclusive lower bound on conference_year.
        year_to: Optional inclusive upper bound on conference_year.
        query_properties: Optional list of property names to restrict BM25/hybrid keyword matching.
            To find a story or a question rather than exact wording, search paragraphs with
            ["stories"] (generated story labels) or ["likely_questions"] (generated questions the
            paragraph answers; not returned); talks also have "search_terms" (not returned). Default search
            barely weighs these fields, so name them when that is what you are looking for.
            hymns: "title", "lyrics" and "topics" by default; ["about"] searches how a hymn came to be, its authors
            and its principles instead (Hymns for Home and Church only; each result then carries the best-matching
            paragraph as about).
        offset: Number of results to skip for pagination (default 0).
        sort_by: Sort order for browse path only — 'date_desc' (newest first) or 'date_asc' (oldest first).
        results_per_talk: Max passages per talk when group_by_talk=True (default 3, max 10).
        book: Scripture collections: book name or abbreviation ("Alma", "1 Ne.", "D&C"). hymns: the hymnbook,
            slug or title ("hymns-for-home-and-church", "Hymns", "Children's Songbook").
        volume: Scripture collections only. Volume title or short name ("Book of Mormon", "bofm").
        chapter: Scripture collections only. Chapter or section number.
        variant: scripture_verses only. "standard" (default), "jst" or "both".
        topic: hymns only. Keeps hymns with a topic holding these words in order, ignoring capitals
            ("faith" matches "Articles of Faith", not "faithful").
        section: hymns only. Keeps hymns whose book section holds these words in order ("Easter").
        content_type: talks only. Keep only talks of this kind: "sermon", "brief_remarks", "report",
            "read_for_speaker" (a talk read by someone else), "prayer", "sustaining" or "other". Default: all
            talks. It describes a whole talk, so any other collection returns an error message.
    """
    app: AppContext = ctx.lifespan_context["app"]

    if collection == "hymns":
        if not app.hymns_loaded:
            return hymn_tools.SEARCH_NOT_AVAILABLE
        if any(x is not None for x in (speaker, year, season, session, cites_scripture, year_from, year_to)):
            return "speaker, year, season, session, cites_scripture and year_from/to apply only to talk collections."
        if any(x is not None for x in (volume, chapter, variant)):
            return "volume, chapter and variant apply only to the scripture_verses and scripture_chapters collections."
        if content_type is not None:
            return "content_type applies only to the talks collection."
        if group_by_talk:
            return "group_by_talk is only supported for the paragraphs collection."
        return hymn_tools.search(app.client, query, book=book, topic=topic, section=section, alpha=alpha, limit=limit,
                                 offset=offset, query_properties=query_properties, sort_by=sort_by)

    scripture_key = collection.removeprefix("scripture_") if collection in ("scripture_verses", "scripture_chapters") else None
    col_name = WEAVIATE_SCRIPTURE_COLLECTION_NAMES[scripture_key] if scripture_key else WEAVIATE_COLLECTION_NAMES.get(collection)
    if col_name is None:
        return f"Unknown collection '{collection}'. Valid: talks, paragraphs, citations, footnotes, scripture_verses, scripture_chapters, hymns."
    if topic is not None or section is not None:
        return "topic and section apply only to the hymns collection."
    if scripture_key and not app.scripture_loaded:
        return SCRIPTURE_NOT_AVAILABLE
    if not scripture_key and any(x is not None for x in (book, volume, chapter, variant)):
        return "book, volume, chapter and variant apply only to the scripture_verses and scripture_chapters collections."
    if scripture_key and any(x is not None for x in (speaker, year, season, session, cites_scripture, year_from, year_to)):
        return "speaker, year, season, session, cites_scripture and year_from/to apply only to talk collections."
    if scripture_key == "chapters" and variant is not None:
        return "variant applies only to the scripture_verses collection."

    if content_type is not None:
        if collection != "talks":
            return "content_type applies only to the talks collection."
        if content_type not in CONTENT_TYPES:
            return f"Unknown content_type '{content_type}'. Valid: {', '.join(CONTENT_TYPES)}."

    if group_by_talk and collection != "paragraphs":
        return "group_by_talk is only supported for the paragraphs collection."

    if alpha is None:
        alpha = 0.4 if scripture_key == "verses" else 0.7
    alpha = max(0.0, min(1.0, alpha))
    limit = max(1, min(limit, 20))
    offset = max(0, offset)
    results_per_talk = max(1, min(results_per_talk, 10))
    fmt = _format_search_result
    if scripture_key:
        weaviate_filter = scripture_tools.build_scripture_filter(
            app.scripture, scripture_key, book=book, volume=volume, chapter=chapter, variant=variant)
        if isinstance(weaviate_filter, str):
            return weaviate_filter
        fmt = lambda _snippet, props, **kw: scripture_tools.format_scripture_result(scripture_key, props, **kw)  # noqa: E731
    else:
        weaviate_filter = _build_weaviate_filters(
            year, season, speaker,
            session=session,
            cites_scripture=cites_scripture,
            year_from=year_from,
            year_to=year_to,
            content_type=content_type,
        )
        if collection == "talks":
            fmt = lambda snippet, props, **kw: _format_search_result(snippet, props, talk=True, **kw)  # noqa: E731
    col = app.client.collections.use(col_name)
    snippet_fn = _SNIPPET_PROP.get(collection, lambda p: "")
    if content_type is not None and "content_type" not in {p.name for p in col.config.get().properties}:
        return "content_type is not available: the talks were loaded without the generated talk metadata."

    # Compute total count for pagination envelope (best-effort; None on failure)
    total = None
    try:
        tc = col.aggregate.over_all(filters=weaviate_filter, total_count=True).total_count
        if tc is not None:
            total = int(tc)
    except Exception:
        pass

    # Validate sort_by — only recognised values are honoured; treat others as None
    if sort_by not in ("date_desc", "date_asc"):
        sort_by = None

    # Empty/whitespace query — browse or error
    if not query.strip():
        # sort_by is honoured per-collection: talks sort by ISO talk_date,
        # paragraphs by conference_year (year granularity). citations/footnotes
        # have no chronological field, so a sort request there is rejected clearly.
        sort_prop = _SORT_PROP.get(collection) if sort_by is not None else None
        if sort_by is not None and sort_prop is None:
            return f"sort_by is not supported for the '{collection}' collection (no chronological field). Use 'talks' or 'paragraphs'."
        if weaviate_filter is None and sort_prop is None:
            return "Provide a query, at least one filter (speaker, year, year_from/to, season, session, cites_scripture, content_type), or sort_by."
        sort_arg = None
        if sort_prop is not None:
            sort_arg = Sort.by_property(sort_prop, ascending=(sort_by == "date_asc"))
        fetch_kwargs: dict = dict(filters=weaviate_filter, limit=limit, offset=offset)
        if sort_arg is not None:
            fetch_kwargs["sort"] = sort_arg
        result = col.query.fetch_objects(**fetch_kwargs)
        if not result.objects:
            return "No results found."
        results = [
            fmt(snippet_fn(obj.properties), obj.properties)
            for obj in result.objects
        ]
        has_more = bool(total is not None and (offset + len(results)) < total)
        return json.dumps(
            {"search_mode": "browse_filtered", "results": results, "total": total, "has_more": has_more},
            ensure_ascii=False,
            indent=2,
        )

    # Embedding — needed when alpha > 0, and always when grouping (group_by_talk
    # is routed through near_vector, which requires a query vector).
    need_vector = alpha != 0.0 or group_by_talk
    query_vector = None
    embedding_failed = False

    if need_vector:
        try:
            embedding_url = resolve_embedding_url()
            ef = get_embedding_function(url=embedding_url, task="query")
            query_vector = ef([query])[0]
        except Exception as e:
            logger.warning("Embedding server unavailable for search (falling back to bm25): %s", e)
            embedding_failed = True

    # Determine effective search path
    if embedding_failed:
        effective_alpha = 0.0
        search_mode = "keyword_only_embedding_unavailable"
    elif alpha == 0.0:
        effective_alpha = 0.0
        search_mode = "keyword"
    elif alpha == 1.0:
        effective_alpha = 1.0
        search_mode = "vector"
    else:
        effective_alpha = alpha
        search_mode = "hybrid"

    # Grouped path — routed through near_vector regardless of alpha. On this
    # Weaviate version hybrid+group_by returns zero groups, so grouping only works
    # via the vector path; it requires a query vector. When none is available
    # (embedding server down), grouping cannot run — say so plainly instead of returning empty.
    if group_by_talk:
        if query_vector is None:
            return (
                "group_by_talk requires semantic search (a query embedding), which is "
                "currently unavailable. Retry without group_by_talk, or once the "
                "embedding service is reachable."
            )
        group_by_arg = GroupBy(prop="talk_id", number_of_groups=limit, objects_per_group=results_per_talk)
        result = col.query.near_vector(
            near_vector=query_vector,
            limit=limit,
            offset=offset,
            filters=weaviate_filter,
            target_vector="default",
            group_by=group_by_arg,
            return_metadata=MetadataQuery(distance=True, certainty=True),
        )
        # weaviate-client returns groups as a dict {group_value: GroupObject};
        # iterate its values and read the group value from .name.
        groups_raw = getattr(result, "groups", None)
        if not groups_raw:
            return "No results found."
        groups_out = []
        for group in groups_raw.values():
            group_val = getattr(group, "name", None)
            try:
                talk_id_str = f"talk_{int(group_val)}"
            except (ValueError, TypeError):
                talk_id_str = str(group_val)
            paragraphs = []
            for obj in group.objects:
                props = obj.properties
                meta = obj.metadata
                relevance = getattr(meta, "certainty", None)
                dist = getattr(meta, "distance", None)
                paragraphs.append(fmt(
                    snippet_fn(props), props,
                    relevance=relevance, score_type="vector_certainty", distance=dist,
                ))
            groups_out.append({"talk_id": talk_id_str, "paragraphs": paragraphs})
        has_more = bool(total is not None and (offset + len(groups_out)) < total)
        return json.dumps(
            {"search_mode": "vector_grouped", "groups": groups_out, "total": total, "has_more": has_more},
            ensure_ascii=False,
            indent=2,
        )

    # Paragraphs that quote the query go first, whatever hybrid search makes of them. The page is then cut from the
    # combined list, so the ranking is read from its start.
    quotes = []
    if (collection == "paragraphs" and 0.0 < alpha < 1.0
            and (not query_properties or "text" in {p.split("^")[0] for p in query_properties})):   # "text^3": boosted
        try:
            quotes = find_quotes(col, query, weaviate_filter)
        except Exception as e:
            logger.warning("Quote lookup failed (search goes on without it): %s", e)
    fetch_offset, fetch_limit = (0, offset + limit) if quotes else (offset, limit)

    # Execute the appropriate Weaviate query (non-grouped)
    if effective_alpha == 1.0:
        result = col.query.near_vector(
            near_vector=query_vector,
            limit=limit,
            offset=offset,
            filters=weaviate_filter,
            target_vector="default",
            return_metadata=MetadataQuery(distance=True, certainty=True),
        )
    elif effective_alpha == 0.0:
        bm25_kwargs: dict = dict(
            query=query,
            limit=fetch_limit,
            offset=fetch_offset,
            filters=weaviate_filter,
            return_metadata=MetadataQuery(score=True),
        )
        if query_properties:
            bm25_kwargs["query_properties"] = query_properties
        result = col.query.bm25(**bm25_kwargs)
    else:
        kwargs: dict = dict(
            query=query,
            vector=query_vector,
            alpha=effective_alpha,
            limit=fetch_limit,
            offset=fetch_offset,
            filters=weaviate_filter,
            target_vector="default",
            return_metadata=MetadataQuery(score=True),
        )
        if query_properties:
            kwargs["query_properties"] = query_properties
        result = col.query.hybrid(**kwargs)

    # Non-grouped output
    objects = result.objects
    quote_share = {obj.uuid: share for obj, share in quotes}
    if quotes:
        ranked = [obj for obj, _ in quotes] + [obj for obj in objects if obj.uuid not in quote_share]
        objects = ranked[offset:offset + limit]
    if not objects:
        return "No results found."

    results = []
    for obj in objects:
        props = obj.properties
        meta = obj.metadata
        if obj.uuid in quote_share:
            row = fmt(snippet_fn(props), props, relevance=quote_share[obj.uuid], score_type="quote_match")
        elif effective_alpha == 1.0:
            relevance = getattr(meta, "certainty", None)
            dist = getattr(meta, "distance", None)
            row = fmt(
                snippet_fn(props), props,
                relevance=relevance, score_type="vector_certainty", distance=dist,
            )
        elif effective_alpha == 0.0:
            relevance = getattr(meta, "score", None)
            row = fmt(
                snippet_fn(props), props,
                relevance=relevance, score_type="bm25",
            )
        else:
            relevance = getattr(meta, "score", None)
            row = fmt(
                snippet_fn(props), props,
                relevance=relevance, score_type="hybrid_fusion",
            )
        results.append(row)

    has_more = bool(total is not None and (offset + len(results)) < total)
    return json.dumps(
        {"search_mode": search_mode, "results": results, "total": total, "has_more": has_more},
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
async def get_talk(
    talk_id: str,
    ctx: Context = None,
) -> str:
    """Retrieve the full text of a General Conference talk by ID.

    Use search to find a talk_id first, then call this to retrieve full text.

    Output: header lines (Speaker, Title, Conference, Session, then Content type and Preview when known), a
    blank line, a "Stories: <label> (¶n); ..." line and a blank line when the talk has stories, then the
    paragraphs, separated by blank lines, each starting with its number "¶n ".
    The title, preview and story labels may be generated (written by a model, not the Church): a generated
    title is marked "(descriptive title)", a generated preview is labelled "Preview (generated summary):",
    and the story labels are always generated. A story shows its ¶ only when its quote was found in that
    paragraph. Present generated text as summaries, never as the Church's words; quote only the paragraph text.

    Args:
        talk_id: Talk identifier (e.g. "talk_8820" or "8820").
    """
    app: AppContext = ctx.lifespan_context["app"]

    talk_num = _parse_talk_id(talk_id)
    if talk_num is None:
        return f"Invalid talk_id format '{talk_id}'. Expected format: 'talk_8820' or '8820'."

    talks_col = app.client.collections.use(WEAVIATE_COLLECTION_NAMES["talks"])
    talk_obj = talks_col.query.fetch_object_by_id(generate_uuid5(f"talk_{talk_num}"))
    if talk_obj is None:
        return f"No talk found with ID '{talk_id}'."

    tm = talk_obj.properties
    title = tm.get("title", "") + (" (descriptive title)" if tm.get("title_generated") is True else "")
    header_lines = [
        f"Speaker: {tm.get('speaker_name', '')}",
        f"Title: {title}",
        f"Conference: {tm.get('conference_month', '')} {tm.get('conference_year', '')}",
        f"Session: {tm.get('session_description', '')}",
    ]
    if tm.get("content_type"):
        header_lines.append(f"Content type: {tm['content_type']}")
    if tm.get("talk_preview"):
        label = "Preview (generated summary)" if tm.get("preview_generated") is True else "Preview"
        header_lines.append(f"{label}: " + " ".join(tm["talk_preview"].split()))
    header = "\n".join(header_lines)
    stories = _stories_line(tm.get("stories"), tm.get("story_paragraphs"))
    if stories:
        header += "\n\n" + stories

    paras_col = app.client.collections.use(WEAVIATE_COLLECTION_NAMES["paragraphs"])
    para_result = paras_col.query.fetch_objects(
        filters=Filter.by_property("talk_id").equal(talk_num),
        limit=10000,
        sort=Sort.by_property("paragraph_number", ascending=True),
    )

    if not para_result.objects:
        return f"No paragraphs found for talk_id '{talk_id}'."

    body = "\n\n".join(_numbered(obj.properties) for obj in para_result.objects)
    return f"{header}\n\n{body}"


def _numbered(props: dict) -> str:
    """A paragraph's text prefixed "¶n " with its paragraph_number (no prefix when it has none)."""
    number = props.get("paragraph_number")
    text = props.get("text", "")
    return f"¶{number} {text}" if number is not None else text


def _stories_line(labels, paragraphs) -> str:
    """'Stories: <label> (¶n); ...' from the talk's parallel stories/story_paragraphs arrays; '' when none."""
    if not labels:
        return ""
    paragraphs = list(paragraphs or [])
    items = []
    for i, label in enumerate(labels):
        number = paragraphs[i] if i < len(paragraphs) else UNCHECKED_STORY_PARAGRAPH
        items.append(" ".join(label.split()) if number == UNCHECKED_STORY_PARAGRAPH else f"{' '.join(label.split())} (¶{number})")
    return "Stories: " + "; ".join(items)


# ---------------------------------------------------------------------------
# Pure helpers and MCP tool for find_by_scripture (Wave 2 Agent C)
# ---------------------------------------------------------------------------


def _normalize_book(book: str) -> str:
    """
    Title-case each word in book, preserving leading digits.

    "romans" -> "Romans", "1 nephi" -> "1 Nephi".
    str.capitalize() leaves digits unchanged, so "1" stays "1".
    """
    return " ".join(w.capitalize() for w in book.strip().split())


def _build_scripture_filter(
    book: str,
    chapter: int | None,
    verse_start: int | None,
    verse_end: int | None,
    resolver=None,
):
    """
    Build a combined Weaviate Filter for scripture citation lookup.

    A citation's `book` is core.db's FullName ("Sections" for the D&C, "First Nephi", "The Epistle to the Romans")
    and its `book_id` is core.db's BookID. When `resolver` (scripture.db's BookResolver) knows the book ("D&C",
    "1 Ne.", "romans"), the filter matches its core book id. Otherwise (no scripture.db, a JST name, or a book the
    resolver lacks such as "Old Testament") `book` is title-cased and matched as written.
    chapter and verse range are ANDed when provided.
    Verse overlap: citation [vs, ve] overlaps query [qs, qe] when vs <= qe AND ve >= qs.
    """
    found = resolver.resolve(book) if resolver is not None else None
    # A JST name keeps the name match: core.db has no separate JST books, so the book id would match every citation.
    core_book_id = found[0].get("core_book_id") if found and not found[1] else None
    if core_book_id is not None:
        f = Filter.by_property("book_id").equal(int(core_book_id))
    else:
        f = Filter.by_property("book").equal(_normalize_book(book))

    if chapter is not None:
        f = f & Filter.by_property("chapter").equal(chapter)

    if verse_start is not None:
        q_end = verse_end if verse_end is not None else verse_start
        # citation.verse_start <= query_end  (citation begins before our range ends)
        f = f & Filter.by_property("verse_start").less_or_equal(q_end)
        # citation.verse_end >= query_start  (citation ends after our range begins)
        f = f & Filter.by_property("verse_end").greater_or_equal(verse_start)

    return f


@mcp.tool()
async def find_by_scripture(
    book: str,
    chapter: int | None = None,
    verse_start: int | None = None,
    verse_end: int | None = None,
    limit: int = 10,
    ctx: Context = None,
) -> str:
    """Find which General Conference talks cite a given scripture.

    Searches the citations collection by scripture reference using a pure property
    filter — no embedding or embedding server required, so this works even when the
    embedding server is unavailable or down.

    Args:
        book: Book name or abbreviation (required), as for get_verse ("Romans", "1 Ne.", "D&C").
            Without scripture.db, or for a name it does not know, the name is matched as core.db spells it.
        chapter: Optional chapter number to narrow results.
        verse_start: Optional starting verse. When combined with verse_end, finds
            citations whose verse range overlaps [verse_start, verse_end].
        verse_end: Optional ending verse (inclusive). Defaults to verse_start when
            verse_start is provided but verse_end is omitted (single-verse lookup).
        limit: Maximum number of citation hits to return (default 10).

    Returns a JSON list of {speaker_name, title, conference_year, talk_id, scripture_ref, context_window}, plus
    title_generated: true when the talk's title was written by a model (a descriptive title for a talk the
    Church calls "Untitled"); present it as a description, not the Church's title.
    """
    app: AppContext = ctx.lifespan_context["app"]

    citations_col = app.client.collections.use(WEAVIATE_COLLECTION_NAMES["citations"])
    talks_col = app.client.collections.use(WEAVIATE_COLLECTION_NAMES["talks"])

    resolver = app.scripture.resolver if app.scripture is not None else None
    scripture_filter = _build_scripture_filter(book, chapter, verse_start, verse_end, resolver)

    # Pure filter query — no vector / no embedding call
    citation_result = citations_col.query.fetch_objects(
        filters=scripture_filter,
        limit=limit,
    )

    if not citation_result.objects:
        return "No talks found citing that scripture."

    # Collect distinct talk_id ints for a single batched join (avoids N+1 queries)
    distinct_ids = list(
        {int(obj.properties.get("talk_id", 0)) for obj in citation_result.objects}
    )

    # One bulk fetch for all related talks
    talk_result = talks_col.query.fetch_objects(
        filters=Filter.any_of(
            [Filter.by_property("talk_id").equal(t) for t in distinct_ids]
        ),
        limit=len(distinct_ids),
    )
    talk_map = {
        int(obj.properties.get("talk_id", 0)): obj.properties
        for obj in talk_result.objects
    }

    results = []
    for obj in citation_result.objects:
        props = obj.properties
        talk_id_int = int(props.get("talk_id", 0))
        talk = talk_map.get(talk_id_int, {})
        entry = {
            "speaker_name": talk.get("speaker_name", ""),
            "title": talk.get("title", ""),
            "conference_year": int(talk.get("conference_year", 0)),
            "talk_id": f"talk_{talk_id_int}",
            "scripture_ref": props.get("scripture_ref", ""),
            "context_window": props.get("context_window", ""),
        }
        if talk.get("title_generated") is True:
            entry["title_generated"] = True
        results.append(entry)

    return json.dumps(results, ensure_ascii=False, indent=2)


@mcp.tool()
async def corpus_stats(
    collection: str = "talks",
    group_by: str | None = None,
    limit: int = 20,
    ctx: Context = None,
) -> str:
    """Returns aggregate counts across a collection, optionally grouped by a field (e.g. speaker_name, conference_year, conference_month); no embedding needed.

    Args:
        collection: Collection to aggregate - "talks" (default), "paragraphs", "citations", "footnotes",
            "scripture_verses" or "scripture_chapters". scripture_verses counts 41,995 standard verses plus
            1,359 JST verses printed in the Church edition (variant "jst", no has_jst); group_by="variant"
            separates them.
        group_by: Optional property name to group by (e.g. "speaker_name", "conference_year", "conference_month";
            for the scripture collections "volume" or "book", and "variant" or "has_jst" on scripture_verses).
        limit: Maximum number of groups to return when group_by is set (default 20).

    On talks, title, topics and the other talk values hold the best value, which may be generated (written by a
    model, not the Church); group_by="topics_generated" or "title_generated" separates them.

    For the scripture collections a grouped result also carries "total" (all objects) and, when some objects
    have no value for group_by (e.g. front-matter pages in scripture_chapters have no book), "ungrouped".
    """
    app: AppContext = ctx.lifespan_context["app"]

    scripture = collection in ("scripture_verses", "scripture_chapters")
    if scripture:
        if not app.scripture_loaded:
            return SCRIPTURE_NOT_AVAILABLE
        col_name = WEAVIATE_SCRIPTURE_COLLECTION_NAMES[collection.removeprefix("scripture_")]
    elif collection in WEAVIATE_COLLECTION_NAMES:
        col_name = WEAVIATE_COLLECTION_NAMES[collection]
    else:
        return f"Unknown collection '{collection}'. Valid: talks, paragraphs, citations, footnotes, scripture_verses, scripture_chapters."

    col = app.client.collections.use(col_name)

    if group_by is None:
        res = col.aggregate.over_all(total_count=True)
        return json.dumps({"collection": collection, "total": res.total_count})

    if not scripture:
        res = col.aggregate.over_all(group_by=GroupByAggregate(prop=group_by), total_count=True)
        groups = [
            {"value": group.grouped_by.value, "count": group.total_count}
            for group in res.groups
        ]
        groups.sort(key=lambda g: g["count"], reverse=True)
        groups = groups[:limit]
        return json.dumps({"collection": collection, "group_by": group_by, "groups": groups}, ensure_ascii=False)

    # Weaviate returns no groups (not an error) for a property the collection lacks, so check it here.
    props = [p.name for p in col.config.get().properties]
    if group_by not in props:
        return f"Unknown group_by property '{group_by}' for {collection}. Valid: {', '.join(props)}."

    total = col.aggregate.over_all(total_count=True).total_count
    # Group-by caps the number of groups (100 by default); ask for all of them so the ungrouped count is exact.
    res = col.aggregate.over_all(group_by=GroupByAggregate(prop=group_by, limit=max(total, 1)), total_count=True)
    groups = [
        {"value": group.grouped_by.value, "count": group.total_count}
        for group in res.groups
    ]
    # Objects with no value for group_by (null) fall in no group.
    ungrouped = total - sum(g["count"] for g in groups)
    groups.sort(key=lambda g: g["count"], reverse=True)
    out = {"collection": collection, "group_by": group_by, "total": total, "groups": groups[:limit]}
    if ungrouped > 0:
        out["ungrouped"] = ungrouped
    return json.dumps(out, ensure_ascii=False)


@mcp.tool()
async def get_talk_citations(
    talk_id: str,
    limit: int = 100,
    ctx: Context = None,
) -> str:
    """Return the ordered scripture citations for a single talk. No embedding needed.

    Args:
        talk_id: Talk identifier (e.g. "talk_8820" or "8820").
        limit: Maximum number of citations to return (default 100, capped at 500).
    """
    app: AppContext = ctx.lifespan_context["app"]

    talk_num = _parse_talk_id(talk_id)
    if talk_num is None:
        return f"Invalid talk_id format '{talk_id}'. Expected format: 'talk_8820' or '8820'."

    limit = max(1, min(limit, 500))

    citations_col = app.client.collections.use(WEAVIATE_COLLECTION_NAMES["citations"])
    result = citations_col.query.fetch_objects(
        filters=Filter.by_property("talk_id").equal(talk_num),
        limit=limit,
        sort=Sort.by_property("paragraph_number", ascending=True),
    )

    if not result.objects:
        return f"No citations found for talk_id '{talk_id}'."

    # Secondary sort by char_position within each paragraph for stable ordering.
    # Weaviate's single-key sort handles paragraph_number; Python handles char_position.
    sorted_objects = sorted(
        result.objects,
        key=lambda o: (
            o.properties.get("paragraph_number") or 0,
            o.properties.get("char_position") or 0,
        ),
    )

    results = []
    for o in sorted_objects:
        props = o.properties
        results.append({
            "scripture_ref": props.get("scripture_ref", ""),
            "book": props.get("book", ""),
            "chapter": props.get("chapter"),
            "verses": props.get("verses", ""),
            "verse_start": props.get("verse_start"),
            "verse_end": props.get("verse_end"),
            "context_window": props.get("context_window", ""),
            "paragraph_number": props.get("paragraph_number"),
        })

    return json.dumps(results, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Scripture tools — read scripture.db directly (no embedding, no Weaviate)
# ---------------------------------------------------------------------------

@mcp.tool()
async def get_verse(
    book: str,
    chapter: int,
    verse_start: int | None = None,
    verse_end: int | None = None,
    include_footnotes: bool = True,
    include_jst: bool = False,
    numbering: str = "standard",
    include_citing_talks: bool = False,
    ctx: Context = None,
) -> str:
    """Return scripture verses with their chapter summary, footnotes and optionally the JST. No embedding needed.

    Args:
        book: Book name or abbreviation ("Alma", "1 Nephi", "1 Ne.", "First Nephi", "D&C", "Psalms").
            "JST Genesis" reads the Joseph Smith Translation in its own chapter and verse numbering.
        chapter: Chapter (or D&C section) number. For a one-chapter book ("Jude", 3) means Jude 1:3.
        verse_start: First verse; omit for the whole chapter.
        verse_end: Last verse of a range (default: verse_start).
        include_footnotes: Attach each verse's footnotes with their references (default true).
        include_jst: Attach the JST verses the Church links to each verse (its JST footnotes and appendix).
        numbering: "standard" (default) or "jst" (same as a "JST ..." book).
        include_citing_talks: Add citing_talks_count (distinct titled talks in core.db that cite these verses,
            conference or not; get_citing_talks lists the same talks), for more than one verse
            citing_talks_by_verse [{reference, count}], and untitled_talks_omitted when untitled citing talks were
            left out. No list of talks: page through them with get_citing_talks. A verse's JST citations count
            through the JST verses its footnotes name and through the JST appendix passages whose Compare range
            covers it, whatever their size. JST Gen. 1:1–8:18 is not followed: its text is published as the Book of
            Moses, and its Compare range (Gen. 1:1–6:13) goes through the Moses footnotes instead: for those verses a
            non-JST citation of a Book of Moses verse that one of the verse's footnotes links to also counts, the
            main verse before any bracket ("Moses 6:21 (21–68)" is Moses 6:21); Moses refs on other verses are not
            followed.

    When hymns link the verses (in JST numbering, the JST verses), hymns lists them: each hymn's book, number and
    title, refs (the linked verses among those asked for, e.g. ["Isa. 60:1–3"]) and whole_chapter: true when the
    hymn links the whole chapter.

    When Teachings of Presidents of the Church passages link the verses in their text or footnotes (in JST
    numbering, those linking the JST verses: "JST Matthew" 3:24), teachings lists up to 10: the president's own
    words first (verse in the paragraph, then in its footnote), then life stories, study questions and Related
    Scriptures lists; one per book within each, newest book first. Each: {book, president, page, chapter?, title, para, section, text, link, refs,
    whole_chapter?, via_note? (only a footnote links it), source_talk? {talk_id, title, date, speaker} (the
    conference talk it is excerpted from: get_talk(talk_id))}, listed in book order; teachings_total counts them
    all, and teachings_by_book [{president, book, count}] says where the rest are (get_teachings_chapter reads
    them). Teachings are lesson manuals, not scripture or official doctrine.

    Returns JSON {reference, chapter_summary, verses: [{reference, verse, text, jst?, footnotes?}],
    citing_talks_count?, citing_talks_by_verse?, untitled_talks_omitted?, hymns?, teachings?, teachings_total?,
    teachings_by_book?}.
    """
    app: AppContext = ctx.lifespan_context["app"]
    if app.scripture is None:
        return SCRIPTURE_NOT_AVAILABLE
    result = scripture_tools.get_verse(app.scripture, book, chapter, verse_start, verse_end,
                                       include_footnotes=include_footnotes, include_jst=include_jst,
                                       numbering=numbering, include_citing_talks=include_citing_talks,
                                       hymns=app.hymns.verse_hymns if app.hymns is not None else None,
                                       teachings=(partial(teachings_tools.verse_teachings, app.teachings)
                                                  if app.teachings is not None else None))
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


@mcp.tool()
async def get_citing_talks(
    book: str,
    chapter: int,
    verse_start: int | None = None,
    verse_end: int | None = None,
    limit: int = 25,
    offset: int = 0,
    conference_only: bool = False,
    order: str = "newest",
    ctx: Context = None,
) -> str:
    """List the talks in core.db that cite a scripture, one page at a time. No embedding needed.

    Matches what get_verse counts: the verses themselves (KJV or "JST ..." input), and for a KJV verse also the
    JST citations of the JST verses its footnotes name and of every JST verse of a JST appendix passage whose
    "Compare" range covers the verse (JST Gen. 14:25–40 compares Gen. 14:18–20, so talks citing it are listed for
    Gen. 14:18), whatever the passage's size. JST Gen. 1:1–8:18 is not followed: its text is published as the
    Book of Moses, and its Compare range (Gen. 1:1–6:13) goes through the Moses footnotes instead: for those verses
    each footnote ref into the Book of Moses is followed, to the verse the ref links to ("Moses 6:21 (21–68)" is Moses
    6:21 only): a non-JST citation of that Moses verse counts for the Genesis verse and shows in the talk's cites
    ("Moses 6:59"). Moses refs on other verses (Gen. 9:1 → Moses 5:2) are not followed; input "Moses" itself is
    unchanged. A talk found only through appendix passages or Moses verses (none of its matched citations is of a
    verse asked for or of a footnote's JST verse) has "via": those passages, written as get_verse(include_jst)
    prints them ("JST Gen. 14:25–40"), and Moses verses ("Moses 6:59", one entry per verse), in canonical order
    (book, chapter, first verse: "Moses 3:7" before "Moses 3:17"); other talks have no "via".
    Every titled talk is listed, conference or not; untitled talks are left out and counted in
    untitled_talks_omitted when there are any. get_talk fetches only the entries with get_talk_available=true.
    A talk's cites merge consecutive verses of one book and chapter into a range ("John 3:14–17", "JST Gen.
    14:17–40"); this is intentional, to keep the response small, since core.db stores each verse of a range
    separately. Standard and JST references are never merged together.

    Args:
        book: Book name or abbreviation, as for get_verse ("John", "D&C", "JST Genesis").
        chapter: Chapter (or D&C section) number.
        verse_start: First verse; omit for the whole chapter.
        verse_end: Last verse of a range (default: verse_start).
        limit: Talks per page (default 25, at most 100).
        offset: Talks to skip; pass the previous page's next_offset to continue.
        conference_only: Only talks with get_talk_available=true; total counts the talks after this filter.
        order: "newest" (default) or "oldest" by date.

    Returns JSON {reference, total, offset, limit, next_offset (null on the last page),
    citing_talks: [{talk_id, title, date, cites, get_talk_available, via?}]}.
    """
    app: AppContext = ctx.lifespan_context["app"]
    if app.scripture is None:
        return SCRIPTURE_NOT_AVAILABLE
    result = scripture_tools.get_citing_talks(app.scripture, book, chapter, verse_start, verse_end, limit=limit,
                                              offset=offset, conference_only=conference_only, order=order)
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


@mcp.tool()
async def get_chapter_overview(
    book: str,
    chapter: int,
    ctx: Context = None,
) -> str:
    """Orient on a chapter before reading it: title, intro, summary, verse count and its most-referenced
    cross-reference targets. No embedding needed.

    Args:
        book: Book name or abbreviation ("Alma", "1 Ne.", "D&C").
        chapter: Chapter (or D&C section) number.
    """
    app: AppContext = ctx.lifespan_context["app"]
    if app.scripture is None:
        return SCRIPTURE_NOT_AVAILABLE
    result = scripture_tools.get_chapter_overview(app.scripture, book, chapter)
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


@mcp.tool()
async def find_cross_references(
    book: str,
    chapter: int,
    verse: int,
    ctx: Context = None,
) -> str:
    """One hop of the footnote graph around a verse: the scripture its footnotes point to (grouped by footnote)
    and the other verses whose footnotes point here. Reads scripture.db only; no embedding needed.

    Outgoing: a JST range is listed one target per JST verse ("JST Rom. 7:5", "JST Rom. 7:6", ...); a target that
    is not a chapter (a facsimile or a book's front matter) is given as its page URI, with the footnote's label.
    Incoming: a footnote naming a verse range counts for every verse in it, and one naming a whole chapter counts
    for every verse of that chapter, marked whole_chapter: true. Study-help links (Topical Guide, ...) are left out.

    Args:
        book: Book name or abbreviation ("Alma", "1 Ne.", "D&C").
        chapter: Chapter (or D&C section) number.
        verse: Verse number.

    Returns JSON {reference, outgoing: [{marker, context, text, targets: [{category, label, target}]}],
    incoming: [{reference, footnotes: [{marker, context, text, whole_chapter?}]}]}.
    """
    app: AppContext = ctx.lifespan_context["app"]
    if app.scripture is None:
        return SCRIPTURE_NOT_AVAILABLE
    result = scripture_tools.find_cross_references(app.scripture, book, chapter, verse)
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Hymns — read hymns.db directly (no embedding, no Weaviate)
# ---------------------------------------------------------------------------

@mcp.tool()
async def get_hymn(
    book: str | None = None,
    number: str | None = None,
    title: str | None = None,
    ctx: Context = None,
) -> str:
    """Return a hymn from Hymns for Home and Church, Hymns (1985) or the Children's Songbook: its words, topics,
    credits, tune, scripture references and media links, and for Hymns for Home and Church the Church's "About the
    Hymns" study page. No embedding needed.

    Look a hymn up by number (with or without the book) or by its whole title (capitals and the apostrophe style
    are ignored). When several hymns match (#2 is in two books; two hymns share a title), returns their list.

    Args:
        book: The hymnbook, slug or title: "hymns-for-home-and-church" ("Hymns for Home and Church"), "hymns"
            ("Hymns"), "childrens-songbook" ("Children's Songbook").
        number: The hymn number, as a string ("1", "1054", "20a"); matches only that exact number.
        title: The whole title ("The Morning Breaks").

    Returns JSON {book, number, title, slug, lang, section, topics, stanzas: [{type, number?, text}], notes?, credits,
    tune, scriptures: [{link_url, link_text, reference, book, chapter, verse_start, verse_end} | {..., whole_chapter}
    | {link_url, link_text, unresolved}], media: [{type, url}], about?, arrangement_of?, arrangements?}, or
    {matches: [{book, number, title}]}. scriptures[].reference reads with get_verse; from_about: true marks one that
    only the study page lists, not the hymnbook. about: {url, byline?, background (how the hymn came to be, what it
    means), principles, questions, study_guides: [{title, url}], family_activities, music_helps?}, lists of paragraphs.
    """
    app: AppContext = ctx.lifespan_context["app"]
    if app.hymns is None:
        return hymn_tools.NOT_AVAILABLE
    result = app.hymns.get_hymn(book, number, title)
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Teachings of Presidents of the Church — search reads PresidentsTeachings; chapters read teachings.db
# ---------------------------------------------------------------------------

@mcp.tool()
async def search_teachings(
    query: str,
    book: str | None = None,
    section: str | None = None,
    kind: str | None = None,
    chapter: int | None = None,
    limit: int = 10,
    alpha: float | None = None,
    ctx: Context = None,
) -> str:
    """Search the 17 Teachings of Presidents of the Church manuals (Joseph Smith to Russell M. Nelson) by meaning
    and wording: one result per paragraph. Teachings of Presidents of the Church are Church lesson manuals:
    excerpts from each president's sermons and writings, chosen and edited by curriculum staff. Use them as
    teaching material, not as scripture or official doctrine.

    Each result: president, book (slug), book_title, page, kind, chapter?, title (the chapter title), section (its
    heading)?, subsection?, para (¶ on the page, as get_teachings_chapter numbers it), text, link, source_talk
    {talk_id, title, date, speaker} when the passage is excerpted from a General Conference talk (get_talk(talk_id)
    opens the original), and also_in [{section, para, link}] when the same paragraph text is elsewhere too
    (Invitations and Promises repeats Teachings paragraphs; one result is shown, preferring the one with a source).

    Args:
        query: Words to find or a question.
        book: A president's name ("John Taylor", "Nelson"; a surname only when no other president has it) or a
            book slug ("teachings-john-taylor").
        section: Only paragraphs under this kind of heading: "teachings" (Teachings of ...: the president's own
            words; use it to quote him), "life" (From the Life of ...), "study" (Suggestions for Study: questions
            written by curriculum staff, not the president's words), "chapter-introduction" (McKay, Lee),
            "invitations" (Invitations and Promises: Nelson), "testimonies" (Joseph Smith), "life-and-ministry"
            (the headed parts of the life and ministry pages), or the book introduction's "intro-how-to-use",
            "intro-sources", "intro-teaching", "intro-personal-study". Paragraphs under no heading (opening quotes,
            historical summaries, the appendix, parts of book introductions and of six books' life and ministry
            pages) have no section: filter those by kind.
        kind: Only paragraphs of this page kind: "chapter", "introduction" (the book's), "life-and-ministry" (incl.
            "ministry"), "historical-summary", "appendix".
        chapter: Only this chapter number (with book: one chapter).
        limit: Number of results (default 10, max 20).
        alpha: Blend of vector (1.0) and keyword/BM25 (0.0). Default 0.4: people remember the wording, so keyword
            matches weigh more; 0.0 for an exact quote, 0.7 for a question in your own words.
    """
    app: AppContext = ctx.lifespan_context["app"]
    if not app.teachings_loaded:
        return teachings_tools.SEARCH_NOT_AVAILABLE
    return teachings_tools.search(app.client, app.teachings, query, book=book, section=section, kind=kind,
                                  chapter=chapter, limit=limit, alpha=alpha)


@mcp.tool()
async def get_teachings_chapter(
    book: str | None = None,
    chapter: int | None = None,
    page: str | None = None,
    include_media: bool = False,
    ctx: Context = None,
) -> str:
    """Read a page of a Teachings of Presidents of the Church manual in order, as the Church site shows it: every
    paragraph with its ¶ number, the section and subsection headings, footnotes, scripture links and the conference
    talks passages are taken from. No embedding needed. Teachings of Presidents of the Church are Church lesson
    manuals: excerpts from each president's sermons and writings, chosen and edited by curriculum staff. Use them
    as teaching material, not as scripture or official doctrine.

    With no book: the 17 books. With a book only: its contents (pages in order). With a book and a chapter or page:
    the page.

    Args:
        book: A president's name ("John Taylor", "Nelson") or a book slug ("teachings-john-taylor").
        chapter: The chapter number.
        page: Instead of a chapter, a page slug or title from the contents ("introduction", "historical-summary",
            "the-life-and-ministry-of-john-taylor").
        include_media: Also list the image captions, video titles and map labels (left out by default).

    Returns JSON {book, president, book_title, page, kind, chapter?, title, title_number, link, previous?, next?,
    blocks: [{para?, role? (heading | citation; absent: prose), element? (absent: p), section?, subsection?,
    subsection_number?, minor_heading?, container?, decision? (store | skip; absent: embed), text, link, notes?
    (footnote markers), source? {talk_id, via, method}, scriptures? [references for get_verse]}], footnotes:
    [{marker, text, links?, talk_id?, method?}], talks: {talk_id: {title, date, speaker, link?}}}. Headings carry
    their section and subsection; a prose block names them only where they change (absent: as the block before).
    A block's source or a footnote's talk_id ("talk_6801") is the conference talk it is from: get_talk(talk_id)
    opens the original. method "...+see_also": the footnote's own source is another work, the talk is a further
    reference.
    """
    app: AppContext = ctx.lifespan_context["app"]
    if app.teachings is None:
        return teachings_tools.NOT_AVAILABLE
    result = teachings_tools.get_chapter(app.teachings, book, chapter, page, include_media)
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


if __name__ == "__main__":
    import asyncio
    asyncio.run(mcp.run_http_async(
        host=FASTMCP_HOST,
        port=FASTMCP_PORT,
        transport="http"
    ))
