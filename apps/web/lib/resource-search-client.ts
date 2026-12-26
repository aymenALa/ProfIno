import { api } from "./api-client";
import type { RoadmapResource } from "./curriculum-roadmap";

type ResourceSearchPayload = {
  title: string;
  provider: string;
  canonical_url: string;
  resource_type: RoadmapResource["format"];
  instructor_or_channel?: string | null;
  description: string;
  free_access_evidence?: { statement: string; verified_at: string } | null;
  verification_status: "verified" | "partially_verified" | "unavailable";
  embed_eligibility: "allowed" | "not_allowed" | "unknown";
  source_attribution: string;
  source_name: ResourceSourceId;
  embed_url?: string | null;
};

type ResourceSearchResponse = {
  resources: ResourceSearchPayload[];
  connector_state: "disabled" | "configured" | "unavailable" | "rate_limited" | "verified" | "failed";
};

export type ResourceSourceId = "youtube" | "official_documentation" | "university_open_course" | "learning_platform";

export type ResourceSourceCapability = {
  source_name: ResourceSourceId;
  display_label: string;
  source_category: string;
  configured: boolean;
  enabled: boolean;
  available: boolean;
  requires_api_key: boolean;
  reason?: "not_configured" | "not_implemented" | "temporarily_unavailable" | "invalid_configuration" | null;
};

export type ResourceSearchInput = {
  query: string;
  subject?: string;
  level?: string;
  language: string;
  resource_type?: "video";
  source?: ResourceSourceId;
  free_only: boolean;
  max_results: number;
};

function mapVerification(status: ResourceSearchPayload["verification_status"]): RoadmapResource["source"]["verification_status"] {
  return status;
}

export async function getResourceSourceCapabilities(): Promise<ResourceSourceCapability[]> {
  const response = await api.get<{ sources: ResourceSourceCapability[] }>("/api/v1/resources/capabilities");
  return response.sources;
}

export async function searchLearningResources(input: ResourceSearchInput): Promise<Pick<ResourceSearchResponse, "connector_state"> & { resources: RoadmapResource[] }> {
  const response = await api.post<ResourceSearchResponse>("/api/v1/resources/search", input);
  return {
    connector_state: response.connector_state,
    resources: response.resources.map((resource) => ({
      title: resource.title,
      canonical_url: resource.canonical_url,
      format: resource.resource_type === "video" ? "video" : "other",
      provider: resource.provider,
      subject: input.subject,
      level: input.level,
      short_description: resource.description,
      instructor: resource.instructor_or_channel ?? undefined,
      free_access_status: resource.free_access_evidence ? "verified_free" : "unverified",
      embed_allowed: resource.embed_eligibility === "allowed",
      embed_url: resource.embed_url ?? undefined,
      source_identifier: resource.source_name,
      free_access_evidence: resource.free_access_evidence ?? undefined,
      source: {
        source_name: resource.source_attribution,
        canonical_url: resource.canonical_url,
        source_type: "curated_resource",
        verification_status: mapVerification(resource.verification_status),
        access_date_or_version: resource.free_access_evidence?.verified_at ?? "connector result",
        reuse_boundary: "Official connector metadata only; follow the canonical source link.",
      },
    })),
  };
}
