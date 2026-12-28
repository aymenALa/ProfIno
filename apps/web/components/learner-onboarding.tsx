"use client";

import { useEffect, useMemo, useState } from "react";
import {
  createLearnerProfile,
  getLearnerProfile,
  isProfileMissing,
  isProfileUnavailable,
  updateLearnerProfile,
  type LearnerProfile,
  type LearnerProfileInput,
} from "../lib/profile-client";
import { requestPrivacySummaryRefresh } from "../lib/privacy-client";

type FormState = {
  usage_type: LearnerProfileInput["usage_type"];
  role: LearnerProfileInput["role"];
  field: LearnerProfileInput["field"];
  current_level: LearnerProfileInput["current_level"];
  subjects: string;
  learning_goals: string;
  preferred_language: string;
  explanation_style: LearnerProfileInput["explanation_style"];
  available_study_time_minutes: string;
  learning_preferences: string;
};

const defaults: FormState = {
  usage_type: "personal",
  role: "student",
  field: "other",
  current_level: "unknown",
  subjects: "",
  learning_goals: "",
  preferred_language: "en",
  explanation_style: "clear",
  available_study_time_minutes: "",
  learning_preferences: "",
};

function formFromProfile(profile: LearnerProfile): FormState {
  return {
    usage_type: profile.usage_type,
    role: profile.role,
    field: profile.field,
    current_level: profile.current_level,
    subjects: profile.subjects.join(", "),
    learning_goals: profile.learning_goals.join(", "),
    preferred_language: profile.preferred_language,
    explanation_style: profile.explanation_style,
    available_study_time_minutes: profile.available_study_time_minutes?.toString() ?? "",
    learning_preferences: profile.learning_preferences.join(", "),
  };
}

function listValue(value: string, limit: number): string[] {
  return Array.from(new Set(value.split(",").map((item) => item.trim()).filter(Boolean))).slice(0, limit);
}

export function LearnerOnboarding() {
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [form, setForm] = useState<FormState>(defaults);
  const [state, setState] = useState<"loading" | "unavailable" | "ready" | "saving" | "error">("loading");
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    getLearnerProfile()
      .then((loaded) => {
        if (!active) return;
        setProfile(loaded);
        setForm(formFromProfile(loaded));
        setOpen(!loaded.onboarding_completed);
        setState("ready");
      })
      .catch((error) => {
        if (!active) return;
        if (isProfileUnavailable(error)) {
          setState("unavailable");
        } else if (isProfileMissing(error)) {
          setProfile(null);
          setOpen(true);
          setState("ready");
        } else {
          setMessage("Your learner profile could not be loaded.");
          setState("error");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const isFirstProfile = profile === null;
  const title = useMemo(() => (isFirstProfile ? "Set up your learning profile" : "Learner profile"), [isFirstProfile]);

  if (state === "loading" || state === "unavailable") return null;
  if (state === "error" && !open) {
    return <p className="mt-4 text-xs text-amber-200" role="status">{message}</p>;
  }

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setState("saving");
    setMessage("");
    const input: LearnerProfileInput = {
      usage_type: form.usage_type,
      role: form.role,
      field: form.field,
      current_level: form.current_level,
      subjects: listValue(form.subjects, 10),
      learning_goals: listValue(form.learning_goals, 5),
      preferred_language: form.preferred_language.trim() || "en",
      explanation_style: form.explanation_style,
      available_study_time_minutes: form.available_study_time_minutes ? Number(form.available_study_time_minutes) : null,
      learning_preferences: listValue(form.learning_preferences, 8),
      onboarding_completed: true,
    };
    try {
      const saved = isFirstProfile ? await createLearnerProfile(input) : await updateLearnerProfile(input);
      setProfile(saved);
      setForm(formFromProfile(saved));
      setOpen(false);
      setState("ready");
      setMessage("Learning profile saved.");
      requestPrivacySummaryRefresh();
    } catch {
      setState("error");
      setMessage("Your learning profile could not be saved.");
    }
  }

  const update = (name: keyof FormState, value: string) => setForm((current) => ({ ...current, [name]: value }));

  return (
    <section className="surface mb-5 p-4 sm:p-5" aria-labelledby="learner-profile-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow">Personal learning context</p>
          <h2 id="learner-profile-title" className="mt-2 text-lg font-semibold text-white">{title}</h2>
          <p className="mt-1 max-w-2xl text-sm text-slate-400">These preferences personalize explanations and study paths. They never change safety or ownership rules.</p>
        </div>
        {!isFirstProfile && <button type="button" onClick={() => setOpen((value) => !value)} className="button-secondary" aria-expanded={open}>{open ? "Close" : "Edit profile"}</button>}
      </div>
      {open && (
        <form className="mt-5 grid gap-4" onSubmit={save} aria-busy={state === "saving"}>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="field-label">Usage type<select className="field-input" value={form.usage_type} onChange={(event) => update("usage_type", event.target.value)}><option value="personal">Personal</option><option value="team">Team</option></select></label>
            <label className="field-label">Role<select className="field-input" value={form.role} onChange={(event) => update("role", event.target.value)}><option value="student">Student</option><option value="developer">Developer</option><option value="researcher">Researcher</option><option value="teacher">Teacher</option><option value="other">Other</option></select></label>
            <label className="field-label">Field<select className="field-input" value={form.field} onChange={(event) => update("field", event.target.value)}><option value="development">Development</option><option value="data">Data</option><option value="ai">AI</option><option value="cybersecurity">Cybersecurity</option><option value="web">Web</option><option value="backend">Backend</option><option value="other">Other</option></select></label>
            <label className="field-label">Current level<select className="field-input" value={form.current_level} onChange={(event) => update("current_level", event.target.value)}><option value="unknown">Choose later</option><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select></label>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="field-label">Subjects <span className="text-slate-500">(optional, comma-separated)</span><input className="field-input" value={form.subjects} onChange={(event) => update("subjects", event.target.value)} maxLength={640} placeholder="Python, data analysis" /></label>
            <label className="field-label">Learning goals <span className="text-slate-500">(optional, comma-separated)</span><input className="field-input" value={form.learning_goals} onChange={(event) => update("learning_goals", event.target.value)} maxLength={1200} placeholder="Build reliable APIs" /></label>
            <label className="field-label">Preferred language<input className="field-input" value={form.preferred_language} onChange={(event) => update("preferred_language", event.target.value)} maxLength={32} /></label>
            <label className="field-label">Explanation style<select className="field-input" value={form.explanation_style} onChange={(event) => update("explanation_style", event.target.value)}><option value="clear">Clear and structured</option><option value="conversational">Conversational</option><option value="technical">Technical</option><option value="socratic">Socratic questions</option><option value="concise">Concise</option></select></label>
            <label className="field-label">Study time per day <span className="text-slate-500">(optional minutes)</span><input className="field-input" type="number" min={0} max={1440} value={form.available_study_time_minutes} onChange={(event) => update("available_study_time_minutes", event.target.value)} /></label>
            <label className="field-label">Learning preferences <span className="text-slate-500">(optional, comma-separated)</span><input className="field-input" value={form.learning_preferences} onChange={(event) => update("learning_preferences", event.target.value)} maxLength={512} placeholder="projects, examples" /></label>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-400">Optional fields can be left blank and edited later.</p>
            <button type="submit" className="button-primary" disabled={state === "saving"}>{state === "saving" ? "Saving…" : "Save learning profile"}</button>
          </div>
        </form>
      )}
      {message && <p className="mt-3 text-xs text-cyan-200" role="status" aria-live="polite">{message}</p>}
    </section>
  );
}
