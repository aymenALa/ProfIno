# Frontend RAG Chat

Task 13 connects the Next.js web shell to the internal RAG chat endpoint with a minimal functional workspace. It is intentionally a product slice, not the final premium dashboard.

## Session flow

`ChatWorkspace` calls the existing deduplicated `bootstrapAnonymousSession()` once on mount. The API creates or resumes the anonymous session and manages credentials in HttpOnly cookies. The browser receives only safe session metadata and never reads or stores cookie values, tokens, JWTs, or keys.

## API client boundary

`apps/web/lib/rag-client.ts` defines the typed RAG request and response shapes and calls `POST /api/v1/conversations/rag-turns` through the existing API client. Requests use `credentials: "include"` and receive an automatically generated `X-Request-ID`. The client accepts only declared request fields and maps provider, quota, ownership, timeout, and unavailable errors to safe user-facing messages.

## Chat lifecycle

The workspace keeps the current conversation ID and visible messages in React state only. The first successful RAG turn establishes the conversation ID; later turns send it back. A new-conversation action clears the local conversation and message state without putting credentials in browser storage. Duplicate sends are prevented while a request is in flight.

## Citations

Assistant responses render only the safe citation contract: citation number, shortened document identifier, source format, page, section, and final relevance score. Storage paths, filesystem paths, owner internals, provider metadata, credentials, and authorization headers are never displayed.

## Errors and accessibility

Loading, session, and request failures use visible status or alert regions. Retry is available for session setup and failed turns. The composer has a label, supports Enter/Shift+Enter keyboard behavior, uses semantic buttons, has visible focus states, and remains usable across desktop and mobile widths.

## Limitations and future work

The current backend uses deterministic fake providers, so responses are not semantically reliable. Streaming, real providers, document upload UI, browser-side Supabase authentication, voice, 3D visualization, and the premium dashboard system remain future work.

Graphify remains a development-time codebase understanding tool. It is not used by the browser and is unrelated to runtime RAG retrieval, prompt construction, or citation rendering.
