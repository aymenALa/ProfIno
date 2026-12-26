import { api } from "./api-client";

export type RoadmapProgressStatus = "not_started" | "studying" | "completed" | "needs_review";
export type RoadmapProgress = {
  roadmap_id: string;
  node_id: string;
  status: RoadmapProgressStatus;
  confidence_level: "low" | "medium" | "high" | null;
  private_note: string | null;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
};

export async function getRoadmapProgress(roadmapId: string): Promise<RoadmapProgress[]> {
  const response = await api.get<{ roadmap_id: string; progress: RoadmapProgress[] }>(`/api/v1/roadmaps/${encodeURIComponent(roadmapId)}/progress`);
  return response.progress;
}

export async function updateRoadmapProgress(roadmapId: string, nodeId: string, status: RoadmapProgressStatus): Promise<RoadmapProgress> {
  return api.patch<RoadmapProgress>(`/api/v1/roadmaps/${encodeURIComponent(roadmapId)}/progress/${encodeURIComponent(nodeId)}`, { status });
}

export async function resetRoadmapProgress(roadmapId: string, nodeId: string): Promise<void> {
  await api.delete(`/api/v1/roadmaps/${encodeURIComponent(roadmapId)}/progress/${encodeURIComponent(nodeId)}`);
}
