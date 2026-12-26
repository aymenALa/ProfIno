# AnythingLLM Hybrid Integration Spike

## Status and decision

AnythingLLM is compatible with ProfIno as an optional, server-side orchestration runtime. It is not a replacement for the ProfIno application, its RAG boundary, its Supabase system of record, or its frontend. This spike is documentation-only: no AnythingLLM runtime, provider, credential, endpoint, MCP server, or configuration flag was added.

AnythingLLM documents a developer API for workspace management and chat, with instance-local API documentation at `/api/docs` ([API access and keys](https://docs.anythingllm.com/features/api)). Its Docker deployment supports persistent host storage ([local Docker installation](https://docs.anythingllm.com/installation-docker/local-docker)). Those capabilities make an adapter feasible, but version-specific endpoint and response compatibility must be verified against the exact pinned instance before implementation.

## Responsibility split

ProfIno remains the product and system of record:

- ProfIno owns the browser UI, command-center shell, knowledge-space graph, document library, conversations, citations, educational presentation, and all caller-facing API contracts.
- Supabase Auth, verified caller identity, Storage, PostgreSQL, RLS, `auth.uid()`, document ownership, conversation ownership, and cleanup remain authoritative.
- ProfIno's retrieval, context assembly, grounding rules, quota boundary, safe error mapping, and citation projection remain authoritative.
- AnythingLLM may become an optional orchestration/runtime adapter for a bounded question, workspace operation, or future agent flow. It must not become the owner of identity, authorization, durable ProfIno metadata, or the visible application UI.

The current native path is already the preferred default: the browser voice adapter or typed composer calls the same RAG request; `RAGChatService` performs ownership-filtered retrieval and context assembly; `LLMGateway` generates the answer; safe citations return to the frontend; and `mapCitationToGraphFocus` lets the ProfIno graph control focus and camera behavior. Graphify remains development-time codebase understanding and is not runtime RAG or a prompt-quota optimizer.

## Recommended adapter boundary

If approved later, add a server-side `RAGRuntime`/`LLMRuntime` protocol adapter next to the existing provider-neutral gateway. The adapter would receive only a bounded, already-authorized request and would call an AnythingLLM workspace through a server-side HTTP client. The browser would never call AnythingLLM directly and would never receive its API key.

The adapter should normalize provider output into ProfIno's existing safe projection:

- `answer`: bounded answer content;
- `citations`: only caller-scoped, deduplicated provenance that ProfIno can verify, such as opaque citation reference, bounded filename, format, page/section, and score;
- `provider_metadata`: provider/runtime name, model, finish reason, and usage only; never raw response data, credentials, headers, or opaque vendor internals;
- internal `graph_focus`: an optional ProfIno-owned focus request derived from verified citation mapping, never a public response field and never a model-controlled arbitrary node selection.

AnythingLLM-provided source metadata must be treated as an untrusted hint. ProfIno should resolve or verify document identity through its caller-scoped repository and omit a citation when it cannot be verified. ProfIno controls graph focus, camera movement, and node visibility; AnythingLLM cannot directly animate the graph or select an internal node ID.

## Runtime modes

The intended modes are explicit:

1. **Native** — the current default and fallback implementation. ProfIno retrieval, grounding, and its configured LLM gateway run directly.
2. **AnythingLLM** — explicit opt-in only. If the adapter is unavailable, it fails with a safe provider error. It must not silently switch to native, fake, or memory behavior after the operator selected this mode.
3. **Hybrid** — a future orchestration mode. AnythingLLM may call an allowlisted ProfIno capability, while ProfIno remains responsible for caller identity, ownership-scoped retrieval, citations, quotas, persistence, and response normalization.

These modes should use one provider-neutral application boundary rather than a second chat contract. The native mode must remain usable when AnythingLLM is absent or disabled.

## Identity, ownership, and safe tools

Supabase Auth and verified JWT claims remain the source of truth. AnythingLLM must never receive a service-role key, a raw Supabase token in a model prompt, or an owner ID supplied by the browser. A future server-side bridge would derive the caller from ProfIno's request identity and forward only the minimum scoped operation. RLS and repository ownership checks must run again at the ProfIno boundary.

Tools or MCP integrations should begin with a small allowlist of read-only capabilities, for example an owner-scoped search or safe document metadata lookup. The model must not choose arbitrary table names, Storage paths, SQL, URLs, owner IDs, or credentials. Tool inputs require typed validation, bounded limits, caller-derived scope, timeout/cancellation, and safe error mapping. Writes, deletion, file access, and cross-workspace operations require separate approval and authorization design.

AnythingLLM documents MCP support for agent tools and notes that tool calls can carry instance/user/workspace context ([MCP compatibility](https://docs.anythingllm.com/mcp-compatibility/overview)). That metadata is useful for correlation but is not a substitute for ProfIno's verified identity or RLS. Untrusted MCP servers must not be enabled by default; the official documentation also warns operators to run only MCPs they trust ([MCP on Docker](https://docs.anythingllm.com/mcp-compatibility/docker)).

## Voice, graph, and response flow

The existing browser `VoiceInputAdapter` should remain the voice boundary. It places a reviewed transcript into the same composer and uses the same RAG request and graph-focus event as typed input. AnythingLLM should not introduce a second browser voice path. Its documented native/browser STT option and optional server transcription providers ([speech to text](https://docs.anythingllm.com/features/transcription-models)) are possible future alternatives, but they would add privacy, permission, timeout, and provider configuration decisions.

If an AnythingLLM response contains verified citations, ProfIno maps them to its existing opaque graph targets and drives the `thinking` → `focusing` → `answering` state. Zero or unverifiable citations produce no graph focus. Future TTS, if approved, should consume the normalized answer after the ProfIno boundary; audio must not enter browser storage, URLs, logs, API metadata, or graph state.

## Docker, persistence, and the $0 plan

For local evaluation, run AnythingLLM in Docker with an explicit host volume for `/app/server/storage`; the official Docker guide states that the volume is required to persist data across restarts ([local Docker installation](https://docs.anythingllm.com/installation-docker/local-docker)). Keep its network endpoint private to the local/demo environment, store secrets only in server-side environment configuration, and never mount ProfIno secrets or Supabase credentials into the browser.

The realistic $0 plan is a local-only, opt-in spike using Docker and a small local model/provider where available, with native ProfIno remaining the working demo path. A free hosted deployment should not be assumed to support an always-on AnythingLLM container, persistent database/vector storage, model memory, Groq usage, and network egress at no cost. CPU/RAM, cold starts, model downloads, workspace persistence, provider quotas, and API rate limits remain practical constraints. AnythingLLM's Docker documentation notes that built-in models require additional resources and store model data in the configured storage folder ([built-in LLM](https://docs.anythingllm.com/installation-docker/built-in-llm)).

## Migration and disablement path

No database migration, RLS change, Supabase setting, document re-ingestion, or frontend contract change is required for the optional adapter. A future implementation should add only a typed, disabled-by-default runtime selection and server-side adapter, with fake transport tests. Disabling it should remove the adapter/configuration and leave native mode unchanged. ProfIno should not embed the AnythingLLM UI or redirect users into a separate workspace product.

## Risks and unknowns

Before implementation, verify these items against the exact AnythingLLM version and deployment:

- API path, authentication header, workspace/chat request shape, streaming behavior, cancellation, and timeout semantics;
- whether source metadata is stable and sufficient for verified ProfIno citation mapping;
- workspace and user isolation when requests originate from a multi-user ProfIno instance;
- agent/tool/MCP trust, prompt injection, tool input validation, and write capability boundaries;
- provider error categories, retry behavior, and malformed response handling;
- Docker persistence, backups, resource usage, cold starts, and local-network exposure;
- whether STT/TTS adds a second data-retention or credential boundary.

Prompt injection in documents and model output remains an application concern. AnythingLLM's agent and tool features must not be allowed to override ProfIno grounding, ownership, quota, or safe-citation policy.

## Recommended next task

Create a small server-side `RAGRuntime` protocol and a disabled-by-default `AnythingLLMRuntime` adapter with a fake HTTP transport. Contract-test request normalization, timeout/unavailable/malformed-response mapping, citation verification, caller-scope propagation, and the guarantee that native mode is unchanged. Do not add live credentials, MCP servers, AnythingLLM UI, or hosted deployment until those tests and the exact-instance API compatibility audit pass.
