# Document storage and upload boundary

Phase 2 Task 4 adds a provider-neutral document metadata and object-storage boundary. It does not parse documents or perform extraction, chunking, embeddings, vector search, RAG, or document download.

## Upload lifecycle

`POST /api/v1/documents` requires the existing request identity context. The API reads the multipart upload in bounded chunks, validates the filename, extension, MIME type, and size, calculates SHA-256, generates the document ID, and creates an owner-scoped storage path:

```text
documents/{verified-owner-id}/{generated-document-id}.{safe-extension}
```

The owner ID and storage root are never accepted from the client. Safe metadata is persisted only after the object is stored. If metadata persistence fails, the service attempts to remove the object and returns a safe cleanup error if compensation also fails.

`GET /api/v1/documents/{document_id}` returns only the caller's safe metadata. `DELETE /api/v1/documents/{document_id}` removes the caller's metadata and object. Neither endpoint returns file contents or storage credentials.

## Metadata versus object storage

`public.documents` stores lifecycle metadata, ownership, checksum, and the future storage object path. Raw document content is never stored in the metadata table, logs, or responses. The storage boundary uses `InMemoryObjectStorage` for deterministic tests and `SupabaseObjectStorage` for the private `profino-local` Supabase Storage bucket.

The Supabase adapter uses the installed SDK's supported `client.storage.from_(bucket).upload(...)`, `.download(...)`, and `.remove(...)` methods with the caller's access token and publishable key. Bucket creation is migration-owned and the adapter never uses a service-role key.

## Validation and allowed types

The initial allowlist is deliberately small:

- PDF: `.pdf` and `application/pdf`;
- plain text: `.txt` and `text/plain`;
- Markdown: `.md` or `.markdown` with `text/markdown` or `text/plain`;
- DOCX: `.docx` and `application/vnd.openxmlformats-officedocument.wordprocessingml.document`.

Files must be non-empty and no larger than 100 MiB. Filenames cannot contain null bytes, path separators, absolute paths, or traversal segments. Checksums and paths are validated again by the database constraints.

## Ownership and anonymous isolation

Document owners come only from the verified request identity. Supabase persistence uses `auth.uid()` through `TO authenticated` RLS policies. Supabase Anonymous Auth users are allowed to own isolated temporary objects because they use the `authenticated` Postgres role and have their own verified `auth.uid()`. The policies do not grant the public `anon` role, so anonymous Auth users cannot access permanent users' objects and permanent users cannot access theirs. `expires_at` and future cleanup provide the retention boundary. Memory mode includes the session scope in its ownership key.

## Compensation behavior

Upload follows object-first, metadata-second ordering. A metadata failure triggers best-effort object deletion. Cleanup failures are mapped to `DOCUMENT_CLEANUP_FAILED` without exposing provider details. Supabase failures never fall back to memory.

## Future insertion points

Document status and `expires_at` provide lifecycle hooks for future extraction and retention workers. A later task may add text extraction, chunk persistence, embeddings, hybrid RAG, citations, and storage preview boundaries. The `20261222200000_document_storage_bucket_rls.sql` migration creates or updates only the private `profino-local` bucket and its owner-scoped insert/select/delete policies.

## Verification and deployment boundary

The migration and adapters are verified against the local Supabase Docker database when Docker and the Supabase CLI are available, plus deterministic static security tests. Hosted document schema or storage deployment is intentionally deferred. The existing hosted project and its storage settings remain unchanged. Local verification uses `npx.cmd supabase db reset --no-seed` followed by catalog inspection; it must never target a linked hosted project.
