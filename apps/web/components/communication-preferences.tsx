"use client";

import { useEffect, useState } from "react";
import { ApiRequestError } from "../lib/api-client";
import { getCommunicationPreferences, optOutCommunicationPreferences, updateCommunicationPreferences, type CommunicationPreferences } from "../lib/communication-preferences-client";
import { requestPrivacySummaryRefresh } from "../lib/privacy-client";

export function CommunicationPreferences() {
  const [preferences, setPreferences] = useState<CommunicationPreferences | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "saving" | "unavailable" | "error">("loading");
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    getCommunicationPreferences().then((value) => {
      if (!active) return;
      setPreferences(value);
      setState("ready");
    }).catch((error) => {
      if (!active) return;
      setState(error instanceof ApiRequestError && (error.status === 401 || error.status === 403) ? "unavailable" : "error");
      setMessage("Communication preferences are currently unavailable.");
    });
    return () => { active = false; };
  }, []);

  if (state === "loading" || state === "unavailable") return null;
  if (!preferences) return <p className="surface mt-4 p-4 text-sm text-amber-200" role="status">{message}</p>;

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const current = preferences;
    if (!current) return;
    setState("saving");
    setMessage("");
    try {
      const saved = await updateCommunicationPreferences({
        newsletter_opt_in: current.newsletter_opt_in,
        learning_updates_opt_in: current.learning_updates_opt_in,
        product_updates_opt_in: current.product_updates_opt_in,
        preferred_language: current.preferred_language,
        update_frequency: current.update_frequency,
      });
      setPreferences(saved);
      setState("ready");
      setMessage("Communication preferences saved. You remain opted out unless you selected an update.");
      requestPrivacySummaryRefresh();
    } catch {
      setState("error");
      setMessage("Communication preferences could not be saved.");
    }
  }

  async function optOut() {
    setState("saving");
    setMessage("");
    try {
      setPreferences(await optOutCommunicationPreferences());
      setState("ready");
      setMessage("You are opted out of all optional updates.");
      requestPrivacySummaryRefresh();
    } catch {
      setState("error");
      setMessage("Your opt-out request could not be saved.");
    }
  }

  const toggle = (key: "newsletter_opt_in" | "learning_updates_opt_in" | "product_updates_opt_in") =>
    setPreferences((current) => current ? { ...current, [key]: !current[key] } : current);

  return (
    <section className="surface mt-5 p-4 sm:p-5" aria-labelledby="communication-preferences-title">
      <p className="eyebrow">Privacy choices</p>
      <h2 id="communication-preferences-title" className="mt-2 text-lg font-semibold text-white">Communication preferences</h2>
      <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-400">Optional newsletters and learning updates are never enabled automatically. ProfIno does not sell learner data; you can change or revoke consent at any time.</p>
      <form className="mt-4 grid gap-3" onSubmit={save} aria-busy={state === "saving"}>
        <label className="flex items-start gap-3 text-sm text-slate-300"><input type="checkbox" checked={preferences.newsletter_opt_in} onChange={() => toggle("newsletter_opt_in")} disabled={state === "saving"} /> <span><span className="font-medium text-white">Newsletter</span><span className="block text-xs text-slate-400">Occasional learning news and product education.</span></span></label>
        <label className="flex items-start gap-3 text-sm text-slate-300"><input type="checkbox" checked={preferences.learning_updates_opt_in} onChange={() => toggle("learning_updates_opt_in")} disabled={state === "saving"} /> <span><span className="font-medium text-white">Learning updates</span><span className="block text-xs text-slate-400">Optional reminders and educational updates.</span></span></label>
        <label className="flex items-start gap-3 text-sm text-slate-300"><input type="checkbox" checked={preferences.product_updates_opt_in} onChange={() => toggle("product_updates_opt_in")} disabled={state === "saving"} /> <span><span className="font-medium text-white">Product updates</span><span className="block text-xs text-slate-400">Optional information about ProfIno improvements.</span></span></label>
        <label className="field-label max-w-xs">Update frequency<select className="field-input" value={preferences.update_frequency} onChange={(event) => setPreferences((current) => current ? { ...current, update_frequency: event.target.value as "weekly" | "monthly" } : current)} disabled={state === "saving"}><option value="monthly">Monthly</option><option value="weekly">Weekly</option></select></label>
        <div className="flex flex-wrap gap-3"><button className="button-primary" type="submit" disabled={state === "saving"}>{state === "saving" ? "Saving…" : "Save preferences"}</button><button className="button-secondary" type="button" onClick={optOut} disabled={state === "saving"}>Opt out of all updates</button></div>
      </form>
      {message && <p className="mt-3 text-xs text-cyan-200" role="status" aria-live="polite">{message}</p>}
    </section>
  );
}
