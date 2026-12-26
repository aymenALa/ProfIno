import { api } from "./api-client";

export type CommunicationPreferences = {
  newsletter_opt_in: boolean;
  learning_updates_opt_in: boolean;
  product_updates_opt_in: boolean;
  preferred_language: string;
  update_frequency: "weekly" | "monthly";
  consent_updated_at: string | null;
  updated_at: string;
};

export type CommunicationPreferencesUpdate = Partial<Pick<CommunicationPreferences, "newsletter_opt_in" | "learning_updates_opt_in" | "product_updates_opt_in" | "preferred_language" | "update_frequency">>;

export function getCommunicationPreferences(): Promise<CommunicationPreferences> {
  return api.get<CommunicationPreferences>("/api/v1/communication-preferences");
}

export function updateCommunicationPreferences(input: CommunicationPreferencesUpdate): Promise<CommunicationPreferences> {
  return api.put<CommunicationPreferences>("/api/v1/communication-preferences", input);
}

export function optOutCommunicationPreferences(): Promise<CommunicationPreferences> {
  return api.post<CommunicationPreferences>("/api/v1/communication-preferences/opt-out", {});
}
