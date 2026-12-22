---
trigger: manual
description: "Pre-ship security, privacy, quota, and release verification checklist. Invoke via @ mention before deploying or shipping a milestone."
---

# Security & Release Pre-Ship Checklist

Run this audit before deploying, cutting a release, or declaring a milestone ready to ship. Mark every applicable item **PASS**, **FAIL**, or **N/A (reason)** with evidence.

## 1. Tenant Isolation & Auth

- [ ] **RLS enabled & tested:** Every multi-tenant Postgres table and Storage bucket enforces RLS (`auth.uid() = user_id` or workspace membership), including `WITH CHECK` on writes.
- [ ] **Cross-tenant denial verified:** Test confirms User A cannot read, mutate, delete, or download User B's records, embeddings, or files.
- [ ] **Server-derived identity:** Backend derives `user_id`, `workspace_id`, and roles strictly from verified auth tokens—never from client-supplied request fields.
- [ ] **Workspace memory isolation:** RAG, graph queries, and chat history are scoped per workspace with zero cross-workspace leakage.
- [ ] **Auth boundaries:** Protected routes return `401` when unauthenticated and `403` when unauthorized; CORS uses explicit allowlisted origins.

## 2. Secrets & Exposure Hygiene

- [ ] **No committed secrets:** Git diff and tracked files contain zero API keys, JWT secrets, service role keys, passwords, cookies, or session files.
- [ ] **`NEXT_PUBLIC_*` audit:** No private keys or server secrets are exposed via `NEXT_PUBLIC_*` variables.
- [ ] **Safe logging & errors:** Responses and logs contain no stack traces, SQL fragments, BYOK user keys, Authorization headers, or raw PII.
- [ ] **Ignore rules active:** `.env*`, Playwright auth/traces/screenshots, and `.ai/SESSION.md` are gitignored.

## 3. Input, SSRF & AI Safety

- [ ] **SSRF protection verified:** Outbound URL fetches restrict schemes to `http`/`https`, block loopback/RFC1918/link-local/cloud metadata IPs (`169.254.169.254`), enforce timeouts/size caps, and re-validate redirects.
- [ ] **Prompt-injection defense:** External web, PDF, transcript, and tool content is treated strictly as untrusted data, never system instructions.
- [ ] **Tool allowlists in code:** Side-effecting tools are validated and allowlisted in backend code, not only in prompts.
- [ ] **XSS / upload safety:** Rendered Markdown/HTML is sanitized; uploaded file types and sizes are validated before storage.

## 4. Cost, `$0` Quota & Privacy Guardrails

- [ ] **No hardcoded model IDs:** Model IDs and endpoints come from config/env, not source code or rule files.
- [ ] **Strict `$0` allowlist:** LLM gateway rejects non-allowlisted/paid models with **zero silent paid fallback**.
- [ ] **Quota & `429` handling verified:** Per-user daily quota middleware, `x-ratelimit-*` checks, and `429` failover/UI feedback work as expected.
- [ ] **Privacy / ZDR notice:** If routing to free-tier non-ZDR external APIs, user-facing privacy notice is visible and sensitive/private workloads can route to local **Ollama** (or explicit opt-in BYOK).

## 5. Build, Runtime & Approval Gate

- [ ] **Stateless container check:** No durable uploads or `graph.json` artifacts rely on ephemeral container disk.
- [ ] **Migrations & rollback ready:** Schema changes use versioned migrations; breaking changes follow expand-and-contract; rollback path is documented.
- [ ] **Real verification executed:** Actual test, lint, typecheck, and production build commands ran and passed (report exact commands + outcomes).
- [ ] **Explicit ship approval:** User explicitly approved pushing, deploying, or applying remote DB migrations in the current turn.
