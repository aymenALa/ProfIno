"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { bootstrapAnonymousSession, type SessionState } from "../lib/session-client";
import { sendRagTurn, safeRagErrorMessage, type RagCitation } from "../lib/rag-client";
import { getConversation, isUnavailableConversationError, safeConversationErrorMessage } from "../lib/conversation-client";
import type { DocumentLibraryItem } from "../lib/document-client";

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: RagCitation[];
  failed?: boolean;
};

type ChatWorkspaceProps = {
  documents: DocumentLibraryItem[];
  selectedDocumentIds: string[];
  onSelectionChange: (documentIds: string[]) => void;
};

function newId(): string {
  return typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `message-${Date.now()}`;
}

const ACTIVE_CONVERSATION_KEY = "profino.active_conversation_id";
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function readStoredConversationId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(ACTIVE_CONVERSATION_KEY);
  } catch {
    return null;
  }
}

function clearStoredConversationId(): void {
  try {
    window.sessionStorage.removeItem(ACTIVE_CONVERSATION_KEY);
  } catch {
    // Browser storage can be unavailable; the API remains the source of truth.
  }
}

function storeConversationId(conversationId: string): void {
  try {
    window.sessionStorage.setItem(ACTIVE_CONVERSATION_KEY, conversationId);
  } catch {
    // Browser storage can be unavailable; the active in-memory state remains usable.
  }
}

export function ChatWorkspace({ documents, selectedDocumentIds, onSelectionChange }: ChatWorkspaceProps) {
  const [session, setSession] = useState<SessionState | { status: "loading" }>({ status: "loading" });
  const [conversationId, setConversationId] = useState<string | undefined>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [query, setQuery] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failedQuery, setFailedQuery] = useState<string | null>(null);
  const [restoringConversation, setRestoringConversation] = useState(false);
  const [restoreAttempt, setRestoreAttempt] = useState(0);
  const restoredConversationRef = useRef<string | null>(null);

  const loadSession = useCallback((force = false) => {
    setSession({ status: "loading" });
    void bootstrapAnonymousSession(force).then(setSession);
  }, []);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  useEffect(() => {
    if (session.status !== "active" || typeof window === "undefined") return;
    const storedConversationId = readStoredConversationId();
    if (!storedConversationId || !UUID_PATTERN.test(storedConversationId)) {
      if (storedConversationId) clearStoredConversationId();
      return;
    }
    if (restoredConversationRef.current === storedConversationId) return;
    restoredConversationRef.current = storedConversationId;
    setRestoringConversation(true);

    let cancelled = false;
    void getConversation(storedConversationId)
      .then((history) => {
        if (cancelled) return;
        setRestoringConversation(false);
        setConversationId(history.conversation.id);
        setMessages(
          history.messages
            .filter((message): message is typeof message & { role: "user" | "assistant" } => message.role === "user" || message.role === "assistant")
            .map((message) => ({
              id: message.id,
              role: message.role,
              content: message.content,
            })),
        );
        const validSelection = selectedDocumentIds.filter((id) =>
          documents.some((document) => document.id === id && document.status === "ready"),
        );
        if (validSelection.length !== selectedDocumentIds.length) onSelectionChange(validSelection);
      })
      .catch((requestError) => {
        if (cancelled) return;
        setRestoringConversation(false);
        if (isUnavailableConversationError(requestError)) {
          clearStoredConversationId();
          restoredConversationRef.current = null;
          setConversationId(undefined);
          setMessages([]);
          return;
        }
        restoredConversationRef.current = null;
        setError(safeConversationErrorMessage(requestError));
      });

    return () => {
      cancelled = true;
    };
  }, [documents, onSelectionChange, restoreAttempt, selectedDocumentIds, session.status]);

  const sessionLabel = useMemo(() => {
    if (session.status === "active") return "Anonymous session active";
    if (session.status === "loading") return "Preparing private session…";
    if (session.status === "provider-unavailable") return "Session provider unavailable";
    return "Session needs attention";
  }, [session]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await send(query, true);
  };

  const send = async (value: string, addUserMessage: boolean) => {
    const normalized = value.trim();
    if (!normalized || sending || session.status !== "active") return;

    setSending(true);
    setError(null);
    setFailedQuery(null);
    if (addUserMessage) {
      setMessages((current) => [...current, { id: newId(), role: "user", content: normalized }]);
      setQuery("");
    }

    try {
      const response = await sendRagTurn({
        ...(conversationId ? { conversation_id: conversationId } : {}),
        query: normalized,
        document_ids: selectedDocumentIds,
        mode: "hybrid",
        top_k: 8,
      });
      setConversationId(response.conversation_id);
      restoredConversationRef.current = response.conversation_id;
      if (typeof window !== "undefined") {
        storeConversationId(response.conversation_id);
      }
      setMessages((current) => {
        const next = [...current];
        if (!addUserMessage) {
          const last = next[next.length - 1];
          if (last?.role === "user" && last.failed && last.content === normalized) {
            next[next.length - 1] = { ...last, failed: false };
          }
        }
        next.push({
          id: response.assistant_message_id,
          role: "assistant",
          content: response.answer.content,
          citations: response.answer.citations,
        });
        return next;
      });
    } catch (requestError) {
      setError(safeRagErrorMessage(requestError));
      setFailedQuery(normalized);
      if (addUserMessage) {
        setMessages((current) => {
          const last = current[current.length - 1];
          return last?.role === "user" && last.content === normalized
            ? [...current.slice(0, -1), { ...last, failed: true }]
            : current;
        });
      }
    } finally {
      setSending(false);
    }
  };

  const startNewConversation = () => {
    if (sending) return;
    setConversationId(undefined);
    if (typeof window !== "undefined") {
      clearStoredConversationId();
      restoredConversationRef.current = null;
    }
    setMessages([]);
    setQuery("");
    setError(null);
    setFailedQuery(null);
    onSelectionChange([]);
  };

  return (
    <section className="mt-10 min-w-0 grid gap-5 lg:grid-cols-[minmax(0,1fr)_280px]" aria-label="ProfIno chat workspace">
      <div className="overflow-hidden rounded-2xl border border-white/10 bg-slate-950/70 shadow-2xl shadow-violet-950/20">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 px-5 py-4">
          <div>
            <p className="text-xs font-medium uppercase tracking-[0.22em] text-violet-300">Research workspace</p>
            <h2 className="mt-1 text-lg font-semibold text-white">Ask ProfIno</h2>
          </div>
          <button
            type="button"
            onClick={startNewConversation}
            disabled={sending || restoringConversation}
            className="rounded-lg border border-cyan/30 px-3 py-2 text-sm text-cyan-100 transition hover:border-cyan/70 hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-40"
          >
            New conversation
          </button>
        </header>

        <div className="min-h-[360px] space-y-4 px-5 py-5" aria-live="polite">
          {messages.length === 0 ? (
            <div className="flex min-h-[300px] items-center justify-center text-center">
              <div className="max-w-sm">
                <p className="text-base font-medium text-slate-200">Start with a research question</p>
                <p className="mt-2 text-sm leading-6 text-slate-400">ProfIno will use the available indexed context and show safe source references when they exist.</p>
              </div>
            </div>
          ) : (
            messages.map((message) => <MessageCard key={message.id} message={message} />)
          )}
          {restoringConversation && <p className="text-sm text-cyan-200" role="status">Restoring your conversation…</p>}
          {sending && <p className="text-sm text-cyan-200" role="status">ProfIno is thinking…</p>}
        </div>

        {error && (
          <div className="mx-5 mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-400/30 bg-rose-400/10 px-4 py-3 text-sm text-rose-100" role="alert">
            <span>{error}</span>
            {failedQuery && (
              <button type="button" onClick={() => void send(failedQuery, false)} disabled={sending} className="rounded-md border border-rose-200/30 px-3 py-1.5 transition hover:bg-rose-200/10 disabled:opacity-40">
                Retry
              </button>
            )}
            {!failedQuery && readStoredConversationId() && (
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setRestoreAttempt((attempt) => attempt + 1);
                }}
                disabled={restoringConversation}
                className="rounded-md border border-rose-200/30 px-3 py-1.5 transition hover:bg-rose-200/10 disabled:opacity-40"
              >
                Retry loading
              </button>
            )}
          </div>
        )}

        <form onSubmit={submit} className="border-t border-white/10 p-4">
          <label htmlFor="profino-question" className="sr-only">Ask a question</label>
          <div className="flex items-end gap-3">
            <textarea
              id="profino-question"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder="Ask a focused question…"
              rows={2}
              maxLength={4000}
              disabled={sending || session.status !== "active"}
              className="min-h-[52px] min-w-0 flex-1 resize-y rounded-xl border border-white/10 bg-white/[0.04] px-4 py-3 text-sm text-white outline-none transition placeholder:text-slate-600 focus:border-cyan/60 focus:ring-2 focus:ring-cyan/20 disabled:cursor-not-allowed disabled:opacity-50"
            />
            <button type="submit" disabled={sending || !query.trim() || session.status !== "active"} className="rounded-xl bg-cyan px-4 py-3 text-sm font-semibold text-slate-950 transition hover:bg-cyan/80 disabled:cursor-not-allowed disabled:opacity-40">
              {sending ? "Sending…" : "Send"}
            </button>
          </div>
          <p className="mt-2 text-xs text-slate-500">Enter to send · Shift+Enter for a new line</p>
        </form>
      </div>

      <aside className="space-y-4">
        <div className="rounded-2xl border border-white/10 bg-panel/80 p-5">
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-slate-500">Session</p>
          <div className="mt-3 flex items-center gap-2 text-sm text-slate-200">
            <span className={`h-2 w-2 rounded-full ${session.status === "active" ? "bg-emerald-300" : "bg-amber-300"}`} />
            {sessionLabel}
          </div>
          {session.status === "active" && <p className="mt-2 text-xs text-slate-500">Credentials remain in HttpOnly browser cookies managed by the API.</p>}
          {session.status !== "active" && session.status !== "loading" && (
            <button type="button" onClick={() => loadSession(true)} className="mt-4 rounded-md border border-cyan/30 px-3 py-2 text-sm text-cyan-100 hover:bg-cyan/10">Retry session</button>
          )}
        </div>
        <div className="rounded-2xl border border-white/10 bg-panel/80 p-5 text-sm text-slate-400">
          <p className="font-medium text-slate-200">Sources</p>
          <p className="mt-2 leading-6">Citations appear beneath responses when indexed documents contribute context.</p>
          <div className="mt-4 space-y-2" aria-label="Ready documents for retrieval">
            {documents.filter((document) => document.status === "ready").map((document) => (
              <button
                key={document.id}
                type="button"
                aria-pressed={selectedDocumentIds.includes(document.id)}
                onClick={() => onSelectionChange(selectedDocumentIds.includes(document.id) ? selectedDocumentIds.filter((id) => id !== document.id) : [...selectedDocumentIds, document.id])}
                className="flex w-full items-center justify-between gap-2 rounded-md border border-white/10 px-3 py-2 text-left text-xs text-slate-300 hover:border-cyan/40"
              >
                <span className="truncate">{document.original_filename}</span><span className="text-cyan-200">{selectedDocumentIds.includes(document.id) ? "Selected" : "Select"}</span>
              </button>
            ))}
            <p className="text-xs text-slate-500">{selectedDocumentIds.length} document{selectedDocumentIds.length === 1 ? "" : "s"} scoped</p>
          </div>
        </div>
      </aside>
    </section>
  );
}

function MessageCard({ message }: { message: ChatMessage }) {
  return (
    <article className={`rounded-xl border px-4 py-3 ${message.role === "user" ? "ml-8 border-violet-300/20 bg-violet-400/10" : "mr-8 border-cyan/15 bg-cyan/5"}`}>
      <p className="mb-1 text-xs font-medium uppercase tracking-[0.16em] text-slate-500">{message.role === "user" ? "You" : "ProfIno"}</p>
      <p className="whitespace-pre-wrap text-sm leading-7 text-slate-200">{message.content}</p>
      {message.failed && <p className="mt-2 text-xs text-rose-200">Not delivered</p>}
      {message.citations && message.citations.length > 0 && (
        <div className="mt-4 border-t border-white/10 pt-3">
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-cyan-200">Sources</p>
          <ul className="mt-2 space-y-2">
            {message.citations.map((citation, index) => <Citation key={citation.citation_id} citation={citation} index={index} />)}
          </ul>
        </div>
      )}
    </article>
  );
}

function Citation({ citation, index }: { citation: RagCitation; index: number }) {
  return (
    <li className="rounded-lg bg-black/20 px-3 py-2 text-xs text-slate-400">
      <span className="font-medium text-cyan-100">[{index + 1}]</span>{" "}
      <span>Document {citation.document_id.slice(0, 8)} · {citation.source_format}</span>
      {citation.page_number ? <span> · page {citation.page_number}</span> : null}
      {citation.section ? <span> · {citation.section}</span> : null}
      <span className="ml-2 text-slate-500">relevance {Math.round(citation.final_score * 100)}%</span>
    </li>
  );
}
