from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest

from apps.api.app.config import AuthBackend, Environment, Settings
from packages.db.profile_repository import SupabaseProfileRepository
from packages.domain.profile import (
    InMemoryProfileRepository,
    ProfileAnonymousForbidden,
    ProfileNotFound,
    ProfileProviderTimeout,
    ProfileRecord,
    ProfileService,
)


USER_ID = UUID("55555555-5555-4555-8555-555555555555")
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def profile(user_id: UUID = USER_ID) -> ProfileRecord:
    return ProfileRecord(
        id=user_id,
        display_name="Ada",
        avatar_url="https://example.invalid/ada.png",
        created_at=NOW,
        updated_at=NOW,
    )


def test_in_memory_profile_service_gets_and_updates_only_the_supplied_owner() -> None:
    repository = InMemoryProfileRepository({USER_ID: profile()})
    service = ProfileService(repository)

    current = service.get_profile(user_id=USER_ID, is_anonymous=False)
    updated = service.update_profile(
        user_id=USER_ID,
        is_anonymous=False,
        changes={"display_name": "Grace"},
    )

    assert current.display_name == "Ada"
    assert updated.display_name == "Grace"
    with pytest.raises(ProfileNotFound):
        service.get_profile(user_id=UUID("66666666-6666-4666-8666-666666666666"), is_anonymous=False)


def test_anonymous_profile_access_is_rejected_without_touching_repository() -> None:
    service = ProfileService(InMemoryProfileRepository({USER_ID: profile()}))

    with pytest.raises(ProfileAnonymousForbidden):
        service.get_profile(user_id=USER_ID, is_anonymous=True)
    with pytest.raises(ProfileAnonymousForbidden):
        service.update_profile(
            user_id=USER_ID,
            is_anonymous=True,
            changes={"display_name": "Should not persist"},
        )


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, row: dict, *, failure: Exception | None = None) -> None:
        self.row = row
        self.failure = failure
        self.updated: dict | None = None

    def select(self, columns: str):
        return self

    def update(self, values: dict):
        self.updated = values
        return self

    def eq(self, name: str, value: str):
        assert name == "id"
        assert value == str(USER_ID)
        return self

    def maybe_single(self):
        return self

    def execute(self):
        if self.failure:
            raise self.failure
        row = dict(self.row)
        if self.updated:
            row.update(self.updated)
        return FakeResponse(row)


class FakeClient:
    def __init__(self, query: FakeQuery) -> None:
        self.query = query

    def table(self, name: str):
        assert name == "profiles"
        return self.query


def test_supabase_repository_uses_caller_token_and_returns_safe_profile() -> None:
    query = FakeQuery(profile().model_dump(mode="json"))
    tokens: list[str] = []
    repository = SupabaseProfileRepository(
        Settings(
            _env_file=None,
            environment=Environment.TEST,
            auth_backend=AuthBackend.SUPABASE,
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="publishable-placeholder",
        ),
        client_builder=lambda token: (tokens.append(token) or FakeClient(query)),
    )

    loaded = repository.get(USER_ID, access_token="caller-access-token")
    changed = repository.update(
        USER_ID,
        {"display_name": "Updated"},
        access_token="caller-access-token",
    )

    assert loaded is not None and loaded.display_name == "Ada"
    assert changed is not None and changed.display_name == "Updated"
    assert tokens == ["caller-access-token", "caller-access-token"]
    assert "caller-access-token" not in loaded.model_dump_json()


def test_supabase_repository_maps_timeout_without_provider_details() -> None:
    query = FakeQuery(profile().model_dump(mode="json"), failure=TimeoutError("private token detail"))
    repository = SupabaseProfileRepository(
        Settings(
            _env_file=None,
            environment=Environment.TEST,
            auth_backend=AuthBackend.SUPABASE,
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="publishable-placeholder",
        ),
        client_builder=lambda token: FakeClient(query),
    )

    with pytest.raises(ProfileProviderTimeout) as error:
        repository.get(USER_ID, access_token="caller-access-token")
    assert "private token detail" not in str(error.value)
