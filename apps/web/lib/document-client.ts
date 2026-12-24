import { api, ApiRequestError } from "./api-client";

export type DocumentStatus = "uploading" | "uploaded" | "processing" | "ready" | "failed" | "deleted";

export type DocumentMetadata = {
  id: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  checksum_sha256: string;
  status: Exclude<DocumentStatus, "uploading" | "processing"> | "uploaded";
  created_at: string;
  request_id: string;
};

export type DocumentLibraryItem = Omit<DocumentMetadata, "request_id" | "status"> & {
  status: Exclude<DocumentStatus, "uploading">;
  source_type: "upload" | "import";
  page_count: number | null;
  updated_at: string;
  expires_at: string | null;
};

export type DocumentListResponse = {
  documents: DocumentLibraryItem[];
  limit: number;
  request_id: string;
};

export type DocumentStatusFilter = "all" | "ready" | "processing" | "failed" | "uploaded";

export function normalizeDocumentSearchText(value: string): string {
  return value
    .normalize("NFKC")
    .toLocaleLowerCase()
    .replace(/[!"#$%&'()*+,./:;<=>?@[\\\]^_`{|}~，。！？；：、（）［］【】《》“”‘’…–—-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function documentMatchesSearch(document: DocumentLibraryItem, query: string): boolean {
  const normalizedQuery = normalizeDocumentSearchText(query);
  return !normalizedQuery || normalizeDocumentSearchText(document.original_filename).includes(normalizedQuery);
}

export type IndexingMetadata = {
  document_id: string;
  status: "ready";
  chunk_count: number;
  embedded_count: number;
  embedding_model: string;
  embedding_dimension: number;
  started_at: string;
  completed_at: string;
  request_id: string;
};

const MAX_DOCUMENT_SIZE_BYTES = 100 * 1024 * 1024;
const MIME_TYPES: Record<string, string[]> = {
  pdf: ["application/pdf"],
  txt: ["text/plain"],
  md: ["text/markdown", "text/plain"],
  markdown: ["text/markdown", "text/plain"],
  docx: ["application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
};

export function validateDocumentFile(file: File): string | null {
  const filename = file.name.trim();
  const extension = filename.includes(".") ? filename.split(".").pop()?.toLowerCase() || "" : "";
  if (!filename || filename.length > 255 || filename === "." || filename === ".." || /[\\/\0]/.test(filename)) {
    return "Use a valid filename under 255 characters.";
  }
  if (!extension || !MIME_TYPES[extension]) {
    return "Supported formats are PDF, plain text, Markdown, and DOCX.";
  }
  if (file.size === 0) return "The selected file is empty.";
  if (file.size > MAX_DOCUMENT_SIZE_BYTES) return "The selected file exceeds the 100 MB limit.";
  if (file.type && !MIME_TYPES[extension].includes(file.type)) {
    return "The file extension and content type do not match a supported format.";
  }
  return null;
}

export async function uploadDocument(file: File): Promise<DocumentMetadata> {
  const form = new FormData();
  form.append("file", file, file.name);
  return api.post<DocumentMetadata>("/api/v1/documents", form);
}

export function listDocuments(limit = 50): Promise<DocumentListResponse> {
  return api.get<DocumentListResponse>(`/api/v1/documents?limit=${limit}`);
}

export function indexDocument(documentId: string): Promise<IndexingMetadata> {
  return api.post<IndexingMetadata>(`/api/v1/documents/${encodeURIComponent(documentId)}/index`);
}

export function getDocument(documentId: string): Promise<DocumentMetadata> {
  return api.get<DocumentMetadata>(`/api/v1/documents/${encodeURIComponent(documentId)}`);
}

export function deleteDocument(documentId: string): Promise<DocumentMetadata> {
  return api.delete<DocumentMetadata>(`/api/v1/documents/${encodeURIComponent(documentId)}`);
}

export function safeDocumentErrorMessage(error: unknown): string {
  if (!(error instanceof ApiRequestError)) return "The document request could not be completed.";
  switch (error.errorCode) {
    case "DOCUMENT_INVALID":
      return "The file is not a supported document or is invalid.";
    case "DOCUMENT_NOT_FOUND":
      return "This document is no longer available in the current session.";
    case "INDEXING_EMBEDDING_UNAVAILABLE":
      return "Indexing is unavailable because the embedding service is not configured.";
    case "INDEXING_EMBEDDING_TIMEOUT":
      return "Indexing took too long. Please retry.";
    case "INDEXING_EMPTY_CONTENT":
      return "The document has no indexable text.";
    case "INDEXING_DOCUMENT_NOT_FOUND":
      return "This document is no longer available in the current session.";
    case "INDEXING_UNSUPPORTED_STATE":
    case "INDEXING_ALREADY_IN_PROGRESS":
      return "The document cannot be indexed in its current state.";
    default:
      if (error.status === 401) return "Your anonymous session is no longer available. Retry session setup.";
      if (error.status === 403 || error.status === 404) return "This document is not available in the current session.";
      if (error.status === 413) return "The selected file is too large.";
      if (error.status === 429) return "The usage limit has been reached. Please try again later.";
      if (error.status === 503 || error.status === 504) return "The document service is temporarily unavailable. Please try again.";
      return "The document request could not be completed.";
  }
}
