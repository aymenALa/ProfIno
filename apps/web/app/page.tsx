"use client";

import { ChatWorkspace } from "../components/chat-workspace";
import { DocumentWorkspace } from "../components/document-workspace";
import { useState } from "react";
import type { DocumentLibraryItem } from "../lib/document-client";

export default function HomePage() {
  const [documents, setDocuments] = useState<DocumentLibraryItem[]>([]);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);

  return (
    <main className="min-h-screen overflow-hidden bg-ink text-slate-100">
      <div className="mx-auto flex min-h-screen w-full max-w-5xl items-center px-6 py-16 sm:px-10">
        <section className="relative min-w-0 w-full overflow-hidden rounded-3xl border border-white/10 bg-panel/80 p-8 shadow-2xl shadow-violet-950/30 backdrop-blur sm:p-14">
          <div className="pointer-events-none absolute -right-24 -top-24 h-64 w-64 rounded-full bg-cyan/10 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-32 -left-20 h-72 w-72 rounded-full bg-violet/10 blur-3xl" />
          <div className="relative min-w-0 w-full max-w-full">
            <div className="mb-8 flex items-center gap-3 text-sm text-slate-400">
              <span className="h-2 w-2 rounded-full bg-cyan shadow-[0_0_14px_rgba(103,232,249,0.9)]" />
              <span>Foundation online</span>
            </div>
            <p className="mb-4 text-sm font-medium uppercase tracking-[0.28em] text-violet-300">
              AI learning command center
            </p>
            <h1 className="text-5xl font-semibold tracking-tight text-white sm:text-7xl">ProfIno</h1>
            <p className="mt-6 max-w-xl text-lg leading-8 text-slate-300">
              A focused foundation for learning, research, and continuous understanding.
            </p>
            <ChatWorkspace documents={documents} selectedDocumentIds={selectedDocumentIds} onSelectionChange={setSelectedDocumentIds} />
            <DocumentWorkspace documents={documents} onDocumentsChange={setDocuments} selectedDocumentIds={selectedDocumentIds} onSelectionChange={setSelectedDocumentIds} />
          </div>
        </section>
      </div>
    </main>
  );
}
