from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from packages.domain.quota import (
    InMemoryQuotaRepository,
    InvalidQuotaAmount,
    QuotaBackendUnavailable,
    QuotaConfigurationInvalid,
    QuotaKind,
    QuotaPrincipal,
    QuotaService,
    RequestQuotaExceeded,
    TokenQuotaExceeded,
)


class Clock:
    def __init__(self) -> None:
        self.value = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, delta: timedelta) -> None:
        self.value += delta


def principal(kind: str, value: str, session: str | None = None) -> QuotaPrincipal:
    return QuotaPrincipal(
        principal_type=kind,
        principal_id=UUID(value),
        session_id=UUID(session) if session else None,
    )


def service(limit: int = 2, tokens: int = 100) -> tuple[QuotaService, Clock]:
    clock = Clock()
    return QuotaService(
        InMemoryQuotaRepository(),
        request_limit_per_minute=limit,
        token_limit_per_day=tokens,
        clock=clock,
    ), clock


def test_anonymous_sessions_have_independent_request_buckets() -> None:
    quota, _ = service(limit=1)
    first = principal("anonymous", "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000011")
    second = principal("anonymous", "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000022")

    quota.admit_request(first)
    quota.admit_request(second)
    with pytest.raises(RequestQuotaExceeded):
        quota.admit_request(first)


def test_authenticated_principals_have_independent_buckets() -> None:
    quota, _ = service(limit=1)
    first = principal("authenticated", "00000000-0000-0000-0000-000000000001")
    second = principal("authenticated", "00000000-0000-0000-0000-000000000002")

    quota.admit_request(first)
    quota.admit_request(second)
    assert quota.request_status(second).remaining == 0


def test_request_rejection_reports_retry_timing() -> None:
    quota, clock = service(limit=1)
    caller = principal("authenticated", "00000000-0000-0000-0000-000000000001")
    quota.admit_request(caller, request_id="request-1")

    with pytest.raises(RequestQuotaExceeded):
        quota.admit_request(caller, request_id="request-2")
    status = quota.request_status(caller, request_id="request-3")
    assert status.quota_kind is QuotaKind.REQUEST
    assert status.remaining == 0
    assert status.retry is not None
    assert status.retry.retry_after_seconds == 60
    clock.advance(timedelta(minutes=1))
    assert quota.admit_request(caller).admitted is True


def test_token_reservation_finalization_and_release() -> None:
    quota, _ = service(tokens=100)
    caller = principal("authenticated", "00000000-0000-0000-0000-000000000001")

    reservation = quota.reserve_tokens(caller, 60, request_id="request-1")
    assert reservation.quota.remaining == 40
    finalized = quota.finalize_tokens(caller, reservation.reservation_id, 40)
    assert finalized.used == 40
    assert finalized.reserved == 0
    assert finalized.remaining == 60

    second = quota.reserve_tokens(caller, 50)
    released = quota.release_tokens(caller, second.reservation_id)
    assert released.used == 40
    assert released.reserved == 0
    assert released.remaining == 60


def test_token_quota_rejection_and_invalid_amounts_are_typed() -> None:
    quota, _ = service(tokens=10)
    caller = principal("authenticated", "00000000-0000-0000-0000-000000000001")
    with pytest.raises(InvalidQuotaAmount):
        quota.reserve_tokens(caller, 0)
    quota.reserve_tokens(caller, 10)
    with pytest.raises(TokenQuotaExceeded):
        quota.reserve_tokens(caller, 1)


def test_configuration_and_backend_failures_are_not_unlimited() -> None:
    with pytest.raises(QuotaConfigurationInvalid):
        QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=0, token_limit_per_day=1)

    class UnavailableRepository:
        def request_count(self, key, now):
            raise QuotaBackendUnavailable()

    quota = QuotaService(UnavailableRepository(), request_limit_per_minute=1, token_limit_per_day=1)
    with pytest.raises(QuotaBackendUnavailable) as error:
        quota.admit_request(principal("authenticated", "00000000-0000-0000-0000-000000000001"))
    assert "token" not in str(error.value).lower()


def test_quota_identity_rejects_ip_and_secret_fields() -> None:
    with pytest.raises(ValidationError):
        QuotaPrincipal(
            principal_type="anonymous",
            principal_id=UUID("00000000-0000-0000-0000-000000000001"),
            session_id=UUID("00000000-0000-0000-0000-000000000011"),
            ip_address="192.0.2.1",
        )
    serialized = principal(
        "anonymous",
        "00000000-0000-0000-0000-000000000001",
        "00000000-0000-0000-0000-000000000011",
    ).model_dump_json()
    assert "token" not in serialized
    assert "cookie" not in serialized


def test_supabase_anonymous_quota_identity_uses_auth_user_when_no_local_session() -> None:
    caller = QuotaPrincipal(
        principal_type="anonymous",
        principal_id=UUID("00000000-0000-0000-0000-000000000001"),
    )

    assert caller.quota_key() == "anonymous-user:00000000-0000-0000-0000-000000000001"
