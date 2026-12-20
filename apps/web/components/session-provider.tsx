"use client";

import { useCallback, useEffect, useState } from "react";

import {
  bootstrapAnonymousSession,
  signOut,
  type AnonymousSession,
  type SessionState,
} from "../lib/session-client";

function initialState(): SessionState | { status: "loading" } {
  return { status: "loading" };
}

export function SessionProvider() {
  const [state, setState] = useState<SessionState | { status: "loading" }>(initialState);

  const load = useCallback((force = false) => {
    setState({ status: "loading" });
    void bootstrapAnonymousSession(force).then(setState);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleSignOut = async () => {
    setState({ status: "loading" });
    try {
      await signOut();
      setState({ status: "unauthenticated", session: null });
    } catch {
      setState({ status: "request-failed", session: null });
    }
  };

  return <SessionStatus state={state} onRetry={() => load(true)} onSignOut={handleSignOut} />;
}

function SessionStatus({
  state,
  onRetry,
  onSignOut,
}: {
  state: SessionState | { status: "loading" };
  onRetry: () => void;
  onSignOut: () => void;
}) {
  if (state.status === "loading") {
    return <p className="mt-8 text-sm text-slate-400">Session: loading…</p>;
  }

  if (state.status === "active") {
    return <ActiveSession session={state.session} onSignOut={onSignOut} />;
  }

  const label = state.status === "provider-unavailable" ? "provider unavailable" : state.status;
  return (
    <div className="mt-8 flex flex-wrap items-center gap-3 text-sm text-slate-400">
      <span>Session: {label}</span>
      <button
        type="button"
        onClick={onRetry}
        className="rounded-md border border-cyan/30 px-3 py-1.5 text-cyan-200 transition hover:border-cyan/70 hover:bg-cyan/10"
      >
        Retry
      </button>
    </div>
  );
}

function ActiveSession({
  session,
  onSignOut,
}: {
  session: AnonymousSession;
  onSignOut: () => void;
}) {
  return (
    <div className="mt-8 flex flex-wrap items-center gap-3 text-sm text-slate-300">
      <span className="inline-flex items-center gap-2 rounded-md border border-emerald-400/20 bg-emerald-400/10 px-3 py-1.5 text-emerald-200">
        <span className="h-2 w-2 rounded-full bg-emerald-300" />
        Anonymous session active
      </span>
      <span className="text-slate-500">
        Expires {new Date(session.expires_at).toLocaleString()}
      </span>
      <button
        type="button"
        onClick={onSignOut}
        className="rounded-md border border-white/15 px-3 py-1.5 text-slate-300 transition hover:border-white/30 hover:bg-white/5"
      >
        Sign out
      </button>
    </div>
  );
}
