"use client";

import { useState } from "react";
import { ApiRequestError } from "../lib/api-client";
import { signInWithEmail, signUpWithEmail } from "../lib/email-auth-client";
import { signOut } from "../lib/session-client";

type Mode = "signin" | "signup";

function safeAuthMessage(error: unknown): string {
  if (!(error instanceof ApiRequestError)) return "Authentication could not be completed.";
  if (error.errorCode === "AUTH_EMAIL_CONFIRMATION_REQUIRED") return "Confirm your email before signing in.";
  if (error.errorCode === "AUTH_RATE_LIMITED") return "Too many attempts. Try again later.";
  if (error.errorCode === "AUTH_PASSWORD_MISMATCH") return "Passwords do not match.";
  if (error.errorCode === "AUTH_CREDENTIALS_INVALID") return "The email or password could not be verified.";
  return "Authentication is temporarily unavailable.";
}

export function EmailAuthControls() {
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmationPassword, setConfirmationPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function submit() {
    setMessage("");
    if (mode === "signup" && password !== confirmationPassword) { setMessage("Passwords do not match."); return; }
    setBusy(true);
    try {
      const result = mode === "signup" ? await signUpWithEmail(email, password, confirmationPassword) : await signInWithEmail(email, password);
      setPassword(""); setConfirmationPassword("");
      if (result.email_confirmation_required) setMessage("Account created. Check your email to confirm before signing in.");
      else { setMessage("Signed in securely. Your private workspace is now using this account."); window.dispatchEvent(new CustomEvent("profino:auth-session-changed")); }
    } catch (error) { setMessage(safeAuthMessage(error)); }
    finally { setBusy(false); }
  }

  async function handleSignOut() {
    setBusy(true);
    try { await signOut(); setMessage("Signed out. The anonymous demo mode remains available."); window.dispatchEvent(new CustomEvent("profino:auth-session-changed")); }
    catch { setMessage("Sign-out could not be completed."); }
    finally { setBusy(false); }
  }

  return <section className="surface mt-5 p-4 sm:p-5" aria-labelledby="email-auth-title"><p className="eyebrow">Permanent access</p><h2 id="email-auth-title" className="mt-2 text-lg font-semibold text-white">Sign in to keep your workspace</h2><p className="mt-1 text-sm leading-6 text-slate-400">Anonymous demo sessions remain separate. Permanent accounts keep caller-owned data across visits.</p><div className="mt-4 flex gap-2" role="tablist" aria-label="Email authentication mode"><button type="button" role="tab" aria-selected={mode === "signin"} className={mode === "signin" ? "button-secondary" : "button-ghost"} onClick={() => setMode("signin")} disabled={busy}>Sign in</button><button type="button" role="tab" aria-selected={mode === "signup"} className={mode === "signup" ? "button-secondary" : "button-ghost"} onClick={() => setMode("signup")} disabled={busy}>Create account</button></div><form className="mt-4 grid gap-3 sm:max-w-xl" onSubmit={(event) => { event.preventDefault(); void submit(); }}><label className="grid gap-1 text-xs text-slate-300">Email<input className="input" type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required maxLength={320} disabled={busy} /></label><label className="grid gap-1 text-xs text-slate-300">Password<input className="input" type="password" autoComplete={mode === "signin" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} required minLength={8} maxLength={128} disabled={busy} /></label>{mode === "signup" && <label className="grid gap-1 text-xs text-slate-300">Confirm password<input className="input" type="password" autoComplete="new-password" value={confirmationPassword} onChange={(event) => setConfirmationPassword(event.target.value)} required minLength={8} maxLength={128} disabled={busy} /></label>}<div className="flex flex-wrap gap-2"><button type="submit" className="button-primary" disabled={busy}>{busy ? "Working…" : mode === "signin" ? "Sign in securely" : "Create account"}</button><button type="button" className="button-secondary" onClick={() => void handleSignOut()} disabled={busy}>Sign out</button></div></form>{message && <p className="mt-3 text-xs text-cyan-200" role="status" aria-live="polite">{message}</p>}</section>;
}
