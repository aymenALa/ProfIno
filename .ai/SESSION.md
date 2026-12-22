# ProfIno Session Handoff

Handoff date: 2026-12-21

## Current goal

Provide the Lead Architect with an accurate current architecture map and session context for the visible frontend error:

`The AI service is temporarily unavailable. Please try again.`

This handoff task is documentation-only. No application code, migrations, Supabase settings, hosted data, or provider configuration was changed while creating this file.

## Skill availability

The repository-local Graphify skill was available and used for scoped architecture lookups. Repository-local `project-learn` and `session-handoff` skill files were not discoverable in `.codex/skills` or the user-level skills directory, so this file follows their requested output objectives using the available Graphify results and targeted inspection.

## Current error context

The frontend chat path is:

`ChatWorkspace` → `sendRagTurn()` → `api.post()` → `POST /api/v1/conversations/rag-turns`.

The backend path is:

`rag_routes.create_rag_turn()` → request identity resolution → `RAGChatService.execute()` → retrieval/context assembly → `RAGChatService._generate()` → `LLMGateway.complete()`.

The safe visible message is produced by `apps/web/lib/rag-client.ts::safeRagErrorMessage()` for either:

- `RAG_GENERATION_UNAVAILABLE`;
- HTTP 503/504 provider-unavailable fallback;
- related embedding/retrieval/generation-unavailable categories.

The backend maps the underlying typed gateway error to a safe RAG error. It does not expose raw provider exceptions, keys, tokens, cookies, authorization headers, or prompt contents.

The current repository intentionally has no real LLM provider connected. `packages/domain/llm.py::create_llm_gateway()` returns `DisabledLLMGateway` when `LLM_ENABLED=false` or `LLM_PROVIDER=disabled`. If generation reaches that gateway, `ProviderDisabled` is converted into the safe unavailable category and the frontend displays the message above. A deterministic fake LLM gateway exists for orchestration tests, but no real provider is configured.

Embedding behavior is separate: local/test configuration now selects the deterministic `FakeEmbeddingGateway` with fixed dimension 32. That correction does not enable LLM generation.

## Recent repository status

The working tree is intentionally not clean. It contains uncommitted approved work from Task 15 and subsequent focused corrections. The current status is:

- Modified application/configuration files include the document library, RAG selection, upload multipart correction, and local fake-embedding configuration changes.
- New documentation: `docs/architecture/document-library-and-rag-selection.md`.
- New regression test: `tests/integration/test_frontend_upload_contract.py`.
- Existing migration and Supabase configuration files were not modified by the handoff task.
- `graphify-out/` remains ignored local development context.

The recent tracked diff includes these modified paths:

`apps/api/.env.example`, `apps/api/app/config.py`, `apps/api/app/contracts.py`, `apps/api/app/document_routes.py`, `apps/api/app/main.py`, `apps/web/app/page.tsx`, `apps/web/components/chat-workspace.tsx`, `apps/web/components/document-workspace.tsx`, `apps/web/lib/api-client.ts`, `apps/web/lib/document-client.ts`, `packages/contracts/schemas/contracts.v1.json`, `packages/db/document_repository.py`, `packages/domain/document.py`, `packages/domain/rag.py`, `tests/contract/test_rag_chat.py`, `tests/integration/test_config.py`, and `tests/integration/test_document_api.py`.

## Recent verification

- `uv sync --directory apps/api` passed.
- Security suite: 17 passed.
- Contract suite: 126 passed.
- Integration suite: 74 passed.
- Configuration tests: 21 passed.
- Embedding gateway tests: 10 passed.
- Indexing tests: 6 passed.
- `pnpm --filter web build` passed.
- `git diff --check` passed with existing Windows line-ending normalization warnings.
- `graphify update .` passed; Graphify reports the existing missing `tree_sitter_sql` dependency for SQL extraction.

The existing Starlette/httpx TestClient deprecation warning remains non-blocking.

## Safety and next-step boundary

Do not infer that the visible unavailable message authorizes connecting a real provider. Grok/xAI, OpenAI, the AI Experimental Lab, real embeddings, hosted Supabase changes, migrations, and storage-bucket changes remain intentionally out of scope. The next diagnostic decision is whether the intended local demo should use the deterministic fake LLM gateway or continue to present the safe disabled-provider state; that decision requires architectural approval before implementation.
