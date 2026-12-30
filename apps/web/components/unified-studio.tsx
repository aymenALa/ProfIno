"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";
import { ChatWorkspace } from "./chat-workspace";
import { VoiceOrb, mapAssistantStateToOrb } from "./voice-orb";
import type { DocumentLibraryItem } from "../lib/document-client";
import type { SessionState } from "../lib/session-client";
import type { AssistantGraphState, GraphFocusRequest, GraphFocusTarget } from "../lib/knowledge-graph";

const KnowledgeGraphCanvas = dynamic(
  () => import("./knowledge-graph-canvas").then((module) => module.KnowledgeGraphCanvas),
  {
    ssr: false,
    loading: () => (
      <section className="graph-surface overflow-hidden p-4 sm:p-6" aria-busy="true" aria-label="Knowledge space loading">
        <div className="flex min-h-[360px] flex-col items-center justify-center gap-3 rounded-2xl border border-[var(--border-hairline)] bg-[#090612] p-6 text-center" role="status">
          <span className="status-dot status-dot-violet" aria-hidden="true" />
          <p className="text-sm text-[var(--text-primary)]">Preparing your knowledge space…</p>
          <p className="text-xs text-[var(--text-muted)]">The assistant remains ready while the graph loads.</p>
        </div>
      </section>
    ),
  },
);

export type StudioLayoutMode = "balanced" | "graph-expanded" | "assistant-expanded";
type MobileStudioPane = "assistant" | "space";

const SPLIT_STORAGE_KEY = "profino.studio.split_ratio";
const MODE_STORAGE_KEY = "profino.studio.layout_mode";
const DEFAULT_SPLIT = 0.67;
const MIN_SPLIT = 0.5;
const MAX_SPLIT = 0.8;

function clampSplit(value: number): number {
  return Math.max(MIN_SPLIT, Math.min(MAX_SPLIT, Number(value.toFixed(3))));
}

function readStoredSplit(): number {
  if (typeof window === "undefined") return DEFAULT_SPLIT;
  try {
    const raw = window.sessionStorage.getItem(SPLIT_STORAGE_KEY);
    const parsed = raw ? Number(raw) : NaN;
    return Number.isFinite(parsed) ? clampSplit(parsed) : DEFAULT_SPLIT;
  } catch {
    return DEFAULT_SPLIT;
  }
}

function readStoredMode(): StudioLayoutMode {
  if (typeof window === "undefined") return "balanced";
  try {
    const raw = window.sessionStorage.getItem(MODE_STORAGE_KEY);
    if (raw === "balanced" || raw === "graph-expanded" || raw === "assistant-expanded") return raw;
  } catch {
    // Ignore storage unavailability
  }
  return "balanced";
}

type UnifiedStudioProps = {
  documents: DocumentLibraryItem[];
  selectedDocumentIds: string[];
  onSelectionChange: (documentIds: string[]) => void;
  documentLibraryState: "loading" | "ready" | "unavailable";
  onSessionStatusChange: (state: SessionState | { status: "loading" }) => void;
  onOpenLibrary: () => void;
};

export function UnifiedStudio({
  documents,
  selectedDocumentIds,
  onSelectionChange,
  documentLibraryState,
  onSessionStatusChange,
  onOpenLibrary,
}: UnifiedStudioProps) {
  const [layoutMode, setLayoutMode] = useState<StudioLayoutMode>("balanced");
  const [splitRatio, setSplitRatio] = useState<number>(DEFAULT_SPLIT);
  const [mobilePane, setMobilePane] = useState<MobileStudioPane>("assistant");
  const [graphFocusRequest, setGraphFocusRequest] = useState<GraphFocusRequest | null>(null);
  const [graphResetSignal, setGraphResetSignal] = useState(0);
  const [assistantState, setAssistantState] = useState<AssistantGraphState>("idle");
  const [voiceSheetOpen, setVoiceSheetOpen] = useState(false);
  const [selectedNodePrompt, setSelectedNodePrompt] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const graphPaneRef = useRef<HTMLDivElement>(null);
  const graphRequestId = useRef(0);

  useEffect(() => {
    setSplitRatio(readStoredSplit());
    setLayoutMode(readStoredMode());
  }, []);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(SPLIT_STORAGE_KEY, String(splitRatio));
    } catch {
      // Safe UI preference only
    }
  }, [splitRatio]);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(MODE_STORAGE_KEY, layoutMode);
    } catch {
      // Safe UI preference only
    }
  }, [layoutMode]);

  useEffect(() => {
    const onPrivacyDeleted = () => {
      setGraphFocusRequest(null);
      setSelectedNodePrompt(null);
      setGraphResetSignal((signal) => signal + 1);
    };
    window.addEventListener("profino:privacy-data-deleted", onPrivacyDeleted);
    return () => window.removeEventListener("profino:privacy-data-deleted", onPrivacyDeleted);
  }, []);

  // Trigger a clean resize event whenever split ratio or layout mode changes so WebGL canvas stays crisp.
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      window.dispatchEvent(new Event("resize"));
    });
    return () => cancelAnimationFrame(frame);
  }, [splitRatio, layoutMode, mobilePane]);

  const handleGraphFocusChange = useCallback((target: GraphFocusTarget | null) => {
    if (!target) {
      setGraphFocusRequest(null);
      setGraphResetSignal((signal) => signal + 1);
      return;
    }
    graphRequestId.current += 1;
    setGraphFocusRequest({ ...target, requestId: graphRequestId.current });
    // Ensure the user can actually see the highlighted node when a citation focuses the graph.
    setLayoutMode((mode) => (mode === "assistant-expanded" ? "balanced" : mode));
    setMobilePane("space");
  }, []);

  const handleAskAboutNode = useCallback((label: string) => {
    setSelectedNodePrompt(`Explain how "${label}" connects to my selected sources.`);
    setLayoutMode((mode) => (mode === "graph-expanded" ? "balanced" : mode));
    setMobilePane("assistant");
  }, []);

  const startResize = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(true);
    const move = (moveEvent: PointerEvent) => {
      const container = containerRef.current;
      if (!container) return;
      const rect = container.getBoundingClientRect();
      if (rect.width <= 0) return;
      const ratio = (moveEvent.clientX - rect.left) / rect.width;
      setSplitRatio(clampSplit(ratio));
    };
    const stop = () => {
      setDragging(false);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
  }, []);

  const handleSeparatorKeyDown = useCallback((event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setSplitRatio((ratio) => clampSplit(ratio - 0.02));
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      setSplitRatio((ratio) => clampSplit(ratio + 0.02));
    } else if (event.key === "Home") {
      event.preventDefault();
      setSplitRatio(MIN_SPLIT);
    } else if (event.key === "End") {
      event.preventDefault();
      setSplitRatio(MAX_SPLIT);
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      setSplitRatio(DEFAULT_SPLIT);
    }
  }, []);

  const graphPercent = Math.round(splitRatio * 100);
  const assistantPercent = 100 - graphPercent;

  return (
    <div className="space-y-3">
      {/* Studio Mode Bar */}
      <div className="studio-pane-bar flex flex-wrap items-center justify-between gap-2">
        {/* Mobile switcher (< 1024px) */}
        <div
          className="inline-flex rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-void)] p-1 lg:hidden"
          role="tablist"
          aria-label="Studio workspace view"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mobilePane === "assistant"}
            onClick={() => setMobilePane("assistant")}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
              mobilePane === "assistant"
                ? "bg-[var(--accent-violet)] text-white"
                : "text-[var(--text-secondary)] hover:text-white"
            }`}
          >
            Assistant
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mobilePane === "space"}
            onClick={() => setMobilePane("space")}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
              mobilePane === "space"
                ? "bg-[var(--accent-violet)] text-white"
                : "text-[var(--text-secondary)] hover:text-white"
            }`}
          >
            Knowledge Space
          </button>
        </div>

        {/* Desktop split controls (>= 1024px) */}
        <div className="hidden items-center gap-2 lg:flex" role="group" aria-label="Studio layout mode">
          <button
            type="button"
            onClick={() => setLayoutMode("balanced")}
            aria-pressed={layoutMode === "balanced"}
            className={layoutMode === "balanced" ? "button-primary" : "button-ghost"}
          >
            Balanced
          </button>
          <button
            type="button"
            onClick={() => setLayoutMode("graph-expanded")}
            aria-pressed={layoutMode === "graph-expanded"}
            className={layoutMode === "graph-expanded" ? "button-primary" : "button-ghost"}
          >
            Expand graph
          </button>
          <button
            type="button"
            onClick={() => setLayoutMode("assistant-expanded")}
            aria-pressed={layoutMode === "assistant-expanded"}
            className={layoutMode === "assistant-expanded" ? "button-primary" : "button-ghost"}
          >
            Expand assistant
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setVoiceSheetOpen(true)}
            className="button-secondary lg:hidden"
            aria-label="Open voice orb controls"
          >
            Voice orb
          </button>
          <button type="button" onClick={onOpenLibrary} className="button-ghost">
            Manage sources ({selectedDocumentIds.length})
          </button>
        </div>
      </div>

      {/* Unified Split Container — both panes remain mounted on mobile to preserve WebGL state */}
      <div
        ref={containerRef}
        className={`flex flex-col gap-3 lg:flex-row lg:items-stretch lg:gap-0 ${dragging ? "select-none" : ""}`}
      >
        {/* Graph Pane */}
        <div
          ref={graphPaneRef}
          className={[
            "min-w-0",
            mobilePane === "space" ? "block" : "hidden",
            layoutMode === "assistant-expanded" ? "lg:hidden" : "lg:block",
            layoutMode === "graph-expanded" ? "lg:w-full" : "",
          ].join(" ")}
          style={
            layoutMode === "balanced"
              ? { flexBasis: `${graphPercent}%`, flexGrow: 0, flexShrink: 0 }
              : undefined
          }
          aria-label="Knowledge graph workspace"
        >
          <KnowledgeGraphCanvas
            documents={documents}
            documentLibraryState={documentLibraryState}
            focusRequest={graphFocusRequest}
            resetSignal={graphResetSignal}
            assistantState={assistantState}
            onAskAboutNode={handleAskAboutNode}
          />
        </div>

        {/* Resizable Split Handle (desktop balanced mode only) */}
        {layoutMode === "balanced" && (
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize graph and assistant panels"
            aria-valuemin={Math.round(MIN_SPLIT * 100)}
            aria-valuemax={Math.round(MAX_SPLIT * 100)}
            aria-valuenow={graphPercent}
            tabIndex={0}
            onPointerDown={startResize}
            onDoubleClick={() => setSplitRatio(DEFAULT_SPLIT)}
            onKeyDown={handleSeparatorKeyDown}
            className={`split-handle relative hidden lg:flex ${dragging ? "split-handle-active" : ""}`}
            title="Drag to resize · Double-click to reset"
          >
            <span className="split-handle-grip" aria-hidden="true" />
            {dragging && (
              <span className="split-tooltip" role="status" aria-live="polite">
                {graphPercent}% / {assistantPercent}%
              </span>
            )}
          </div>
        )}

        {/* AI Assistant Pane */}
        <div
          className={[
            "min-w-0 flex-1",
            mobilePane === "assistant" ? "block" : "hidden",
            layoutMode === "graph-expanded" ? "lg:hidden" : "lg:block",
          ].join(" ")}
          aria-label="AI assistant panel"
        >
          <div className={`workspace-frame flex h-full min-h-[540px] flex-col p-3 sm:p-4 lg:h-[calc(100vh-10.5rem)] ${layoutMode === "assistant-expanded" ? "mx-auto max-w-4xl" : ""}`}>
            <div className="workspace-bar mb-2.5 flex shrink-0 items-center justify-between gap-3 px-1">
              <div className="flex items-center gap-2.5">
                <VoiceOrb
                  state={mapAssistantStateToOrb(assistantState)}
                  size="sm"
                  onClick={() => setVoiceSheetOpen(true)}
                />
                <div className="min-w-0">
                  <p className="eyebrow">AI Assistant</p>
                  <p className="truncate text-xs text-[var(--text-secondary)]">
                    <span className="capitalize text-[var(--text-primary)]">{assistantState}</span>
                  </p>
                </div>
              </div>
              {layoutMode !== "balanced" && (
                <button
                  type="button"
                  onClick={() => setLayoutMode("balanced")}
                  className="button-secondary hidden lg:inline-flex"
                >
                  Balanced view
                </button>
              )}
            </div>

            {selectedNodePrompt && (
              <div className="mb-2.5 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border-strong)] bg-[rgba(139,92,246,0.1)] px-3 py-2 text-xs text-[var(--text-primary)]" role="status">
                <span className="min-w-0 truncate">Node context ready: {selectedNodePrompt}</span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      if (navigator.clipboard?.writeText) {
                        void navigator.clipboard.writeText(selectedNodePrompt);
                      }
                    }}
                    className="button-ghost min-h-[28px] px-2 py-1 text-[11px]"
                  >
                    Copy prompt
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedNodePrompt(null)}
                    className="button-ghost min-h-[28px] px-2 py-1 text-[11px]"
                    aria-label="Dismiss node context"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            )}

            <div className="min-h-0 flex-1">
              <ChatWorkspace
                documents={documents}
                selectedDocumentIds={selectedDocumentIds}
                onSelectionChange={onSelectionChange}
                onSessionStatusChange={onSessionStatusChange}
                onGraphFocusChange={handleGraphFocusChange}
                onAssistantStateChange={setAssistantState}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Expandable Voice Orb Sheet (mobile & quick focus) */}
      {voiceSheetOpen && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-3 sm:items-center"
          role="dialog"
          aria-modal="true"
          aria-labelledby="voice-orb-sheet-title"
          onClick={() => setVoiceSheetOpen(false)}
        >
          <div
            className="mobile-voice-sheet w-full max-w-md rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-surface-elevated)] p-6 text-center shadow-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <p id="voice-orb-sheet-title" className="eyebrow">Voice Studio</p>
            <div className="my-6 flex justify-center">
              <VoiceOrb state={mapAssistantStateToOrb(assistantState)} size="lg" />
            </div>
            <p className="text-xs leading-5 text-[var(--text-secondary)]">
              Use the microphone and speech controls inside the assistant composer to start or stop voice input/output.
            </p>
            <button
              type="button"
              onClick={() => setVoiceSheetOpen(false)}
              className="button-secondary mt-5 w-full"
            >
              Close voice view
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
