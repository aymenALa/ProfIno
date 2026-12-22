# ProfIno Project Map

Generated for the Lead Architect handoff on 2026-12-21 from the current repository state and the local Graphify code graph. This is an architecture map, not an implementation plan.

## Repository shape

ProfIno is a pnpm/uv monorepo:

- `apps/web/` — Next.js App Router frontend, TypeScript, Tailwind CSS.
- `apps/api/` — FastAPI application, typed settings, HTTP routes, request identity, and safe error mapping.
- `apps/worker/` — reserved worker application boundary.
- `packages/domain/` — provider-neutral domain models and application services, including identity, documents, indexing, retrieval, RAG, LLM, embeddings, quotas, and conversations.
- `packages/db/` — persistence and retrieval adapters, including in-memory and Supabase/RLS-bound repositories.
- `packages/auth/` — provider-neutral authentication gateway and Supabase lazy client boundary.
- `packages/storage/` — provider-neutral object-storage boundary and adapters.
- `packages/contracts/` — canonical JSON Schema and shared contract definitions.
- `packages/graphify-adapter/` — future Graphify integration boundary; Graphify itself remains development-time codebase context.
- `tests/contract/`, `tests/integration/`, `tests/security/`, and `tests/e2e/` — layered verification.
- `supabase/` — local migration/configuration source; hosted deployment is controlled separately.
- `docs/architecture/` — architecture decisions and feature-boundary documentation.

## Runtime entry points

### Backend

- `apps/api/app/main.py` creates the FastAPI `app`, configures request IDs and credentialed CORS, initializes application state, and includes the route routers.
- API startup constructs identity, auth, profile, quota, conversation, document, indexing, embedding, retrieval, and RAG services from typed settings.
- The backend is synchronous at the current route/service boundaries and remains stateless in production; durable data is delegated to persistence/storage adapters.

### Frontend

- `apps/web/app/page.tsx` is the current client page and composes `ChatWorkspace` and `DocumentWorkspace`.
- `apps/web/components/chat-workspace.tsx` manages anonymous session state, conversation state, question submission, retry, safe errors, citations, and selected-document state.
- `apps/web/components/document-workspace.tsx` manages the owned document library, upload/index/delete controls, ready-document selection, and library refresh.
- `apps/web/lib/api-client.ts` is the shared fetch boundary. It uses `credentials: "include"`, request IDs, safe JSON error parsing, and preserves multipart `FormData`.
- `apps/web/lib/session-client.ts`, `document-client.ts`, and `rag-client.ts` provide typed browser-safe API calls. Tokens and cookies are not placed in browser storage or React state.

## Current backend route map

- `/health`, `/ready` — foundation health/readiness.
- `/api/v1/sessions/anonymous`, `/api/v1/sessions/current` — anonymous session lifecycle.
- `/api/v1/profile` — protected profile boundary.
- `/api/v1/conversations`, `/api/v1/conversations/{id}`, and related history/delete routes — conversation lifecycle.
- `/api/v1/conversations/rag-turns` — RAG chat orchestration boundary.
- `/api/v1/documents`, `/api/v1/documents/{id}`, and `/api/v1/documents/{id}/index` — owned document, storage, and indexing boundaries.

## Active AI/RAG architecture

The runtime RAG path is:

1. `ChatWorkspace` calls `sendRagTurn()` in `apps/web/lib/rag-client.ts`.
2. The browser sends `POST /api/v1/conversations/rag-turns` through `apiRequest()` with credentials included.
3. `apps/api/app/rag_routes.py` resolves the provider-neutral request identity and delegates to `RAGChatService`.
4. `packages/domain/rag.py::RAGChatService.execute()` admits request quota, validates selected document ownership/readiness, loads or creates the owned conversation, obtains a query embedding for vector/hybrid mode, calls the retriever, assembles bounded context/citations, generates an answer, and persists user/assistant messages.
5. `packages/domain/retrieval.py` provides the hybrid retrieval protocol and in-memory implementation. `packages/db/retrieval_repository.py` provides the Supabase RPC/PostgREST adapter with caller-scoped filters.
6. `packages/domain/context.py` assembles bounded context and citation provenance.
7. `packages/domain/llm.py` defines the provider-neutral `LLMGateway`, fake/disabled gateways, quota reservation/finalization, and safe provider errors.

Graphify/code graph remains separate from runtime hybrid RAG. Graphify is for scoped codebase understanding and relationship discovery; it is not a prompt-quota optimizer or a user-document retrieval engine.

## Active AI/LLM error path

The current repository intentionally has no real LLM provider connected. The default safe configuration is disabled for LLM generation (`llm_enabled=false`, `llm_provider=disabled`) while local/test embedding configuration uses the deterministic fake embedding gateway.

When the RAG route reaches generation:

1. `RAGChatService._generate()` calls `LLMGateway.complete()`.
2. `DisabledLLMGateway.complete()` raises the safe `ProviderDisabled` domain error when the LLM is disabled. A fake gateway can instead raise deterministic timeout, unavailable, invalid-request, rate-limit, or malformed-response errors.
3. `RAGChatService._generate()` maps LLM gateway failures to `RAGGenerationUnavailable` or `RAGGenerationTimeout`.
4. `apps/api/app/rag_routes.py` converts the typed RAG error into a safe HTTP error payload with status, error code, retryability, and request ID; raw provider exceptions and secrets are not retained.
5. `apps/web/lib/api-client.ts` extracts the safe payload from FastAPI's `detail` wrapper into `ApiRequestError`.
6. `apps/web/lib/rag-client.ts::safeRagErrorMessage()` maps `RAG_GENERATION_UNAVAILABLE`, HTTP 503, and related provider-unavailable categories to the visible message: `The AI service is temporarily unavailable. Please try again.`

Therefore, the visible message identifies a safe provider/gateway category, not a raw provider diagnosis. With the current disabled local LLM configuration, the expected cause is that generation is intentionally unavailable. This map does not enable a provider or change configuration.

## Configuration and provider boundaries

- `apps/api/app/config.py` owns typed environment validation.
- Local/test embedding defaults now select `FakeEmbeddingGateway` with dimension 32; production rejects fake embedding selection and requires real-provider configuration when enabled.
- `packages/domain/embedding.py::create_embedding_gateway()` constructs the fake or disabled gateway; no real embedding SDK is registered.
- `packages/domain/llm.py::create_llm_gateway()` constructs fake, disabled, or fails for an unregistered real provider; no real LLM SDK is registered.
- Supabase access is lazy and provider-neutral. Request-level profile/document/conversation access is caller-scoped and must not use service-role credentials.

## Verification and current repository state

Recent verification has passed the security, contract, integration, configuration, indexing, and frontend build suites. The known non-blocking warning is the existing Starlette/httpx TestClient deprecation warning.

At handoff time, the working tree contains uncommitted work from the approved Task 15 document library/RAG-selection work and the subsequent upload/configuration corrections. No application source was modified for this mapping task.
