import { api } from "./api-client";

export type RuntimeName = "native" | "anythingllm" | "hybrid" | "educational_tree";

export type RuntimeCapability = {
  name: RuntimeName;
  display_label: string;
  configured: boolean;
  enabled: boolean;
  available: boolean;
  default: boolean;
  reason?: "not_configured" | "incomplete_configuration" | "invalid_configuration" | "not_implemented" | null;
};

export type RuntimeCapabilitiesResponse = {
  runtimes: RuntimeCapability[];
  request_id: string;
};

export async function getRuntimeCapabilities(): Promise<RuntimeCapabilitiesResponse> {
  return api.get<RuntimeCapabilitiesResponse>("/api/v1/runtime/capabilities");
}
