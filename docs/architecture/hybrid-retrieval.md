# Hybrid Retrieval Boundary

Task 10 adds a provider-neutral retrieval boundary over indexed document chunks. It is not a chat, RAG answer, prompt-construction, citation-rendering, or LLM-reranking feature.

`RetrievalRequest` accepts a bounded query, caller-selected search mode (`keyword`, `vector`, or `hybrid`), top-k, minimum score, and safe document metadata filters. The owner is supplied by the authenticated application boundary, never by an HTTP client. Retrieval results carry content for the next internal application stage and explicit provenance: document/chunk identifiers, ordinal, page, section, source format, content hash, and character offsets.

The in-memory retriever is deterministic and owner-scoped. Keyword search uses normalized token overlap. Vector search uses fixed-dimension cosine similarity. Hybrid search unions both result sets, deduplicates by chunk ID, applies deterministic weights, and breaks ties by document ID, ordinal, and chunk ID. Query text and chunk contents are not logged.

The local Supabase adapter uses caller-scoped PostgREST RPCs. The local-only migration adds a generated PostgreSQL full-text vector and GIN index plus owner-filtered keyword and pgvector cosine functions. The functions join document metadata for optional conversation, status, and source-type filters and are executable only by `authenticated`; they do not use the service-role key.

The retrieval boundary is separate from runtime hybrid RAG. A future orchestration layer may use retrieval results to assemble a bounded context and citations, but it must still apply token budgets, summaries, and any approved reranking. Graphify remains a development-time codebase graph and is not a prompt-quota optimizer.

The migration `20261220220000_document_chunks_hybrid_search.sql` is local-only for this task and must not be deployed to hosted Supabase without explicit authorization. No retrieval endpoint is exposed yet.
