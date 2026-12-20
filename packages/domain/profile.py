from __future__ import annotations

from datetime import datetime
from typing import Mapping, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ProfileRecord(BaseModel):
    """Safe persisted profile data; no authentication material is permitted."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    display_name: str | None = None
    avatar_url: str | None = None
    created_at: datetime
    updated_at: datetime


class ProfileRepositoryError(Exception):
    """Base class for provider-neutral profile persistence failures."""


class ProfileProviderTimeout(ProfileRepositoryError):
    pass


class ProfileProviderUnavailable(ProfileRepositoryError):
    pass


class ProfileRepository(Protocol):
    def get(self, user_id: UUID, *, access_token: str | None = None) -> ProfileRecord | None: ...

    def update(
        self,
        user_id: UUID,
        changes: Mapping[str, str | None],
        *,
        access_token: str | None = None,
    ) -> ProfileRecord | None: ...


class InMemoryProfileRepository:
    """Deterministic repository for local/test composition and service tests."""

    def __init__(self, initial: Mapping[UUID, ProfileRecord] | None = None) -> None:
        self._profiles = dict(initial or {})

    def put(self, profile: ProfileRecord) -> None:
        self._profiles[profile.id] = profile

    def get(self, user_id: UUID, *, access_token: str | None = None) -> ProfileRecord | None:
        return self._profiles.get(user_id)

    def update(
        self,
        user_id: UUID,
        changes: Mapping[str, str | None],
        *,
        access_token: str | None = None,
    ) -> ProfileRecord | None:
        current = self._profiles.get(user_id)
        if current is None:
            return None
        updated = current.model_copy(update={**changes, "updated_at": datetime.now(current.created_at.tzinfo)})
        self._profiles[user_id] = updated
        return updated


class ProfileService:
    """Application service enforcing profile ownership and anonymous-user policy."""

    def __init__(self, repository: ProfileRepository) -> None:
        self._repository = repository

    def get_profile(
        self,
        *,
        user_id: UUID,
        is_anonymous: bool,
        access_token: str | None = None,
    ) -> ProfileRecord:
        self._reject_anonymous(is_anonymous)
        profile = self._repository.get(user_id, access_token=access_token)
        if profile is None:
            raise ProfileNotFound()
        return profile

    def update_profile(
        self,
        *,
        user_id: UUID,
        is_anonymous: bool,
        changes: Mapping[str, str | None],
        access_token: str | None = None,
    ) -> ProfileRecord:
        self._reject_anonymous(is_anonymous)
        profile = self._repository.update(user_id, changes, access_token=access_token)
        if profile is None:
            raise ProfileNotFound()
        return profile

    @staticmethod
    def _reject_anonymous(is_anonymous: bool) -> None:
        if is_anonymous:
            raise ProfileAnonymousForbidden()


class ProfileAnonymousForbidden(ProfileRepositoryError):
    pass


class ProfileNotFound(ProfileRepositoryError):
    pass
