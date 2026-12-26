from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest

from packages.domain.profile import ProfileRecord, learner_profile_context
from packages.domain.roadmap import RoadmapResource, RoadmapSource, profino_curriculum_roadmap
from packages.domain.roadmap_planner import (
    DeterministicRoadmapPlanner,
    NativeRoadmapPlanner,
    RoadmapPlannerError,
    RoadmapPlannerRequest,
    planner_request_from_profile,
)
from packages.domain.llm import LLMCompletionResponse, LLMFinishReason, LLMProviderMetadata, LLMUsage


def request() -> RoadmapPlannerRequest:
    profile = ProfileRecord(id=UUID("11111111-1111-4111-8111-111111111111"), current_level="beginner", study_field="development", learning_goals=["Build reliable APIs"], created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    return planner_request_from_profile(learner_profile_context(profile), selected_subject="development")


def test_deterministic_planner_personalizes_without_changing_progress_or_source_policy() -> None:
    result = DeterministicRoadmapPlanner().plan(request(), request_id="planner-test")
    assert result.title.startswith("Personalized")
    assert result.personalization_summary
    assert {node.node_id for node in result.nodes} == {node.node_id for node in profino_curriculum_roadmap().nodes}
    assert all(source.source_type == "profino_original" for source in result.sources if source.canonical_url != "https://roadmap.sh/")
    assert any("roadmap.sh" in source.canonical_url for source in result.sources)


def test_missing_optional_profile_fields_are_safe_and_verified_resources_are_bounded() -> None:
    result = DeterministicRoadmapPlanner().plan(request(), request_id="planner-test")
    assert result.nodes
    source = RoadmapSource(source_name="Approved catalog", canonical_url="https://docs.python.org/", source_type="curated_resource", verification_status="verified", access_date_or_version="current", reuse_boundary="Approved record only.")
    resource = RoadmapResource(title="Python tutorial", canonical_url="https://docs.python.org/3/tutorial/", source=source, format="documentation", free_access_status="verified_free")
    planned = DeterministicRoadmapPlanner().plan(request().model_copy(update={"verified_resources": [resource, resource]}), request_id="planner-test")
    assert len(planned.nodes[0].resources) <= 1


def test_unverified_resources_are_rejected_without_fabrication() -> None:
    source = RoadmapSource(source_name="Unknown", canonical_url="https://example.com/", source_type="curated_resource", verification_status="unavailable", access_date_or_version="unknown", reuse_boundary="Not verified.")
    resource = RoadmapResource(title="Unknown", canonical_url="https://example.com/course", source=source, format="course", free_access_status="unverified")
    with pytest.raises(RoadmapPlannerError) as error:
        DeterministicRoadmapPlanner().plan(request().model_copy(update={"verified_resources": [resource]}), request_id="planner-test")
    assert error.value.category == "resource_unverified"


class MalformedGateway:
    def complete(self, request, *, quota_principal=None, request_id=None):
        return LLMCompletionResponse(content="not roadmap json", usage=LLMUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2), finish_reason=LLMFinishReason.STOP, provider=LLMProviderMetadata(provider="fake", model="test"))


def test_native_planner_maps_malformed_output_without_falling_back() -> None:
    planner = NativeRoadmapPlanner(MalformedGateway(), model={"provider": "fake", "model": "test"})
    with pytest.raises(RoadmapPlannerError) as error:
        planner.plan(request(), request_id="planner-test")
    assert error.value.category == "invalid_output"
