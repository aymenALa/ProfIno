from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Literal, Protocol
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .resource_connectors import FreeAccessEvidence
from .resource_curator import APPROVED_RESOURCE_SOURCES


SavedResourceType = Literal["course", "documentation", "lecture", "tutorial", "video", "exercise", "book", "other"]
SavedVerificationStatus = Literal["verified", "partially_verified"]
SavedEmbedEligibility = Literal["allowed", "not_allowed", "unknown"]


class SavedLearningResourceError(ValueError):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__()


class SavedLearningResourceNotFound(SavedLearningResourceError):
    def __init__(self) -> None:
        super().__init__("not_found")


class SavedLearningResourceDuplicate(SavedLearningResourceError):
    def __init__(self) -> None:
        super().__init__("duplicate")


class SavedLearningResourceAnonymousForbidden(SavedLearningResourceError):
    def __init__(self) -> None:
        super().__init__("anonymous_forbidden")


class SavedLearningResourceProviderUnavailable(SavedLearningResourceError):
    def __init__(self) -> None:
        super().__init__("provider_unavailable")


class SavedLearningResourceValidationError(SavedLearningResourceError):
    def __init__(self, category: str = "invalid_resource") -> None:
        super().__init__(category)


def _normalize_safe_text(value: object) -> str | None:
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKC", str(value))
    normalized = "".join(char if not unicodedata.category(char).startswith("C") else " " for char in normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized or None


class SavedLearningResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    provider: str = Field(min_length=1, max_length=96)
    canonical_url: str = Field(min_length=1, max_length=2_048)
    resource_type: SavedResourceType
    subject: str | None = Field(default=None, max_length=128)
    level: str | None = Field(default=None, max_length=64)
    language: str = Field(default="en", min_length=2, max_length=32)
    instructor_or_author: str | None = Field(default=None, max_length=160)
    description: str = Field(min_length=1, max_length=500)
    free_access_evidence: FreeAccessEvidence | None = None
    verification_status: SavedVerificationStatus
    source_attribution: str = Field(min_length=1, max_length=160)
    embed_eligibility: SavedEmbedEligibility = "unknown"
    embed_url: str | None = Field(default=None, max_length=2_048)
    roadmap_node_id: str | None = Field(default=None, max_length=64)
    private_note: str | None = Field(default=None, max_length=500)
    private_label: str | None = Field(default=None, max_length=64)

    @field_validator("title", "provider", "subject", "level", "language", "instructor_or_author", "description", "source_attribution", "private_note", "private_label", mode="before")
    @classmethod
    def normalize_text(cls, value: object) -> object:
        if value is None:
            return None
        return _normalize_safe_text(value)


class SavedLearningResourceRecord(SavedLearningResourceInput):
    id: UUID = Field(default_factory=uuid4)
    owner_id: UUID
    saved_at: datetime
    updated_at: datetime


class SavedLearningResourceRepository(Protocol):
    def list(self, owner_id: UUID, *, access_token: str | None = None) -> list[SavedLearningResourceRecord]: ...
    def create(self, record: SavedLearningResourceRecord, *, access_token: str | None = None) -> SavedLearningResourceRecord: ...
    def get(self, owner_id: UUID, resource_id: UUID, *, access_token: str | None = None) -> SavedLearningResourceRecord | None: ...
    def update(self, record: SavedLearningResourceRecord, *, access_token: str | None = None) -> SavedLearningResourceRecord: ...
    def delete(self, owner_id: UUID, resource_id: UUID, *, access_token: str | None = None) -> bool: ...


def _canonical_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    host = (parsed.hostname or "").casefold().rstrip(".")
    if parsed.scheme != "https" or not host or parsed.username or parsed.password or parsed.fragment:
        raise SavedLearningResourceValidationError("invalid_url")
    approved_hosts = {"youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}
    approved_hosts.update(source.host.casefold().removeprefix("www.") for source in APPROVED_RESOURCE_SOURCES)
    if host.removeprefix("www.") not in approved_hosts:
        raise SavedLearningResourceValidationError("unapproved_source")
    if any(key.casefold().startswith("utm_") or key.casefold() in {"affiliate", "redirect", "ref", "next", "target", "url"} for key in (part.split("=", 1)[0] for part in parsed.query.split("&") if part)):
        raise SavedLearningResourceValidationError("invalid_url")
    return value.strip().rstrip("/")


def validate_saved_resource_input(payload: SavedLearningResourceInput) -> SavedLearningResourceInput:
    if payload.free_access_evidence is None or payload.verification_status not in {"verified", "partially_verified"}:
        raise SavedLearningResourceValidationError("unverified_resource")
    try:
        payload.canonical_url = _canonical_url(payload.canonical_url)
        if payload.embed_url:
            payload.embed_url = _canonical_url(payload.embed_url)
    except SavedLearningResourceValidationError:
        raise
    if payload.roadmap_node_id == "":
        payload.roadmap_node_id = None
    return payload


class InMemorySavedLearningResourceRepository:
    def __init__(self) -> None:
        self._records: dict[UUID, SavedLearningResourceRecord] = {}

    def list(self, owner_id: UUID, *, access_token: str | None = None) -> list[SavedLearningResourceRecord]:
        return sorted((record for record in self._records.values() if record.owner_id == owner_id), key=lambda item: (item.updated_at, str(item.id)), reverse=True)

    def create(self, record: SavedLearningResourceRecord, *, access_token: str | None = None) -> SavedLearningResourceRecord:
        if any(item.owner_id == record.owner_id and item.canonical_url == record.canonical_url for item in self._records.values()):
            raise SavedLearningResourceDuplicate()
        self._records[record.id] = record
        return record

    def get(self, owner_id: UUID, resource_id: UUID, *, access_token: str | None = None) -> SavedLearningResourceRecord | None:
        record = self._records.get(resource_id)
        return record if record and record.owner_id == owner_id else None

    def update(self, record: SavedLearningResourceRecord, *, access_token: str | None = None) -> SavedLearningResourceRecord:
        if record.id not in self._records or self._records[record.id].owner_id != record.owner_id:
            raise SavedLearningResourceNotFound()
        self._records[record.id] = record
        return record

    def delete(self, owner_id: UUID, resource_id: UUID, *, access_token: str | None = None) -> bool:
        record = self.get(owner_id, resource_id, access_token=access_token)
        if record is None:
            return False
        del self._records[resource_id]
        return True


class SavedLearningResourceService:
    def __init__(self, repository: SavedLearningResourceRepository, valid_node_ids: set[str]) -> None:
        self._repository = repository
        self._valid_node_ids = valid_node_ids

    def list(self, *, owner_id: UUID, is_anonymous: bool, access_token: str | None = None) -> list[SavedLearningResourceRecord]:
        self._reject_anonymous(is_anonymous)
        return self._repository.list(owner_id, access_token=access_token)

    def save(self, *, owner_id: UUID, is_anonymous: bool, payload: SavedLearningResourceInput, access_token: str | None = None) -> SavedLearningResourceRecord:
        self._reject_anonymous(is_anonymous)
        payload = validate_saved_resource_input(payload)
        self._validate_node(payload.roadmap_node_id)
        now = datetime.now(timezone.utc)
        return self._repository.create(SavedLearningResourceRecord(**payload.model_dump(), owner_id=owner_id, saved_at=now, updated_at=now), access_token=access_token)

    def update(self, *, owner_id: UUID, is_anonymous: bool, resource_id: UUID, changes: Mapping[str, object], access_token: str | None = None) -> SavedLearningResourceRecord:
        self._reject_anonymous(is_anonymous)
        record = self._repository.get(owner_id, resource_id, access_token=access_token)
        if record is None:
            raise SavedLearningResourceNotFound()
        if "private_note" in changes:
            record.private_note = _normalize_safe_text(changes["private_note"])
        if "private_label" in changes:
            record.private_label = _normalize_safe_text(changes["private_label"])
        if "roadmap_node_id" in changes:
            record.roadmap_node_id = _normalize_safe_text(changes["roadmap_node_id"])
            self._validate_node(record.roadmap_node_id)
        record.updated_at = datetime.now(timezone.utc)
        return self._repository.update(record, access_token=access_token)

    def remove(self, *, owner_id: UUID, is_anonymous: bool, resource_id: UUID, access_token: str | None = None) -> None:
        self._reject_anonymous(is_anonymous)
        if not self._repository.delete(owner_id, resource_id, access_token=access_token):
            raise SavedLearningResourceNotFound()

    def _validate_node(self, node_id: str | None) -> None:
        if node_id is not None and node_id not in self._valid_node_ids:
            raise SavedLearningResourceValidationError("roadmap_node_not_found")

    @staticmethod
    def _reject_anonymous(is_anonymous: bool) -> None:
        if is_anonymous:
            raise SavedLearningResourceAnonymousForbidden()
