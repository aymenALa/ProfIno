# ProfIno Phase 0 Architecture and Scope Report

**Status:** Phase 0 complete; implementation intentionally not started  
**Source of truth:** The Phase 0 requirements supplied in the project prompt  
**Date:** 2026-12-19

## A. Refined product definition

ProfIno is a multilingual AI learning, research, and continuous topic-monitoring companion. It helps a person or future workspace investigate topics, ingest trusted material, ask questions, learn progressively, monitor change over time, and understand why an answer was produced.

The product has two complementary experiences:

1. A premium dark command-center workspace for conversations, documents, research topics, learning progress, sources, agent traces, and a navigable knowledge graph.
2. A modular AI platform that can run locally with Docker and later operate as a stateless, multi-tenant SaaS backend using managed services and external object storage.

The first public deployment is a portfolio-quality slice, not a throwaway prototype. It should establish durable contracts for identity, isolation, ingestion, retrieval, providers, observability, and extension points while postponing expensive capabilities until their boundaries are validated.

Supported long-term interaction modes are English, French, and Arabic text and voice. The assistant can use user-provided documents and URLs, retrieve relevant knowledge through hybrid RAG, cite sources, maintain scoped memory, explain its tool and retrieval path, and support learning and monitoring workflows.

## B. Platform boundaries

### Core platform

Owns application identity, anonymous sessions, workspaces, authorization, quotas, configuration, persistence contracts, audit events, lifecycle/cleanup, API boundaries, observability, and frontend shell. It must be stateless at the application tier and must not treat container disk as durable storage.

### Runtime RAG

Owns document and URL ingestion pipelines, content extraction, normalization, chunking, metadata, embeddings, keyword indexing, vector search, hybrid fusion, reranking, context assembly, token budgets, and citations. Runtime RAG is the answer-generation retrieval path; it is not delegated to a graph optimizer.

### Graphify code graph and explainability layer

ProfIno explicitly selects [Graphify](https://github.com/Graphify-Labs/graphify) as a project component. Graphify is responsible for development-time codebase understanding for Codex, scoped codebase queries instead of unnecessarily reading full directories, graph traversal and relationship discovery, explainability and provenance support, and future knowledge-graph/3D-space integration where technically validated.

Graphify is not an automatic prompt-quota optimizer. Runtime token reduction still comes from hybrid RAG, limited retrieval, reranking, summaries, context budgets, and caching. The boundary is explicit:

- **Graphify/code graph:** codebase structure, relationships, explainability, provenance, and graph traversal.
- **Runtime hybrid RAG:** user-document retrieval, embeddings, keyword search, vector search, reranking, citations, and context assembly.

The adapter boundary is planned now, but Graphify integration is not implemented in Phase 0.

### Pluggable tools

Tools are capability adapters invoked by the agent runtime, such as URL fetch, document parsing, search, graph traversal, summarization, monitoring, and export. Each tool has a typed input/output contract, permission scope, timeout, quota cost, and audit record.

### Pluggable skills

Skills are higher-level workflows composed from tools and policies: research, tutor, monitor, summarize, compare, quiz, and explain. Skills should be independently enabled, versioned, tested, and constrained by workspace/user policy.

### Voice layer

Owns speech-to-text, text-to-speech, streaming/session state, language selection, browser capability detection, provider fallback, and consent/privacy controls. Voice is an adapter layer and must not be embedded in core conversation or provider-specific code.

### Provider gateway

Provides a stable internal interface for LLMs, embeddings, rerankers, speech services, and optional search providers. It handles routing policy, capability discovery, retries, timeouts, cost/quota accounting, fallback, redaction, and provider telemetry. Provider credentials remain server-side and environment-configured.

### Future commercial extensions

These include paid plans, billing, usage metering, workspace invitations, role administration, SSO/SAML, enterprise retention policies, customer-managed keys, audit exports, support tooling, SLAs, regional deployment, data residency, and stronger compliance controls. Their contracts should be anticipated now, but they are not Phase 1 implementation targets.

## C. Recommended monorepo tree

```text
ProfIno/
├─ apps/
│  ├─ web/                         # dashboard, public demo, auth UX
│  ├─ api/                         # stateless HTTP/API application
│  └─ worker/                      # ingestion, indexing, monitoring jobs
├─ packages/
│  ├─ domain/                      # entities, value objects, policies
│  ├─ contracts/                   # API, events, tool, skill, provider schemas
│  ├─ config/                      # validated environment configuration
│  ├─ auth/                        # identity, session, tenancy, authorization
│  ├─ db/                          # repositories and database adapters
│  ├─ storage/                     # object storage abstraction and lifecycle
│  ├─ rag/                         # ingestion, retrieval, citations, budgets
│  ├─ graph/                       # graph model, traversal, provenance
│  ├─ agent-runtime/               # orchestration, traces, tool/skill execution
│  ├─ provider-gateway/            # model and voice provider adapters/routing
│  ├─ tools/                       # safe, typed tool implementations
│  ├─ skills/                      # independently registered workflows
│  ├─ voice/                       # STT/TTS/session adapters
│  ├─ observability/               # logs, metrics, traces, audit events
│  └─ ui/                          # shared dashboard components and design tokens
├─ supabase/
│  ├─ migrations/                  # added only in a later implementation phase
│  ├─ functions/                   # edge functions where appropriate
│  ├─ seed.sql                     # development-only seed data, later
│  └─ config.jsonc                 # local development configuration
├─ infra/
│  ├─ docker/                      # local containers and compose overlays
│  ├─ deployment/                  # hosting manifests, later phases
│  └─ observability/               # dashboards and alert definitions
├─ docs/
│  ├─ architecture/
│  ├─ security/
│  ├─ operations/
│  └─ adr/                         # architecture decision records
├─ tests/
│  ├─ contract/
│  ├─ integration/
│  ├─ security/
│  └─ e2e/
├─ .env.example
├─ docker-compose.yml
└─ PHASE_0_ARCHITECTURE_REPORT.md
```

The exact framework and package manager remain configurable. The boundaries above are the important commitment; they can be implemented as workspace packages without forcing premature service decomposition.

The `packages/graphify-adapter/` boundary is reserved for the official Graphify integration, and `docs/graphify/` is reserved for the scoped Codex/code-graph workflow. Neither is implemented in Phase 0.

## D. Confirmed phase roadmap

### Phase 0 — Architecture and scope locking

Define product boundaries, tenancy/isolation, security posture, data lifecycle, provider/tool/skill contracts, roadmap, and risks. No migrations, dependency installation, or full application code.

### Phase 1 — Foundation vertical slice

Establish the monorepo, validated configuration, domain contracts, application shell, anonymous session isolation, initial authenticated identity path, Supabase persistence interfaces, object-storage interface, health checks, structured logging, and a minimal text conversation slice with deterministic test doubles. After the monorepo skeleton exists and the Phase 1 toolchain is established, configure the official Graphify CLI for a scoped local codebase graph and a Codex query-first workflow.

### Phase 2 — Ingestion and hybrid RAG

Implement document upload and URL ingestion with safety limits, extraction, chunking, metadata, embeddings, keyword/vector retrieval, reranking, citations, source display, and lifecycle cleanup. Keep providers behind the gateway.

### Phase 3 — Agent runtime, tools, skills, and traces

Add typed tool execution, skill registration, policy checks, trace events, retries/timeouts, budget accounting, and explainable answer assembly. Introduce memory only with explicit scope and retention rules.

### Phase 4 — Graph knowledge layer and 3D space

Add knowledge entities, provenance edges, traversal APIs, codebase/knowledge graph ingestion, Graphify adapter validation, graph-based explanations, and the visual 3D knowledge space. Define graph-size and freshness controls.

### Phase 5 — Topic monitoring and learning

Add monitored topics, scheduled fetch/index jobs, change detection, notifications, learning plans, progress, quizzes, review signals, and user-controlled memory workflows.

### Phase 6 — Voice and multilingual quality

Add browser capability detection, STT/TTS adapters, streaming where supported, English/French/Arabic UX and prompting, accessibility, pronunciation/latency fallbacks, and consent controls.

### Phase 7 — Local Docker and deployment readiness

Package local development, external object storage, background workers, secrets/configuration, CI checks, observability, backups, cleanup jobs, and deployment manifests without localhost assumptions in production paths.

### Phase 8 — Commercial SaaS readiness

Add workspaces and membership roles, invitations, billing/plan limits, usage metering, administrative controls, retention/export/deletion workflows, enterprise identity, auditability, and reliability/security hardening.

### Final phase — Production hardening and commercialization

Complete load and failure testing, provider resilience, cost controls, security review, privacy/compliance work appropriate to launch markets, SLOs, incident runbooks, support tooling, and staged production rollout.

## E. Locked architectural decisions

- The complete long-term product vision remains in scope.
- The backend is stateless; durable data lives in managed database/object-storage/vector/graph services behind abstractions.
- Supabase is the default cloud platform: hosted Supabase PostgreSQL, pgvector, Supabase Auth, Supabase Storage, RLS/database policies, and hosted production/demo persistence.
- The local Supabase Docker stack is the local development and integration-testing environment; it is not the hosted Supabase project and must not be confused with it.
- Anonymous visitors receive isolated sessions without a visible login requirement.
- Anonymous data is expirable and subject to quotas and abuse controls.
- Authenticated users can have persistent personal data and scoped memory.
- Future workspaces and memberships are first-class tenancy concepts.
- Hybrid RAG is the runtime retrieval strategy: keyword search, vector search, fusion, reranking, citations, summaries, and token budgets.
- Graphify is the explicitly selected code-graph component: https://github.com/Graphify-Labs/graphify. It supports development-time Codex codebase understanding, scoped codebase queries, relationship discovery, traversal, explainability, provenance, and future validated knowledge-graph/3D-space integration—not prompt-quota optimization.
- Graphify/code graph and runtime hybrid RAG are separate systems: Graphify handles codebase structure and relationships; hybrid RAG handles user-document retrieval, embeddings, keyword/vector search, reranking, citations, and context assembly.
- Tools, skills, voice, MCP, providers, monitoring, memory, and AnythingLLM integration are modular capabilities.
- Provider credentials and operational settings are environment-based.
- No critical data may depend on container disk.
- Security boundaries include authorization, RLS or equivalent database enforcement, SSRF protection, prompt-injection defenses, quotas, and auditability.
- Local Docker mode is a supported architectural target.
- The UI direction is a premium dark AI command center with fixed navigation, workspace/search bar, analytics cards, central knowledge space, assistant/voice panel, and purple/cyan accents.

## F. Decisions that remain configurable

- Frontend/backend language and framework choices.
- Exact database, vector index, graph engine, object-storage vendor, queue, and scheduler.
- Supabase deployment topology, project regions, and local-versus-hosted operational details.
- Provider lineup, routing weights, failover order, model families, embedding model, reranker, STT, and TTS vendors.
- Anonymous session TTL, quota values, file-size limits, allowed MIME types, retention periods, and abuse thresholds.
- Authentication methods, email confirmation policy, OAuth providers, MFA timing, and session duration.
- Workspace roles and future commercial plan definitions.
- Chunking, overlap, retrieval counts, reranking thresholds, context budgets, and summarization policies.
- Graph storage schema, entity taxonomy, refresh cadence, maximum traversal depth, and visualization limits.
- Supported MCP servers and tool allowlists.
- Monitoring sources, notification channels, language defaults, and voice quality/latency targets.
- Hosting provider, regions, observability vendor, CI/CD strategy, and rollout model.

## G. Data-isolation strategy

### Anonymous visitors

Create a server-issued opaque anonymous principal and session identifier. Do not use IP address, browser-readable user IDs, or a shared global guest account as the tenant key. Every conversation, document, chunk, embedding, memory, quota counter, trace, and uploaded object carries the anonymous principal/session scope. Enforce ownership in the API and database policy layer, use signed short-lived object URLs, rate-limit by multiple signals, and attach an expiration timestamp to all anonymous records. Provide a controlled upgrade/link flow that can transfer only the visitor's own data to an authenticated account.

### Authenticated users

Use the identity provider subject as the stable user identity. Personal data is user-scoped by default, with explicit workspace scope where applicable. Session claims are not the sole authorization check: the backend resolves the current principal and resource scope, and database policies enforce the same ownership invariant. Persistent memory is opt-in, inspectable, editable, and deletable.

### Future workspace members

Model a workspace/tenant separately from users. Membership rows define roles and status; resources reference a workspace ID and, where needed, an owner ID. Every request resolves user → membership → role → resource scope. Support private personal resources inside a workspace, shared workspace resources, and explicit sharing; do not infer sharing from membership alone. Keep tenant IDs on all relevant records so a future migration to stronger tenant isolation remains possible.

### Administrator/developer access

Separate application users from operational administrators and service accounts. Use narrowly scoped, audited break-glass access for support, with redaction and no default content visibility. Use service-role credentials only in trusted server-side paths, never in the browser. Developer/local access must use synthetic data or explicit local credentials and must not bypass production authorization silently.

## H. Risk register

| Risk | Impact | Initial mitigation |
|---|---|---|
| Free hosting limits | Suspended services, small databases, unreliable jobs | Keep architecture portable; use external durable services; define graceful degradation and a paid-hosting migration path. |
| Cold starts | Poor first-response and monitoring latency | Health checks, lazy noncritical work, queued jobs, streaming where possible, and user-visible progress states. |
| Provider quotas | Failed or unexpectedly expensive requests | Gateway-level budgets, per-principal quotas, model fallback, caching where safe, retries with caps, and usage telemetry. |
| Anonymous storage abuse | Cost, spam, and malicious content | TTL cleanup, size/type limits, rate limits, IP/device heuristics, CAPTCHA escalation, quotas, moderation hooks, and no anonymous unlimited persistence. |
| SSRF | Internal network or metadata-service access | URL allow/deny policy, DNS/IP resolution checks, redirect limits, egress isolation, timeouts, content-size limits, and safe fetch workers. |
| Prompt injection | Data exfiltration or unsafe tool use | Treat retrieved content as untrusted, isolate instructions from data, tool allowlists, confirmation for side effects, provenance, output validation, and adversarial tests. |
| RLS mistakes | Cross-user or cross-tenant data disclosure | Default-deny policies, service-role isolation, policy tests for anonymous/auth/workspace/admin paths, and API authorization tests. |
| Document privacy | Sensitive content leakage through logs, providers, or citations | Explicit privacy scopes, encryption, redaction, provider data controls, signed URLs, retention/deletion workflows, and minimal telemetry. |
| Graph size | Slow traversal, expensive indexing, unreadable 3D view | Bounded ingestion, deduplication, namespaces, depth/edge limits, pagination, summarization, and visualization sampling. |
| Voice browser compatibility | Unavailable microphone/STT/TTS or inconsistent streaming | Capability detection, permission UX, text fallback, adapter abstraction, supported-browser matrix, and no voice-only workflows. |

## I. Explicitly postponed from the first implementation task

- Database migrations and production schema.
- Full dashboard/application implementation.
- Production provider integrations and paid API commitments.
- Full hybrid RAG ingestion and retrieval pipeline.
- Graphify-backed knowledge-graph integration and 3D visualization; the Phase 1 development-only scoped CLI setup is separately planned after the toolchain exists.
- Voice streaming, STT, and TTS.
- MCP server integrations.
- AnythingLLM integration.
- Topic monitoring schedulers, notifications, and learning-progress logic.
- Persistent memory beyond contract-level design.
- Billing, subscriptions, enterprise workspaces, SSO, and advanced administration.
- Production hosting, custom domains, CI/CD, backups, and disaster recovery.
- Large-scale evaluation, load testing, compliance certification, and formal threat modeling.

## J. Proposed Phase 1 task breakdown

Each item should be a small, independently reviewable commit with tests where applicable.

1. Add the workspace/package skeleton and root development documentation.
1a. After the skeleton exists and the Phase 1 toolchain is established, install or configure only the official Graphify CLI; generate a scoped local codebase graph; configure the Codex query-first workflow; verify that Graphify queries return focused results; document the command and limitations; keep sensitive source code out of external services; and never dump the whole graph into prompts.
2. Add `.env.example` and a typed configuration module with startup validation; reject missing production secrets and avoid production localhost defaults.
3. Define shared IDs, principal types, resource scopes, error format, and API response contracts.
4. Define domain interfaces for users, anonymous sessions, workspaces, memberships, conversations, documents, traces, quotas, and object storage; use in-memory adapters initially.
5. Implement anonymous principal issuance, rotation, expiry metadata, and ownership checks.
6. Implement authenticated principal mapping and a minimal personal-scope authorization policy.
7. Add resource-access test fixtures covering anonymous isolation, authenticated ownership, and future workspace role checks.
8. Add the initial web shell with the locked visual layout direction and no feature-heavy dashboard claims.
9. Add a minimal text conversation endpoint using a deterministic fake provider through the provider gateway interface.
10. Add structured request IDs, audit events, health/readiness endpoints, and safe error handling.
11. Add quota interfaces and an in-memory implementation with tests for anonymous and authenticated limits.
12. Add the object-storage interface with a local test adapter that is clearly non-production and never used as durable production storage.
13. Add contract tests for tool, skill, provider, trace, and citation schemas without implementing real tools.
14. Add security checks for input size, log redaction, unsafe URL rejection at the boundary, and secret non-exposure.
15. Add a minimal Docker-compatible development entrypoint and document the local run contract without installing dependencies as part of Phase 0.
16. Run formatting, type, unit, contract, and static security checks once the Phase 1 toolchain is selected.

## 1. Files inspected

- `supabase/README.md`
- `supabase/config.jsonc`
- Repository file listing, including hidden files excluding `.git` internals and dependency directories.

No separate blueprint file or repository-level `AGENTS.md`, `CLAUDE.md`, or `CONTRIBUTING.md` was present. The workspace also did not expose a usable `.git` repository root during inspection, despite the request describing a clean repository.

## 2. Files created or modified

- Modified `PHASE_0_ARCHITECTURE_REPORT.md` only.
- Exact sections amended: B (Graphify boundaries and RAG separation), C (Graphify adapter/documentation boundaries), D (roadmap), E (locked Graphify and Supabase decisions), F (configurable decisions), I (postponed Graphify work), J (Phase 1 Graphify setup task), and sections 2–9 (amendment record, conclusions, open questions, checks, limitations, cost, and recommendation).
- No migrations created.
- No dependencies installed.
- No application code written.

## 3. Architectural conclusions

The project should begin as a modular monorepo with a single deployable foundation and clear package contracts, not as a collection of prematurely independent services. Identity/isolation, configuration, provider abstraction, object storage, RAG, graph, tools, skills, voice, and observability need stable boundaries from the beginning. Graphify is locked as the development-time code graph and future validated graph integration boundary, while hybrid RAG remains the runtime user-document retrieval path. Supabase is locked as the default cloud platform; its local Docker stack is for development and integration testing, while local `127.0.0.1` values must never become production assumptions.

## 4. Open questions requiring approval

- Which implementation stack and package manager should Phase 1 use?
- Which first provider(s) are acceptable for the deterministic-to-real provider transition?
- What are the initial anonymous TTL, storage quota, request quota, and maximum upload limits?
- Should anonymous sessions use an application-issued principal or enable the auth platform's anonymous sign-in feature?
- Which hosting target and object-storage provider should deployment contracts optimize for first?
- What privacy jurisdiction/launch market should inform retention and provider policies?

## 5. Tests run

No automated tests were run because the repository has no application/test toolchain yet and dependency installation was explicitly prohibited. Read-only report verification was completed successfully, including checks for the Graphify repository URL, Supabase platform decision, Phase 1 Graphify task, and required separation of Graphify/code graph from runtime hybrid RAG.

## 6. Manual verification steps

1. Review the boundaries in sections B and E against the supplied Phase 0 prompt.
2. Confirm the isolation model in section G covers anonymous, authenticated, workspace, and operational access.
3. Confirm no Phase 1 implementation, migration, dependency installation, or hosting work is included; Graphify CLI setup is only a future Phase 1 task after toolchain selection.
4. Approve the remaining open questions before selecting the Phase 1 stack and writing contracts.

## 7. Known limitations

This is an architecture and scope report, not an executable design. It does not validate a framework, provider pricing, database-specific RLS syntax, graph-engine performance, browser voice support, or a hosting plan. Those require decisions and targeted verification in later phases.

## 8. Cost and quota considerations

The main variable costs are model tokens, embeddings, reranking, speech, URL/document processing, object storage, vector/graph storage, egress, and scheduled monitoring. Anonymous usage must be bounded before public exposure. Quotas should be tracked by principal, workspace, provider capability, and time window, with separate hard limits and soft warning thresholds. Use cheap models for classification/summarization where quality permits, avoid re-embedding unchanged content, deduplicate documents/chunks, cap context, and make monitoring cadence configurable. Free hosting should be treated as a constrained demo tier rather than a reliability or privacy guarantee.

## 9. Recommendation

**APPROVE PHASE 0.** The product vision, system boundaries, isolation strategy, Graphify/Supabase decisions, risks, and phased delivery model are coherent and ready to guide Phase 1. This amendment is required before beginning Phase 1. Phase 1 should remain gated on the open stack, provider, quota, and privacy decisions above; this approval does not authorize implementation in this Phase 0 task.
