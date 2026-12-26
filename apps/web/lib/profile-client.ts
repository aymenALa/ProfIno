import { ApiRequestError, api } from "./api-client";

export type LearnerProfile = {
  display_name?: string | null;
  avatar_url?: string | null;
  usage_type: "personal" | "team";
  role: "student" | "developer" | "researcher" | "teacher" | "other";
  field: "development" | "data" | "ai" | "cybersecurity" | "web" | "backend" | "other";
  current_level: "beginner" | "intermediate" | "advanced" | "unknown";
  subjects: string[];
  learning_goals: string[];
  preferred_language: string;
  explanation_style: "clear" | "conversational" | "technical" | "socratic" | "concise";
  available_study_time_minutes: number | null;
  learning_preferences: string[];
  onboarding_completed: boolean;
  created_at: string;
  updated_at: string;
};

export type LearnerProfileInput = Omit<LearnerProfile, "created_at" | "updated_at">;

function safeProfile(payload: LearnerProfile): LearnerProfile {
  const { id: _ignoredId, user_id: _ignoredUserId, ...safe } = payload as LearnerProfile & {
    id?: unknown;
    user_id?: unknown;
  };
  return safe;
}

export async function getLearnerProfile(): Promise<LearnerProfile> {
  const payload = await api.get<LearnerProfile>("/api/v1/profile");
  return safeProfile(payload);
}

export async function createLearnerProfile(input: LearnerProfileInput): Promise<LearnerProfile> {
  const payload = await api.post<LearnerProfile>("/api/v1/profile", input);
  return safeProfile(payload);
}

export async function updateLearnerProfile(input: Partial<LearnerProfileInput>): Promise<LearnerProfile> {
  const payload = await api.patch<LearnerProfile>("/api/v1/profile", input);
  return safeProfile(payload);
}

export function isProfileUnavailable(error: unknown): boolean {
  return error instanceof ApiRequestError && (error.status === 401 || error.status === 403);
}

export function isProfileMissing(error: unknown): boolean {
  return error instanceof ApiRequestError && error.status === 404;
}
