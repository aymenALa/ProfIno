# Document text extraction boundary

Phase 2 Task 5 adds a provider-neutral, local text-extraction boundary for uploaded PDF, plain-text, Markdown, and DOCX documents. It does not add chunking, embeddings, vector search, RAG, citations, agents, OCR, or an extraction HTTP endpoint.

## Protocol and service

Callers depend on `DocumentExtractionService` and the `DocumentExtractor` protocol. `ExtractionRequest` carries the internal document ID, filename, content type, and bounded bytes. `ExtractedDocument` contains normalized text and safe `ExtractionMetadata`; raw content is not placed in metadata or errors.

Format-specific implementations are isolated in `packages/extraction/parsers.py`:

- `PDFDocumentExtractor` uses `pypdf` and reports page count;
- `TextDocumentExtractor` decodes UTF-8 with BOM support;
- `MarkdownDocumentExtractor` uses the same controlled text decoder;
- `DOCXDocumentExtractor` uses `python-docx` to read paragraphs and tables without executing macros or external content.

The service is deterministic and does not make network calls or call an LLM. The existing upload route is intentionally not made synchronous with extraction; a future worker can consume this boundary after a provider-neutral status transition.

## Normalization and limits

Normalization performs Unicode NFC normalization, converts line endings, removes control characters, collapses excessive whitespace, limits repeated blank lines, preserves page form-feed boundaries, and trims outer whitespace. The default input limit is 100 MiB. The default extracted-text limit is 5,000,000 characters; truncation is explicit in metadata with status `truncated` and warning `EXTRACTED_TEXT_TRUNCATED`.

Supported MIME/extension pairs remain conservative:

- `.pdf` / `application/pdf`;
- `.txt` / `text/plain`;
- `.md` or `.markdown` / `text/markdown` (with controlled `text/plain` compatibility);
- `.docx` / `application/vnd.openxmlformats-officedocument.wordprocessingml.document`.

## Safe failure categories

Malformed files, encrypted PDFs, invalid encodings, unsupported formats, empty text, input/output size limits, parser unavailability, timeouts, and internal failures map to typed safe errors. Parser exception text and document contents are never returned or logged.

## Future integration

The extraction result is the insertion point for future page-aware chunking, summaries, embeddings, hybrid RAG, and citations. A future worker can load an owner-scoped object through the storage boundary, call this service, and persist status/results without adding provider logic to the API route.

The parser dependencies are `pypdf` and `python-docx`; neither executes macros, scripts, external links, or network requests in this boundary. Hosted storage deployment and bucket creation remain deferred.
