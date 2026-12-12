# Abinadom

> And behold, the record of this people is engraven upon plates which is had by the kings, according to the generations; and I know of no revelation save that which has been written, neither prophecy; wherefore, that which is sufficient is written. And I make an end.
>
> — Omni 1:11

An MCP (Model Context Protocol) server that exposes the BYU Scripture Citation Index as a hybrid semantic + keyword search tool. Built on Weaviate vector embeddings (Ollama `nomic-embed-text`) of 5,838 General Conference talks (1942–present), covering talks, paragraphs, citations, and footnotes. Connect from Claude.ai, Claude Desktop, or any MCP-compatible client.

## Tools

- **`search`** — Hybrid semantic + keyword search across talks, paragraphs, citations, and footnotes. An `alpha` parameter blends vector and BM25 (0.0 = keyword, 1.0 = semantic, default 0.7); results carry a relevance score. Optional speaker, year, and season filters, plus `group_by_talk` (paragraphs) to spread results across talks.
- **`get_talk`** — Retrieve the full ordered text of a conference talk by ID.
- **`find_by_scripture`** — Find which talks cite a given scripture by book (required), chapter, and verses. No embedding required.
- **`corpus_stats`** — Aggregate counts across a collection, optionally grouped by a field (e.g. speaker, year).
- **`get_hymn`** — A hymn from Hymns for Home and Church, Hymns or the Children's Songbook, by number or title: words, topics, credits, scripture references and media links. `search(collection="hymns")` finds hymns by a line of their words, a title or a topic, and `get_verse` lists the hymns that link a verse.

## Skills

The server ships three Agent Skills from `skills/` (`gospel-research`, `study-scripture-passage`, `prepare-talk-or-lesson`). MCP clients with skills support get them from the server automatically; nothing to install.

To use them in claude.ai, which loads skills by upload, make one zip per skill and upload each:

```bash
python scripts/package_skills.py dist/skills   # writes dist/skills/<name>.zip (stdlib only)
```

Then in claude.ai open Settings → Capabilities → Skills, choose Upload skill, and select each zip.

## Guides

| Guide | Description |
|-------|-------------|
| [Connection Guide](docs/CONNECTION.md) | Connect Claude.ai, Claude Desktop, or any MCP client |
| [Self-Deploy Guide](docs/DEPLOY.md) | Deploy the full stack on a new Linux server |
| [Infrastructure Setup](infra/SETUP.md) | Caddy reverse proxy + Cloudflare Tunnel |

## Quick Start

**Connecting to an existing server:**

1. Open Claude.ai → Settings → Integrations → Add MCP Server
2. Enter: `https://mcp.yourdomain.com/mcp`
3. Complete the OAuth login
4. Search for "faith and repentance" in chat

**Deploying a new instance:**

See [docs/DEPLOY.md](docs/DEPLOY.md) for the full walkthrough.

## Tech Stack

- **Runtime:** Python 3.12, FastMCP (HTTP transport)
- **Vector DB:** Weaviate with Ollama nomic-embed-text embeddings
- **Auth:** ScaleKit OAuth 2.1 (JWT via JWKS), RFC 9728 resource metadata
- **Infra:** Docker Compose, Caddy, Cloudflare Tunnel

## License

This project is for personal/educational use.
