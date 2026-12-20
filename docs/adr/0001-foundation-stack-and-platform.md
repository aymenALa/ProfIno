# ADR 0001: Foundation stack and platform

- **Status:** Accepted
- **Date:** 2026-12-20
- **Scope:** Phase 1, Task 1

## Decision

ProfIno uses Next.js App Router, TypeScript, and Tailwind CSS for the frontend. The backend uses Python 3.12 and FastAPI, with uv as the Python package/tool manager. pnpm is the JavaScript package manager.

Supabase is the default hosted platform: hosted PostgreSQL, pgvector, Supabase Auth, Supabase Storage, and RLS/database policies provide the default production and demo persistence boundary. The local Supabase CLI Docker stack is the development and integration-testing environment and is distinct from the hosted Supabase project.

Graphify-Labs/graphify is the selected future graph/codebase component: https://github.com/Graphify-Labs/graphify. Graphify will support scoped codebase understanding, graph traversal, relationship discovery, explainability, and future validated knowledge-graph/3D-space work. It is not an automatic prompt-quota optimizer.

Runtime hybrid RAG remains separate and will handle user-document retrieval, embeddings, keyword search, vector search, reranking, citations, and context assembly. No Graphify installation or runtime RAG implementation is part of this task.

## Consequences

- The repository can establish frontend/backend contracts without prematurely implementing product features.
- Production persistence is designed around managed Supabase services rather than container disk.
- Local development can run against the existing Supabase Docker configuration without changing the hosted project.
- Future Graphify work has a dedicated package boundary and must use scoped, query-first codebase access.
