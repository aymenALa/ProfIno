import { ApiRequestError, api } from "./api-client";

export type AnonymousSession = {
  principal_type: "anonymous" | "authenticated";
  status: "active" | "expired" | "revoked";
  created_at: string;
  expires_at: string;
  request_id: string;
  is_anonymous?: boolean | null;
};

export type SessionState =
  | { status: "active"; session: AnonymousSession }
  | { status: "unauthenticated"; session: null }
  | { status: "provider-unavailable"; session: null; requestId?: string }
  | { status: "request-failed"; session: null; requestId?: string };

let bootstrapPromise: Promise<SessionState> | null = null;
let cachedSession: AnonymousSession | null = null;

async function currentSession(): Promise<AnonymousSession | null> {
  try {
    return await api.get<AnonymousSession>("/api/v1/sessions/current");
  } catch (error) {
    if (error instanceof ApiRequestError && error.status === 401) {
      return null;
    }
    throw error;
  }
}

function failureState(error: unknown): SessionState {
  const requestId = error instanceof ApiRequestError ? error.requestId : undefined;
  if (
    error instanceof ApiRequestError &&
    (error.errorCode.includes("PROVIDER") || error.status === 503 || error.status === 504)
  ) {
    return { status: "provider-unavailable", session: null, requestId };
  }
  return { status: "request-failed", session: null, requestId };
}

async function bootstrap(): Promise<SessionState> {
  if (cachedSession) {
    return { status: "active", session: cachedSession };
  }

  try {
    const existing = await currentSession();
    if (existing) {
      cachedSession = existing;
      return { status: "active", session: existing };
    }

    await api.post<AnonymousSession>("/api/v1/sessions/anonymous");
    const created = await currentSession();
    if (!created) {
      return { status: "unauthenticated", session: null };
    }
    cachedSession = created;
    return { status: "active", session: created };
  } catch (error) {
    return failureState(error);
  }
}

export function bootstrapAnonymousSession(force = false): Promise<SessionState> {
  if (force) {
    cachedSession = null;
  }
  if (!bootstrapPromise) {
    bootstrapPromise = bootstrap().finally(() => {
      bootstrapPromise = null;
    });
  }
  return bootstrapPromise;
}

export async function signOut(): Promise<void> {
  await api.delete<{ status: "revoked" }>("/api/v1/sessions/current");
  cachedSession = null;
}

export function resetSessionClientForTests(): void {
  cachedSession = null;
  bootstrapPromise = null;
}
