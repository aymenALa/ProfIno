from datetime import datetime, timezone
from uuid import UUID

import pytest

from apps.api.app.contracts import CommunicationPreferencesUpdateRequest
from apps.api.app.config import AuthBackend, Environment, Settings
from packages.domain.communication_preferences import (
    CommunicationPreferencesAnonymousForbidden,
    CommunicationPreferencesService,
    InMemoryCommunicationPreferencesRepository,
)
from packages.db.communication_preferences_repository import SupabaseCommunicationPreferencesRepository, _build_client
from packages.db.deletion_diagnostics import response_shape, status_class


USER_ID = UUID("11111111-1111-4111-8111-111111111111")


def test_preferences_default_to_opt_out_and_updates_are_idempotent() -> None:
    service = CommunicationPreferencesService(InMemoryCommunicationPreferencesRepository())
    initial = service.get(owner_id=USER_ID, is_anonymous=False)
    assert not initial.newsletter_opt_in
    assert not initial.learning_updates_opt_in
    updated = service.update(
        owner_id=USER_ID,
        is_anonymous=False,
        changes={"newsletter_opt_in": True, "preferred_language": "  FR ", "update_frequency": "weekly"},
    )
    assert updated.newsletter_opt_in is True
    assert updated.preferred_language == "fr"
    assert updated.update_frequency == "weekly"
    opted_out = service.update(owner_id=USER_ID, is_anonymous=False, changes={"newsletter_opt_in": False, "learning_updates_opt_in": False, "product_updates_opt_in": False})
    assert opted_out.newsletter_opt_in is False


def test_persisted_preferences_are_distinguished_from_safe_default() -> None:
    service = CommunicationPreferencesService(InMemoryCommunicationPreferencesRepository())
    assert service.get_persisted(owner_id=USER_ID, is_anonymous=False) is None
    assert service.get(owner_id=USER_ID, is_anonymous=False).newsletter_opt_in is False


def test_preferences_reject_anonymous_and_unknown_fields() -> None:
    service = CommunicationPreferencesService(InMemoryCommunicationPreferencesRepository())
    with pytest.raises(CommunicationPreferencesAnonymousForbidden):
        service.get(owner_id=USER_ID, is_anonymous=True)
    with pytest.raises(Exception):
        CommunicationPreferencesUpdateRequest.model_validate({"owner_id": str(USER_ID)})
    with pytest.raises(Exception):
        CommunicationPreferencesUpdateRequest.model_validate({"update_frequency": "daily"})


class _DeleteQuery:
    def __init__(self) -> None:
        self.deleted = False
        self.present = True
        self.predicate: tuple[str, str] | None = None

    def select(self, columns: str):
        return self

    def maybe_single(self):
        return self

    def delete(self):
        self.deleted = True
        return self

    def eq(self, name: str, value: str):
        self.predicate = (name, value)
        return self

    def execute(self):
        if self.deleted:
            self.present = False
            return type("Response", (), {"data": []})()
        if self.present:
            return type("Response", (), {"data": {"owner_id": str(USER_ID)}})()
        return type("Response", (), {"data": []})()


class _DeleteClient:
    def __init__(self, query: _DeleteQuery) -> None:
        self.query = query

    def table(self, name: str):
        assert name == "communication_preferences"
        return self.query


def test_supabase_preferences_delete_forwards_caller_token_and_owner_predicate() -> None:
    query = _DeleteQuery()
    tokens: list[str] = []
    repository = SupabaseCommunicationPreferencesRepository(
        object(),
        client_builder=lambda token: (tokens.append(token) or _DeleteClient(query)),
    )

    assert repository.delete(USER_ID, access_token="caller-access-token") is True
    assert query.deleted is True
    assert query.predicate == ("owner_id", str(USER_ID))
    assert tokens == ["caller-access-token"]


def test_supabase_preferences_delete_returns_false_when_already_empty() -> None:
    query = _DeleteQuery()
    query.present = False
    repository = SupabaseCommunicationPreferencesRepository(
        object(), client_builder=lambda token: _DeleteClient(query)
    )
    assert repository.delete(USER_ID, access_token="caller-access-token") is False


def test_supabase_client_uses_supported_httpx_client_option() -> None:
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )
    assert _build_client(settings, "caller-access-token") is not None


def test_supabase_preferences_delete_maps_provider_failure_without_details() -> None:
    class FailingQuery(_DeleteQuery):
        def execute(self):
            raise TimeoutError("private token detail")

    repository = SupabaseCommunicationPreferencesRepository(
        object(), client_builder=lambda token: _DeleteClient(FailingQuery())
    )
    with pytest.raises(Exception) as error:
        repository.delete(USER_ID, access_token="caller-access-token")
    assert "private token detail" not in str(error.value)


def test_preferences_delete_diagnostic_metadata_handles_empty_200_and_204() -> None:
    assert response_shape(type("Response", (), {"data": [], "status_code": 200})()) == "list_empty"
    assert response_shape(type("Response", (), {"data": None, "status_code": 204})()) == "empty"
    assert status_class(type("Response", (), {"data": None, "status_code": 204})()) == "2xx"
