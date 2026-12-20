from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from packages.domain.identity import (
    IdentitySessionService,
    IdentitySessionStore,
    InMemoryIdentitySessionStore,
    RevokedSessionError,
    ExpiredSessionError,
    SessionStatus,
    UnknownSessionError,
)


class FakeClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value

    def advance(self, delta: timedelta) -> None:
        self.value += delta


def make_service() -> tuple[IdentitySessionService, FakeClock, InMemoryIdentitySessionStore]:
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    store = InMemoryIdentitySessionStore()
    return IdentitySessionService(store, session_ttl=timedelta(hours=1), clock=clock), clock, store


def test_anonymous_session_creation_generates_unique_ids_and_associates_principal() -> None:
    service, _, _ = make_service()

    first = service.create_anonymous_session()
    second = service.create_anonymous_session()

    assert first.status is SessionStatus.ACTIVE
    assert first.principal.principal_type == "anonymous"
    assert first.principal.session_id == first.scope.session_id
    assert first.principal.principal_id == first.scope.principal_id
    assert first.scope.session_id != second.scope.session_id
    assert first.scope.principal_id != second.scope.principal_id


def test_active_session_resolution_returns_utc_safe_metadata() -> None:
    service, _, _ = make_service()
    created = service.create_anonymous_session()

    resolved = service.resolve_active_session(created.scope.session_id)

    assert resolved.status is SessionStatus.ACTIVE
    assert resolved.created_at.tzinfo == timezone.utc
    assert resolved.expires_at.tzinfo == timezone.utc
    assert set(resolved.model_dump()) == {
        "principal",
        "scope",
        "created_at",
        "expires_at",
        "revoked_at",
        "status",
    }


def test_unknown_session_is_rejected() -> None:
    service, _, _ = make_service()

    with pytest.raises(UnknownSessionError, match="was not found"):
        service.resolve_active_session(str(uuid4()))


def test_expired_session_is_rejected() -> None:
    service, clock, _ = make_service()
    created = service.create_anonymous_session()
    clock.advance(timedelta(hours=1))

    with pytest.raises(ExpiredSessionError, match="has expired"):
        service.resolve_active_session(created.scope.session_id)


def test_revoked_session_is_rejected() -> None:
    service, _, _ = make_service()
    created = service.create_anonymous_session()

    revoked = service.revoke_session(created.scope.session_id)

    assert revoked.status is SessionStatus.REVOKED
    with pytest.raises(RevokedSessionError, match="has been revoked"):
        service.resolve_active_session(created.scope.session_id)


def test_session_rotation_changes_session_id_but_preserves_principal_ownership() -> None:
    service, _, _ = make_service()
    created = service.create_anonymous_session()

    rotated = service.rotate_session(created.scope.session_id)

    assert rotated.scope.session_id != created.scope.session_id
    assert rotated.principal.session_id != created.principal.session_id
    assert rotated.scope.principal_id == created.scope.principal_id
    assert rotated.principal.principal_id == created.principal.principal_id
    with pytest.raises(RevokedSessionError):
        service.resolve_active_session(created.scope.session_id)
    assert service.resolve_active_session(rotated.scope.session_id).status is SessionStatus.ACTIVE


def test_two_anonymous_sessions_are_isolated() -> None:
    service, _, _ = make_service()
    first = service.create_anonymous_session()
    second = service.create_anonymous_session()

    service.revoke_session(first.scope.session_id)

    assert service.resolve_active_session(second.scope.session_id).status is SessionStatus.ACTIVE
    with pytest.raises(RevokedSessionError):
        service.resolve_active_session(first.scope.session_id)


def test_service_uses_the_identity_session_store_protocol() -> None:
    store = InMemoryIdentitySessionStore()
    assert isinstance(store, IdentitySessionStore)
    service, _, _ = make_service()
    assert isinstance(service, IdentitySessionService)


def test_metadata_serialization_contains_no_secret_or_token_fields() -> None:
    service, _, _ = make_service()
    metadata = service.create_anonymous_session()
    serialized = metadata.model_dump(mode="json")

    assert "access_token" not in serialized
    assert "service_role_key" not in serialized
    assert "provider_api_key" not in serialized
