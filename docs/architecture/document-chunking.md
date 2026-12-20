# Document Chunking Boundary

ProfIno chunks an `ExtractedDocument` through the provider-neutral
`DocumentChunkingService`. The boundary consumes normalized text and extraction
metadata; it does not parse files, call an LLM, make network requests, create
embeddings, or access a database.

## Deterministic behavior

`DeterministicDocumentChunker` applies page boundaries first, then prefers
paragraph boundaries, and finally splits long paragraphs into bounded character
windows. Configurable overlap provides controlled context continuity. Whitespace
only fragments are discarded, Unicode is handled as Python text, and each chunk
has a stable ordinal, source offsets, page and heading context where available,
format, character count, and SHA-256 content checksum. The chunk ID is derived
from document identity, ordinal, offsets, and content, so repeated runs over the
same extracted input produce the same output.

## Configuration and limits

`CHUNK_TARGET_SIZE`, `CHUNK_OVERLAP`, `CHUNK_MAX_CHUNKS`, `CHUNK_MAX_SIZE`, and
`CHUNK_MIN_SIZE` are typed settings. Overlap must be smaller than the target,
the target cannot exceed the maximum, and the minimum cannot exceed the target.
Invalid values fail configuration validation; production does not silently use
an invalid configuration. A per-request maximum chunk count prevents runaway
work.

## Future retrieval pipeline

This boundary is intentionally separate from runtime hybrid RAG. A later RAG
pipeline may embed, index, keyword-search, rerank, cite, and assemble these
chunks under an explicit context budget. Chunking itself has no provider or
embedding dependency, and it does not use Graphify. Graphify remains a
development-time codebase graph and explainability tool, not a prompt-quota
optimizer.
