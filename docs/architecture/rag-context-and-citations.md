# RAG Context and Citation Boundary

Task 11 adds an internal, provider-neutral context assembly boundary. It consumes ranked `FusedRetrievalResult` values from the Task 10 hybrid retrieval boundary and produces bounded `AssembledContext` values for a future orchestration layer.

## Assembly stages

1. Validate the bounded query, retrieval result models, and `ContextBudget`.
2. Walk retrieval results in their supplied final-ranking order.
3. Deduplicate by stable chunk ID; the first ranked occurrence wins.
4. Create a deterministic citation ID from the document and chunk IDs.
5. Preserve provenance and retrieval component/final scores.
6. Add the highest-ranked content first until character, estimated-token, chunk, or citation limits are reached.
7. Use explicit source separators and return diagnostics for selected, omitted, and truncated content.

The assembler does not call an LLM, embedding provider, database, storage service, network service, or quota service. Context assembly alone does not consume daily user quota. It is safe to use with deterministic tests and later orchestration code.

## Budgets and estimation

`ContextBudget` supports maximum context characters, maximum estimated input tokens, maximum citations, maximum chunks, reserved output tokens, and separator settings. Reserved output tokens reduce the available input-token limit so a future generation boundary can protect its output budget.

The current estimator is deliberately conservative and approximate: four Unicode code points are treated as one token, rounded up. It is not a tokenizer and must be replaced or calibrated when a real provider-specific tokenizer is selected. Python string slicing preserves Unicode code points; the assembler never emits an invalid UTF-8 sequence.

If a full result does not fit, the assembler deterministically keeps the largest safe prefix that fits. It never emits an empty item. Diagnostics report selected and omitted chunks, character and estimated-token usage, effective limits, reserved output, and truncation.

## Citations and provenance

Each citation preserves document ID, chunk ID, ordinal, page, section, source format, content hash, offsets, keyword score, vector score, and final fused score. Citation IDs are stable for the same document/chunk pair within and across equivalent assemblies. Storage paths, filesystem paths, credentials, tokens, cookies, and authorization headers are not part of the context contract.

The current result contains internal context content plus safe citation metadata. A future answer-rendering layer may map approved citations to user-visible references; this task does not generate answers, prompts, or citation UI.

Graphify remains a development-time codebase graph for scoped source understanding. It is separate from runtime hybrid RAG and is not used to optimize prompts or assemble user-document context.
