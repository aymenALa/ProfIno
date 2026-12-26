import { api } from "./api-client";
import type { RoadmapResource } from "./curriculum-roadmap";

type SavedResourcePayload = {
  id: string;
  title: string;
  provider: string;
  canonical_url: string;
  resource_type: RoadmapResource["format"];
  subject?: string | null;
  level?: string | null;
  language: string;
  instructor_or_author?: string | null;
  description: string;
  free_access_evidence: { statement: string; verified_at: string };
  verification_status: "verified" | "partially_verified";
  source_attribution: string;
  embed_eligibility: "allowed" | "not_allowed" | "unknown";
  embed_url?: string | null;
  roadmap_node_id?: string | null;
  private_note?: string | null;
  private_label?: string | null;
  saved_at: string;
  updated_at: string;
};

export type SavedResource = RoadmapResource & {
  id: string;
  roadmap_node_id: string | null;
  private_note: string | null;
  private_label: string | null;
  saved_at: string;
  updated_at: string;
};

function payload(resource: RoadmapResource, roadmapNodeId?: string, privateNote?: string | null) {
  if (!resource.free_access_evidence) throw new Error("Only verified resource projections can be saved.");
  if (resource.source.verification_status === "unavailable") throw new Error("Unavailable resource projections cannot be saved.");
  return {
    title: resource.title,
    provider: resource.provider ?? resource.source.source_name,
    canonical_url: resource.canonical_url,
    resource_type: resource.format === "article" ? "other" : resource.format,
    subject: resource.subject,
    level: resource.level,
    language: "en",
    instructor_or_author: resource.instructor,
    description: resource.short_description ?? resource.title,
    free_access_evidence: resource.free_access_evidence,
    verification_status: resource.source.verification_status,
    source_attribution: resource.source.source_name,
    embed_eligibility: resource.embed_allowed ? "allowed" : "unknown",
    embed_url: resource.embed_url,
    roadmap_node_id: roadmapNodeId,
    private_note: privateNote,
  };
}

function mapSavedResource(resource: SavedResourcePayload): SavedResource {
  return {
    id: resource.id,
    title: resource.title,
    canonical_url: resource.canonical_url,
    format: resource.resource_type === "video" ? "video" : resource.resource_type === "course" ? "course" : "other",
    provider: resource.provider,
    subject: resource.subject ?? undefined,
    level: resource.level ?? undefined,
    short_description: resource.description,
    instructor: resource.instructor_or_author ?? undefined,
    free_access_status: "verified_free",
    free_access_evidence: resource.free_access_evidence,
    embed_allowed: resource.embed_eligibility === "allowed",
    embed_url: resource.embed_url ?? undefined,
    source: {
      source_name: resource.source_attribution,
      canonical_url: resource.canonical_url,
      source_type: "curated_resource",
      verification_status: resource.verification_status,
      access_date_or_version: resource.free_access_evidence.verified_at,
      reuse_boundary: "Saved normalized resource metadata only.",
    },
    roadmap_node_id: resource.roadmap_node_id ?? null,
    private_note: resource.private_note ?? null,
    private_label: resource.private_label ?? null,
    saved_at: resource.saved_at,
    updated_at: resource.updated_at,
  };
}

export async function listSavedResources(): Promise<SavedResource[]> {
  const response = await api.get<{ resources: SavedResourcePayload[] }>("/api/v1/resources/saved");
  return response.resources.map(mapSavedResource);
}

export async function saveLearningResource(resource: RoadmapResource, roadmapNodeId?: string): Promise<SavedResource> {
  return mapSavedResource(await api.post<SavedResourcePayload>("/api/v1/resources/saved", payload(resource, roadmapNodeId)));
}

export async function updateSavedResource(id: string, changes: { private_note?: string | null; private_label?: string | null; roadmap_node_id?: string | null }): Promise<SavedResource> {
  return mapSavedResource(await api.patch<SavedResourcePayload>(`/api/v1/resources/saved/${encodeURIComponent(id)}`, changes));
}

export async function removeSavedResource(id: string): Promise<void> {
  await api.delete(`/api/v1/resources/saved/${encodeURIComponent(id)}`);
}
