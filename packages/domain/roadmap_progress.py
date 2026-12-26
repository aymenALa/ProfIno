from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Mapping, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .roadmap import CurriculumRoadmap


ProgressStatus = Literal["not_started", "studying", "completed", "needs_review"]
ConfidenceLevel = Literal["low", "medium", "high"]


class RoadmapProgressError(ValueError):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__()


class RoadmapProgressNotFound(RoadmapProgressError):
    def __init__(self) -> None:
        super().__init__("progress_not_found")


class RoadmapProgressAnonymousForbidden(RoadmapProgressError):
    def __init__(self) -> None:
        super().__init__("anonymous_forbidden")


class RoadmapProgressProviderUnavailable(RoadmapProgressError):
    def __init__(self) -> None:
        super().__init__("provider_unavailable")


class RoadmapProgressRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: UUID
    roadmap_id: str = Field(min_length=1, max_length=64)
    node_id: str = Field(min_length=1, max_length=64)
    status: ProgressStatus = "not_started"
    confidence_level: ConfidenceLevel | None = None
    private_note: str | None = Field(default=None, max_length=500)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime


class RoadmapProgressRepository(Protocol):
    def list(self, owner_id: UUID, roadmap_id: str, *, access_token: str | None = None) -> list[RoadmapProgressRecord]: ...

    def get(self, owner_id: UUID, roadmap_id: str, node_id: str, *, access_token: str | None = None) -> RoadmapProgressRecord | None: ...

    def upsert(self, record: RoadmapProgressRecord, *, access_token: str | None = None) -> RoadmapProgressRecord: ...

    def delete(self, owner_id: UUID, roadmap_id: str, node_id: str, *, access_token: str | None = None) -> bool: ...


class InMemoryRoadmapProgressRepository:
    def __init__(self) -> None:
        self._records: dict[tuple[UUID, str, str], RoadmapProgressRecord] = {}

    def list(self, owner_id: UUID, roadmap_id: str, *, access_token: str | None = None) -> list[RoadmapProgressRecord]:
        return sorted(
            (record for (record_owner, record_roadmap, _), record in self._records.items() if record_owner == owner_id and record_roadmap == roadmap_id),
            key=lambda record: (record.updated_at, record.node_id),
            reverse=True,
        )

    def get(self, owner_id: UUID, roadmap_id: str, node_id: str, *, access_token: str | None = None) -> RoadmapProgressRecord | None:
        return self._records.get((owner_id, roadmap_id, node_id))

    def upsert(self, record: RoadmapProgressRecord, *, access_token: str | None = None) -> RoadmapProgressRecord:
        self._records[(record.owner_id, record.roadmap_id, record.node_id)] = record
        return record

    def delete(self, owner_id: UUID, roadmap_id: str, node_id: str, *, access_token: str | None = None) -> bool:
        return self._records.pop((owner_id, roadmap_id, node_id), None) is not None


class RoadmapProgressService:
    def __init__(self, repository: RoadmapProgressRepository, roadmap: CurriculumRoadmap) -> None:
        self._repository = repository
        self._roadmap = roadmap

    def list_progress(self, *, owner_id: UUID, is_anonymous: bool, access_token: str | None = None) -> list[RoadmapProgressRecord]:
        self._reject_anonymous(is_anonymous)
        self._validate_roadmap()
        return self._repository.list(owner_id, self._roadmap.roadmap_id, access_token=access_token)

    def get_progress(self, *, owner_id: UUID, is_anonymous: bool, node_id: str, access_token: str | None = None) -> RoadmapProgressRecord:
        self._reject_anonymous(is_anonymous)
        self._validate_node(node_id)
        record = self._repository.get(owner_id, self._roadmap.roadmap_id, node_id, access_token=access_token)
        if record is None:
            raise RoadmapProgressNotFound()
        return record

    def update_progress(
        self,
        *,
        owner_id: UUID,
        is_anonymous: bool,
        node_id: str,
        changes: Mapping[str, object],
        access_token: str | None = None,
    ) -> RoadmapProgressRecord:
        self._reject_anonymous(is_anonymous)
        self._validate_node(node_id)
        current = self._repository.get(owner_id, self._roadmap.roadmap_id, node_id, access_token=access_token)
        now = datetime.now(timezone.utc)
        values = dict(changes)
        values.pop("owner_id", None)
        values.pop("roadmap_id", None)
        values.pop("node_id", None)
        if current is not None:
            values = {**current.model_dump(), **values}
        status = values.get("status", "not_started")
        if status == "not_started":
            values["started_at"] = None
            values["completed_at"] = None
        elif values.get("started_at") is None:
            values["started_at"] = now
        values["completed_at"] = now if status == "completed" else None
        values.update(owner_id=owner_id, roadmap_id=self._roadmap.roadmap_id, node_id=node_id, updated_at=now)
        record = RoadmapProgressRecord.model_validate(values)
        return self._repository.upsert(record, access_token=access_token)

    def reset_progress(self, *, owner_id: UUID, is_anonymous: bool, node_id: str, access_token: str | None = None) -> None:
        self._reject_anonymous(is_anonymous)
        self._validate_node(node_id)
        self._repository.delete(owner_id, self._roadmap.roadmap_id, node_id, access_token=access_token)

    def _validate_roadmap(self) -> None:
        if not self._roadmap.roadmap_id:
            raise RoadmapProgressError("roadmap_not_found")

    def _validate_node(self, node_id: str) -> None:
        if node_id not in {node.node_id for node in self._roadmap.nodes}:
            raise RoadmapProgressError("node_not_found")

    @staticmethod
    def _reject_anonymous(is_anonymous: bool) -> None:
        if is_anonymous:
            raise RoadmapProgressAnonymousForbidden()
