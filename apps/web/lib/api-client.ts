export type SafeApiErrorPayload = {
  error_code?: string;
  message?: string;
  request_id?: string;
  retryable?: boolean;
};

export class ApiRequestError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly requestId?: string;
  readonly retryable: boolean;

  constructor(status: number, payload: SafeApiErrorPayload) {
    super(payload.message || "The API request failed.");
    this.name = "ApiRequestError";
    this.status = status;
    this.errorCode = payload.error_code || "API_REQUEST_FAILED";
    this.requestId = payload.request_id;
    this.retryable = payload.retryable === true;
  }
}

function requestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `web-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function apiUrl(path: string): string {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
  return `${base.replace(/\/$/, "")}${path}`;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isFormData = typeof FormData !== "undefined" && init.body instanceof FormData;
  const response = await fetch(apiUrl(path), {
    ...init,
    credentials: "include",
    headers: {
      Accept: "application/json",
      "X-Request-ID": requestId(),
      ...(init.body && !isFormData ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
    },
  });

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const safePayload = (payload && typeof payload === "object" && "error_code" in payload
      ? payload
      : payload && typeof payload === "object" && "detail" in payload
        ? (payload as { detail?: SafeApiErrorPayload }).detail
        : {}) as SafeApiErrorPayload;
    throw new ApiRequestError(response.status, safePayload);
  }

  return payload as T;
}

export const api = {
  get: <T>(path: string) => apiRequest<T>(path),
  post: <T>(path: string, body?: unknown) =>
    apiRequest<T>(path, {
      method: "POST",
      ...(body === undefined
        ? {}
        : { body: typeof FormData !== "undefined" && body instanceof FormData ? body : JSON.stringify(body) }),
    }),
  put: <T>(path: string, body: unknown) => apiRequest<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  delete: <T>(path: string, body?: unknown) => apiRequest<T>(path, { method: "DELETE", ...(body === undefined ? {} : { body: JSON.stringify(body) }) }),
  patch: <T>(path: string, body: unknown) => apiRequest<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
};
