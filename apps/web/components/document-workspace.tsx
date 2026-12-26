"use client";

import { ChangeEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { bootstrapAnonymousSession, type SessionState } from "../lib/session-client";
import {
  deleteDocument,
  documentMatchesSearch,
  indexDocument,
  listDocuments,
  safeDocumentErrorMessage,
  uploadDocument,
  validateDocumentFile,
  type DocumentLibraryItem,
  type DocumentMetadata,
  type DocumentStatus,
  type DocumentStatusFilter,
} from "../lib/document-client";

type WorkspaceStatus = DocumentStatus | "idle";

type DocumentWorkspaceProps = {
  documents: DocumentLibraryItem[];
  onDocumentsChange: (documents: DocumentLibraryItem[]) => void;
  selectedDocumentIds: string[];
  onSelectionChange: (documentIds: string[]) => void;
  onLibraryStatusChange?: (status: "loading" | "ready" | "unavailable") => void;
};

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentWorkspace({ documents, onDocumentsChange, selectedDocumentIds, onSelectionChange, onLibraryStatusChange }: DocumentWorkspaceProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [session, setSession] = useState<SessionState | { status: "loading" }>({ status: "loading" });
  const [file, setFile] = useState<File | null>(null);
  const [document, setDocument] = useState<DocumentMetadata | null>(null);
  const [status, setStatus] = useState<WorkspaceStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loadingLibrary, setLoadingLibrary] = useState(false);
  const [documentSearch, setDocumentSearch] = useState("");
  const [documentStatusFilter, setDocumentStatusFilter] = useState<DocumentStatusFilter>("all");
  const [detailsDocumentId, setDetailsDocumentId] = useState<string | null>(null);
  const [indexingDocumentId, setIndexingDocumentId] = useState<string | null>(null);

  const filteredDocuments = useMemo(
    () => documents.filter((item) => (
      (documentStatusFilter === "all" || item.status === documentStatusFilter) && documentMatchesSearch(item, documentSearch)
    )),
    [documentSearch, documentStatusFilter, documents],
  );

  const detailsDocument = useMemo(
    () => documents.find((item) => item.id === detailsDocumentId) ?? null,
    [detailsDocumentId, documents],
  );

  const refreshDocuments = useCallback(async () => {
    setLoadingLibrary(true);
    onLibraryStatusChange?.("loading");
    try {
      const response = await listDocuments();
      onDocumentsChange(response.documents);
      onLibraryStatusChange?.("ready");
      const validSelection = selectedDocumentIds.filter((id) => response.documents.some((item) => item.id === id && item.status === "ready"));
      if (validSelection.length !== selectedDocumentIds.length) onSelectionChange(validSelection);
    } catch (requestError) {
      setError(safeDocumentErrorMessage(requestError));
      onLibraryStatusChange?.("unavailable");
    } finally {
      setLoadingLibrary(false);
    }
  }, [onDocumentsChange, onLibraryStatusChange, onSelectionChange, selectedDocumentIds]);

  useEffect(() => {
    const load = (force = false) => void bootstrapAnonymousSession(force).then(setSession);
    load();
    const reloadAfterAuth = () => load(true);
    window.addEventListener("profino:auth-session-changed", reloadAfterAuth);
    return () => window.removeEventListener("profino:auth-session-changed", reloadAfterAuth);
  }, []);
  useEffect(() => { if (session.status === "active") void refreshDocuments(); }, [refreshDocuments, session.status]);

  const chooseFile = useCallback((candidate: File | null) => {
    setError(null);
    if (!candidate) return;
    const validationError = validateDocumentFile(candidate);
    if (validationError) { setFile(null); setError(validationError); return; }
    setFile(candidate); setDocument(null); setStatus("idle");
  }, []);

  const onFileChange = (event: ChangeEvent<HTMLInputElement>) => { chooseFile(event.target.files?.[0] || null); event.target.value = ""; };

  const upload = async () => {
    if (!file || busy || session.status !== "active") return;
    setBusy(true); setStatus("uploading"); setError(null);
    try { const uploaded = await uploadDocument(file); setDocument(uploaded); setStatus("uploaded"); await refreshDocuments(); }
    catch (requestError) { setStatus("failed"); setError(safeDocumentErrorMessage(requestError)); }
    finally { setBusy(false); }
  };

  const runIndexing = async (documentId: string) => {
    if (busy || indexingDocumentId || session.status !== "active") return;
    setIndexingDocumentId(documentId);
    setBusy(true); setStatus("processing"); setError(null);
    try { await indexDocument(documentId); if (document?.id === documentId) setStatus("ready"); await refreshDocuments(); }
    catch (requestError) { setStatus("failed"); setError(safeDocumentErrorMessage(requestError)); await refreshDocuments(); }
    finally { setIndexingDocumentId(null); setBusy(false); }
  };

  const index = async () => {
    if (!document) return;
    await runIndexing(document.id);
  };

  const remove = async () => {
    if (!document || busy) return;
    const documentId = document.id;
    setBusy(true); setError(null);
    try { await deleteDocument(documentId); setDocument(null); setFile(null); setStatus("idle"); onSelectionChange(selectedDocumentIds.filter((id) => id !== documentId)); await refreshDocuments(); }
    catch (requestError) { setError(safeDocumentErrorMessage(requestError)); }
    finally { setBusy(false); }
  };

  const toggleSelection = (item: DocumentLibraryItem) => {
    if (item.status !== "ready") return;
    onSelectionChange(selectedDocumentIds.includes(item.id) ? selectedDocumentIds.filter((id) => id !== item.id) : [...selectedDocumentIds, item.id]);
  };

  const sessionReady = session.status === "active";
  const hasNoMatch = documents.length > 0 && filteredDocuments.length === 0;

  useEffect(() => {
    if (detailsDocumentId && !detailsDocument) setDetailsDocumentId(null);
  }, [detailsDocument, detailsDocumentId]);

  return (
    <section id="knowledge-library" className="mt-5 min-w-0 scroll-mt-6 rounded-2xl border border-white/[0.1] bg-slate-950/45 p-4 shadow-2xl shadow-black/10 sm:p-6" aria-label="Document workspace">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-cyan-300">Knowledge sources</p><h2 className="mt-1 text-xl font-semibold tracking-tight text-white">Document library</h2><p className="mt-1 text-sm text-slate-400">Your private context, ready when you are.</p></div>
        <span className="rounded-full border border-cyan/20 bg-cyan/[0.04] px-3 py-1.5 text-xs text-cyan-100" aria-live="polite">{selectedDocumentIds.length} selected</span>
      </div>
      <div className="mt-5 rounded-xl border border-dashed border-cyan/30 bg-cyan/[0.03] p-5 text-center"><input ref={inputRef} type="file" accept=".pdf,.txt,.md,.markdown,.docx,application/pdf,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={onFileChange} className="sr-only" aria-label="Choose a document" /><p className="text-sm text-slate-300">Select a supported document to add it to your library.</p><button type="button" onClick={() => inputRef.current?.click()} disabled={busy || !sessionReady} className="mt-3 rounded-lg border border-cyan/40 px-4 py-2 text-sm text-cyan-100 transition hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-40">Choose file</button><p className="mt-3 text-xs text-slate-500">PDF · TXT · Markdown · DOCX · max 100 MB</p></div>
      {file && !document && <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 bg-black/20 px-4 py-3"><div className="min-w-0"><p className="truncate text-sm text-slate-200">{file.name}</p><p className="text-xs text-slate-500">{formatSize(file.size)}</p></div><button type="button" onClick={() => void upload()} disabled={busy || !sessionReady} className="rounded-lg bg-cyan px-4 py-2 text-sm font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-40">{status === "uploading" ? "Uploading…" : "Upload"}</button></div>}
      {document && <div className="mt-4 rounded-lg border border-white/10 bg-black/20 p-4" aria-live="polite"><div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><p className="truncate text-sm text-slate-200">{document.original_filename}</p><p className="mt-1 text-xs text-slate-500">{formatSize(document.size_bytes)} · {document.content_type}</p></div><StatusBadge status={status} /></div><div className="mt-4 flex flex-wrap gap-2">{(status === "uploaded" || status === "failed") && <button type="button" onClick={() => void index()} disabled={busy} className="rounded-md border border-cyan/30 px-3 py-2 text-sm text-cyan-100 hover:bg-cyan/10 disabled:opacity-40">{status === "failed" ? "Retry indexing" : "Start indexing"}</button>}{status === "processing" && <span className="rounded-md border border-violet/30 px-3 py-2 text-sm text-violet-200">Indexing…</span>}<button type="button" onClick={() => void remove()} disabled={busy} className="rounded-md border border-rose-300/20 px-3 py-2 text-sm text-rose-200 hover:bg-rose-300/10 disabled:opacity-40">Delete</button></div></div>}
      <div className="mt-5" aria-label="Owned documents">
        <div className="flex items-center justify-between gap-3"><h3 className="text-sm font-medium text-slate-200">Your documents</h3>{loadingLibrary && <span className="text-xs text-cyan-200" role="status">Refreshing…</span>}</div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <label htmlFor="document-library-search" className="sr-only">Search document library</label>
          <input id="document-library-search" type="search" value={documentSearch} onChange={(event) => setDocumentSearch(event.target.value)} placeholder="Search filenames" maxLength={255} className="min-w-0 flex-1 rounded-md border border-white/10 bg-slate-950/60 px-3 py-2 text-xs text-white outline-none transition placeholder:text-slate-600 focus:border-cyan/60 focus:ring-2 focus:ring-cyan/20" />
          <label htmlFor="document-status-filter" className="sr-only">Filter documents by status</label>
          <select id="document-status-filter" value={documentStatusFilter} onChange={(event) => setDocumentStatusFilter(event.target.value as DocumentStatusFilter)} className="rounded-md border border-white/10 bg-slate-950/60 px-3 py-2 text-xs text-slate-200 outline-none focus:border-cyan/60 focus:ring-2 focus:ring-cyan/20">
            <option value="all">All statuses</option><option value="ready">Ready</option><option value="processing">Processing</option><option value="failed">Failed</option><option value="uploaded">Uploaded</option>
          </select>
          {(documentSearch || documentStatusFilter !== "all") && <button type="button" onClick={() => { setDocumentSearch(""); setDocumentStatusFilter("all"); }} className="rounded px-2 py-2 text-xs text-slate-300 hover:bg-white/10" aria-label="Clear document search and filters">Clear</button>}
        </div>
        <div className="mt-3">
          <label htmlFor="document-details-select" className="sr-only">Choose a document to view details</label>
          <select id="document-details-select" value={detailsDocumentId ?? ""} onChange={(event) => setDetailsDocumentId(event.target.value || null)} className="w-full rounded-md border border-white/10 bg-slate-950/60 px-3 py-2 text-xs text-slate-200 outline-none focus:border-cyan/60 focus:ring-2 focus:ring-cyan/20">
            <option value="">View document details</option>
            {documents.map((item) => <option key={item.id} value={item.id}>{item.original_filename}</option>)}
          </select>
        </div>
        {detailsDocument && (
          <div className="mt-3 rounded-lg border border-cyan/20 bg-cyan/[0.03] p-4" aria-label="Document details" aria-live="polite">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0"><h4 className="text-sm font-medium text-slate-200">Document details</h4><p className="mt-1 truncate text-sm text-white">{detailsDocument.original_filename}</p></div>
              <StatusBadge status={detailsDocument.status} />
            </div>
            <dl className="mt-3 grid gap-2 text-xs text-slate-400 sm:grid-cols-2">
              <div><dt className="text-slate-500">Content type</dt><dd>{detailsDocument.content_type}</dd></div>
              <div><dt className="text-slate-500">Size</dt><dd>{formatSize(detailsDocument.size_bytes)}</dd></div>
              <div><dt className="text-slate-500">Source</dt><dd>{detailsDocument.source_type}</dd></div>
              <div><dt className="text-slate-500">Pages</dt><dd>{detailsDocument.page_count ?? "Not available"}</dd></div>
              <div><dt className="text-slate-500">Created</dt><dd>{new Date(detailsDocument.created_at).toLocaleString()}</dd></div>
              <div><dt className="text-slate-500">Updated</dt><dd>{new Date(detailsDocument.updated_at).toLocaleString()}</dd></div>
            </dl>
            {(detailsDocument.status === "ready" || detailsDocument.status === "failed") && (
              <button type="button" onClick={() => void runIndexing(detailsDocument.id)} disabled={busy || indexingDocumentId !== null || !sessionReady} className="mt-4 rounded-md border border-cyan/30 px-3 py-2 text-xs text-cyan-100 hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-40">
                {indexingDocumentId === detailsDocument.id ? "Re-indexing…" : detailsDocument.status === "failed" ? "Retry indexing" : "Re-index document"}
              </button>
            )}
            {detailsDocument.status === "processing" && <p className="mt-3 text-xs text-violet-200" role="status">Indexing is in progress…</p>}
            {detailsDocument.status === "uploaded" && <p className="mt-3 text-xs text-slate-400">Start indexing from the upload controls above.</p>}
          </div>
        )}
        {documents.length === 0 && !loadingLibrary ? <p className="mt-3 rounded-lg border border-white/10 bg-black/20 px-4 py-4 text-sm text-slate-400">No documents yet. Upload one to make it available for scoped retrieval.</p> : hasNoMatch ? <p className="mt-3 rounded-lg border border-white/10 bg-black/20 px-4 py-4 text-sm text-slate-400" role="status">No documents match your search.</p> : <ul className="mt-3 space-y-2">{filteredDocuments.map((item) => { const ready = item.status === "ready"; return <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 bg-black/20 px-4 py-3"><div className="min-w-0"><p className="truncate text-sm text-slate-200">{item.original_filename}</p><p className="text-xs text-slate-500">{formatSize(item.size_bytes)} · {item.content_type}</p></div><div className="flex items-center gap-2"><StatusBadge status={item.status} /><button type="button" onClick={() => toggleSelection(item)} disabled={!ready} aria-pressed={selectedDocumentIds.includes(item.id)} className="rounded-md border border-cyan/30 px-3 py-1.5 text-xs text-cyan-100 disabled:cursor-not-allowed disabled:opacity-35">{selectedDocumentIds.includes(item.id) ? "Selected" : ready ? "Select" : "Unavailable"}</button></div></li>; })}</ul>}
      </div>
      {error && <div className="mt-4 rounded-lg border border-rose-400/30 bg-rose-400/10 px-4 py-3 text-sm text-rose-100" role="alert">{error}</div>}{!sessionReady && session.status !== "loading" && <p className="mt-3 text-xs text-amber-200" role="status">An active anonymous session is required before using the document library.</p>}
    </section>
  );
}

function StatusBadge({ status }: { status: WorkspaceStatus }) {
  const labels: Record<WorkspaceStatus, string> = { idle: "Ready", uploading: "Uploading", uploaded: "Uploaded", processing: "Processing", ready: "Ready", failed: "Failed", deleted: "Deleted" };
  return <span className={`rounded-full border px-3 py-1 text-xs ${status === "ready" ? "border-emerald-300/30 text-emerald-200" : status === "failed" ? "border-rose-300/30 text-rose-200" : "border-cyan/30 text-cyan-200"}`}>{labels[status]}</span>;
}
