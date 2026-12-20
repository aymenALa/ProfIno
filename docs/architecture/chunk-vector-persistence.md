# Chunk and Vector Persistence Boundary

Phase 2 Task 8 establishes the local PostgreSQL/pgvector persistence foundation
for extracted document chunks. It does not implement indexing, retrieval,
hybrid search, reranking, citations, or RAG.

## Fixed dimension

The initial database dimension is fixed at **32**. `public.document_chunks`
uses `extensions.vector(32)`, and the application `EMBEDDING_DIMENSION` setting
is typed as the literal value `32` so application configuration cannot silently
drift from the database schema. The deterministic fake embedding gateway can
still use other dimensions in isolated unit tests, but the production boundary
is locked to 32 until an explicitly coordinated migration changes both sides.

## Schema and integrity

The migration enables the `vector` extension in the `extensions` schema and
creates `public.document_chunks`. Each row stores a stable chunk key, ordinal,
content, SHA-256 content hash, page/section/offset provenance, optional model
metadata, optional vector, JSON object metadata, and timestamps. Content is
bounded to 4,000 characters, hashes must be lowercase SHA-256 values, offsets
must be non-negative and ordered, and metadata must be a JSON object.

Embedding rows must provide a model and dimension 32 together with the vector;
unembedded rows contain none of those three values. A composite foreign key
enforces that `owner_id` matches the parent document owner. Unique document
ordinal and document hash constraints prevent duplicate chunk persistence.

## Ownership and indexes

RLS is enabled with owner-only policies for the `authenticated` role. This
includes Supabase anonymous users because they receive authenticated JWTs, but
each user can see and mutate only rows whose `owner_id` equals `auth.uid()`.
There are no anon, public, or service-role policies. The vector index uses HNSW
with cosine distance and is partial to rows that have embeddings, so an empty
or small local table remains valid while the index becomes useful as vectors
arrive.

## Repository boundary

`DocumentChunkRepository` supports single creation, ordered batch creation,
document listing, owner listing, deletion, and embedding updates. The in-memory
adapter is deterministic and owner-isolated. The Supabase adapter uses only a
caller access token, sets the owner from the request identity context, relies on
RLS and the composite foreign key, validates dimension 32, and maps provider
failures to safe errors without memory fallback or service-role access.

## Future work and retention

Anonymous chunks are temporary user-owned data and require a future expiration
cleanup policy consistent with their parent documents. A later indexing service
can consume extraction and chunking outputs, call a real embedding adapter, and
persist vectors through this boundary. Hosted deployment is deferred until a
separate explicit authorization; this task only verifies the migration against
the local Supabase Docker database.

Graphify remains a development-time codebase graph. It is unrelated to
embedding generation, vector persistence, or runtime hybrid RAG.
