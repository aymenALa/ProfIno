---
name: project-learn
description: "Updates `learn/PROJECT_MAP.md` with a concise, table-first 1-page summary after completing a phase, major feature, or tricky bugfix. Use when capturing durable architecture decisions, gotchas, or recurring AI mistakes for SelfStack feedback. Do NOT use when making trivial typo fixes or while work is still unverified mid-edit."
---

# Project Learn

Keep `learn/PROJECT_MAP.md` an accurate, scannable 1-page visual summary (`<= 120` lines) of what is actually built.

## Procedure

### Step 1 — Gather Verified Context

1. Inspect recent changes:
   - `git diff --stat` and `git status -sb`
   - When Graphify is available, run `graphify query "<changed module or flow>"` to confirm real entry points and dependencies.
2. Read the current `learn/PROJECT_MAP.md` (or copy from `templates/PROJECT_MAP.md` if missing).
3. Check the latest verification result—never record unbuilt or unverified features as `done`.

### Step 2 — Update `learn/PROJECT_MAP.md` In Place

Keep the file **strictly `<= 120` lines** and table-first:

1. **System Snapshot table** (`Layer | Tech | Entry Point | Status`): update only layers touched, using honest statuses (`planned` | `in_progress` | `done`).
2. **High-Level Overview Mermaid graph** (`flowchart LR`, **5–8 nodes max**): quote any label containing parentheses, brackets, or colons. Keep it focused on real live components.
3. **Key Decisions table** (`Decision | Why | Revisit When`): add durable architectural or trade-off decisions only (remove obsolete ones).
4. **Gotchas & Fixes table** (`Issue | Root Cause | Fix`): capture non-obvious bugs, platform quirks, or environment pitfalls so they are not repeated.
5. **SelfStack Rule Feedback** (1–3 bullets max): flag any recurring AI mistake that belongs as a single canonical update in `SelfStack` (never duplicate project rules).

### Step 3 — Hygiene Check

Confirm `learn/PROJECT_MAP.md`:
- Contains **zero secrets, tokens, API keys, passwords, cookies, or raw PII**.
- Contains **zero hardcoded LLM model IDs** where config/env applies.
- Stays `<= 120` lines with valid Mermaid syntax and no unbuilt features marked `done`.

## Output Format

Report briefly:
- Path updated (`learn/PROJECT_MAP.md`) and final line count.
- 1-line summary of decisions/gotchas added.
- Any `SelfStack` rule-feedback item worth promoting (or `None`).
