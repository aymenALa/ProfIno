from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Callable, Protocol, runtime_checkable
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from apps.api.app.contracts import AnonymousPrincipal, AnonymousSessionScope


UTC = timezone.utc
Clock = Callable[[], datetime]


class SessionStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"


class IdentitySessionError(Exception):
    """Base class for safe identity/session domain errors."""


class UnknownSessionError(IdentitySessionError):
    """Raised when a session identifier has no stored session."""


class ExpiredSessionError(IdentitySessionError):
    """Raised when a session has passed its expiration time."""


class RevokedSessionError(IdentitySessionError):
    """Raised when a session was explicitly revoked."""


class AnonymousSessionMetadata(BaseModel):
    """Safe identity metadata; it contains no token or credential material."""

    model_config = ConfigDict(extra="forbid")

    principal: AnonymousPrincipal
    scope: AnonymousSessionScope
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    status: SessionStatus


@dataclass(frozen=True)
class SessionRecord:
    principal: AnonymousPrincipal
    scope: AnonymousSessionScope
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


@runtime_checkable
class IdentitySessionStore(Protocol):
    """Persistence port required by the identity/session service."""

    def create(self, record: SessionRecord) -> None:
        """Persist a new session record."""

    def get(self, session_id: str) -> SessionRecord | None:
        """Return a session record by session ID, if present."""

    def replace(self, session_id: str, record: SessionRecord) -> None:
        """Replace an existing record during safe session rotation."""

    def revoke(self, session_id: str, revoked_at: datetime) -> None:
        """Mark a session as revoked."""


class InMemoryIdentitySessionStore:
    """Development/test-only store; state is process-local and non-durable."""

    def __init__(self) -> None:
        self._records: dict[str, SessionRecord] = {}

    def create(self, record: SessionRecord) -> None:
        self._records[record.scope.session_id] = record

    def get(self, session_id: str) -> SessionRecord | None:
        return self._records.get(session_id)

    def replace(self, session_id: str, record: SessionRecord) -> None:
        if session_id not in self._records:
            raise UnknownSessionError("Anonymous session was not found.")
        self._records.pop(session_id)
        self.create(record)

    def revoke(self, session_id: str, revoked_at: datetime) -> None:
        record = self._records.get(session_id)
        if record is None:
            raise UnknownSessionError("Anonymous session was not found.")
        self._records[session_id] = SessionRecord(
            principal=record.principal,
            scope=record.scope,
            created_at=record.created_at,
            expires_at=record.expires_at,
            revoked_at=revoked_at,
        )


class IdentitySessionService:
    """Application service that depends on the store port, not its storage implementation."""

    def __init__(
        self,
        store: IdentitySessionStore,
        *,
        session_ttl: timedelta = timedelta(hours=24),
        clock: Clock | None = None,
    ) -> None:
        if session_ttl <= timedelta(0):
            raise ValueError("session_ttl must be positive")
        self._store = store
        self._session_ttl = session_ttl
        self._clock = clock or (lambda: datetime.now(UTC))

    def create_anonymous_session(self) -> AnonymousSessionMetadata:
        now = self._now()
        session_id = str(uuid4())
        principal_id = str(uuid4())
        principal = AnonymousPrincipal(
            principal_type="anonymous",
            principal_id=principal_id,
            session_id=session_id,
        )
        scope = AnonymousSessionScope(
            scope_type="anonymous_session",
            principal_id=principal_id,
            session_id=session_id,
        )
        record = SessionRecord(
            principal=principal,
            scope=scope,
            created_at=now,
            expires_at=now + self._session_ttl,
        )
        self._store.create(record)
        return self._metadata(record, now)

    def resolve_active_session(self, session_id: str) -> AnonymousSessionMetadata:
        record = self._get_record(session_id)
        now = self._now()
        if record.revoked_at is not None:
            raise RevokedSessionError("Anonymous session has been revoked.")
        if now >= record.expires_at:
            raise ExpiredSessionError("Anonymous session has expired.")
        return self._metadata(record, now)

    def revoke_session(self, session_id: str) -> AnonymousSessionMetadata:
        record = self._get_record(session_id)
        now = self._now()
        if record.revoked_at is None:
            self._store.revoke(session_id, now)
            record = self._get_record(session_id)
        return self._metadata(record, now)

    def rotate_session(self, session_id: str) -> AnonymousSessionMetadata:
        current = self.resolve_active_session(session_id)
        now = self._now()
        new_session_id = str(uuid4())
        principal = AnonymousPrincipal(
            principal_type="anonymous",
            principal_id=current.principal.principal_id,
            session_id=new_session_id,
        )
        scope = AnonymousSessionScope(
            scope_type="anonymous_session",
            principal_id=current.principal.principal_id,
            session_id=new_session_id,
        )
        rotated = SessionRecord(
            principal=principal,
            scope=scope,
            created_at=now,
            expires_at=now + self._session_ttl,
        )
        self._store.create(rotated)
        self._store.revoke(session_id, now)
        return self._metadata(rotated, now)

    def _get_record(self, session_id: str) -> SessionRecord:
        record = self._store.get(session_id)
        if record is None:
            raise UnknownSessionError("Anonymous session was not found.")
        return record

    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            raise ValueError("Identity clock must return a timezone-aware UTC datetime")
        return now.astimezone(UTC)

    @staticmethod
    def _metadata(record: SessionRecord, now: datetime) -> AnonymousSessionMetadata:
        if record.revoked_at is not None:
            status = SessionStatus.REVOKED
        elif now >= record.expires_at:
            status = SessionStatus.EXPIRED
        else:
            status = SessionStatus.ACTIVE
        return AnonymousSessionMetadata(
            principal=record.principal,
            scope=record.scope,
            created_at=record.created_at,
            expires_at=record.expires_at,
            revoked_at=record.revoked_at,
            status=status,
        )
