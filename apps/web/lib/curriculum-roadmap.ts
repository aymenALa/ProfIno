export type RoadmapSourceType = "profino_original" | "external_reference" | "curated_resource" | "document_summary";
export type RoadmapVerificationStatus = "verified" | "partially_verified" | "unavailable";
export type RoadmapNodeStatus = "required" | "optional" | "checkpoint";

export type RoadmapSource = {
  source_name: string;
  canonical_url: string;
  source_type: RoadmapSourceType;
  verification_status: RoadmapVerificationStatus;
  access_date_or_version: string;
  reuse_boundary: string;
};

export type RoadmapResource = {
  title: string;
  canonical_url: string;
  source: RoadmapSource;
  format: "article" | "course" | "documentation" | "video" | "exercise" | "other";
  free_access_status: "verified_free" | "partially_verified" | "unverified";
  provider?: string;
  subject?: string;
  level?: string;
  short_description?: string;
  instructor?: string;
  verification_timestamp?: string;
  source_reliability?: "institutional" | "recognized_platform" | "reviewed_channel";
  embed_allowed?: boolean;
  embed_url?: string;
  source_identifier?: "youtube" | "official_documentation" | "university_open_course" | "learning_platform";
  free_access_evidence?: { statement: string; verified_at: string };
};

export type DocumentSummaryReference = {
  citation_reference: string;
  filename: string;
  summary: string;
};

export type RoadmapProject = { title: string; description: string; checkpoint: string };
export type RoadmapNode = {
  node_id: string;
  title: string;
  description: string;
  subject: string;
  difficulty: "foundation" | "developing" | "applied" | "advanced";
  estimated_effort_minutes: number;
  prerequisites: string[];
  alternatives: string[];
  resources: RoadmapResource[];
  project?: RoadmapProject;
  document_summaries: DocumentSummaryReference[];
  source: RoadmapSource;
  order: number;
  status: RoadmapNodeStatus;
};
export type RoadmapStage = { stage_id: string; title: string; description: string; order: number; node_ids: string[] };
export type RoadmapEdge = { from_node: string; to_node: string; edge_type: "prerequisite" | "sequence" | "alternative" };
export type CurriculumRoadmap = { roadmap_id: string; title: string; description: string; stages: RoadmapStage[]; nodes: RoadmapNode[]; edges: RoadmapEdge[]; sources: RoadmapSource[]; personalization_summary?: string };

const APPROVED_EMBED_HOSTS = new Set(["youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"]);

export function isApprovedRoadmapResource(resource: RoadmapResource): boolean {
  return resource.source.source_type === "curated_resource" && resource.source.verification_status !== "unavailable" && resource.free_access_status !== "unverified";
}

export function safeRoadmapEmbedUrl(resource: RoadmapResource): string | null {
  if (!resource.embed_allowed || resource.format !== "video") return null;
  try {
    const parsed = new URL(resource.embed_url ?? resource.canonical_url);
    if (parsed.protocol !== "https:" || !parsed.hostname || !APPROVED_EMBED_HOSTS.has(parsed.hostname.toLowerCase()) || !parsed.pathname.toLowerCase().startsWith("/embed/") || parsed.search || parsed.hash) return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

const originalSource: RoadmapSource = {
  source_name: "ProfIno curriculum team",
  canonical_url: "https://profino.local/curriculum",
  source_type: "profino_original",
  verification_status: "verified",
  access_date_or_version: "phase-3-foundation",
  reuse_boundary: "Original ProfIno curriculum description.",
};

export const profinoCurriculumRoadmap: CurriculumRoadmap = {
  roadmap_id: "profino-learning-foundation",
  title: "ProfIno learning foundation",
  description: "An original curriculum for moving from learning habits to evidence-aware practice and a first useful project.",
  stages: [
    { stage_id: "foundations", title: "Learning foundations", description: "Build a reliable way to learn and reason.", order: 0, node_ids: ["learning-workflow", "problem-decomposition"] },
    { stage_id: "fundamentals", title: "Subject fundamentals", description: "Connect reasoning to technical and research fundamentals.", order: 1, node_ids: ["data-and-interfaces", "evidence-aware-research"] },
    { stage_id: "practice", title: "Guided practice", description: "Apply the ideas in a bounded project.", order: 2, node_ids: ["guided-build"] },
    { stage_id: "review", title: "Review and next steps", description: "Reflect and choose the next learning branch.", order: 3, node_ids: ["review-and-next-step"] },
  ],
  nodes: [
    { node_id: "learning-workflow", title: "Learning workflow", description: "Set a repeatable cycle for questions, notes, practice, and reflection.", subject: "foundations", difficulty: "foundation", estimated_effort_minutes: 90, prerequisites: [], alternatives: [], resources: [], document_summaries: [], source: originalSource, order: 0, status: "required" },
    { node_id: "problem-decomposition", title: "Problem decomposition", description: "Break a broad challenge into smaller questions that can be tested and explained.", subject: "reasoning", difficulty: "foundation", estimated_effort_minutes: 120, prerequisites: ["learning-workflow"], alternatives: [], resources: [], document_summaries: [], source: originalSource, order: 1, status: "required" },
    { node_id: "data-and-interfaces", title: "Data and interfaces", description: "Understand how information moves between inputs, transformations, and dependable interfaces.", subject: "development", difficulty: "developing", estimated_effort_minutes: 180, prerequisites: ["problem-decomposition"], alternatives: [], resources: [], document_summaries: [], source: originalSource, order: 2, status: "required" },
    { node_id: "evidence-aware-research", title: "Evidence-aware research", description: "Compare sources, record uncertainty, and connect claims to supporting evidence.", subject: "research", difficulty: "developing", estimated_effort_minutes: 150, prerequisites: ["problem-decomposition"], alternatives: [], resources: [], document_summaries: [], source: originalSource, order: 3, status: "required" },
    { node_id: "guided-build", title: "Guided build", description: "Turn a small idea into a working artifact with a clear scope and acceptance checks.", subject: "projects", difficulty: "applied", estimated_effort_minutes: 300, prerequisites: ["data-and-interfaces", "evidence-aware-research"], alternatives: [], resources: [], project: { title: "Build a learning utility", description: "Create a small tool that solves one well-defined problem and explains its design.", checkpoint: "Demo the artifact and write a short trade-off note." }, document_summaries: [], source: originalSource, order: 4, status: "checkpoint" },
    { node_id: "review-and-next-step", title: "Review and next step", description: "Review what is solid, what needs practice, and which branch is most useful next.", subject: "reflection", difficulty: "applied", estimated_effort_minutes: 90, prerequisites: ["guided-build"], alternatives: [], resources: [], document_summaries: [], source: originalSource, order: 5, status: "checkpoint" },
  ],
  edges: [
    { from_node: "learning-workflow", to_node: "problem-decomposition", edge_type: "sequence" },
    { from_node: "problem-decomposition", to_node: "data-and-interfaces", edge_type: "prerequisite" },
    { from_node: "problem-decomposition", to_node: "evidence-aware-research", edge_type: "prerequisite" },
    { from_node: "data-and-interfaces", to_node: "guided-build", edge_type: "prerequisite" },
    { from_node: "evidence-aware-research", to_node: "guided-build", edge_type: "prerequisite" },
    { from_node: "guided-build", to_node: "review-and-next-step", edge_type: "sequence" },
  ],
  sources: [originalSource, { source_name: "roadmap.sh external reference", canonical_url: "https://roadmap.sh/", source_type: "external_reference", verification_status: "unavailable", access_date_or_version: "link-only reference", reuse_boundary: "Link and visible attribution only; no roadmap content is copied or redistributed." }],
};
