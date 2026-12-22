---
name: security-audit
description: "Runs an adversarial security, privacy, and `$0` cost/quota audit on changed files or a target feature before shipping. Use when reviewing auth, RLS, API endpoints, outbound URL fetches, AI/RAG pipelines, secrets, or pre-release milestones. Do NOT use for general code style, naming, or formatting reviews."
---

# Security Audit

Perform an evidence-based, adversarial audit against real attack surfaces. Never rubber-stamp code as "secure."

## Procedure

### Step 1 — Scope the Audit

1. Identify changed files (`git diff --name-only` / `git status -sb`) or the user-specified target module.
2. When Graphify is available, run `graphify query` / `graphify path` to trace auth, storage, outbound network, and LLM call paths without dumping full directories.
3. Read `.agents/rules/security-release.md` if performing a full pre-ship milestone check.

### Step 2 — Audit Core Attack Surfaces

Inspect each applicable surface directly in code/SQL/config:

1. **Tenant Isolation & Auth**
   - Every multi-tenant Postgres table and Storage bucket has `ENABLE ROW LEVEL SECURITY` with explicit `USING` and `WITH CHECK` policies (`auth.uid() = user_id` or workspace membership).
   - Backend derives `user_id`, `workspace_id`, and roles strictly from verified tokens—never from client-supplied request fields or headers.
   - Protected routes enforce auth (`401`) and RBAC/ownership (`403`); CORS uses explicit allowlisted origins.
   - RAG, vector queries, and graph reads are strictly scoped per workspace/user.

2. **Network & AI Safety**
   - **SSRF:** Outbound URL fetches restrict schemes to `http`/`https`, resolve DNS and block loopback, RFC1918 private IPs, link-local/cloud metadata IPs (`169.254.169.254`), enforce timeouts/size caps, and re-validate redirects.
   - **Prompt Injection:** Retrieved web pages, PDFs, transcripts, and tool outputs are treated strictly as untrusted data—never concatenated as system instructions.
   - **Tool Allowlists:** Side-effecting tools are validated and allowlisted in backend code, not only in prompts.
   - **Injection & XSS:** Parameterized SQL only, validated file uploads (type + size), sanitized HTML/Markdown rendering.

3. **Secrets & `$0` Cost / Privacy Guard**
   - Zero committed API keys, tokens, cookies, passwords, or service role keys; zero private secrets in `NEXT_PUBLIC_*`.
   - No hardcoded LLM model IDs; gateway enforces env-driven model config and a strict `$0` free-tier allowlist with **zero silent paid fallback**.
   - Per-user daily quota middleware, `x-ratelimit-*` checks, and `429` handling exist where external LLM APIs are called.
   - Privacy notice exists for non-ZDR free-tier external APIs, with local **Ollama** (or explicit opt-in BYOK) option for sensitive data.
   - Logs and error responses leak no stack traces, SQL snippets, Authorization headers, or BYOK keys.

### Step 3 — Report Findings by Severity

Output a severity-ranked table with exact locations and actionable fixes:

```markdown
| Severity | Location | Issue | Exact Fix |
| :--- | :--- | :--- | :--- |
| Critical | `db/001_init.sql:24` | Missing `WITH CHECK` on `UPDATE` policy allows cross-tenant reassignment | Add `WITH CHECK (auth.uid() = user_id)` |
| High | `app/fetch.py:41` | Follows redirects without re-validating resolved IP (SSRF bypass) | Validate each redirect hop against IP blocklist |
```

Use severities: `Critical` | `High` | `Medium` | `Low`. If zero findings appear in a surface, state what was actually inspected.

### Step 4 — Declare Coverage & Gaps

Explicitly list:
- **Checked:** surfaces/files inspected.
- **Unchecked Gaps:** runtime checks, external configs, or cloud dashboards not verifiable locally.

Never claim a system is "100% secure" without documenting scope and remaining gaps.
