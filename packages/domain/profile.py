from __future__ import annotations

from datetime import datetime, timezone
import re
import unicodedata
from typing import Literal, Mapping, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


UsageType = Literal["personal", "team"]
ProfileRole = Literal["student", "developer", "researcher", "teacher", "other"]
StudyField = Literal["development", "data", "ai", "cybersecurity", "web", "backend", "other"]
LearningLevel = Literal["beginner", "intermediate", "advanced", "unknown"]
ExplanationStyle = Literal["clear", "conversational", "technical", "socratic", "concise"]


def normalize_profile_text(value: str, *, max_length: int) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    normalized = "".join(
        " " if unicodedata.category(character) in {"Cc", "Cf"} else character
        for character in normalized
    )
    return re.sub(r"\s+", " ", normalized).strip()[:max_length]


def normalize_profile_list(values: list[str], *, max_items: int, max_length: int) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values[:max_items]:
        normalized = normalize_profile_text(value, max_length=max_length)
        key = normalized.casefold()
        if normalized and key not in seen:
            result.append(normalized)
            seen.add(key)
    return result


class ProfileRecord(BaseModel):
    """Safe persisted profile data; no authentication material is permitted."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    display_name: str | None = None
    avatar_url: str | None = None
    usage_type: UsageType = "personal"
    role: ProfileRole = "student"
    study_field: StudyField = "other"
    current_level: LearningLevel = "unknown"
    subjects: list[str] = Field(default_factory=list, max_length=10)
    learning_goals: list[str] = Field(default_factory=list, max_length=5)
    preferred_language: str = Field(default="en", min_length=2, max_length=32)
    explanation_style: ExplanationStyle = "clear"
    available_study_time_minutes: int | None = Field(default=None, ge=0, le=1_440)
    learning_preferences: list[str] = Field(default_factory=list, max_length=8)
    onboarding_completed: bool = False
    created_at: datetime
    updated_at: datetime


class LearnerProfileContext(BaseModel):
    """Bounded preference projection for internal educational consumers."""

    model_config = ConfigDict(extra="forbid")

    usage_type: UsageType
    role: ProfileRole
    study_field: StudyField
    current_level: LearningLevel
    subjects: list[str] = Field(max_length=10)
    learning_goals: list[str] = Field(max_length=5)
    preferred_language: str = Field(min_length=2, max_length=32)
    explanation_style: ExplanationStyle
    available_study_time_minutes: int | None = Field(default=None, ge=0, le=1_440)
    learning_preferences: list[str] = Field(max_length=8)


def learner_profile_context(profile: ProfileRecord) -> LearnerProfileContext:
    return LearnerProfileContext(
        usage_type=profile.usage_type,
        role=profile.role,
        study_field=profile.study_field,
        current_level=profile.current_level,
        subjects=normalize_profile_list(profile.subjects, max_items=10, max_length=64),
        learning_goals=normalize_profile_list(profile.learning_goals, max_items=5, max_length=240),
        preferred_language=normalize_profile_text(profile.preferred_language, max_length=32) or "en",
        explanation_style=profile.explanation_style,
        available_study_time_minutes=profile.available_study_time_minutes,
        learning_preferences=normalize_profile_list(profile.learning_preferences, max_items=8, max_length=64),
    )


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
        changes: Mapping[str, object],
        *,
        access_token: str | None = None,
    ) -> ProfileRecord | None: ...

    def create(self, profile: ProfileRecord, *, access_token: str | None = None) -> ProfileRecord: ...
    def delete(self, user_id: UUID, *, access_token: str | None = None, request_id: str = "privacy-delete") -> bool: ...


class InMemoryProfileRepository:
    """Deterministic repository for local/test composition and service tests."""

    def __init__(self, initial: Mapping[UUID, ProfileRecord] | None = None) -> None:
        self._profiles = dict(initial or {})

    def put(self, profile: ProfileRecord) -> None:
        self._profiles[profile.id] = profile

    def get(self, user_id: UUID, *, access_token: str | None = None) -> ProfileRecord | None:
        return self._profiles.get(user_id)

    def create(self, profile: ProfileRecord, *, access_token: str | None = None) -> ProfileRecord:
        if profile.id in self._profiles:
            return self._profiles[profile.id]
        self._profiles[profile.id] = profile
        return profile

    def update(
        self,
        user_id: UUID,
        changes: Mapping[str, object],
        *,
        access_token: str | None = None,
    ) -> ProfileRecord | None:
        current = self._profiles.get(user_id)
        if current is None:
            return None
        updated = current.model_copy(update={**changes, "updated_at": datetime.now(current.created_at.tzinfo)})
        self._profiles[user_id] = updated
        return updated

    def delete(self, user_id: UUID, *, access_token: str | None = None, request_id: str = "privacy-delete") -> bool:
        return self._profiles.pop(user_id, None) is not None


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
        changes: Mapping[str, object],
        access_token: str | None = None,
    ) -> ProfileRecord:
        self._reject_anonymous(is_anonymous)
        profile = self._repository.update(
            user_id,
            self._normalize_changes(changes),
            access_token=access_token,
        )
        if profile is None:
            raise ProfileNotFound()
        return profile

    def create_profile(
        self,
        *,
        user_id: UUID,
        is_anonymous: bool,
        changes: Mapping[str, object],
        access_token: str | None = None,
    ) -> ProfileRecord:
        self._reject_anonymous(is_anonymous)
        existing = self._repository.get(user_id, access_token=access_token)
        if existing is not None:
            return existing
        now = datetime.now(timezone.utc)
        profile = ProfileRecord(
            id=user_id,
            created_at=now,
            updated_at=now,
            **self._normalize_changes(changes),
        )
        return self._repository.create(profile, access_token=access_token)

    def delete_profile(self, *, user_id: UUID, is_anonymous: bool, access_token: str | None = None, request_id: str = "privacy-delete") -> bool:
        self._reject_anonymous(is_anonymous)
        return self._repository.delete(user_id, access_token=access_token, request_id=request_id)

    @staticmethod
    def _normalize_changes(changes: Mapping[str, object]) -> dict[str, object]:
        normalized = dict(changes)
        for name, limit, maximum in (
            ("subjects", 10, 64),
            ("learning_goals", 5, 240),
            ("learning_preferences", 8, 64),
        ):
            if name in normalized and normalized[name] is not None:
                normalized[name] = normalize_profile_list(list(normalized[name]), max_items=limit, max_length=maximum)
        for name, maximum in (("preferred_language", 32),):
            if name in normalized and normalized[name] is not None:
                normalized[name] = normalize_profile_text(str(normalized[name]), max_length=maximum) or "en"
        return normalized

    @staticmethod
    def _reject_anonymous(is_anonymous: bool) -> None:
        if is_anonymous:
            raise ProfileAnonymousForbidden()


class ProfileAnonymousForbidden(ProfileRepositoryError):
    pass


class ProfileNotFound(ProfileRepositoryError):
    pass
