# Graphify Development-Time Workflow

## Purpose and boundary

ProfIno uses the official Graphify project for local development-time codebase understanding:

<https://github.com/Graphify-Labs/graphify>

Graphify is used for code structure, scoped queries, relationship discovery, provenance, and development context. It is not an automatic prompt-quota optimizer. Runtime hybrid RAG remains a separate system for user-document retrieval, embeddings, keyword search, vector search, reranking, citations, and context assembly. This task does not add runtime Graphify endpoints, user-document ingestion, or 3D graph UI functionality.

## Installation

The official PyPI package is `graphifyy` (double `y`); the installed executable is `graphify`:

```powershell
uv tool install graphifyy
graphify --version
graphify --help
```

The project-scoped Codex setup is:

```powershell
graphify install --project --platform codex
```

This installs the local Codex skill under `.codex/skills/graphify/`, registers the project hook, and updates `AGENTS.md`. It does not configure a hosted Graphify MCP service.

## Local graph generation and updates

The current graph was generated with the deterministic, code-only workflow:

```powershell
graphify extract . --code-only --no-cluster
```

This writes local output to `graphify-out/`, including `graph.json`. `--code-only` uses local AST parsing and skips semantic LLM extraction. After code changes, update the existing graph with the supported AST-only command:

```powershell
graphify update .
```

Re-run the `extract` command when a clean rebuild is needed. `graphify-out/` is ignored by `.gitignore` and must remain local development context unless a later architecture decision explicitly changes that policy.

## Scoped queries and relationship tracing

Use the graph before broad source inspection. Examples:

```powershell
graphify query "Where is the FastAPI app defined and how are the health endpoints exposed?" --depth 2 --budget 600
graphify path "health()" "_request_id()"
graphify explain "RequestIDMiddleware"
```

Prefer the smallest query that answers the question. Open only the source files or symbols identified by the scoped result. If the graph is stale, incomplete, or does not answer the question, fall back to direct repository inspection and then update the graph after code changes.

## Codex workflow and safety

Codex should query Graphify first for codebase-structure questions, use the returned scoped files/symbols, and inspect raw source only after the relevant locations are identified. Graphify output is local development context, not a substitute for source review.

- Never send secrets, credentials, `.env` files, private keys, or sensitive source content to Graphify.
- The code-only workflow is preferred because it performs deterministic local AST parsing without an external model.
- Never copy the entire `graph.json` or the entire graph into an LLM prompt; pass only the smallest relevant query result.
- Do not use Graphify as runtime hybrid RAG or as a user-document ingestion engine.
- Do not use Graphify to claim token-quota optimization. Runtime token control belongs to limited hybrid-RAG retrieval, reranking, summaries, context budgets, and caching.

`.graphifyignore` excludes environment files, virtual environments, local Supabase state, build artifacts, and Graphify output. The repository `.gitignore` excludes `graphify-out/` so generated output is not accidentally committed.

## Current limitations

The current repository is small. The code-only build indexed 18 code files and produced 125 nodes and 161 edges without clustering. Unsupported configuration, lock, documentation, and placeholder files are not represented as AST nodes. Community reports were intentionally skipped with `--no-cluster`, and the graph must be refreshed after source changes. Graphify is a development aid; source files and tests remain authoritative.
