"use client";

import { ChatWorkspace } from "../components/chat-workspace";
import { DocumentWorkspace } from "../components/document-workspace";
import { LearnerOnboarding } from "../components/learner-onboarding";
import { CommunicationPreferences } from "../components/communication-preferences";
import { PrivacyControls } from "../components/privacy-controls";
import { EmailAuthControls } from "../components/email-auth-controls";
import { CurriculumRoadmap } from "../components/curriculum-roadmap";
import dynamic from "next/dynamic";
import { useCallback, useRef, useState } from "react";
import type { DocumentLibraryItem } from "../lib/document-client";
import type { AssistantGraphState, GraphFocusRequest, GraphFocusTarget } from "../lib/knowledge-graph";

const KnowledgeGraphCanvas = dynamic(
  () => import("../components/knowledge-graph-canvas").then((module) => module.KnowledgeGraphCanvas),
  {
    ssr: false,
    loading: () => (
      <section className="graph-surface mt-5 overflow-hidden p-4 sm:p-6" aria-busy="true" aria-label="Knowledge space loading">
        <div className="flex min-h-[390px] flex-col items-center justify-center gap-3 rounded-2xl border border-white/[0.08] bg-[#050a16] p-6 text-center" role="status">
          <span className="status-dot" aria-hidden="true" />
          <p>Preparing your knowledge space…</p>
          <p className="text-xs text-slate-400">The research workspace remains ready while the graph loads.</p>
        </div>
      </section>
    ),
  },
);

type WorkspaceArea = "research" | "conversations" | "knowledge" | "knowledge-space";
type SessionIndicator = "loading" | "anonymous" | "authenticated" | "attention";

const navigation = [
  { id: "research" as const, label: "Research workspace", detail: "Ask and explore", icon: "⌁", target: "research-workspace" },
  { id: "conversations" as const, label: "Conversations", detail: "History and continuity", icon: "◌", target: "conversation-history" },
  { id: "knowledge" as const, label: "Knowledge library", detail: "Your private sources", icon: "◇", target: "knowledge-library" },
  { id: "knowledge-space" as const, label: "Knowledge space", detail: "Graph prototype", icon: "✧", target: "knowledge-space" },
];

export default function HomePage() {
  const [documents, setDocuments] = useState<DocumentLibraryItem[]>([]);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [activeArea, setActiveArea] = useState<WorkspaceArea>("research");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sessionIndicator, setSessionIndicator] = useState<SessionIndicator>("loading");
  const [documentLibraryState, setDocumentLibraryState] = useState<"loading" | "ready" | "unavailable">("loading");
  const [graphFocusRequest, setGraphFocusRequest] = useState<GraphFocusRequest | null>(null);
  const [graphResetSignal, setGraphResetSignal] = useState(0);
  const [assistantGraphState, setAssistantGraphState] = useState<AssistantGraphState>("idle");
  const graphRequestId = useRef(0);

  const moveTo = (area: WorkspaceArea, target: string) => {
    setActiveArea(area);
    setMobileNavOpen(false);
    document.getElementById(target)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const handleGraphFocusChange = useCallback((target: GraphFocusTarget | null) => {
    if (!target) {
      setGraphFocusRequest(null);
      setGraphResetSignal((signal) => signal + 1);
      return;
    }
    graphRequestId.current += 1;
    setGraphFocusRequest({ ...target, requestId: graphRequestId.current });
  }, []);

  const sessionLabel = sessionIndicator === "authenticated"
    ? "Permanent session active"
    : sessionIndicator === "anonymous"
      ? "Anonymous session active"
      : sessionIndicator === "loading"
        ? "Preparing session"
        : "Session needs attention";

  return (
    <main className="app-shell min-h-screen overflow-x-hidden text-slate-100">
      <div className="ambient ambient-one" aria-hidden="true" />
      <div className="ambient ambient-two" aria-hidden="true" />
      <div className="mx-auto grid w-full max-w-[1680px] gap-4 px-3 py-3 sm:px-5 lg:grid-cols-[236px_minmax(0,1fr)] lg:gap-6 lg:px-8 lg:py-6">
        <aside className="command-sidebar hidden rounded-2xl border border-white/[0.1] bg-slate-950/45 p-4 lg:flex lg:flex-col" aria-label="Primary navigation">
          <div className="flex items-center gap-3 border-b border-white/[0.08] px-2 pb-5">
            <div className="brand-mark" aria-hidden="true">P</div>
            <div><p className="text-sm font-semibold tracking-[0.16em] text-white">PROFINO</p><p className="text-[10px] uppercase tracking-[0.16em] text-slate-400">Research OS</p></div>
          </div>
          <nav className="mt-6 flex-1" aria-label="Workspace navigation">
            <p className="nav-section-label">Workspace</p>
            <div className="mt-2 space-y-1">
              {navigation.map((item) => (
                <button key={item.id} type="button" onClick={() => moveTo(item.id, item.target)} aria-current={activeArea === item.id ? "page" : undefined} className={`nav-item ${activeArea === item.id ? "nav-item-active" : ""}`}>
                  <span className="nav-icon" aria-hidden="true">{item.icon}</span><span className="min-w-0 text-left"><span className="block truncate text-sm">{item.label}</span><span className="mt-0.5 block truncate text-[11px] text-slate-400">{item.detail}</span></span>
                </button>
              ))}
            </div>
            <p className="nav-section-label mt-7">Coming next</p>
            <div className="mt-2 space-y-1">
              <button type="button" disabled aria-disabled="true" className="nav-item nav-item-disabled"><span className="nav-icon" aria-hidden="true">◉</span><span><span className="block text-sm">Voice workspace</span><span className="mt-0.5 block text-[11px] text-slate-400">Planned</span></span></button>
            </div>
          </nav>
          <div className="rounded-xl border border-white/[0.07] bg-white/[0.025] p-3 text-xs text-slate-500"><span className="status-dot mr-2 inline-block align-middle" />Private workspace<br /><span className="pl-4 text-[11px] text-slate-400">Your context stays scoped</span></div>
        </aside>

        <div className="min-w-0">
        <header className="topbar mb-4 flex flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-5 lg:mb-6">
          <div className="flex min-w-0 items-center gap-3">
            <button type="button" onClick={() => setMobileNavOpen((open) => !open)} aria-label="Toggle workspace navigation" aria-expanded={mobileNavOpen} className="mobile-nav-toggle rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-lg text-slate-300 hover:border-cyan/40 hover:text-cyan-100 lg:hidden">☰</button>
            <div className="brand-mark" aria-hidden="true">P</div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="truncate text-sm font-semibold tracking-[0.16em] text-white">PROFINO</span>
                <span className="hidden rounded-full border border-cyan/20 px-2 py-0.5 text-[10px] font-medium uppercase tracking-[0.16em] text-cyan-200 sm:inline-flex">Research OS</span>
              </div>
              <p className="truncate text-xs text-slate-500">Personal learning intelligence workspace</p>
            </div>
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-400">
            <span className="hidden items-center gap-2 rounded-full border border-white/[0.08] bg-white/[0.03] px-3 py-2 sm:flex" aria-live="polite"><span className={`status-dot ${sessionIndicator === "attention" ? "status-dot-warning" : ""}`} />{sessionLabel}</span>
            <span className="rounded-lg border border-white/[0.08] bg-white/[0.03] px-3 py-2 text-slate-500">{navigation.find((item) => item.id === activeArea)?.label ?? "Research workspace"}</span>
          </div>
        </header>

        {mobileNavOpen && <div className="mobile-nav-panel mb-4 rounded-2xl border border-white/[0.1] bg-slate-950/95 p-3 shadow-2xl lg:hidden"><nav aria-label="Mobile workspace navigation"><p className="nav-section-label px-2 pb-2">Workspace</p>{navigation.map((item) => <button key={item.id} type="button" onClick={() => moveTo(item.id, item.target)} aria-current={activeArea === item.id ? "page" : undefined} className={`nav-item ${activeArea === item.id ? "nav-item-active" : ""}`}><span className="nav-icon" aria-hidden="true">{item.icon}</span><span className="text-left"><span className="block text-sm">{item.label}</span><span className="mt-0.5 block text-[11px] text-slate-400">{item.detail}</span></span></button>)}<p className="nav-section-label mt-4 px-2 pb-2">Coming next</p><div className="grid gap-1 sm:grid-cols-2"><button type="button" disabled aria-disabled="true" className="nav-item nav-item-disabled"><span className="nav-icon" aria-hidden="true">◉</span><span className="text-sm">Voice workspace <span className="block text-[11px] text-slate-400">Planned</span></span></button></div></nav></div>}

        <section className="mb-6 grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px] lg:items-end">
          <div className="px-1 sm:px-2">
            <p className="eyebrow">AI learning command center</p>
            <h1 className="mt-3 max-w-3xl text-4xl font-semibold tracking-[-0.04em] text-white sm:text-6xl">Turn scattered knowledge into clear next steps.</h1>
            <p className="mt-4 max-w-2xl text-sm leading-7 text-slate-400 sm:text-base">Ask focused questions, ground answers in your private library, and keep every research thread organized.</p>
          </div>
          <div className="surface flex items-center gap-3 p-4 text-sm text-slate-300">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-cyan/20 bg-cyan/10 text-cyan-200">✦</div>
            <div><p className="font-medium text-white">Your workspace is ready</p><p className="mt-1 text-xs text-slate-500">Private session · scoped retrieval</p></div>
          </div>
        </section>

        <LearnerOnboarding />
        <CommunicationPreferences />
        <PrivacyControls isPermanent={sessionIndicator === "authenticated"} />
        <EmailAuthControls />

        <section className="workspace-frame p-3 sm:p-5" aria-label="ProfIno research workspace">
          <div className="workspace-bar mb-4 flex flex-wrap items-center justify-between gap-3 px-2 sm:px-3">
            <div className="flex items-center gap-2 text-xs text-slate-500"><span className="h-1.5 w-1.5 rounded-full bg-cyan" />Research workspace <span className="text-slate-700">/</span> Active context</div>
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.14em] text-slate-400"><span>Conversation</span><span className="h-px w-5 bg-slate-700" /><span>Sources</span></div>
          </div>
          <ChatWorkspace documents={documents} selectedDocumentIds={selectedDocumentIds} onSelectionChange={setSelectedDocumentIds} onSessionStatusChange={(state) => setSessionIndicator(state.status === "active" ? (state.session.is_anonymous === false ? "authenticated" : "anonymous") : state.status === "loading" ? "loading" : "attention")} onGraphFocusChange={handleGraphFocusChange} onAssistantStateChange={setAssistantGraphState} />
          <DocumentWorkspace documents={documents} onDocumentsChange={setDocuments} selectedDocumentIds={selectedDocumentIds} onSelectionChange={setSelectedDocumentIds} onLibraryStatusChange={setDocumentLibraryState} />
          <KnowledgeGraphCanvas documents={documents} documentLibraryState={documentLibraryState} focusRequest={graphFocusRequest} resetSignal={graphResetSignal} assistantState={assistantGraphState} />
          <CurriculumRoadmap />
        </section>

        <footer className="flex flex-wrap items-center justify-between gap-3 px-2 py-5 text-[11px] text-slate-400"><span>ProfIno · Learn with context</span><span>Voice controls are next in the roadmap</span></footer>
        </div>
      </div>
    </main>
  );
}
