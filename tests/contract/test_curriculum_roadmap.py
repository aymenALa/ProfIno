from __future__ import annotations

import pytest
from pydantic import ValidationError

from packages.domain.roadmap import (
    CurriculumRoadmap,
    RoadmapEdge,
    profino_curriculum_roadmap,
)


def test_sample_roadmap_is_original_bounded_and_deterministic() -> None:
    first = profino_curriculum_roadmap()
    second = profino_curriculum_roadmap()

    assert first.model_dump() == second.model_dump()
    assert len({node.node_id for node in first.nodes}) == len(first.nodes)
    assert first.nodes[0].title == "Learning workflow"
    assert all(len(node.description) <= 500 for node in first.nodes)
    assert any(source.canonical_url == "https://roadmap.sh/" for source in first.sources)
    assert "copied" in next(source for source in first.sources if source.canonical_url == "https://roadmap.sh/").reuse_boundary


def test_roadmap_rejects_missing_nodes_and_cycles() -> None:
    roadmap = profino_curriculum_roadmap()
    with pytest.raises(ValidationError):
        CurriculumRoadmap.model_validate({**roadmap.model_dump(), "edges": [RoadmapEdge(from_node="missing", to_node="learning-workflow", edge_type="sequence").model_dump()]})
    cyclic = roadmap.model_dump()
    cyclic["edges"] = [
        {"from_node": "learning-workflow", "to_node": "problem-decomposition", "edge_type": "sequence"},
        {"from_node": "problem-decomposition", "to_node": "learning-workflow", "edge_type": "prerequisite"},
    ]
    with pytest.raises(ValidationError):
        CurriculumRoadmap.model_validate(cyclic)


def test_roadmap_rejects_unbounded_or_non_https_sources() -> None:
    roadmap = profino_curriculum_roadmap().model_dump()
    roadmap["sources"][0]["canonical_url"] = "http://example.invalid"
    with pytest.raises(ValidationError):
        CurriculumRoadmap.model_validate(roadmap)
    roadmap = profino_curriculum_roadmap().model_dump()
    roadmap["nodes"][0]["title"] = " " * 121
    with pytest.raises(ValidationError):
        CurriculumRoadmap.model_validate(roadmap)
