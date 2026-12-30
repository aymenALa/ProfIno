"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { bootstrapAnonymousSession, type SessionState } from "../lib/session-client";
import { sendRagTurn, safeRagErrorMessage, type RagCitation } from "../lib/rag-client";
import { getRuntimeCapabilities, type RuntimeCapability, type RuntimeName } from "../lib/runtime-client";
import { mapCitationToGraphFocus, type AssistantGraphState, type GraphDocumentRecord, type GraphFocusTarget } from "../lib/knowledge-graph";
import { createBrowserVoiceInputAdapter, type VoiceInputErrorCode, type VoiceInputState } from "../lib/voice-input";
import { createBrowserVoiceOutputAdapter, type VoiceOutputState } from "../lib/voice-output";
import { DEFAULT_VOICE_PREFERENCES, loadVoicePreferences, normalizeVoicePreferences, saveVoicePreferences, type VoicePreferences } from "../lib/voice-preferences";
import {
  getConversation,
  deleteConversation,
  isUnavailableConversationError,
  listConversations,
  renameConversation,
  safeConversationDeleteErrorMessage,
  safeConversationRenameErrorMessage,
  safeConversationErrorMessage,
  conversationMatchesSearch,
  type ConversationListItem,
  type ConversationMessage,
} from "../lib/conversation-client";
import type { DocumentLibraryItem } from "../lib/document-client";

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: RagCitation[];
  failed?: boolean;
};

type AssistantStatus = "idle" | "sending" | "focusing" | "answering" | "error";

type ChatWorkspaceProps = {
  documents: DocumentLibraryItem[];
  selectedDocumentIds: string[];
  onSelectionChange: (documentIds: string[]) => void;
  onSessionStatusChange?: (state: SessionState | { status: "loading" }) => void;
  onGraphFocusChange?: (target: GraphFocusTarget | null) => void;
  onAssistantStateChange?: (state: AssistantGraphState) => void;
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

function restoredCitations(metadata: Record<string, unknown>): RagCitation[] | undefined {
  const values = metadata.citations;
  if (!Array.isArray(values)) return undefined;
  const citations = values.flatMap((value) => {
    if (!value || typeof value !== "object") return [];
    const item = value as Record<string, unknown>;
    if (
      typeof item.citation_id !== "string" || !/^c-[0-9a-f]{16}$/i.test(item.citation_id) ||
      typeof item.ordinal !== "number" || !Number.isInteger(item.ordinal) || item.ordinal < 0 ||
      typeof item.source_format !== "string" || item.source_format.length === 0 || item.source_format.length > 32 ||
      typeof item.final_score !== "number" || item.final_score < 0 || item.final_score > 1
    ) return [];
    const pageNumber = item.page_number;
    const section = item.section;
    const filename = item.document_filename;
    return [{
      citation_id: item.citation_id,
      document_id: "",
      chunk_id: "",
      ordinal: item.ordinal,
      source_format: item.source_format,
      document_filename: typeof filename === "string" && filename.length > 0 && filename.length <= 255 ? filename : null,
      final_score: item.final_score,
      content_sha256: "",
      start_offset: 0,
      end_offset: 0,
      page_number: typeof pageNumber === "number" && Number.isInteger(pageNumber) && pageNumber > 0 ? pageNumber : null,
      section: typeof section === "string" && section.length <= 512 ? section : null,
    }];
  });
  return citations.length > 0 ? citations : undefined;
}

function restoredChatMessage(message: ConversationMessage): ChatMessage {
  return {
    id: message.id,
    role: message.role as "user" | "assistant",
    content: message.content,
    citations: message.role === "assistant" ? restoredCitations(message.metadata) : undefined,
  };
}

function firstGraphFocusTarget(citations: RagCitation[], documents: readonly GraphDocumentRecord[]): GraphFocusTarget | null {
  return citations.map((citation) => mapCitationToGraphFocus(citation, documents)).find((target): target is GraphFocusTarget => target !== null) ?? null;
}

function focusTargetFromHistory(messages: ConversationMessage[], documents: readonly GraphDocumentRecord[]): GraphFocusTarget | null {
  for (const message of messages) {
    if (message.role !== "assistant") continue;
    const target = firstGraphFocusTarget(restoredCitations(message.metadata) ?? [], documents);
    if (target) return target;
  }
  return null;
}

function safeVoiceErrorMessage(code: VoiceInputErrorCode): string {
  switch (code) {
    case "unsupported": return "Voice input is not supported in this browser.";
    case "permission-denied": return "Microphone permission was denied. You can continue with typed input.";
    case "no-speech": return "No speech was detected. Please try again or type your question.";
    case "timeout": return "Voice input timed out. Please try again or type your question.";
    case "cancelled": return "Voice input cancelled.";
    default: return "Voice input could not be completed. Please try again or type your question.";
  }
}

function graphStateForVoiceInput(state: VoiceInputState): AssistantGraphState {
  if (state === "listening" || state === "requesting-permission") return "listening";
  if (state === "transcribing") return "transcribing";
  if (state === "error") return "error";
  return "idle";
}

function graphStateForVoiceOutput(state: VoiceOutputState): AssistantGraphState {
  if (state === "speaking") return "speaking";
  if (state === "paused") return "paused";
  if (state === "error") return "error";
  return "idle";
}

export function ChatWorkspace({ documents, selectedDocumentIds, onSelectionChange, onSessionStatusChange, onGraphFocusChange, onAssistantStateChange }: ChatWorkspaceProps) {
  const [session, setSession] = useState<SessionState | { status: "loading" }>({ status: "loading" });
  const [conversationId, setConversationId] = useState<string | undefined>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [query, setQuery] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failedQuery, setFailedQuery] = useState<string | null>(null);
  const [restoringConversation, setRestoringConversation] = useState(false);
  const [restoreAttempt, setRestoreAttempt] = useState(0);
  const [conversationList, setConversationList] = useState<ConversationListItem[]>([]);
  const [loadingConversationList, setLoadingConversationList] = useState(false);
  const [conversationListError, setConversationListError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingConversationId, setDeletingConversationId] = useState<string | null>(null);
  const [editingConversationId, setEditingConversationId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [renamingConversationId, setRenamingConversationId] = useState<string | null>(null);
  const [conversationSearch, setConversationSearch] = useState("");
  const [voiceState, setVoiceState] = useState<VoiceInputState>("unavailable");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [runtimeCapabilities, setRuntimeCapabilities] = useState<RuntimeCapability[]>([]);
  const [runtimeName, setRuntimeName] = useState<RuntimeName>("native");
  const [runtimeCapabilitiesError, setRuntimeCapabilitiesError] = useState<string | null>(null);
  const [assistantStatus, setAssistantStatus] = useState<AssistantStatus>("idle");
  const [voiceOutputState, setVoiceOutputState] = useState<VoiceOutputState>("unavailable");
  const [activeDrawer, setActiveDrawer] = useState<"none" | "history" | "sources">("none");
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const [voicePreferences, setVoicePreferences] = useState<VoicePreferences>(DEFAULT_VOICE_PREFERENCES);
  const [availableVoices, setAvailableVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [browserReady, setBrowserReady] = useState(false);
  const restoredConversationRef = useRef<string | null>(null);
  const voiceAdapter = useMemo(() => createBrowserVoiceInputAdapter(15000, browserReady), [browserReady]);
  const voiceOutputAdapter = useMemo(() => createBrowserVoiceOutputAdapter(browserReady), [browserReady]);

  useEffect(() => {
    setBrowserReady(true);
  }, []);

  const updateVoicePreferences = (next: VoicePreferences) => {
    const normalized = normalizeVoicePreferences(next);
    setVoicePreferences(normalized);
    saveVoicePreferences(normalized);
  };

  const updateAssistantStatus = (status: AssistantStatus) => {
    setAssistantStatus(status);
    onAssistantStateChange?.(status === "sending" ? "thinking" : status);
  };

  const stopVoiceOutput = useCallback(() => {
    voiceOutputAdapter.stop();
    setSpeakingMessageId(null);
    setVoiceOutputState(voiceOutputAdapter.supported ? "stopped" : "unavailable");
    onAssistantStateChange?.("idle");
  }, [voiceOutputAdapter]);

  const speakAnswer = useCallback((message: ChatMessage) => {
    if (message.role !== "assistant" || !voiceOutputAdapter.supported) return;
    stopVoiceOutput();
    const started = voiceOutputAdapter.speak(message.content, {
      onStateChange: (state) => {
        setVoiceOutputState(state);
        onAssistantStateChange?.(graphStateForVoiceOutput(state));
        if (state === "idle" || state === "stopped" || state === "error") setSpeakingMessageId(null);
      },
      onError: () => setSpeakingMessageId(null),
    }, voicePreferences);
    if (started) setSpeakingMessageId(message.id);
  }, [onAssistantStateChange, stopVoiceOutput, voiceOutputAdapter, voicePreferences]);

  const filteredConversationList = useMemo(
    () => conversationList.filter((conversation) => (
      conversation.id === conversationId || conversationMatchesSearch(conversation, conversationSearch)
    )),
    [conversationId, conversationList, conversationSearch],
  );

  const loadSession = useCallback((force = false) => {
    setSession({ status: "loading" });
    void bootstrapAnonymousSession(force).then(setSession);
  }, []);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  useEffect(() => {
    const reloadAfterAuth = () => loadSession(true);
    window.addEventListener("profino:auth-session-changed", reloadAfterAuth);
    return () => window.removeEventListener("profino:auth-session-changed", reloadAfterAuth);
  }, [loadSession]);

  useEffect(() => {
    onSessionStatusChange?.(session);
  }, [onSessionStatusChange, session]);

  useEffect(() => {
    setVoiceState(voiceAdapter.supported ? "idle" : "unavailable");
    return () => voiceAdapter.cancel();
  }, [voiceAdapter]);

  useEffect(() => {
    setVoiceOutputState(voiceOutputAdapter.supported ? "idle" : "unavailable");
    return () => voiceOutputAdapter.stop();
  }, [voiceOutputAdapter]);

  useEffect(() => {
    setVoicePreferences(loadVoicePreferences());
    if (!voiceOutputAdapter.supported) return;
    const refreshVoices = () => {
      const voices = voiceOutputAdapter.getVoices();
      setAvailableVoices(voices);
      setVoicePreferences((current) => {
        if (!current.voiceName || voices.some((voice) => voice.name === current.voiceName)) return current;
        const fallback = { ...current, voiceName: null };
        saveVoicePreferences(fallback);
        return fallback;
      });
    };
    refreshVoices();
    window.speechSynthesis.addEventListener("voiceschanged", refreshVoices);
    return () => window.speechSynthesis.removeEventListener("voiceschanged", refreshVoices);
  }, [voiceOutputAdapter]);

  useEffect(() => {
    let cancelled = false;
    void getRuntimeCapabilities()
      .then((response) => {
        if (cancelled) return;
        setRuntimeCapabilities(response.runtimes);
        const native = response.runtimes.find((runtime) => runtime.name === "native");
        const selected = response.runtimes.find((runtime) => runtime.default && runtime.available) ?? native;
        setRuntimeName(selected?.available ? selected.name : "native");
        setRuntimeCapabilitiesError(null);
      })
      .catch(() => {
        if (!cancelled) {
          setRuntimeCapabilities([]);
          setRuntimeName("native");
          setRuntimeCapabilitiesError("Runtime availability could not be loaded. ProfIno Native remains selected.");
        }
      });
    return () => { cancelled = true; };
  }, []);

  const refreshConversationList = useCallback(async () => {
    setLoadingConversationList(true);
    setConversationListError(null);
    try {
      const response = await listConversations();
      setConversationList(response.conversations);
    } catch (requestError) {
      setConversationListError(safeConversationErrorMessage(requestError));
    } finally {
      setLoadingConversationList(false);
    }
  }, []);

  useEffect(() => {
    if (session.status === "active") void refreshConversationList();
  }, [refreshConversationList, session.status]);

  useEffect(() => {
    const handlePrivacyDeletion = () => {
      clearStoredConversationId();
      restoredConversationRef.current = null;
      setConversationId(undefined);
      setMessages([]);
      onSelectionChange([]);
      onGraphFocusChange?.(null);
      stopVoiceOutput();
    };
    window.addEventListener("profino:privacy-data-deleted", handlePrivacyDeletion);
    return () => window.removeEventListener("profino:privacy-data-deleted", handlePrivacyDeletion);
  }, [onGraphFocusChange, onSelectionChange, stopVoiceOutput]);

  useEffect(() => {
    if (session.status !== "active" || typeof window === "undefined") return;
    const storedConversationId = readStoredConversationId();
    if (!storedConversationId || !UUID_PATTERN.test(storedConversationId)) {
      if (storedConversationId) clearStoredConversationId();
      return;
    }
    if (restoredConversationRef.current === storedConversationId) return;
    restoredConversationRef.current = storedConversationId;
    stopVoiceOutput();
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
          .map(restoredChatMessage),
        );
        onGraphFocusChange?.(focusTargetFromHistory(history.messages, documents));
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
          onGraphFocusChange?.(null);
          return;
        }
        restoredConversationRef.current = null;
        setError(safeConversationErrorMessage(requestError));
      });

    return () => {
      cancelled = true;
    };
  }, [documents, onGraphFocusChange, onSelectionChange, restoreAttempt, selectedDocumentIds, session.status, stopVoiceOutput]);

  const sessionLabel = useMemo(() => {
    if (session.status === "active") {
      return session.session.is_anonymous === false ? "Permanent session active" : "Anonymous session active";
    }
    if (session.status === "loading") return "Preparing private session…";
    if (session.status === "provider-unavailable") return "Session provider unavailable";
    return "Session needs attention";
  }, [session]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await send(query, true);
  };

  const startVoiceInput = () => {
    if (!voiceAdapter.supported) {
      setVoiceState("unavailable");
      setVoiceError(safeVoiceErrorMessage("unsupported"));
      return;
    }
    if (voiceState === "listening" || voiceState === "requesting-permission" || voiceState === "transcribing") {
      voiceAdapter.stop();
      return;
    }
    setVoiceError(null);
    voiceAdapter.start({
      onStateChange: (state) => {
        setVoiceState(state);
        onAssistantStateChange?.(graphStateForVoiceInput(state));
      },
      onTranscript: (transcript) => setQuery(transcript.slice(0, 4000)),
      onError: ({ code }) => {
        setVoiceError(safeVoiceErrorMessage(code));
        onAssistantStateChange?.("error");
      },
    });
  };

  const cancelVoiceInput = () => {
    voiceAdapter.cancel();
    setVoiceState(voiceAdapter.supported ? "idle" : "unavailable");
    setVoiceError(null);
  };

  const send = async (value: string, addUserMessage: boolean) => {
    const normalized = value.trim();
    if (!normalized || sending || session.status !== "active") return;

    stopVoiceOutput();
    stopVoiceOutput();
    setSending(true);
    updateAssistantStatus("sending");
    setError(null);
    setFailedQuery(null);
    if (voiceState !== "idle" && voiceState !== "unavailable") {
      voiceAdapter.cancel();
      setVoiceState(voiceAdapter.supported ? "idle" : "unavailable");
    }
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
        runtime: runtimeName === "educational_tree" ? "native" : runtimeName,
        ...(runtimeName === "educational_tree" ? { rag_mode: "educational_tree" as const } : {}),
      });
      setConversationId(response.conversation_id);
      restoredConversationRef.current = response.conversation_id;
      if (typeof window !== "undefined") {
        storeConversationId(response.conversation_id);
      }
      void refreshConversationList();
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
      updateAssistantStatus(response.answer.citations.length > 0 ? "focusing" : "answering");
      onGraphFocusChange?.(firstGraphFocusTarget(response.answer.citations, documents));
      updateAssistantStatus("answering");
    } catch (requestError) {
      updateAssistantStatus("error");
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
    cancelVoiceInput();
    stopVoiceOutput();
    setConversationId(undefined);
    if (typeof window !== "undefined") {
      clearStoredConversationId();
      restoredConversationRef.current = null;
    }
    setMessages([]);
    setQuery("");
    setError(null);
    setFailedQuery(null);
    setRuntimeName("native");
    updateAssistantStatus("idle");
    onSelectionChange([]);
    onGraphFocusChange?.(null);
  };

  const openConversation = async (id: string) => {
    if (sending || restoringConversation) return;
    stopVoiceOutput();
    setRestoringConversation(true);
    setError(null);
    try {
      const history = await getConversation(id);
      setConversationId(history.conversation.id);
      restoredConversationRef.current = history.conversation.id;
      storeConversationId(history.conversation.id);
      setMessages(
        history.messages
          .filter((message): message is typeof message & { role: "user" | "assistant" } => message.role === "user" || message.role === "assistant")
          .map(restoredChatMessage),
      );
      onGraphFocusChange?.(focusTargetFromHistory(history.messages, documents));
      const validSelection = selectedDocumentIds.filter((selectedId) =>
        documents.some((document) => document.id === selectedId && document.status === "ready"),
      );
      if (validSelection.length !== selectedDocumentIds.length) onSelectionChange(validSelection);
    } catch (requestError) {
      if (isUnavailableConversationError(requestError)) {
        clearStoredConversationId();
        restoredConversationRef.current = null;
        setConversationId(undefined);
        setMessages([]);
        onGraphFocusChange?.(null);
        setConversationList((current) => current.filter((conversation) => conversation.id !== id));
      }
      setError(safeConversationErrorMessage(requestError));
    } finally {
      setRestoringConversation(false);
    }
  };

  const removeConversation = async (id: string) => {
    if (sending || restoringConversation || deletingConversationId) return;
    if (confirmDeleteId !== id) {
      setConfirmDeleteId(id);
      return;
    }

    setDeletingConversationId(id);
    stopVoiceOutput();
    setConversationListError(null);
    try {
      await deleteConversation(id);
      setConversationList((current) => current.filter((conversation) => conversation.id !== id));
      setConfirmDeleteId(null);
      if (conversationId === id) {
        setConversationId(undefined);
        restoredConversationRef.current = null;
        clearStoredConversationId();
        setMessages([]);
        setQuery("");
        setError(null);
        setFailedQuery(null);
        onSelectionChange([]);
        onGraphFocusChange?.(null);
      }
    } catch (requestError) {
      if (isUnavailableConversationError(requestError)) {
        setConversationList((current) => current.filter((conversation) => conversation.id !== id));
        setConfirmDeleteId(null);
        if (conversationId === id) {
          setConversationId(undefined);
          restoredConversationRef.current = null;
          clearStoredConversationId();
          setMessages([]);
          setQuery("");
          setError(null);
          setFailedQuery(null);
          onSelectionChange([]);
          onGraphFocusChange?.(null);
        }
      } else {
        setConversationListError(safeConversationDeleteErrorMessage(requestError));
      }
    } finally {
      setDeletingConversationId(null);
    }
  };

  const saveConversationTitle = async (id: string) => {
    if (renamingConversationId) return;
    setRenamingConversationId(id);
    setConversationListError(null);
    try {
      const updated = await renameConversation(id, editingTitle);
      setConversationList((current) => current.map((conversation) => (
        conversation.id === id ? { ...conversation, title: updated.title || "New conversation", updated_at: updated.updated_at } : conversation
      )));
      setEditingConversationId(null);
      setEditingTitle("");
    } catch (requestError) {
      if (isUnavailableConversationError(requestError)) {
        setConversationList((current) => current.filter((conversation) => conversation.id !== id));
        setEditingConversationId(null);
        setEditingTitle("");
        if (conversationId === id) {
          setConversationId(undefined);
          restoredConversationRef.current = null;
          clearStoredConversationId();
          setMessages([]);
          setQuery("");
          setError(null);
          setFailedQuery(null);
          onSelectionChange([]);
          onGraphFocusChange?.(null);
        }
      } else {
        setConversationListError(safeConversationRenameErrorMessage(requestError));
      }
    } finally {
      setRenamingConversationId(null);
    }
  };

  return (
    <section id="research-workspace" className="mt-0 flex h-full min-h-0 min-w-0 flex-col scroll-mt-6" aria-label="ProfIno chat workspace">
      <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-2xl border border-[var(--border-hairline)] bg-[var(--bg-void)]/55">
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] bg-white/[0.02] px-3.5 py-2.5 sm:px-4">
          <div className="flex min-w-0 items-center gap-2">
            <h2 className="truncate text-sm font-semibold tracking-tight text-white">Ask ProfIno</h2>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] bg-white/[0.03] px-2 py-0.5 text-[10px] text-[var(--text-secondary)]`}
              title={sessionLabel}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${session.status === "active" ? "bg-emerald-300" : "bg-amber-300"}`} aria-hidden="true" />
              <span className="sr-only">{sessionLabel}</span>
              <span aria-hidden="true">{session.status === "active" ? "Ready" : session.status === "loading" ? "Loading" : "Retry"}</span>
            </span>
            {session.status !== "active" && session.status !== "loading" && (
              <button type="button" onClick={() => loadSession(true)} className="rounded-md border border-cyan/30 px-2 py-0.5 text-[10px] text-cyan-100 hover:bg-cyan/10">
                Retry
              </button>
            )}
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setActiveDrawer((current) => (current === "history" ? "none" : "history"))}
              aria-expanded={activeDrawer === "history"}
              aria-controls="conversation-history"
              className={`rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${activeDrawer === "history" ? "border-[var(--border-strong)] bg-[rgba(139,92,246,0.2)] text-white" : "border-[var(--border-hairline)] text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-white"}`}
            >
              History{conversationList.length > 0 ? ` (${conversationList.length})` : ""}
            </button>
            <button
              type="button"
              onClick={() => setActiveDrawer((current) => (current === "sources" ? "none" : "sources"))}
              aria-expanded={activeDrawer === "sources"}
              aria-controls="assistant-sources-drawer"
              className={`rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${activeDrawer === "sources" ? "border-[var(--border-strong)] bg-[rgba(139,92,246,0.2)] text-white" : "border-[var(--border-hairline)] text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-white"}`}
            >
              Sources{selectedDocumentIds.length > 0 ? ` (${selectedDocumentIds.length})` : ""}
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveDrawer("none");
                startNewConversation();
              }}
              disabled={sending || restoringConversation}
              className="rounded-lg border border-cyan/25 bg-cyan/[0.04] px-2.5 py-1.5 text-[11px] font-medium text-cyan-100 transition hover:border-cyan/60 hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-40"
            >
              New
            </button>
          </div>
        </header>

        {/* Collapsible Conversation History Drawer */}
        {activeDrawer === "history" && (
          <div id="conversation-history" className="max-h-[42%] shrink-0 overflow-y-auto border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]/95 p-3" aria-label="Conversation history">
            <div className="flex items-center gap-2">
              <label htmlFor="conversation-history-search" className="sr-only">Search conversation history</label>
              <input
                id="conversation-history-search"
                type="search"
                value={conversationSearch}
                onChange={(event) => setConversationSearch(event.target.value)}
                placeholder="Search conversations"
                maxLength={120}
                className="min-w-0 flex-1 rounded-md border border-[var(--border-hairline)] bg-[var(--bg-void)] px-2.5 py-1.5 text-xs text-white outline-none transition placeholder:text-[var(--text-muted)] focus:border-[var(--accent-lilac)]"
              />
              {conversationSearch && (
                <button type="button" onClick={() => setConversationSearch("")} className="rounded px-2 py-1 text-xs text-[var(--text-secondary)] hover:bg-white/10" aria-label="Clear conversation search">
                  Clear
                </button>
              )}
              <button type="button" onClick={() => setActiveDrawer("none")} className="rounded px-2 py-1 text-xs text-[var(--text-muted)] hover:bg-white/10" aria-label="Close conversation history">
                Close
              </button>
            </div>
            {loadingConversationList && <p className="mt-2.5 text-xs text-cyan-200" role="status">Loading conversations…</p>}
            {conversationListError && <p className="mt-2.5 text-xs text-rose-200" role="alert">{conversationListError}</p>}
            {!loadingConversationList && !conversationListError && conversationList.length === 0 && (
              <p className="mt-2.5 text-xs text-[var(--text-muted)]">No previous conversations yet.</p>
            )}
            {!loadingConversationList && !conversationListError && conversationList.length > 0 && filteredConversationList.length === 0 && (
              <p className="mt-2.5 text-xs text-[var(--text-muted)]" role="status">No conversations match your search.</p>
            )}
            <div className="mt-2.5 space-y-1.5">
              {filteredConversationList.map((conversation) => (
                <div key={conversation.id} className={`rounded-lg border p-2 ${conversation.id === conversationId ? "border-cyan/50 bg-cyan/10" : "border-[var(--border-hairline)]"}`}>
                  <div className="flex items-start gap-2">
                    {editingConversationId === conversation.id ? (
                      <form className="flex min-w-0 flex-1 items-center gap-1.5" onSubmit={(event) => { event.preventDefault(); void saveConversationTitle(conversation.id); }}>
                        <label htmlFor={`conversation-title-${conversation.id}`} className="sr-only">Conversation title</label>
                        <input
                          id={`conversation-title-${conversation.id}`}
                          value={editingTitle}
                          onChange={(event) => setEditingTitle(event.target.value)}
                          maxLength={80}
                          autoFocus
                          disabled={renamingConversationId === conversation.id}
                          className="min-w-0 flex-1 rounded border border-cyan/40 bg-[var(--bg-void)] px-2 py-1 text-xs text-white outline-none"
                        />
                        <button type="submit" disabled={renamingConversationId === conversation.id} className="rounded px-2 py-1 text-xs text-cyan-100 hover:bg-cyan/10 disabled:opacity-50">{renamingConversationId === conversation.id ? "Saving…" : "Save"}</button>
                        <button type="button" onClick={() => { setEditingConversationId(null); setEditingTitle(""); }} disabled={renamingConversationId === conversation.id} className="rounded px-2 py-1 text-xs text-slate-300 hover:bg-white/10 disabled:opacity-50">Cancel</button>
                      </form>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          void openConversation(conversation.id);
                          setActiveDrawer("none");
                        }}
                        disabled={sending || restoringConversation || deletingConversationId !== null || renamingConversationId !== null}
                        aria-current={conversation.id === conversationId ? "true" : undefined}
                        className="min-w-0 flex-1 rounded px-1 py-0.5 text-left text-xs text-[var(--text-secondary)] transition hover:bg-white/5 hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <span className="block truncate font-medium">{conversation.title}</span>
                        <span className="mt-0.5 block text-[10px] text-[var(--text-muted)]">{conversation.status} · {new Date(conversation.updated_at).toLocaleString()}</span>
                      </button>
                    )}
                    {editingConversationId !== conversation.id && (
                      <button
                        type="button"
                        onClick={() => { setEditingConversationId(conversation.id); setEditingTitle(conversation.title); setConversationListError(null); }}
                        disabled={sending || restoringConversation || deletingConversationId !== null || renamingConversationId !== null}
                        aria-label={`Rename ${conversation.title}`}
                        className="rounded px-1.5 py-1 text-[11px] text-cyan-200 transition hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        Rename
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void removeConversation(conversation.id)}
                      disabled={sending || restoringConversation || deletingConversationId !== null || renamingConversationId !== null}
                      aria-label={confirmDeleteId === conversation.id ? `Confirm deletion of ${conversation.title}` : `Delete ${conversation.title}`}
                      className="rounded px-1.5 py-1 text-[11px] text-rose-200 transition hover:bg-rose-400/10 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {deletingConversationId === conversation.id ? "Deleting…" : confirmDeleteId === conversation.id ? "Confirm" : "Delete"}
                    </button>
                  </div>
                  {confirmDeleteId === conversation.id && deletingConversationId !== conversation.id && (
                    <div className="mt-2 rounded border border-rose-300/20 bg-rose-400/10 px-2 py-2 text-xs text-rose-100" role="alertdialog" aria-label={`Confirm deletion of ${conversation.title}`}>
                      <p>Delete this conversation and its messages?</p>
                      <button type="button" onClick={() => setConfirmDeleteId(null)} className="mt-1.5 rounded border border-white/20 px-2 py-1 text-slate-200 hover:bg-white/10">Cancel</button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Collapsible Sources Drawer */}
        {activeDrawer === "sources" && (
          <div id="assistant-sources-drawer" className="max-h-[38%] shrink-0 overflow-y-auto border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]/95 p-3 text-xs text-[var(--text-secondary)]" aria-label="Ready documents for retrieval">
            <div className="flex items-center justify-between gap-2">
              <p className="font-medium text-white">Scoped sources ({selectedDocumentIds.length})</p>
              <button type="button" onClick={() => setActiveDrawer("none")} className="rounded px-2 py-1 text-xs text-[var(--text-muted)] hover:bg-white/10" aria-label="Close sources drawer">
                Close
              </button>
            </div>
            <div className="mt-2 space-y-1.5">
              {documents.filter((document) => document.status === "ready").length === 0 ? (
                <p className="text-[var(--text-muted)]">No ready sources available yet. Upload and index documents in Library.</p>
              ) : (
                documents.filter((document) => document.status === "ready").map((document) => (
                  <button
                    key={document.id}
                    type="button"
                    aria-pressed={selectedDocumentIds.includes(document.id)}
                    onClick={() => onSelectionChange(selectedDocumentIds.includes(document.id) ? selectedDocumentIds.filter((id) => id !== document.id) : [...selectedDocumentIds, document.id])}
                    className={`flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left text-xs transition ${selectedDocumentIds.includes(document.id) ? "border-cyan/45 bg-cyan/10 text-white" : "border-[var(--border-hairline)] text-[var(--text-secondary)] hover:border-[var(--border-strong)]"}`}
                  >
                    <span className="truncate">{document.original_filename}</span>
                    <span className="shrink-0 text-[11px] text-cyan-200">{selectedDocumentIds.includes(document.id) ? "Selected" : "Select"}</span>
                  </button>
                ))
              )}
            </div>
          </div>
        )}

        <div className="min-h-[240px] flex-1 space-y-3 overflow-y-auto px-3.5 py-4 sm:px-4" aria-live="polite">
          {messages.length === 0 ? (
            <div className="flex min-h-[300px] items-center justify-center text-center">
              <div className="max-w-sm rounded-2xl border border-white/[0.06] bg-white/[0.02] px-6 py-8">
                <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl border border-cyan/20 bg-cyan/10 text-cyan-200">✦</div>
                <p className="mt-4 text-base font-medium text-slate-200">Start with a research question</p>
                <p className="mt-2 text-sm leading-6 text-slate-400">ProfIno will use the available indexed context and show safe source references when they exist.</p>
              </div>
            </div>
          ) : (
            messages.map((message) => (
              <MessageCard
                key={message.id}
                message={message}
                voiceOutputState={message.id === speakingMessageId ? voiceOutputState : "idle"}
                onSpeak={message.role === "assistant" ? () => speakAnswer(message) : undefined}
                onPause={message.id === speakingMessageId ? () => voiceOutputAdapter.pause() : undefined}
                onResume={message.id === speakingMessageId ? () => voiceOutputAdapter.resume() : undefined}
                onStop={message.id === speakingMessageId ? stopVoiceOutput : undefined}
                voiceOutputSupported={voiceOutputAdapter.supported}
                voiceOutputEnabled={voicePreferences.enabled}
              />
            ))
          )}
          {restoringConversation && <p className="text-sm text-cyan-200" role="status">Restoring your conversation…</p>}
          {sending && <p className="text-sm text-cyan-200" role="status">ProfIno is thinking…</p>}
          <p id="profino-assistant-status" className="sr-only" role="status" aria-live="polite">
            {assistantStatus === "sending" && "Sending your question."}
            {assistantStatus === "focusing" && "Focusing on supporting sources."}
            {assistantStatus === "answering" && "Answer ready."}
            {assistantStatus === "error" && "The request failed safely."}
          </p>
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

        <form onSubmit={submit} className="shrink-0 border-t border-[var(--border-hairline)] bg-white/[0.015] p-3 sm:p-4">
          <details className="mb-3 rounded-lg border border-white/10 bg-slate-950/40 px-3 py-2">
            <summary className="cursor-pointer text-xs font-medium text-slate-300 outline-none focus-visible:text-cyan-100">Voice playback settings</summary>
            <div className="mt-3 grid gap-3 text-xs text-slate-400 sm:grid-cols-2" aria-label="Voice playback settings">
              <label className="flex items-center gap-2 sm:col-span-2">
                <input
                  type="checkbox"
                  checked={voicePreferences.enabled}
                  onChange={(event) => updateVoicePreferences({ ...voicePreferences, enabled: event.target.checked })}
                  disabled={!voiceOutputAdapter.supported}
                />
                <span>Enable optional speech playback</span>
              </label>
              <label className="grid gap-1">
                <span>Browser voice</span>
                <select
                  value={voicePreferences.voiceName ?? ""}
                  onChange={(event) => updateVoicePreferences({ ...voicePreferences, voiceName: event.target.value || null })}
                  disabled={!voiceOutputAdapter.supported || availableVoices.length === 0}
                  className="rounded border border-white/10 bg-slate-950 px-2 py-1.5 text-slate-200 disabled:opacity-50"
                >
                  <option value="">Browser default</option>
                  {availableVoices.map((voice) => <option key={`${voice.name}-${voice.lang}`} value={voice.name}>{voice.name} ({voice.lang})</option>)}
                </select>
                {voiceOutputAdapter.supported && availableVoices.length === 0 && <span role="status">Waiting for browser voices…</span>}
              </label>
              <label className="grid gap-1">Rate <input type="range" min="0.5" max="2" step="0.1" value={voicePreferences.rate} onChange={(event) => updateVoicePreferences({ ...voicePreferences, rate: Number(event.target.value) })} disabled={!voiceOutputAdapter.supported} aria-label="Speech rate" /></label>
              <label className="grid gap-1">Pitch <input type="range" min="0" max="2" step="0.1" value={voicePreferences.pitch} onChange={(event) => updateVoicePreferences({ ...voicePreferences, pitch: Number(event.target.value) })} disabled={!voiceOutputAdapter.supported} aria-label="Speech pitch" /></label>
              <label className="grid gap-1">Volume <input type="range" min="0" max="1" step="0.1" value={voicePreferences.volume} onChange={(event) => updateVoicePreferences({ ...voicePreferences, volume: Number(event.target.value) })} disabled={!voiceOutputAdapter.supported} aria-label="Speech volume" /></label>
              <span className="sm:col-span-2" role="status" aria-live="polite">{!voiceOutputAdapter.supported ? "Speech synthesis is unavailable in this browser." : voicePreferences.enabled ? "Speech starts only when you choose Speak answer." : "Speech playback is disabled."}</span>
            </div>
          </details>
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <label htmlFor="profino-runtime" className="text-xs font-medium uppercase tracking-[0.16em] text-slate-400">Runtime</label>
            <select
              id="profino-runtime"
              value={runtimeName}
              onChange={(event) => setRuntimeName(event.target.value as RuntimeName)}
              disabled={sending || restoringConversation}
              aria-describedby="profino-runtime-status"
              className="rounded-lg border border-white/10 bg-slate-950/80 px-3 py-2 text-xs text-slate-100 outline-none transition focus:border-cyan/60 focus:ring-2 focus:ring-cyan/20 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <option value="native">ProfIno Native</option>
              {(() => {
                const educational = runtimeCapabilities.find((runtime) => runtime.name === "educational_tree");
                const anything = runtimeCapabilities.find((runtime) => runtime.name === "anythingllm");
                return (
                  <>
                    <option value="educational_tree" disabled={!educational?.available}>
                      Educational Professor{educational?.available ? "" : " — unavailable"}
                    </option>
                    <option value="anythingllm" disabled={!anything?.available}>
                      AnythingLLM{anything?.available ? "" : " — unavailable"}
                    </option>
                  </>
                );
              })()}
              <option value="hybrid" disabled>Hybrid — not available yet</option>
            </select>
            <span id="profino-runtime-status" className="text-xs text-slate-500" role="status" aria-live="polite">
              {runtimeCapabilitiesError ?? (runtimeName === "native" ? "Available" : "Selected runtime")}
            </span>
          </div>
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
            <button type="button" onClick={startVoiceInput} disabled={sending || session.status !== "active" || voiceState === "unavailable"} aria-label={voiceState === "listening" || voiceState === "requesting-permission" || voiceState === "transcribing" ? "Stop voice input" : "Start voice input"} className={`rounded-xl border px-3 py-3 text-sm transition disabled:cursor-not-allowed disabled:opacity-40 ${voiceState === "listening" || voiceState === "transcribing" ? "border-rose-300/40 bg-rose-400/10 text-rose-100" : "border-cyan/30 text-cyan-100 hover:bg-cyan/10"}`}>
              {voiceState === "listening" || voiceState === "requesting-permission" || voiceState === "transcribing" ? "Stop" : "Voice"}
            </button>
            {(voiceState === "listening" || voiceState === "requesting-permission" || voiceState === "transcribing") && <button type="button" onClick={cancelVoiceInput} aria-label="Cancel voice input" className="rounded-xl border border-white/15 px-3 py-3 text-sm text-slate-300 hover:bg-white/10">Cancel</button>}
            <button type="submit" disabled={sending || !query.trim() || session.status !== "active"} className="rounded-xl bg-cyan px-4 py-3 text-sm font-semibold text-slate-950 transition hover:bg-cyan/80 disabled:cursor-not-allowed disabled:opacity-40">
              {sending ? "Sending…" : "Send"}
            </button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-500">
            <span>Enter to send · Shift+Enter for a new line</span>
            {voiceState !== "unavailable" && voiceState !== "idle" && <span role="status" aria-live="polite">Voice: {voiceState.replace("-", " ")}. Review the transcript before sending.</span>}
            {voiceError && <span role="alert" className="text-rose-200">{voiceError}</span>}
          </div>
        </form>
      </div>
    </section>
  );
}

function MessageCard({
  message,
  voiceOutputState,
  voiceOutputSupported,
  voiceOutputEnabled,
  onSpeak,
  onPause,
  onResume,
  onStop,
}: {
  message: ChatMessage;
  voiceOutputState: VoiceOutputState;
  voiceOutputSupported: boolean;
  voiceOutputEnabled: boolean;
  onSpeak?: () => void;
  onPause?: () => void;
  onResume?: () => void;
  onStop?: () => void;
}) {
  return (
    <article className={`rounded-xl border px-3.5 py-3 ${message.role === "user" ? "ml-4 border-violet-300/20 bg-violet-400/10" : "mr-2 border-cyan/15 bg-cyan/5"}`}>
      <p className="mb-1 text-xs font-medium uppercase tracking-[0.16em] text-slate-500">{message.role === "user" ? "You" : "ProfIno"}</p>
      <p className="whitespace-pre-wrap text-sm leading-7 text-slate-200">{message.content}</p>
      {message.role === "assistant" && (
        <div className="mt-3 flex flex-wrap items-center gap-2" aria-label="Voice answer controls">
          <button type="button" onClick={onSpeak} disabled={!voiceOutputSupported || !voiceOutputEnabled || voiceOutputState === "preparing" || voiceOutputState === "speaking" || voiceOutputState === "paused"} aria-label="Speak answer" className="rounded-md border border-cyan/30 px-2 py-1 text-xs text-cyan-100 transition hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-40">Speak answer</button>
          {voiceOutputState === "speaking" && <button type="button" onClick={onPause} aria-label="Pause answer speech" className="rounded-md border border-white/15 px-2 py-1 text-xs text-slate-200 hover:bg-white/10">Pause</button>}
          {voiceOutputState === "paused" && <button type="button" onClick={onResume} aria-label="Resume answer speech" className="rounded-md border border-white/15 px-2 py-1 text-xs text-slate-200 hover:bg-white/10">Resume</button>}
          {(voiceOutputState === "speaking" || voiceOutputState === "paused" || voiceOutputState === "preparing") && <button type="button" onClick={onStop} aria-label="Stop answer speech" className="rounded-md border border-rose-200/30 px-2 py-1 text-xs text-rose-100 hover:bg-rose-400/10">Stop</button>}
          <span className="text-xs text-slate-500" role="status" aria-live="polite">
            {voiceOutputState === "unavailable" ? "Speech unavailable" : !voiceOutputEnabled ? "Speech disabled" : voiceOutputState === "error" ? "Speech could not be started" : voiceOutputState === "speaking" ? "Speaking" : voiceOutputState === "paused" ? "Speech paused" : "Text answer is authoritative"}
          </span>
        </div>
      )}
      {message.failed && <p className="mt-2 text-xs text-rose-200">Not delivered</p>}
      {message.citations && message.citations.length > 0 && (
        <div className="mt-4 border-t border-white/10 pt-3">
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-cyan-200">Sources</p>
          <ul className="mt-2 space-y-2">
            {message.citations.map((citation, index) => <SafeCitation key={citation.citation_id} citation={citation} index={index} />)}
          </ul>
        </div>
      )}
      {message.role === "assistant" && (!message.citations || message.citations.length === 0) && (
        <p className="mt-3 border-t border-white/10 pt-3 text-xs text-slate-500" role="status">No supporting sources were found for this answer.</p>
      )}
    </article>
  );
}

function SafeCitation({ citation, index }: { citation: RagCitation; index: number }) {
  return (
    <li className="rounded-lg bg-black/20 px-3 py-2 text-xs text-slate-400">
      <details>
        <summary className="cursor-pointer list-inside rounded text-cyan-100 outline-none focus:ring-2 focus:ring-cyan/40">
          <span className="font-medium">[{index + 1}] {citation.document_filename || "Source"} - {citation.source_format}</span>
          <span className="ml-2 text-slate-500">relevance {Math.round(citation.final_score * 100)}%</span>
        </summary>
        <dl className="mt-2 grid gap-1 border-t border-white/10 pt-2 sm:grid-cols-2">
          <div><dt className="text-slate-500">Citation reference</dt><dd className="font-mono text-slate-300">{citation.citation_id}</dd></div>
          {citation.document_filename ? <div><dt className="text-slate-500">Document</dt><dd className="truncate">{citation.document_filename}</dd></div> : null}
          <div><dt className="text-slate-500">Format</dt><dd>{citation.source_format}</dd></div>
          {citation.page_number ? <div><dt className="text-slate-500">Page</dt><dd>{citation.page_number}</dd></div> : null}
          {citation.section ? <div><dt className="text-slate-500">Section</dt><dd>{citation.section}</dd></div> : null}
          <div><dt className="text-slate-500">Relevance</dt><dd>{Math.round(citation.final_score * 100)}%</dd></div>
        </dl>
      </details>
    </li>
  );
}

function LegacyCitation({ citation, index }: { citation: RagCitation; index: number }) {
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
