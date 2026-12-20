# Frontend Document Workspace

Task 14 adds a functional document workspace to the Next.js shell. It uses the existing anonymous session provider and the provider-neutral document APIs; it does not add browser-side Supabase authentication or hosted storage behavior.

## Upload flow

The user selects one PDF, plain-text, Markdown, or DOCX file. The browser performs convenience checks for filename safety, extension, MIME compatibility, emptiness, and the 100 MB configured limit. These checks are not a security boundary; the backend remains authoritative.

The typed client creates a `FormData` payload and sends it with `credentials: "include"`. It intentionally does not set `Content-Type`, allowing the browser to provide the correct multipart boundary. The response stores only safe metadata and the document ID in React state.

## Indexing flow and states

After upload, the user starts indexing. The workspace displays `uploading`, `uploaded`, `processing`, `ready`, and `failed` states. Indexing uses the existing deterministic local extraction, chunking, and fake embedding pipeline. Retry is available for safe failures, and deletion uses the caller-scoped document API.

The UI never displays document contents, storage paths, filesystem paths, owner IDs, tokens, cookies, or authorization headers. A ready document ID remains in component state for future RAG document selection; this task does not change the RAG request flow.

## Session and errors

Uploads require the existing active anonymous session. Safe status-based messages map invalid files, missing ownership, unavailable indexing, timeouts, quota limits, and unsupported states without exposing raw backend exceptions. No credentials are stored in localStorage, sessionStorage, URLs, or frontend-created cookies.

## Current limitations and future work

The current workspace is intended for local/memory mode and deterministic fake embeddings. Hosted document persistence and storage are not deployed by this task. Document preview, OCR, richer multi-document management, hosted storage integration, and selecting ready documents in the RAG composer remain future work.
