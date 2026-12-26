from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from apps.api.app.contracts import ProfileUpdateRequest
from packages.domain.profile import (
    InMemoryProfileRepository,
    ProfileAnonymousForbidden,
    ProfileRecord,
    ProfileService,
    learner_profile_context,
    normalize_profile_list,
    normalize_profile_text,
)


USER_ID = UUID("11111111-1111-4111-8111-111111111111")


def test_profile_normalization_is_unicode_aware_bounded_and_deduplicated() -> None:
    assert normalize_profile_text("  ＡＰＩ\u200b\n design  ", max_length=32) == "API design"
    assert normalize_profile_list(
        [" Python ", "python", "Data\nanalysis", "", "ignored"],
        max_items=4,
        max_length=32,
    ) == ["Python", "Data analysis"]


def test_profile_service_creates_partial_profile_for_caller_only() -> None:
    repository = InMemoryProfileRepository()
    service = ProfileService(repository)
    created = service.create_profile(
        user_id=USER_ID,
        is_anonymous=False,
        changes={"role": "developer", "subjects": [" Python ", "python"]},
    )

    assert created.id == USER_ID
    assert created.role == "developer"
    assert created.subjects == ["Python"]
    assert service.get_profile(user_id=USER_ID, is_anonymous=False).id == USER_ID

    with pytest.raises(ProfileAnonymousForbidden):
        service.create_profile(user_id=USER_ID, is_anonymous=True, changes={})


def test_profile_context_is_bounded_preference_data_without_identity_or_secrets() -> None:
    profile = ProfileRecord(
        id=USER_ID,
        role="student",
        subjects=[" Python ", "python"],
        learning_goals=["Build safe APIs"],
        preferred_language=" EN ",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    context = learner_profile_context(profile)
    payload = context.model_dump()

    assert payload["subjects"] == ["Python"]
    assert payload["preferred_language"] == "EN"
    assert "id" not in payload
    assert "owner_id" not in payload
    assert "api_key" not in payload
    assert "prompt" not in payload


def test_profile_contract_rejects_credentials_and_invalid_bounds() -> None:
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"api_key": "secret"})
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"available_study_time_minutes": 1441})
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"role": "administrator"})
