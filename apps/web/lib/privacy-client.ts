import { api, apiRequest } from "./api-client";

export const PRIVACY_SUMMARY_REFRESH_EVENT = "profino:privacy-summary-refresh";

export function requestPrivacySummaryRefresh(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(PRIVACY_SUMMARY_REFRESH_EVENT));
  }
}

export type PrivacySummary = {
  categories: Array<{
    category: string;
    count?: number | null;
    persisted?: boolean;
    status: "available" | "already_empty" | "unavailable";
    error_category?: string | null;
  }>;
  diagnostics?: Array<{
    category: string;
    status: "available" | "already_empty" | "unavailable";
    error_category?: string | null;
    request_id: string;
    duration_ms: number;
  }>;
};
export type PrivacyCategoryStatus = { category: string; status: "deleted" | "already_empty" | "failed" | "not_verified"; count?: number | null };
export function getPrivacySummary(): Promise<PrivacySummary> {
  return apiRequest<PrivacySummary>("/api/v1/privacy/summary", { cache: "no-store" });
}
export function exportPrivacyData(): Promise<{ data: Record<string, unknown> }> { return api.get<{ data: Record<string, unknown> }>("/api/v1/privacy/export"); }
export function deletePrivacyCategory(category: string): Promise<unknown> { return api.delete<unknown>(`/api/v1/privacy/${encodeURIComponent(category)}`, { confirmation: "DELETE" }); }
export function deleteAllPrivacyData(): Promise<{ status: "deleted" | "partial"; completed_categories: string[]; failed_categories: string[]; not_verified_categories: string[]; category_statuses: PrivacyCategoryStatus[] }> { return api.post<{ status: "deleted" | "partial"; completed_categories: string[]; failed_categories: string[]; not_verified_categories: string[]; category_statuses: PrivacyCategoryStatus[] }>("/api/v1/privacy/delete-all", { confirmation: "DELETE ALL" }); }
export type ManualAuthDeletionResult = { status: "application_data_deleted_auth_manual" | "partial"; completed_categories: string[]; failed_categories: string[]; not_verified_categories?: string[]; category_statuses?: PrivacyCategoryStatus[]; auth_account_deletion: "manual_dashboard_required"; session_status?: "signed_out" | "sign_out_pending" };
export function deletePersonalDataForManualAuthRemoval(): Promise<ManualAuthDeletionResult> { return api.post<ManualAuthDeletionResult>("/api/v1/account/delete-personal-data", { confirmation: "DELETE ACCOUNT DATA" }); }
