"use client";

import { ChangeEvent, useCallback, useEffect, useRef, useState } from "react";

import { bootstrapAnonymousSession, type SessionState } from "../lib/session-client";
import {
  deleteDocument,
  indexDocument,
  safeDocumentErrorMessage,
  uploadDocument,
  validateDocumentFile,
  type DocumentMetadata,
  type DocumentStatus,
} from "../lib/document-client";

type WorkspaceStatus = DocumentStatus | "idle";

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentWorkspace() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [session, setSession] = useState<SessionState | { status: "loading" }>({ status: "loading" });
  const [file, setFile] = useState<File | null>(null);
  const [document, setDocument] = useState<DocumentMetadata | null>(null);
  const [status, setStatus] = useState<WorkspaceStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void bootstrapAnonymousSession().then(setSession);
  }, []);

  const chooseFile = useCallback((candidate: File | null) => {
    setError(null);
    if (!candidate) return;
    const validationError = validateDocumentFile(candidate);
    if (validationError) {
      setFile(null);
      setError(validationError);
      return;
    }
    setFile(candidate);
    setDocument(null);
    setStatus("idle");
  }, []);

  const onFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    chooseFile(event.target.files?.[0] || null);
    event.target.value = "";
  };

  const upload = async () => {
    if (!file || busy || session.status !== "active") return;
    setBusy(true);
    setStatus("uploading");
    setError(null);
    try {
      const uploaded = await uploadDocument(file);
      setDocument(uploaded);
      setStatus("uploaded");
    } catch (requestError) {
      setStatus("failed");
      setError(safeDocumentErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  const index = async () => {
    if (!document || busy || session.status !== "active") return;
    setBusy(true);
    setStatus("processing");
    setError(null);
    try {
      await indexDocument(document.id);
      setStatus("ready");
    } catch (requestError) {
      setStatus("failed");
      setError(safeDocumentErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!document || busy) return;
    setBusy(true);
    setError(null);
    try {
      await deleteDocument(document.id);
      setDocument(null);
      setFile(null);
      setStatus("idle");
    } catch (requestError) {
      setError(safeDocumentErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  };

  const retry = () => {
    if (document && (status === "failed" || status === "uploaded")) void index();
    else if (file) void upload();
  };

  const sessionReady = session.status === "active";
  return (
    <section className="mt-6 min-w-0 rounded-2xl border border-white/10 bg-panel/70 p-5" aria-label="Document workspace">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.2em] text-violet-300">Knowledge sources</p>
          <h2 className="mt-1 text-lg font-semibold text-white">Upload a document</h2>
          <p className="mt-1 text-sm text-slate-400">Add PDF, TXT, Markdown, or DOCX files for local indexing.</p>
        </div>
        <span className="rounded-full border border-white/10 px-3 py-1 text-xs text-slate-400">Max 100 MB</span>
      </div>

      <div className="mt-5 rounded-xl border border-dashed border-cyan/30 bg-cyan/[0.03] p-5 text-center">
        <input ref={inputRef} type="file" accept=".pdf,.txt,.md,.markdown,.docx,application/pdf,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={onFileChange} className="sr-only" aria-label="Choose a document" />
        <p className="text-sm text-slate-300">Select a supported document to begin.</p>
        <button type="button" onClick={() => inputRef.current?.click()} disabled={busy || !sessionReady} className="mt-3 rounded-lg border border-cyan/40 px-4 py-2 text-sm text-cyan-100 transition hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-40">Choose file</button>
        <p className="mt-3 text-xs text-slate-500">PDF · TXT · Markdown · DOCX · client checks are only for convenience</p>
      </div>

      {file && !document && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 bg-black/20 px-4 py-3">
          <div className="min-w-0"><p className="truncate text-sm text-slate-200">{file.name}</p><p className="text-xs text-slate-500">{formatSize(file.size)}</p></div>
          <button type="button" onClick={() => void upload()} disabled={busy || !sessionReady} className="rounded-lg bg-cyan px-4 py-2 text-sm font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-40">{status === "uploading" ? "Uploading…" : "Upload"}</button>
        </div>
      )}

      {document && (
        <div className="mt-4 rounded-lg border border-white/10 bg-black/20 p-4" aria-live="polite">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0"><p className="truncate text-sm text-slate-200">{document.original_filename}</p><p className="mt-1 text-xs text-slate-500">{formatSize(document.size_bytes)} · {document.content_type}</p></div>
            <StatusBadge status={status} />
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            {(status === "uploaded" || status === "failed") && <button type="button" onClick={() => void (status === "failed" ? retry() : index())} disabled={busy} className="rounded-md border border-cyan/30 px-3 py-2 text-sm text-cyan-100 hover:bg-cyan/10 disabled:opacity-40">{status === "failed" ? "Retry" : "Start indexing"}</button>}
            {status === "processing" && <span className="rounded-md border border-violet/30 px-3 py-2 text-sm text-violet-200">Indexing…</span>}
            <button type="button" onClick={() => void remove()} disabled={busy} className="rounded-md border border-rose-300/20 px-3 py-2 text-sm text-rose-200 hover:bg-rose-300/10 disabled:opacity-40">Delete</button>
          </div>
        </div>
      )}

      {error && <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-400/30 bg-rose-400/10 px-4 py-3 text-sm text-rose-100" role="alert"><span>{error}</span>{(file || document) && <button type="button" onClick={retry} disabled={busy} className="rounded-md border border-rose-200/30 px-3 py-1.5 hover:bg-rose-200/10 disabled:opacity-40">Retry</button>}</div>}
      {!sessionReady && session.status !== "loading" && <p className="mt-3 text-xs text-amber-200" role="status">An active anonymous session is required before uploading.</p>}
    </section>
  );
}

function StatusBadge({ status }: { status: WorkspaceStatus }) {
  const labels: Record<WorkspaceStatus, string> = { idle: "Ready", uploading: "Uploading", uploaded: "Uploaded", processing: "Processing", ready: "Ready", failed: "Failed", deleted: "Deleted" };
  return <span className={`rounded-full border px-3 py-1 text-xs ${status === "ready" ? "border-emerald-300/30 text-emerald-200" : status === "failed" ? "border-rose-300/30 text-rose-200" : "border-cyan/30 text-cyan-200"}`}>{labels[status]}</span>;
}
