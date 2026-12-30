"use client";

import { UnifiedStudio } from "../components/unified-studio";
import { DocumentWorkspace } from "../components/document-workspace";
import { LearnerOnboarding } from "../components/learner-onboarding";
import { CommunicationPreferences } from "../components/communication-preferences";
import { PrivacyControls } from "../components/privacy-controls";
import { EmailAuthControls } from "../components/email-auth-controls";
import { CurriculumRoadmap } from "../components/curriculum-roadmap";
import { useState } from "react";
import type { DocumentLibraryItem } from "../lib/document-client";

type WorkspaceArea = "studio" | "library" | "roadmap" | "account" | "settings";
type SessionIndicator = "loading" | "anonymous" | "authenticated" | "attention";

const primaryNavigation: ReadonlyArray<{
  id: Exclude<WorkspaceArea, "settings">;
  label: string;
  detail: string;
  icon: string;
}> = [
  { id: "studio", label: "Studio", detail: "Graph, chat & voice", icon: "◉" },
  { id: "library", label: "Library", detail: "Private sources", icon: "◇" },
  { id: "roadmap", label: "Roadmap", detail: "Path & saved items", icon: "⌁" },
  { id: "account", label: "Account & Privacy", detail: "Profile, auth & data", icon: "◌" },
];

const PLANNED_SETTINGS = [
  { title: "AI providers", detail: "Provider selection and model routing" },
  { title: "Integrations", detail: "External research tools and connectors" },
  { title: "API keys", detail: "Personal scoped API keys (never service-role)" },
  { title: "Usage and limits", detail: "Token budgets and request quotas" },
] as const;

export default function HomePage() {
  const [documents, setDocuments] = useState<DocumentLibraryItem[]>([]);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [activeArea, setActiveArea] = useState<WorkspaceArea>("studio");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sessionIndicator, setSessionIndicator] = useState<SessionIndicator>("loading");
  const [documentLibraryState, setDocumentLibraryState] = useState<"loading" | "ready" | "unavailable">("loading");

  const selectArea = (area: WorkspaceArea) => {
    setActiveArea(area);
    setMobileNavOpen(false);
  };

  const sessionLabel =
    sessionIndicator === "authenticated"
      ? "Permanent session active"
      : sessionIndicator === "anonymous"
        ? "Anonymous session active"
        : sessionIndicator === "loading"
          ? "Preparing session"
          : "Session attention";

  const activeNav =
    activeArea === "settings"
      ? { id: "settings" as const, label: "Settings", detail: "Runtime & workspace configuration", icon: "⚙" }
      : primaryNavigation.find((item) => item.id === activeArea) ?? primaryNavigation[0];

  const readyCount = documents.filter((doc) => doc.status === "ready").length;

  return (
    <main className="app-shell min-h-screen overflow-x-hidden text-[var(--text-primary)]">
      <div className="ambient ambient-one" aria-hidden="true" />
      <div className="ambient ambient-two" aria-hidden="true" />
      <div className="studio-grain" aria-hidden="true" />

      <div className="mx-auto grid w-full max-w-[1680px] gap-4 px-3 py-3 sm:px-5 lg:grid-cols-[228px_minmax(0,1fr)] lg:gap-5 lg:px-5 lg:py-4">
        <aside className="command-sidebar hidden p-4 lg:flex lg:flex-col" aria-label="Primary navigation">
          <div className="flex items-center gap-3 border-b border-[var(--border-hairline)] px-2 pb-4">
            <div className="brand-mark" aria-hidden="true">P</div>
            <div className="min-w-0">
              <p className="text-sm font-semibold tracking-[0.14em] text-white">PROFINO</p>
              <p className="text-[10px] uppercase tracking-[0.14em] text-[var(--text-muted)]">Research Studio</p>
            </div>
          </div>

          <nav className="mt-5 flex-1" aria-label="Workspace navigation">
            <p className="nav-section-label px-2">Workspace</p>
            <div className="mt-2 space-y-1">
              {primaryNavigation.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => selectArea(item.id)}
                  aria-current={activeArea === item.id ? "page" : undefined}
                  className={`nav-item ${activeArea === item.id ? "nav-item-active" : ""}`}
                >
                  <span className="nav-icon" aria-hidden="true">{item.icon}</span>
                  <span className="min-w-0 text-left">
                    <span className="block truncate text-sm font-medium">{item.label}</span>
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--text-muted)]">{item.detail}</span>
                  </span>
                </button>
              ))}
            </div>
          </nav>

          {/* Secondary Settings entry */}
          <div className="mt-4 border-t border-[var(--border-hairline)] pt-3">
            <button
              type="button"
              onClick={() => selectArea("settings")}
              aria-current={activeArea === "settings" ? "page" : undefined}
              className={`nav-item ${activeArea === "settings" ? "nav-item-active" : ""}`}
            >
              <span className="nav-icon" aria-hidden="true">⚙</span>
              <span className="min-w-0 text-left">
                <span className="block truncate text-sm font-medium">Settings</span>
                <span className="mt-0.5 block truncate text-[11px] text-[var(--text-muted)]">Runtime & planned options</span>
              </span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => selectArea("account")}
            className="mt-3 rounded-xl border border-[var(--border-hairline)] bg-white/[0.025] p-3 text-left text-xs transition hover:border-[var(--border-strong)]"
          >
            <span className="flex items-center gap-2 font-medium text-[var(--text-primary)]">
              <span
                className={`status-dot ${
                  sessionIndicator === "attention"
                    ? "status-dot-warning"
                    : sessionIndicator === "anonymous"
                      ? "status-dot-violet"
                      : ""
                }`}
                aria-hidden="true"
              />
              {sessionLabel}
            </span>
            <span className="mt-1 block pl-4 text-[11px] text-[var(--text-muted)]">
              {sessionIndicator === "authenticated"
                ? "Private data scoped to account"
                : "Sign in to keep work across visits"}
            </span>
          </button>
        </aside>

        <div className="min-w-0">
          <header className="topbar mb-4 flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-5">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileNavOpen((open) => !open)}
                aria-label="Toggle workspace navigation"
                aria-expanded={mobileNavOpen}
                className="button-ghost min-h-[40px] px-2.5 text-lg lg:hidden"
              >
                ☰
              </button>
              <div className="brand-mark lg:hidden" aria-hidden="true">P</div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h1 className="truncate text-sm font-semibold tracking-tight text-white sm:text-base">
                    {activeNav.label}
                  </h1>
                  <span className="hidden rounded-full border border-[var(--border-hairline)] bg-white/[0.03] px-2 py-0.5 font-mono text-[10px] text-[var(--accent-lilac)] sm:inline-flex">
                    Violet Studio
                  </span>
                </div>
                <p className="truncate text-xs text-[var(--text-muted)]">{activeNav.detail}</p>
              </div>
            </div>

            <div className="flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => selectArea("library")}
                className="hidden items-center gap-1.5 rounded-full border border-[var(--border-hairline)] bg-white/[0.03] px-3 py-1.5 text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-white sm:inline-flex"
              >
                <span className="font-mono text-[var(--accent-cyan)]">{selectedDocumentIds.length}</span>
                <span>{selectedDocumentIds.length === 1 ? "source" : "sources"} selected</span>
                <span className="text-[var(--text-muted)]">· {readyCount} ready</span>
              </button>
              <button
                type="button"
                onClick={() => selectArea("account")}
                className="inline-flex items-center gap-2 rounded-full border border-[var(--border-hairline)] bg-white/[0.03] px-3 py-1.5 text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-white"
                aria-live="polite"
              >
                <span
                  className={`status-dot ${
                    sessionIndicator === "attention"
                      ? "status-dot-warning"
                      : sessionIndicator === "anonymous"
                        ? "status-dot-violet"
                        : ""
                  }`}
                  aria-hidden="true"
                />
                <span>{sessionLabel}</span>
              </button>
            </div>
          </header>

          {mobileNavOpen && (
            <div className="mobile-nav-panel mb-4 rounded-2xl border border-[var(--border-strong)] bg-[#0d091c]/95 p-3 shadow-2xl lg:hidden">
              <nav aria-label="Mobile workspace navigation">
                <p className="nav-section-label px-2 pb-2">Workspace</p>
                <div className="grid gap-1 sm:grid-cols-2">
                  {primaryNavigation.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => selectArea(item.id)}
                      aria-current={activeArea === item.id ? "page" : undefined}
                      className={`nav-item ${activeArea === item.id ? "nav-item-active" : ""}`}
                    >
                      <span className="nav-icon" aria-hidden="true">{item.icon}</span>
                      <span className="text-left">
                        <span className="block text-sm font-medium">{item.label}</span>
                        <span className="block text-[11px] text-[var(--text-muted)]">{item.detail}</span>
                      </span>
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => selectArea("settings")}
                    aria-current={activeArea === "settings" ? "page" : undefined}
                    className={`nav-item ${activeArea === "settings" ? "nav-item-active" : ""}`}
                  >
                    <span className="nav-icon" aria-hidden="true">⚙</span>
                    <span className="text-left">
                      <span className="block text-sm font-medium">Settings</span>
                      <span className="block text-[11px] text-[var(--text-muted)]">Runtime & planned options</span>
                    </span>
                  </button>
                </div>
              </nav>
            </div>
          )}

          {/* Unified Studio (Graph + Assistant + VoiceOrb) */}
          <section className={activeArea === "studio" ? "block" : "hidden"} aria-label="ProfIno research workspace">
            <UnifiedStudio
              documents={documents}
              selectedDocumentIds={selectedDocumentIds}
              onSelectionChange={setSelectedDocumentIds}
              documentLibraryState={documentLibraryState}
              onSessionStatusChange={(state) =>
                setSessionIndicator(
                  state.status === "active"
                    ? state.session.is_anonymous === false
                      ? "authenticated"
                      : "anonymous"
                    : state.status === "loading"
                      ? "loading"
                      : "attention",
                )
              }
              onOpenLibrary={() => selectArea("library")}
            />
          </section>

          <section className={activeArea === "library" ? "block" : "hidden"} aria-label="Knowledge library">
            <div className="workspace-frame p-3 sm:p-5">
              <DocumentWorkspace
                documents={documents}
                onDocumentsChange={setDocuments}
                selectedDocumentIds={selectedDocumentIds}
                onSelectionChange={setSelectedDocumentIds}
                onLibraryStatusChange={setDocumentLibraryState}
              />
            </div>
          </section>

          <section className={activeArea === "roadmap" ? "block" : "hidden"} aria-label="Curriculum roadmap">
            <div className="workspace-frame p-3 sm:p-5">
              <CurriculumRoadmap />
            </div>
          </section>

          <section className={activeArea === "account" ? "block" : "hidden"} aria-label="Account and privacy">
            <div className="mx-auto max-w-3xl space-y-5">
              <EmailAuthControls />
              <LearnerOnboarding />
              <CommunicationPreferences />
              <PrivacyControls isPermanent={sessionIndicator === "authenticated"} />
              <div className="surface flex flex-wrap items-center justify-between gap-3 p-4">
                <div>
                  <p className="text-sm font-medium text-white">Workspace settings</p>
                  <p className="mt-0.5 text-xs text-[var(--text-muted)]">View read-only runtime status and upcoming provider controls.</p>
                </div>
                <button type="button" onClick={() => selectArea("settings")} className="button-secondary">
                  Open Settings
                </button>
              </div>
            </div>
          </section>

          {activeArea === "settings" && (
            <section className="mx-auto max-w-3xl space-y-4" aria-label="Settings">
              <div className="surface p-5">
                <p className="eyebrow">Runtime</p>
                <h2 className="mt-1.5 text-lg font-semibold text-white">Workspace status</h2>
                <p className="mt-1 text-sm text-[var(--text-secondary)]">
                  Read-only diagnostics only. Backend credentials and service-role keys are never exposed in the browser.
                </p>
                <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-3">
                  <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-void)] p-3">
                    <dt className="text-[var(--text-muted)]">Session mode</dt>
                    <dd className="mt-1 font-medium text-white">{sessionLabel}</dd>
                  </div>
                  <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-void)] p-3">
                    <dt className="text-[var(--text-muted)]">Library status</dt>
                    <dd className="mt-1 font-medium capitalize text-white">{documentLibraryState}</dd>
                  </div>
                  <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-void)] p-3">
                    <dt className="text-[var(--text-muted)]">Ready sources</dt>
                    <dd className="mt-1 font-mono font-medium text-[var(--accent-cyan)]">{readyCount}</dd>
                  </div>
                </dl>
              </div>

              <div className="surface p-5">
                <p className="eyebrow">Coming next</p>
                <h2 className="mt-1.5 text-lg font-semibold text-white">Advanced workspace configuration</h2>
                <p className="mt-1 text-sm text-[var(--text-secondary)]">
                  These controls stay disabled until ProfIno enables them on the backend.
                </p>
                <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
                  {PLANNED_SETTINGS.map((item) => (
                    <div
                      key={item.title}
                      aria-disabled="true"
                      className="rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-void)]/60 p-3.5 opacity-60"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-sm font-medium text-[var(--text-primary)]">{item.title}</p>
                        <span className="rounded-full border border-[var(--border-hairline)] px-2 py-0.5 text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                          Planned
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">{item.detail}</p>
                    </div>
                  ))}
                </div>
              </div>
            </section>
          )}

          <footer className="flex flex-wrap items-center justify-between gap-3 px-2 py-5 text-[11px] text-[var(--text-muted)]">
            <span>ProfIno · Violet Research Studio</span>
            <span>Private session · scoped retrieval</span>
          </footer>
        </div>
      </div>
    </main>
  );
}
