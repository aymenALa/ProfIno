# Educational agent tree boundary

Phase 3 Task 23 defines an internal, deterministic contract for a small educational tree:

- Supervisor: plans bounded child work and owns the final projection.
- Retrieval: uses only caller-scoped ProfIno retrieval tools.
- Tutor: receives bounded controlled context and produces an educational explanation.
- Verifier: checks the proposed answer against controlled evidence and citation support.

The allowed transitions are Supervisor → Retrieval, Tutor, or Verifier, and Verifier → Supervisor. A Supervisor cannot recursively invoke another Supervisor. The fake implementation is disabled by default and exists only for contract tests; it makes no provider or network calls.

The tree does not replace Native RAG, expose a route, or alter frontend voice/graph behavior. It never returns intermediate reasoning, raw tool results, owner identifiers, tokens, storage paths, prompts, or internal graph identifiers. Limits cover steps, context, results, citations, total time, and supervisor depth.

Luna may later be added as an optional provider for selected deep-analysis roles only after API, quota, privacy, ownership, and failure behavior are separately verified. No Luna integration is included here.
