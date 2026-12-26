from __future__ import annotations

from collections import defaultdict, deque
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


RoadmapDifficulty = Literal["foundation", "developing", "applied", "advanced"]
RoadmapNodeStatus = Literal["required", "optional", "checkpoint"]
RoadmapEdgeType = Literal["prerequisite", "sequence", "alternative"]
RoadmapSourceType = Literal[
    "profino_original",
    "external_reference",
    "curated_resource",
    "document_summary",
]
RoadmapVerificationStatus = Literal["verified", "partially_verified", "unavailable"]


def _bounded_text(value: str, maximum: int) -> str:
    normalized = " ".join(value.split()).strip()
    if not normalized:
        raise ValueError("text must contain non-whitespace characters")
    return normalized[:maximum]


def _https_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("source URLs must be absolute HTTPS URLs without credentials")
    return value.strip()


class RoadmapSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_name: str = Field(min_length=1, max_length=96)
    canonical_url: str = Field(min_length=1, max_length=2_048)
    source_type: RoadmapSourceType
    verification_status: RoadmapVerificationStatus
    access_date_or_version: str = Field(min_length=1, max_length=64)
    reuse_boundary: str = Field(min_length=1, max_length=240)

    @field_validator("source_name", "access_date_or_version", "reuse_boundary")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return _bounded_text(value, 240)

    @field_validator("canonical_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return _https_url(value)


class RoadmapResource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    canonical_url: str = Field(min_length=1, max_length=2_048)
    source: RoadmapSource
    format: Literal["article", "course", "documentation", "video", "exercise", "other"]
    free_access_status: Literal["verified_free", "partially_verified", "unverified"]

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return _bounded_text(value, 160)

    @field_validator("canonical_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return _https_url(value)


class RoadmapProject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=500)
    checkpoint: str = Field(min_length=1, max_length=240)

    @field_validator("title", "description", "checkpoint")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return _bounded_text(value, 500)


class DocumentSummaryReference(BaseModel):
    """Safe reference to a caller-owned summary; never contains document text."""

    model_config = ConfigDict(extra="forbid")

    citation_reference: str = Field(min_length=1, max_length=128)
    filename: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=300)

    @field_validator("citation_reference", "filename", "summary")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return _bounded_text(value, 300)


class RoadmapNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    subject: str = Field(min_length=1, max_length=80)
    difficulty: RoadmapDifficulty
    estimated_effort_minutes: int = Field(gt=0, le=10_080)
    prerequisites: list[str] = Field(default_factory=list, max_length=8)
    alternatives: list[str] = Field(default_factory=list, max_length=6)
    resources: list[RoadmapResource] = Field(default_factory=list, max_length=6)
    project: RoadmapProject | None = None
    document_summaries: list[DocumentSummaryReference] = Field(default_factory=list, max_length=4)
    source: RoadmapSource
    order: int = Field(ge=0, le=1_000)
    status: RoadmapNodeStatus = "required"

    @field_validator("title", "description", "subject")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return _bounded_text(value, 500)


class RoadmapStage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=300)
    order: int = Field(ge=0, le=100)
    node_ids: list[str] = Field(min_length=1, max_length=20)


class RoadmapEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_node: str = Field(min_length=1, max_length=64)
    to_node: str = Field(min_length=1, max_length=64)
    edge_type: RoadmapEdgeType


class CurriculumRoadmap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    roadmap_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    stages: list[RoadmapStage] = Field(min_length=1, max_length=12)
    nodes: list[RoadmapNode] = Field(min_length=1, max_length=100)
    edges: list[RoadmapEdge] = Field(default_factory=list, max_length=200)
    sources: list[RoadmapSource] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_structure(self) -> "CurriculumRoadmap":
        node_ids = [node.node_id for node in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("roadmap node IDs must be unique")
        known = set(node_ids)
        stage_ids = [stage.stage_id for stage in self.stages]
        if len(stage_ids) != len(set(stage_ids)):
            raise ValueError("roadmap stage IDs must be unique")
        if any(node_id not in known for stage in self.stages for node_id in stage.node_ids):
            raise ValueError("stages may only reference known nodes")
        if set().union(*(set(stage.node_ids) for stage in self.stages)) != known:
            raise ValueError("every node must belong to a stage")
        for node in self.nodes:
            if any(reference not in known for reference in node.prerequisites + node.alternatives):
                raise ValueError("node relationships must reference known nodes")
        adjacency: dict[str, set[str]] = defaultdict(set)
        indegree = {node_id: 0 for node_id in known}
        for edge in self.edges:
            if edge.from_node not in known or edge.to_node not in known:
                raise ValueError("edges must reference known nodes")
            if edge.edge_type != "alternative":
                adjacency[edge.from_node].add(edge.to_node)
                indegree[edge.to_node] += 1
        queue = deque(node_id for node_id, count in indegree.items() if count == 0)
        visited = 0
        while queue:
            current = queue.popleft()
            visited += 1
            for child in adjacency[current]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        if visited != len(known):
            raise ValueError("roadmap prerequisite/sequence relationships cannot contain cycles")
        return self


PROFINO_ROADMAP_REFERENCE = RoadmapSource(
    source_name="roadmap.sh external reference",
    canonical_url="https://roadmap.sh/",
    source_type="external_reference",
    verification_status="unavailable",
    access_date_or_version="link-only reference",
    reuse_boundary="Link and visible attribution only; no roadmap content is copied or redistributed.",
)


def profino_curriculum_roadmap() -> CurriculumRoadmap:
    original = RoadmapSource(
        source_name="ProfIno curriculum team",
        canonical_url="https://profino.local/curriculum",
        source_type="profino_original",
        verification_status="verified",
        access_date_or_version="phase-3-foundation",
        reuse_boundary="Original ProfIno curriculum description.",
    )
    nodes = [
        RoadmapNode(node_id="learning-workflow", title="Learning workflow", description="Set a repeatable cycle for questions, notes, practice, and reflection.", subject="foundations", difficulty="foundation", estimated_effort_minutes=90, source=original, order=0),
        RoadmapNode(node_id="problem-decomposition", title="Problem decomposition", description="Break a broad challenge into smaller questions that can be tested and explained.", subject="reasoning", difficulty="foundation", estimated_effort_minutes=120, prerequisites=["learning-workflow"], source=original, order=1),
        RoadmapNode(node_id="data-and-interfaces", title="Data and interfaces", description="Understand how information moves between inputs, transformations, and dependable interfaces.", subject="development", difficulty="developing", estimated_effort_minutes=180, prerequisites=["problem-decomposition"], source=original, order=2),
        RoadmapNode(node_id="evidence-aware-research", title="Evidence-aware research", description="Compare sources, record uncertainty, and connect claims to supporting evidence.", subject="research", difficulty="developing", estimated_effort_minutes=150, prerequisites=["problem-decomposition"], source=original, order=3),
        RoadmapNode(node_id="guided-build", title="Guided build", description="Turn a small idea into a working artifact with a clear scope and acceptance checks.", subject="projects", difficulty="applied", estimated_effort_minutes=300, prerequisites=["data-and-interfaces", "evidence-aware-research"], project=RoadmapProject(title="Build a learning utility", description="Create a small tool that solves one well-defined problem and explains its design.", checkpoint="Demo the artifact and write a short trade-off note."), source=original, order=4, status="checkpoint"),
        RoadmapNode(node_id="review-and-next-step", title="Review and next step", description="Review what is solid, what needs practice, and which branch is most useful next.", subject="reflection", difficulty="applied", estimated_effort_minutes=90, prerequisites=["guided-build"], source=original, order=5, status="checkpoint"),
    ]
    stages = [
        RoadmapStage(stage_id="foundations", title="Learning foundations", description="Build a reliable way to learn and reason.", order=0, node_ids=["learning-workflow", "problem-decomposition"]),
        RoadmapStage(stage_id="fundamentals", title="Subject fundamentals", description="Connect reasoning to technical and research fundamentals.", order=1, node_ids=["data-and-interfaces", "evidence-aware-research"]),
        RoadmapStage(stage_id="practice", title="Guided practice", description="Apply the ideas in a bounded project.", order=2, node_ids=["guided-build"]),
        RoadmapStage(stage_id="review", title="Review and next steps", description="Reflect and choose the next learning branch.", order=3, node_ids=["review-and-next-step"]),
    ]
    edges = [
        RoadmapEdge(from_node="learning-workflow", to_node="problem-decomposition", edge_type="sequence"),
        RoadmapEdge(from_node="problem-decomposition", to_node="data-and-interfaces", edge_type="prerequisite"),
        RoadmapEdge(from_node="problem-decomposition", to_node="evidence-aware-research", edge_type="prerequisite"),
        RoadmapEdge(from_node="data-and-interfaces", to_node="guided-build", edge_type="prerequisite"),
        RoadmapEdge(from_node="evidence-aware-research", to_node="guided-build", edge_type="prerequisite"),
        RoadmapEdge(from_node="guided-build", to_node="review-and-next-step", edge_type="sequence"),
    ]
    return CurriculumRoadmap(
        roadmap_id="profino-learning-foundation",
        title="ProfIno learning foundation",
        description="An original curriculum for moving from learning habits to evidence-aware practice and a first useful project.",
        stages=stages,
        nodes=nodes,
        edges=edges,
        sources=[original, PROFINO_ROADMAP_REFERENCE],
    )
