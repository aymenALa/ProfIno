# Document Library and RAG Selection

ProfIno exposes `GET /api/v1/documents` as a caller-scoped document library. It returns bounded, deterministically ordered metadata only: filename, content type, size, checksum, status, source type, page count, timestamps, and expiration metadata. Storage paths, owner identifiers, document content, and credentials are never returned.

Only the current request identity may list documents. Memory persistence keys records by the anonymous session scope; Supabase persistence applies the caller access token and RLS. A second anonymous session therefore receives an independent empty library.

Documents may be selected for `POST /api/v1/conversations/rag-turns` only by ID. The API validates every selected ID against the current caller and requires `ready` status before retrieval. Retrieval receives the validated document filter and never trusts client ownership fields. An unavailable or foreign document produces a safe not-found error.

The frontend shares library state with the RAG composer. Ready documents have an enabled Select control; uploaded, processing, failed, and deleted documents cannot be selected. Upload, indexing, retry, and deletion refresh the library. New Conversation clears the selected-document state. No token or cookie is stored in React state or browser storage.

The current endpoint uses a bounded limit rather than cursor pagination. Sharing, workspaces, document preview, hosted document migrations, hosted storage buckets, OCR, and advanced pagination remain future extensions. Automated tests use deterministic memory repositories and do not contact Supabase or external providers.
