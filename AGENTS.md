# ProfIno Agent Rules

- Follow `PHASE_0_ARCHITECTURE_REPORT.md` as the approved architecture source of truth.
- Work only on the requested task and do not modify unrelated files.
- Do not expose secrets, credentials, tokens, or private source content.
- Never place Supabase service-role keys or other server credentials in frontend code.
- For hosted/demo persistence, use Supabase Anonymous Auth for public visitors and `auth.uid()` plus verified JWT claims for authorization; never treat `profino_session` as the sole authority.
- Keep anonymous-user RLS restrictions explicit and restrictive; use `to authenticated`, `(select auth.uid())`, and the JWT `is_anonymous` claim in future policies.
- Use Graphify-Labs/graphify for scoped codebase understanding when that integration is introduced.
- Graphify is not an automatic prompt-quota optimizer.
- Keep the Graphify/code graph separate from runtime hybrid RAG.
- For codebase-structure questions, query Graphify first and use only scoped graph results.
- Open source files only after Graphify identifies the relevant files or symbols; fall back to direct repository inspection when Graphify lacks coverage or is stale.
- Never expose secrets to Graphify and never include the full graph in an LLM prompt.
- Do not add migrations, authentication, chat, RAG, agents, voice, monitoring, Graphify installation, or 3D interface work unless explicitly requested by a later task.
- Keep the backend stateless in production and keep durable data outside container disk.
- Preserve the existing `supabase/` configuration unless a task explicitly authorizes a change.
- Provide a complete implementation report after every task, including files, commands, checks, limitations, and security impact.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

When the user types `/graphify`, use the installed graphify skill or instructions before doing anything else.

Rules:
- When graphify-out/graph.json exists, use the graph before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. For a precise structural lookup, run a terse `file:line` command — `graphify def NAME`, `graphify callers NAME` / `graphify callees NAME` (add `--depth 3` for callers of callers), `graphify chain FROM TO`, `graphify importers FILE`, `graphify tests NAME`, or `graphify outline FILE`; `callers` already cross-checks with rg, so do not grep again to confirm. Use `graphify query "<question>"` for a broad question about how a feature spans files. Read raw files only for the lines these commands point to. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- Dirty graphify-out/ files are expected after hooks or incremental updates; dirty graph files are not a reason to skip graphify. Only skip graphify if the task is about stale or incorrect graph output, or the user explicitly says not to use it.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- `graphify-out/` is local development context and is intentionally ignored; do not commit generated graph files or copy the full graph into prompts. Rebuild it locally after code changes with `graphify update .`.
