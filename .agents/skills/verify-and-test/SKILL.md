---
name: verify-and-test
description: "Runs real verification commands and a quick secret/hygiene scan to enforce the Definition of Done before reporting any task complete. Use when finishing code, config, migration, or script changes. Do NOT use for pure brainstorming, Q&A, or docs-only edits with no code or config changes."
---

# Verify and Test

Prove that changes actually work with real command output before claiming completion.

## Procedure

### Step 1 — Inspect Scope & Detect Touched Stacks

1. Check modified files:
   - `git status -sb`
   - `git diff --stat`
2. Identify every stack touched by the change:
   - **Next.js / TypeScript** (`*.ts`, `*.tsx`, `*.css`, `next.config.*`, `package.json`)
   - **Python / FastAPI** (`*.py`, `pyproject.toml`, `requirements.txt`, `Dockerfile`)
   - **Spring Boot / Java** (`*.java`, `pom.xml`, `build.gradle*`, `application*.yml/properties`)
   - **Database / SQL** (`*.sql`, migrations, Supabase config)
   - **Docs / Markdown / Config only** (validate links, frontmatter, or syntax where applicable)

### Step 2 — Run Real Verification Commands per Stack

If `.ai/verify-gate.ps1` (Windows) or `.ai/verify-gate.sh` (macOS/Linux/Bash) exists in the project, **prefer running it** to execute the checks below and emit a paste-ready `PASS` block for `.ai/SESSION.md`:

- PowerShell: `.\.ai\verify-gate.ps1 -Command "<cmd1>", "<cmd2>"`
- Bash: `./.ai/verify-gate.sh --cmd "<cmd1>" --cmd "<cmd2>"`

Run the repository's actual scripts first (inspect `package.json`, `pyproject.toml`, `pom.xml`/`build.gradle`). Standard checks:

- **Next.js / TypeScript:**
  - Typecheck: `npx tsc --noEmit` (or repo `typecheck` script)
  - Lint: `npm run lint` (if configured)
  - Tests: `npm test` (if configured)
  - Build: `npm run build` (for UI, routing, config, or release changes)
- **Python / FastAPI:**
  - Tests: `pytest`
  - Lint / Typecheck: `ruff check .` and/or `mypy .` (if configured)
  - Sanity check: fast import or `docker build` check when dependencies or `Dockerfile` changed
- **Spring Boot / Java:**
  - Build & tests: `./mvnw test` (or `mvn test`) / `./gradlew test` (use `.cmd` / `.bat` on Windows as appropriate)

Do **not** silence failures with skipped tests, weakened assertions, or empty catch blocks.

### Step 3 — Quick Secret & Hygiene Scan

Inspect modified/added files for:
- Hardcoded API keys, tokens, passwords, private keys, or session files.
- Secrets exposed via `NEXT_PUBLIC_*` variables.
- Unintended `.env*`, Playwright traces/auth state, or `.ai/SESSION.md` staged in git.
- Hardcoded LLM model IDs introduced where env/config is required.

### Step 4 — Report Verification Table

Output a concise table with exact commands and real outcomes:

```markdown
| Check | Command | Result |
| :--- | :--- | :--- |
| Typecheck | `npx tsc --noEmit` | PASS (0 errors) |
| Unit tests | `pytest` | PASS (24 passed) |
| Secret scan | `<exact command>` | PASS (0 hits) |
```

## Guardrails

- **Never claim a task is done** if any required check failed, was skipped, or could not run.
- If a check cannot execute (missing runtime, offline sandbox, no DB), mark it `NOT RUN — <exact reason>` and state the residual risk clearly.
- Include brief key error excerpts when reporting a `FAIL`.
