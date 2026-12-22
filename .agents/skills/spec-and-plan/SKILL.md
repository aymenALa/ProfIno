---
name: spec-and-plan
description: "Executes Tier 2 mini-specs and Tier 3 architecture locks before writing application code. Use when planning a new feature, new project, auth/security change, database schema change, or architectural refactor. Do NOT use for Tier 1 quick bugfixes, typos, or simple single-file edits."
---

# Spec and Plan

Produce an approved specification and commit-sized execution plan **before** writing application code.

## Procedure

### Step 1 — Gather Context (Graphify-First)

1. If working inside an existing repository with Graphify configured, run:
   - `graphify query "<feature or architecture question>"`
   - `graphify path <EntryA> <TargetB>`
2. Read only the scoped files surfaced by Graphify or targeted search. Do not dump full directories.
3. Load only the relevant `.agents/rules/*.md` files for the stacks involved.

### Step 2 — Classify the Tier

State the tier explicitly:

- **Tier 2 (Feature):** Additive change with no auth, multi-tenancy, billing, or breaking schema changes.
- **Tier 3 (Architecture / New Project / Auth / Schema):** Any new project, database schema/RLS change, auth/RBAC boundary, billing/quota flow, or major architectural change.

If a Tier 2 request uncovers auth, multi-tenancy, billing, or schema changes, **escalate immediately to Tier 3**.

### Step 3 — Draft the Specification

#### For Tier 2 — 5-Line Mini-Spec

Output exactly:
1. **Goal:** One-sentence outcome.
2. **Scope (In / Out):** Files/components touched and what is explicitly excluded.
3. **Contracts:** Request/response, props, or state shapes affected.
4. **Acceptance Checks:** 2–5 testable pass/fail checks.
5. **Verification Command(s):** Exact test/typecheck/lint/build commands to run.

#### For Tier 3 — Architecture Lock

Output all of the following sections (mark non-applicable sections `N/A — <reason>`):
1. **Finalized Folder Tree:** Only real files/modules required for the milestone.
2. **Database Migrations & RLS Policies:** Ordered SQL changes (`001_*.sql`), `ENABLE ROW LEVEL SECURITY`, `USING` + `WITH CHECK` policies, and Storage bucket policies.
3. **API / SSE Event Contracts:** Endpoints, HTTP status codes, typed request/response schemas, streaming event shapes, and error envelope.
4. **Security, SSRF & Quota Assumptions:** Auth derivation, tenant/workspace isolation, SSRF guards, prompt-injection boundaries, env-driven model IDs, and `$0` free-tier allowlist/quota strategy.
5. **Commit-Sized Task Breakdown:** Ordered tasks where each task contains:
   - **Objective**
   - **Files**
   - **Acceptance Criteria**
   - **Verification Command**
   - **Cost Check** (`$0` / local / env-allowlisted)

### Step 4 — Record & Stop for Approval

1. Create or update `.ai/SESSION.md` (via `templates/SESSION.md`) with the tier, active phase, acceptance checklist, key decisions, and pending approval note.
2. Present the spec/plan concisely.
3. **STOP and wait for explicit user approval** before generating application code (mandatory for Tier 3; confirm before coding if scope or trade-offs remain ambiguous on Tier 2).

## Output Rules

- Never hardcode LLM model IDs, API keys, or secrets in specs, SQL seeds, or examples.
- Flag open questions and irreversible decisions explicitly at the end of the plan.
- Do not write application source files during this skill.
