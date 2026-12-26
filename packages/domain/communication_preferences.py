from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Mapping, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .profile import normalize_profile_text

UpdateFrequency = Literal["weekly", "monthly"]


class CommunicationPreferencesError(ValueError):
    pass


class CommunicationPreferencesAnonymousForbidden(CommunicationPreferencesError):
    pass


class CommunicationPreferencesProviderUnavailable(CommunicationPreferencesError):
    pass


class CommunicationPreferencesRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: UUID
    newsletter_opt_in: bool = False
    learning_updates_opt_in: bool = False
    product_updates_opt_in: bool = False
    preferred_language: str = Field(default="en", min_length=2, max_length=32)
    update_frequency: UpdateFrequency = "monthly"
    consent_updated_at: datetime | None = None
    updated_at: datetime


class CommunicationPreferencesRepository(Protocol):
    def get(self, owner_id: UUID, *, access_token: str | None = None) -> CommunicationPreferencesRecord | None: ...
    def upsert(self, record: CommunicationPreferencesRecord, *, access_token: str | None = None) -> CommunicationPreferencesRecord: ...
    def delete(self, owner_id: UUID, *, access_token: str | None = None, request_id: str = "privacy-delete") -> bool: ...


class InMemoryCommunicationPreferencesRepository:
    def __init__(self) -> None:
        self._records: dict[UUID, CommunicationPreferencesRecord] = {}

    def get(self, owner_id: UUID, *, access_token: str | None = None) -> CommunicationPreferencesRecord | None:
        return self._records.get(owner_id)

    def upsert(self, record: CommunicationPreferencesRecord, *, access_token: str | None = None) -> CommunicationPreferencesRecord:
        self._records[record.owner_id] = record
        return record

    def delete(self, owner_id: UUID, *, access_token: str | None = None, request_id: str = "privacy-delete") -> bool:
        return self._records.pop(owner_id, None) is not None


class CommunicationPreferencesService:
    def __init__(self, repository: CommunicationPreferencesRepository) -> None:
        self._repository = repository

    def get(self, *, owner_id: UUID, is_anonymous: bool, access_token: str | None = None) -> CommunicationPreferencesRecord:
        record = self.get_persisted(owner_id=owner_id, is_anonymous=is_anonymous, access_token=access_token)
        return record or self._default(owner_id)

    def get_persisted(self, *, owner_id: UUID, is_anonymous: bool, access_token: str | None = None) -> CommunicationPreferencesRecord | None:
        self._reject_anonymous(is_anonymous)
        return self._repository.get(owner_id, access_token=access_token)

    def update(
        self,
        *,
        owner_id: UUID,
        is_anonymous: bool,
        changes: Mapping[str, object],
        access_token: str | None = None,
    ) -> CommunicationPreferencesRecord:
        self._reject_anonymous(is_anonymous)
        current = self._repository.get(owner_id, access_token=access_token)
        now = datetime.now(timezone.utc)
        values = current.model_dump() if current else self._default(owner_id).model_dump()
        values.update({key: value for key, value in changes.items() if key in {
            "newsletter_opt_in", "learning_updates_opt_in", "product_updates_opt_in",
            "preferred_language", "update_frequency",
        }})
        values["preferred_language"] = normalize_profile_text(str(values.get("preferred_language", "en")), max_length=32).casefold() or "en"
        values["consent_updated_at"] = now
        values["updated_at"] = now
        values["owner_id"] = owner_id
        return self._repository.upsert(CommunicationPreferencesRecord.model_validate(values), access_token=access_token)

    def delete(self, *, owner_id: UUID, is_anonymous: bool, access_token: str | None = None, request_id: str = "privacy-delete") -> bool:
        self._reject_anonymous(is_anonymous)
        return self._repository.delete(owner_id, access_token=access_token, request_id=request_id)

    @staticmethod
    def _default(owner_id: UUID) -> CommunicationPreferencesRecord:
        return CommunicationPreferencesRecord(owner_id=owner_id, updated_at=datetime.now(timezone.utc))

    @staticmethod
    def _reject_anonymous(is_anonymous: bool) -> None:
        if is_anonymous:
            raise CommunicationPreferencesAnonymousForbidden()
