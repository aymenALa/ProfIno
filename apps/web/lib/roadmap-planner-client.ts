import { api } from "./api-client";
import type { CurriculumRoadmap } from "./curriculum-roadmap";

export async function generatePersonalizedRoadmap(input: { selected_subject?: string; learning_goal?: string; available_time_minutes?: number; free_only?: boolean } = {}): Promise<CurriculumRoadmap> {
  const response = await api.post<{ roadmap: CurriculumRoadmap }>("/api/v1/roadmaps/personalized", input);
  return response.roadmap;
}
