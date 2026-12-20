# RAG Chat Orchestration Boundary

Task 12 adds the first provider-neutral RAG vertical slice. `RAGChatService` is an internal application service; the FastAPI route only resolves request identity, maps declared input, and serializes the safe response.

## Orchestration stages

1. The request dependency resolves the caller from the existing memory or Supabase identity boundary.
2. The service admits one request against the caller-scoped quota key.
3. It loads an owned active conversation or creates one for the caller. Client owner IDs are never accepted.
4. Vector and hybrid modes create a query vector through the configured embedding gateway. Keyword mode does not require an embedding.
5. The existing owner-scoped hybrid retriever runs with a server-controlled weight policy and bounded filters.
6. The existing deterministic context assembler deduplicates results and applies character, token, citation, and chunk budgets.
7. The service constructs an internal system instruction plus bounded question/context messages for the provider-neutral LLM gateway.
8. The gateway owns generation token reservation/finalization/release through the existing quota integration.
9. The user and assistant messages are persisted through the existing conversation/message repositories.
10. The response contains only answer content, selected citations, safe generation metadata, diagnostics, and IDs.

## Retrieval, context, and citations

The route permits only query, conversation ID, bounded document IDs, top-k, minimum score, and the approved retrieval mode. It does not accept owner IDs, raw vectors, arbitrary weights, SQL, metadata filters, model overrides, or token budgets.

The service returns exactly the citations selected by context assembly. It never fabricates citations, cites a chunk omitted from context, or returns duplicate citation IDs. Zero retrieval results are valid: the fake gateway receives an explicit no-context marker and the response has an empty citation list plus `empty_retrieval=true`.

## Quota and persistence

Request quota is admitted before orchestration. The existing fake/provider-neutral LLM gateway reserves, finalizes, and releases token quota; provider failures release reservations. Retrieval and context assembly do not consume daily token quota. Persistence stores only the user query, assistant answer, status, and safe generation usage fields. Prompts, retrieved diagnostics, tokens, cookies, keys, and authorization headers are not persisted.

For a newly created conversation, failure cleanup attempts to remove the temporary conversation. Existing conversation state is never silently replaced or moved to memory. Persistence failures are mapped to safe retryable errors without raw exceptions.

## Error behavior

The boundary maps invalid requests, ownership failures, quota failures, embedding failures/timeouts, retrieval failures, context failures, LLM timeout/unavailability, and persistence failures to typed safe errors. The endpoint never returns provider exceptions, stack traces, credentials, or raw request content in error payloads.

## Future extensions

The deterministic fake embedding and LLM gateways are test providers only; their output is not semantically reliable. A real provider adapter can be added behind the existing gateway interfaces after separate approval. Streaming, provider-specific tokenizers, reranking, answer citation rendering, frontend chat UI, agents, and voice remain future work.

Graphify remains a development-time codebase understanding tool. It is unrelated to runtime retrieval, context assembly, prompt optimization, and answer generation.
