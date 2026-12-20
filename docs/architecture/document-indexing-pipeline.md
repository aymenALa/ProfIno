# Document Indexing Pipeline

Phase 2 Task 9 adds a synchronous, provider-neutral indexing application
service. It connects an owned stored document to extraction, deterministic
chunking, embedding batches, and chunk persistence. It does not implement
retrieval, hybrid search, reranking, citations, RAG, or a worker queue.

## Pipeline stages and ownership

`POST /api/v1/documents/{document_id}/index` uses the existing request identity
dependency. The route derives ownership from the authenticated or anonymous
principal and never accepts an owner ID or storage path from the client.

The service loads caller-owned metadata, downloads the object through the
`ObjectStorage` boundary, transitions the document to `processing`, extracts
normalized text, chunks it deterministically, sends bounded batches through the
`EmbeddingGateway`, validates vector dimensions, persists chunks and vectors,
and transitions the document to `ready`. The response contains only safe
metadata: document ID, status, counts, model, dimension, timestamps, and request
ID. It never returns content, chunks, vectors, tokens, cookies, or keys.

## Status transitions and failures

Documents in `uploaded`, `ready`, or `failed` states may be indexed. `processing`
returns `INDEXING_ALREADY_IN_PROGRESS`; deleted documents return an unsupported
state error. After processing starts, failures map to safe categories and mark
the document `failed` with only a stable error code and safe message. Created
chunks are cleaned up after persistence failures. Parser, storage, provider,
database, and filesystem details are not returned or logged.

Extraction, chunking, embedding, and persistence remain separate provider-neutral
boundaries. The embedding gateway controls deterministic batch behavior and
quota implications remain a future integration concern; this task does not add a
new quota reservation flow.

## Idempotency strategy

The selected strategy is deterministic delete-before-rebuild. Extraction and all
embedding batches complete before old chunks are deleted. The service then
removes the document's existing chunks, persists the new ordered set, and marks
the document ready. Repeated indexing therefore cannot leave duplicate or stale
chunks.

If persistence fails after the old rows are removed, cleanup removes any partial
replacement rows and the document is marked failed. The previous ready chunk set
is not retained in that narrow failure window; this is an explicit limitation of
the delete-before-rebuild strategy. A future generation/version migration can
provide atomic replacement semantics if required.

## Future work

The synchronous endpoint is intentionally bounded to the current application
process. A later worker integration can move the same service behind a durable
job boundary. A later retrieval layer can consume persisted chunks and vectors
for keyword search, vector search, reranking, citations, and hybrid RAG.

No hosted migration deployment is performed by this task. Hosted persistence
remains deferred until separately authorized. Graphify remains a development-time
codebase graph and is unrelated to runtime indexing or RAG.
