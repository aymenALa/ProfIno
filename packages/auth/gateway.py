from __future__ import annotations

from datetime import datetime
from enum import StrEnum
import logging
from typing import Any, Mapping, Protocol, runtime_checkable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr


REDACTED_TOKEN = "[REDACTED]"
LOGGER = logging.getLogger(__name__)
_SENSITIVE_KEY_PARTS = (
    "access_token",
    "refresh_token",
    "authorization",
    "cookie",
    "token",
    "api_key",
    "secret",
)


def _is_sensitive_key(key: object) -> bool:
    normalized = str(key).lower().replace("-", "_")
    return any(part in normalized for part in _SENSITIVE_KEY_PARTS)


def redact_token(value: object) -> str:
    """Return a fixed marker for token-like values; never echo the input."""

    return REDACTED_TOKEN if value is not None else ""


def redact_sensitive_mapping(value: object) -> object:
    """Recursively redact token and credential values from log/error payloads."""

    if isinstance(value, Mapping):
        return {
            key: REDACTED_TOKEN if _is_sensitive_key(key) else redact_sensitive_mapping(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_sensitive_mapping(item) for item in value]
    return value


class AuthGatewayError(Exception):
    """Base class for safe, provider-neutral authentication failures."""


class AuthConfigurationError(AuthGatewayError):
    pass


class AuthProviderUnavailable(AuthGatewayError):
    pass


class AuthProviderTimeout(AuthProviderUnavailable):
    pass


class AuthInvalidToken(AuthGatewayError):
    pass


class AuthExpiredToken(AuthInvalidToken):
    pass


class AuthRefreshFailed(AuthGatewayError):
    pass


class AuthSignOutFailed(AuthGatewayError):
    pass


class AuthInvalidCredentials(AuthGatewayError):
    pass


class AuthEmailConfirmationRequired(AuthGatewayError):
    pass


class AuthRateLimited(AuthGatewayError):
    pass


class AuthCapabilityUnavailable(AuthGatewayError):
    pass


class AuthProvider(StrEnum):
    SUPABASE = "supabase"
    FAKE = "fake"


class AuthIdentity(BaseModel):
    """Safe user metadata. It intentionally contains no token material."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    is_anonymous: bool
    role: str | None = None


class AuthTokenSession(BaseModel):
    """Internal session material; use ``AuthSessionResult.safe_metadata`` externally."""

    model_config = ConfigDict(extra="forbid")

    access_token: SecretStr
    refresh_token: SecretStr
    expires_at: datetime | None = None
    expires_in: int | None = Field(default=None, ge=0)
    token_type: str = "bearer"


class AuthSessionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identity: AuthIdentity
    session: AuthTokenSession
    provider: AuthProvider

    def safe_metadata(self) -> dict[str, object]:
        """Return the only part suitable for logs or future non-secret API contracts."""

        return {
            "user_id": str(self.identity.user_id),
            "is_anonymous": self.identity.is_anonymous,
            "role": self.identity.role,
            "provider": self.provider.value,
        }


class AuthRegistrationResult(BaseModel):
    """Safe result for email signup; session may be absent until confirmation."""

    model_config = ConfigDict(extra="forbid")

    identity: AuthIdentity
    session: AuthTokenSession | None = None
    provider: AuthProvider

    @property
    def email_confirmation_required(self) -> bool:
        return self.session is None


@runtime_checkable
class AuthGateway(Protocol):
    def sign_in_anonymous(self, captcha_token: str | None = None) -> AuthSessionResult: ...

    def sign_up_email(self, email: str, password: str) -> AuthRegistrationResult: ...

    def sign_in_email(self, email: str, password: str) -> AuthSessionResult: ...

    def refresh_access_token(self, refresh_token: str) -> AuthSessionResult: ...

    def get_current_user(self, access_token: str) -> AuthIdentity: ...

    def sign_out(self, access_token: str) -> None: ...

    def link_identity(self, access_token: str, provider: str) -> AuthSessionResult:
        """Reserved for a later, explicit anonymous-to-permanent flow."""

        ...


@runtime_checkable
class SupabaseAuthClientProtocol(Protocol):
    """Small SDK-shaped seam, allowing the adapter to be tested without a network."""

    class AuthProtocol(Protocol):
        def sign_in_anonymously(self, credentials: dict[str, Any] | None = None) -> Any: ...

        def sign_up(self, credentials: dict[str, Any]) -> Any: ...

        def sign_in_with_password(self, credentials: dict[str, Any]) -> Any: ...

        def refresh_session(self, refresh_token: str | None = None) -> Any: ...

        def get_user(self, jwt: str | None = None) -> Any: ...

        def sign_out(self, options: dict[str, str] | None = None) -> Any: ...

    auth: AuthProtocol


@runtime_checkable
class SupabaseAuthConfigurationProtocol(Protocol):
    """The typed configuration values required by this adapter only."""

    supabase_url: str | None
    supabase_publishable_key: SecretStr | None
    supabase_auth_timeout_seconds: float


def _read_value(value: object, name: str, default: object = None) -> object:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _extract_user(response: object) -> object:
    user = _read_value(response, "user")
    if user is None:
        user = _read_value(_read_value(response, "data", {}), "user")
    if user is None:
        raise AuthProviderUnavailable("Authentication provider returned no user.")
    return user


def _extract_session(response: object) -> object:
    session = _read_value(response, "session")
    if session is None:
        session = _read_value(_read_value(response, "data", {}), "session")
    if session is None:
        raise AuthProviderUnavailable("Authentication provider returned no session.")
    return session


def _identity_from_user(user: object) -> AuthIdentity:
    raw_id = _read_value(user, "id")
    if not raw_id:
        raise AuthProviderUnavailable("Authentication provider returned an incomplete user.")
    try:
        user_id = UUID(str(raw_id))
    except (TypeError, ValueError) as exc:
        raise AuthProviderUnavailable("Authentication provider returned an invalid user.") from exc
    return AuthIdentity(
        user_id=user_id,
        is_anonymous=bool(_read_value(user, "is_anonymous", False)),
        role=_read_value(user, "role"),
    )


def _result_from_response(response: object, provider: AuthProvider) -> AuthSessionResult:
    session = _extract_session(response)
    user = _extract_user(response)
    access_token = _read_value(session, "access_token")
    refresh_token = _read_value(session, "refresh_token")
    if not access_token or not refresh_token:
        raise AuthProviderUnavailable("Authentication provider returned incomplete session data.")
    expires_in = _read_value(session, "expires_in")
    return AuthSessionResult(
        identity=_identity_from_user(user),
        session=AuthTokenSession(
            access_token=SecretStr(str(access_token)),
            refresh_token=SecretStr(str(refresh_token)),
            expires_at=_read_value(session, "expires_at"),
            expires_in=int(expires_in) if expires_in is not None else None,
            token_type=str(_read_value(session, "token_type", "bearer")),
        ),
        provider=provider,
    )


def _registration_from_response(response: object, provider: AuthProvider) -> AuthRegistrationResult:
    user = _extract_user(response)
    raw_session = _read_value(response, "session")
    if raw_session is None:
        raw_session = _read_value(_read_value(response, "data", {}), "session")
    session = None
    if raw_session is not None:
        access_token = _read_value(raw_session, "access_token")
        refresh_token = _read_value(raw_session, "refresh_token")
        if access_token and refresh_token:
            expires_in = _read_value(raw_session, "expires_in")
            session = AuthTokenSession(
                access_token=SecretStr(str(access_token)),
                refresh_token=SecretStr(str(refresh_token)),
                expires_at=_read_value(raw_session, "expires_at"),
                expires_in=int(expires_in) if expires_in is not None else None,
                token_type=str(_read_value(raw_session, "token_type", "bearer")),
            )
    return AuthRegistrationResult(
        identity=_identity_from_user(user),
        session=session,
        provider=provider,
    )


def _raise_safe(operation: str, exc: Exception) -> None:
    name = type(exc).__name__.lower()
    provider_code = str(getattr(exc, "code", "") or "").lower()
    provider_status = getattr(exc, "status", None)
    detail = str(exc).lower()
    if operation in {"sign_up", "sign_in"}:
        if provider_status == 429 or "rate" in name or "rate" in provider_code or "rate" in detail:
            raise AuthRateLimited("Authentication requests are temporarily limited.") from None
        if "confirm" in name or "confirm" in provider_code or "email_not_confirmed" in provider_code or "confirm" in detail:
            raise AuthEmailConfirmationRequired("Email confirmation is required.") from None
        if "invalid" in name or "credential" in name or provider_code in {"invalid_credentials", "invalid_grant"} or "invalid credential" in detail:
            raise AuthInvalidCredentials("The email or password could not be verified.") from None
    if isinstance(exc, TimeoutError) or "timeout" in name:
        LOGGER.warning(
            "supabase_auth_operation_timed_out operation=%s failure_kind=timeout",
            operation,
        )
        raise AuthProviderTimeout("Authentication provider request timed out.") from None
    LOGGER.warning(
        "supabase_auth_operation_failed operation=%s failure_kind=provider",
        operation,
    )
    if operation == "refresh":
        raise AuthRefreshFailed("Authentication session refresh failed.") from None
    if operation == "user":
        if "expired" in name:
            raise AuthExpiredToken("The access token has expired.") from None
        raise AuthInvalidToken("The access token is invalid or expired.") from None
    if operation == "sign_out":
        raise AuthSignOutFailed("Authentication sign-out failed.") from None
    raise AuthProviderUnavailable("Authentication provider is unavailable.") from None


class SupabaseAuthGateway:
    """Supabase Auth adapter using only the publishable/anonymous key.

    The SDK client is injected by a future composition root. Importing or creating this
    adapter performs no network I/O, and no service-role key is needed for these methods.
    """

    def __init__(self, client: SupabaseAuthClientProtocol, *, settings: SupabaseAuthConfigurationProtocol) -> None:
        if not settings.supabase_url or not settings.supabase_publishable_key:
            raise AuthConfigurationError("Supabase Auth requires a project URL and publishable key.")
        self._client = client

    def sign_in_anonymous(self, captcha_token: str | None = None) -> AuthSessionResult:
        LOGGER.info("supabase_auth_operation_started operation=sign_in_anonymous")
        try:
            response = (
                self._client.auth.sign_in_anonymously({"options": {"captcha_token": captcha_token}})
                if captcha_token
                else self._client.auth.sign_in_anonymously()
            )
            result = _result_from_response(response, AuthProvider.SUPABASE)
            LOGGER.info("supabase_auth_operation_succeeded operation=sign_in_anonymous")
            return result
        except AuthGatewayError:
            LOGGER.warning(
                "supabase_auth_operation_failed operation=sign_in_anonymous failure_kind=typed"
            )
            raise
        except Exception as exc:
            _raise_safe("sign_in", exc)
        raise AssertionError("unreachable")

    def sign_up_email(self, email: str, password: str) -> AuthRegistrationResult:
        LOGGER.info("supabase_auth_operation_started operation=sign_up_email")
        try:
            result = _registration_from_response(
                self._client.auth.sign_up({"email": email, "password": password}),
                AuthProvider.SUPABASE,
            )
            LOGGER.info("supabase_auth_operation_succeeded operation=sign_up_email")
            return result
        except AuthGatewayError:
            raise
        except Exception as exc:
            _raise_safe("sign_up", exc)
        raise AssertionError("unreachable")

    def sign_in_email(self, email: str, password: str) -> AuthSessionResult:
        LOGGER.info("supabase_auth_operation_started operation=sign_in_email")
        try:
            result = _result_from_response(
                self._client.auth.sign_in_with_password({"email": email, "password": password}),
                AuthProvider.SUPABASE,
            )
            if result.identity.is_anonymous:
                raise AuthInvalidCredentials("A permanent email session was not returned.")
            LOGGER.info("supabase_auth_operation_succeeded operation=sign_in_email")
            return result
        except AuthGatewayError:
            raise
        except Exception as exc:
            _raise_safe("sign_in", exc)
        raise AssertionError("unreachable")

    def refresh_access_token(self, refresh_token: str) -> AuthSessionResult:
        LOGGER.info("supabase_auth_operation_started operation=refresh_access_token")
        try:
            result = _result_from_response(
                self._client.auth.refresh_session(refresh_token), AuthProvider.SUPABASE
            )
            LOGGER.info("supabase_auth_operation_succeeded operation=refresh_access_token")
            return result
        except AuthGatewayError:
            LOGGER.warning(
                "supabase_auth_operation_failed operation=refresh_access_token failure_kind=typed"
            )
            raise
        except Exception as exc:
            _raise_safe("refresh", exc)
        raise AssertionError("unreachable")

    def get_current_user(self, access_token: str) -> AuthIdentity:
        LOGGER.info("supabase_auth_operation_started operation=get_current_user")
        try:
            identity = _identity_from_user(_extract_user(self._client.auth.get_user(access_token)))
            LOGGER.info("supabase_auth_operation_succeeded operation=get_current_user")
            return identity
        except AuthGatewayError:
            LOGGER.warning(
                "supabase_auth_operation_failed operation=get_current_user failure_kind=typed"
            )
            raise
        except Exception as exc:
            _raise_safe("user", exc)
        raise AssertionError("unreachable")

    def sign_out(self, access_token: str) -> None:
        LOGGER.info("supabase_auth_operation_started operation=sign_out")
        try:
            self._client.auth.get_user(access_token)
            self._client.auth.sign_out({"scope": "local"})
            LOGGER.info("supabase_auth_operation_succeeded operation=sign_out")
        except AuthGatewayError:
            LOGGER.warning("supabase_auth_operation_failed operation=sign_out failure_kind=typed")
            raise
        except Exception as exc:
            _raise_safe("sign_out", exc)

    def link_identity(self, access_token: str, provider: str) -> AuthSessionResult:
        raise AuthCapabilityUnavailable(
            "Identity linking is reserved for a later approved implementation."
        )


class FakeAuthGateway:
    """Deterministic no-network gateway for contract and service tests."""

    def __init__(self, *, identity: AuthIdentity | None = None, failure: Exception | None = None) -> None:
        self.identity = identity or AuthIdentity(user_id=UUID("00000000-0000-0000-0000-000000000001"), is_anonymous=True)
        self.failure = failure
        self.signed_out = False

    def _check(self) -> None:
        if self.failure is not None:
            raise self.failure

    def sign_in_anonymous(self, captcha_token: str | None = None) -> AuthSessionResult:
        self._check()
        return self._result()

    def sign_up_email(self, email: str, password: str) -> AuthRegistrationResult:
        self._check()
        return AuthRegistrationResult(identity=self.identity, session=self._result().session, provider=AuthProvider.FAKE)

    def sign_in_email(self, email: str, password: str) -> AuthSessionResult:
        self._check()
        if self.identity.is_anonymous:
            raise AuthInvalidCredentials("A permanent email session was not returned.")
        return self._result()

    def refresh_access_token(self, refresh_token: str) -> AuthSessionResult:
        self._check()
        return self._result()

    def get_current_user(self, access_token: str) -> AuthIdentity:
        self._check()
        return self.identity

    def sign_out(self, access_token: str) -> None:
        self._check()
        self.signed_out = True

    def link_identity(self, access_token: str, provider: str) -> AuthSessionResult:
        raise AuthCapabilityUnavailable("Identity linking is reserved for a later approved implementation.")

    def _result(self) -> AuthSessionResult:
        return AuthSessionResult(
            identity=self.identity,
            session=AuthTokenSession(
                access_token=SecretStr("fake-access-token"),
                refresh_token=SecretStr("fake-refresh-token"),
                expires_in=3600,
                token_type="bearer",
            ),
            provider=AuthProvider.FAKE,
        )
