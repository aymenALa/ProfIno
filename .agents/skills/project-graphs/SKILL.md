---
name: project-graphs
description: "Creates or updates `learn/GRAPHS.md` with up to 4 accurate Mermaid diagrams (Architecture, Request Flow, Data/RLS Map, Phase Roadmap). Use when completing a visual-mapping phase, onboarding, or after architecture, route, schema, or phase changes. Do NOT use when making tiny single-file edits that do not change system structure or flow."
---

# Project Graphs

Maintain `learn/GRAPHS.md` as a dedicated, accurate visual reference backed by real code, routes, and migrations.

## Procedure

### Step 1 — Inspect Real System Structure

1. Use `graphify query` / `graphify path` first when Graphify is available to trace real module and data boundaries without dumping directories.
2. Inspect actual entry points, routes, services, SQL migrations/RLS policies, and `.ai/SESSION.md` / `learn/PROJECT_MAP.md` for phase status.
3. **Never draw unbuilt components as live**—clearly label planned/future nodes or omit them until designed.

### Step 2 — Update `learn/GRAPHS.md` (Up to 4 Mermaid Graphs)

Start from `templates/GRAPHS.md` if `learn/GRAPHS.md` does not exist. Include only the graphs that add real clarity:

1. **Graph 1: System Architecture** (`flowchart TB`) — Frontend, API, Agents/Tools, DB/Storage, External Providers.
2. **Graph 2: Core Request & Streaming Flow** (`sequenceDiagram`) — User → UI → API → RAG/Graphify → LLM Gateway → SSE/Response.
3. **Graph 3: Data & RLS Ownership Map** (`erDiagram`) — core tables and `user_id` / `workspace_id` ownership relationships from real migrations.
4. **Graph 4: Phase & Dependency Roadmap** (`flowchart LR`) — Completed vs. Active vs. Next phases.

### Step 3 — Mermaid Syntax & Accuracy Hygiene

- **Quote every node label** containing parentheses, brackets, or colons (e.g., `API["API Service (FastAPI)"]`).
- Keep each diagram compact and readable (avoid sprawling spaghetti graphs).
- Verify table names, foreign keys, and route flows match actual files on disk.
- Confirm **zero secrets, tokens, hardcoded model IDs, or private URLs** appear in any diagram.

## Output Format

Report briefly:
- Path updated (`learn/GRAPHS.md`)
- Which graphs were created/updated (1–4)
- Any planned/unbuilt nodes explicitly flagged (or `All shown components verified on disk`).
