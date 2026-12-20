from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


UTC = timezone.utc


class QuotaKind(StrEnum):
    REQUEST = "request"
    TOKEN = "token"


class QuotaError(Exception):
    """Base class for safe quota and rate-limit failures."""


class RequestQuotaExceeded(QuotaError):
    def __init__(self, status: QuotaStatus) -> None:
        self.status = status
        super().__init__("Request quota exceeded.")


class TokenQuotaExceeded(QuotaError):
    def __init__(self, status: QuotaStatus) -> None:
        self.status = status
        super().__init__("Token quota exceeded.")


class InvalidQuotaAmount(QuotaError):
    pass


class QuotaBackendUnavailable(QuotaError):
    pass


class QuotaConfigurationInvalid(QuotaError):
    pass


class QuotaPrincipal(BaseModel):
    """Identity input for quota keys; no credential material is accepted."""

    model_config = ConfigDict(extra="forbid")

    principal_type: str = Field(min_length=1, max_length=32)
    principal_id: UUID
    session_id: UUID | None = None

    def quota_key(self) -> str:
        if self.principal_type == "anonymous":
            if self.session_id is not None:
                return f"anonymous-session:{self.session_id}"
            # Supabase Anonymous Auth has a stable Auth UUID but no local
            # profino_session cookie. Keep that identity isolated for quotas.
            return f"anonymous-user:{self.principal_id}"
        if self.principal_type in {"authenticated", "service", "operator", "administrator"}:
            return f"{self.principal_type}:{self.principal_id}"
        raise QuotaConfigurationInvalid("Unsupported quota principal type.")


class RetryMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retry_after_seconds: int = Field(ge=0)
    retry_at: datetime


class QuotaStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quota_kind: QuotaKind
    limit: int = Field(ge=1)
    used: int = Field(ge=0)
    reserved: int = Field(ge=0)
    remaining: int = Field(ge=0)
    retry: RetryMetadata | None = None
    request_id: str | None = None


class QuotaDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    admitted: bool
    quota: QuotaStatus


class QuotaReservation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reservation_id: UUID
    amount: int = Field(gt=0)
    quota: QuotaStatus


class QuotaUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quota_kind: QuotaKind
    used: int = Field(ge=0)
    reserved: int = Field(ge=0)
    remaining: int = Field(ge=0)
    request_id: str | None = None


class QuotaRepository(Protocol):
    """Storage port; durable implementations must make check/update atomic."""

    def request_count(self, key: str, now: datetime) -> int: ...

    def record_request(self, key: str, now: datetime) -> None: ...

    def token_totals(self, key: str, now: datetime) -> tuple[int, int]: ...

    def create_token_reservation(self, key: str, amount: int, now: datetime) -> UUID: ...

    def finalize_token_reservation(self, key: str, reservation_id: UUID, actual: int, now: datetime) -> None: ...

    def release_token_reservation(self, key: str, reservation_id: UUID, now: datetime) -> None: ...


@dataclass
class _TokenReservation:
    amount: int
    created_at: datetime


@dataclass
class InMemoryQuotaRepository:
    """Deterministic process-local adapter; not suitable for multi-instance production."""

    request_events: dict[str, list[datetime]] = field(default_factory=dict)
    token_usage: dict[str, tuple[int, int]] = field(default_factory=dict)
    reservations: dict[tuple[str, UUID], _TokenReservation] = field(default_factory=dict)

    def request_count(self, key: str, now: datetime) -> int:
        self._prune_requests(key, now)
        return len(self.request_events.get(key, []))

    def record_request(self, key: str, now: datetime) -> None:
        self._prune_requests(key, now)
        self.request_events.setdefault(key, []).append(now)

    def token_totals(self, key: str, now: datetime) -> tuple[int, int]:
        self._prune_tokens(key, now)
        used, reserved = self.token_usage.get(key, (0, 0))
        return used, reserved

    def create_token_reservation(self, key: str, amount: int, now: datetime) -> UUID:
        reservation_id = uuid4()
        self.reservations[(key, reservation_id)] = _TokenReservation(amount=amount, created_at=now)
        used, reserved = self.token_totals(key, now)
        self.token_usage[key] = (used, reserved + amount)
        return reservation_id

    def finalize_token_reservation(self, key: str, reservation_id: UUID, actual: int, now: datetime) -> None:
        reservation = self.reservations.pop((key, reservation_id), None)
        if reservation is None:
            raise QuotaBackendUnavailable("Token reservation was not found.")
        used, reserved = self.token_totals(key, now)
        self.token_usage[key] = (used + actual, max(0, reserved - reservation.amount))

    def release_token_reservation(self, key: str, reservation_id: UUID, now: datetime) -> None:
        reservation = self.reservations.pop((key, reservation_id), None)
        if reservation is None:
            raise QuotaBackendUnavailable("Token reservation was not found.")
        used, reserved = self.token_totals(key, now)
        self.token_usage[key] = (used, max(0, reserved - reservation.amount))

    def _prune_requests(self, key: str, now: datetime) -> None:
        cutoff = now - timedelta(minutes=1)
        events = [event for event in self.request_events.get(key, []) if event > cutoff]
        if events:
            self.request_events[key] = events
        else:
            self.request_events.pop(key, None)

    def _prune_tokens(self, key: str, now: datetime) -> None:
        day = now.date()
        existing = self.token_usage.get(key)
        marker = getattr(self, "_token_days", {}).get(key)
        if marker != day:
            if not hasattr(self, "_token_days"):
                self._token_days: dict[str, object] = {}
            self._token_days[key] = day
            self.token_usage[key] = (0, 0)
        elif existing is None:
            self.token_usage[key] = (0, 0)


class QuotaService:
    """Policy service separating request admission from token budgeting."""

    def __init__(
        self,
        repository: QuotaRepository,
        *,
        request_limit_per_minute: int,
        token_limit_per_day: int,
        clock=None,
    ) -> None:
        if request_limit_per_minute <= 0 or token_limit_per_day <= 0:
            raise QuotaConfigurationInvalid("Quota limits must be positive.")
        self._repository = repository
        self._request_limit = request_limit_per_minute
        self._token_limit = token_limit_per_day
        self._clock = clock or (lambda: datetime.now(UTC))

    def admit_request(self, principal: QuotaPrincipal, *, request_id: str | None = None) -> QuotaDecision:
        now = self._now()
        key = principal.quota_key()
        used = self._repository.request_count(key, now)
        if used >= self._request_limit:
            status = self._request_status(key, used, now, request_id=request_id)
            raise RequestQuotaExceeded(status)
        self._repository.record_request(key, now)
        status = self._request_status(key, used + 1, now, request_id=request_id)
        return QuotaDecision(admitted=True, quota=status)

    def request_status(self, principal: QuotaPrincipal, *, request_id: str | None = None) -> QuotaStatus:
        now = self._now()
        return self._request_status(
            principal.quota_key(),
            self._repository.request_count(principal.quota_key(), now),
            now,
            request_id=request_id,
        )

    def reserve_tokens(
        self,
        principal: QuotaPrincipal,
        amount: int,
        *,
        request_id: str | None = None,
    ) -> QuotaReservation:
        self._validate_amount(amount)
        now = self._now()
        key = principal.quota_key()
        used, reserved = self._repository.token_totals(key, now)
        if used + reserved + amount > self._token_limit:
            status = self._token_status(used, reserved, now, request_id=request_id)
            raise TokenQuotaExceeded(status)
        reservation_id = self._repository.create_token_reservation(key, amount, now)
        return QuotaReservation(
            reservation_id=reservation_id,
            amount=amount,
            quota=self._token_status(used, reserved + amount, now, request_id=request_id),
        )

    def finalize_tokens(
        self,
        principal: QuotaPrincipal,
        reservation_id: UUID,
        actual: int,
        *,
        request_id: str | None = None,
    ) -> QuotaUsage:
        self._validate_amount(actual, allow_zero=True)
        now = self._now()
        key = principal.quota_key()
        used, reserved = self._repository.token_totals(key, now)
        reservation = self._repository.reservations.get((key, reservation_id)) if isinstance(self._repository, InMemoryQuotaRepository) else None
        if reservation is not None and actual > reservation.amount:
            raise InvalidQuotaAmount("Final token usage cannot exceed the reservation.")
        self._repository.finalize_token_reservation(key, reservation_id, actual, now)
        new_used, new_reserved = self._repository.token_totals(key, now)
        return self._usage(QuotaKind.TOKEN, new_used, new_reserved, request_id=request_id)

    def release_tokens(
        self,
        principal: QuotaPrincipal,
        reservation_id: UUID,
        *,
        request_id: str | None = None,
    ) -> QuotaUsage:
        now = self._now()
        key = principal.quota_key()
        self._repository.release_token_reservation(key, reservation_id, now)
        used, reserved = self._repository.token_totals(key, now)
        return self._usage(QuotaKind.TOKEN, used, reserved, request_id=request_id)

    def token_status(self, principal: QuotaPrincipal, *, request_id: str | None = None) -> QuotaStatus:
        now = self._now()
        used, reserved = self._repository.token_totals(principal.quota_key(), now)
        return self._token_status(used, reserved, now, request_id=request_id)

    def _request_status(self, key: str, used: int, now: datetime, *, request_id: str | None) -> QuotaStatus:
        retry = None
        if used >= self._request_limit:
            events = self._repository.request_events.get(key, []) if isinstance(self._repository, InMemoryQuotaRepository) else []
            oldest = events[0] if events else now
            retry = self._retry(oldest + timedelta(minutes=1), now)
        return QuotaStatus(
            quota_kind=QuotaKind.REQUEST,
            limit=self._request_limit,
            used=used,
            reserved=0,
            remaining=max(0, self._request_limit - used),
            retry=retry,
            request_id=request_id,
        )

    def _token_status(self, used: int, reserved: int, now: datetime, *, request_id: str | None) -> QuotaStatus:
        retry = None
        if used + reserved >= self._token_limit:
            tomorrow = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
            retry = self._retry(tomorrow, now)
        return QuotaStatus(
            quota_kind=QuotaKind.TOKEN,
            limit=self._token_limit,
            used=used,
            reserved=reserved,
            remaining=max(0, self._token_limit - used - reserved),
            retry=retry,
            request_id=request_id,
        )

    def _usage(self, kind: QuotaKind, used: int, reserved: int, *, request_id: str | None) -> QuotaUsage:
        return QuotaUsage(
            quota_kind=kind,
            used=used,
            reserved=reserved,
            remaining=max(0, self._token_limit - used - reserved) if kind is QuotaKind.TOKEN else max(0, self._request_limit - used),
            request_id=request_id,
        )

    @staticmethod
    def _retry(retry_at: datetime, now: datetime) -> RetryMetadata:
        return RetryMetadata(
            retry_after_seconds=max(0, int((retry_at - now).total_seconds())),
            retry_at=retry_at,
        )

    @staticmethod
    def _validate_amount(amount: int, *, allow_zero: bool = False) -> None:
        if not isinstance(amount, int) or amount < (0 if allow_zero else 1):
            raise InvalidQuotaAmount("Quota amount must be a positive integer.")

    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            raise QuotaConfigurationInvalid("Quota clock must be timezone-aware.")
        return now.astimezone(UTC)
