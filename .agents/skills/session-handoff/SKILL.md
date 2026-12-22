---
name: session-handoff
description: "Creates or updates `.ai/SESSION.md` to preserve verified engineering context across pauses, model switches, and milestone boundaries. Use when working on multi-step tasks, handing off, switching models, or ending a session. Do NOT use for trivial one-turn tasks that require no follow-up continuity."
---

# Session Handoff

Maintain a crisp, credential-free `.ai/SESSION.md` so work resumes accurately without losing state or re-scanning the repo.

## Procedure

### Step 1 — Read Existing State

1. Read `templates/SESSION.md` if present (to preserve canonical field structure).
2. Read existing `.ai/SESSION.md` if it exists.
3. Never read or copy `.env*`, cookie files, token caches, or credential stores into session notes.

### Step 2 — Gather Ground-Truth Evidence

Run lightweight read-only checks to capture actual state:
- `git status -sb` (if inside a git repo)
- Review the exact verification command(s) and real outcomes from the current session.
- **Never invent, assume, or carry over stale `PASS` results**—if something was not re-run after edits, mark it `not run` or note when it last ran.

### Step 3 — Write or Update `.ai/SESSION.md`

Ensure `.ai/SESSION.md` contains every required field:

- **Status:** `in_progress` | `blocked` | `ready_for_review` | `done`
- **Workflow Tier:** `Tier 1` | `Tier 2` | `Tier 3`
- **Updated:** timestamp (`YYYY-MM-DD HH:MM UTC`)
- **Current Goal & Active Phase:** concise objective and milestone/phase
- **Acceptance Checks:** checklist reflecting real completion status (`[x]` only when verified)
- **Key Decisions Made:** short bullet per architectural/scope decision with rationale
- **Working Tree / Modified Files:** exact paths and brief summary of changes
- **Last Verification Command & Outcome:** verbatim command and actual result
- **Open Risks / Blockers / Pending Approvals:** anything awaiting user decision, approval, or fix (or `None`)
- **Exact Next Action:** one concrete, immediately executable next step

Keep the file scannable (under ~80 lines) so the next session loads it cheaply.

### Step 4 — Credential Hygiene Check

Before finishing, verify `.ai/SESSION.md` contains:
- Zero API keys, tokens, cookies, passwords, signing keys, or connection strings.
- Zero raw PII or private user records.
- Confirmation that `.ai/SESSION.md` is covered by `.gitignore` (warn the user if not).

## Output Format

Report briefly to the user:
- Path updated (`.ai/SESSION.md`)
- Current `Status` and `Workflow Tier`
- Exact Next Action in one sentence
