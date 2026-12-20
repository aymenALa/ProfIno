from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict

from packages.auth.gateway import (
    AuthExpiredToken,
    AuthGateway,
    AuthIdentity,
    AuthInvalidToken,
    AuthProviderTimeout,
    AuthProviderUnavailable,
    AuthRefreshFailed,
    AuthSessionResult,
)
from packages.domain.identity import (
    ExpiredSessionError,
    IdentitySessionService,
    RevokedSessionError,
    UnknownSessionError,
)

from .config import AuthBackend, Settings
from .contracts import ErrorResponse


class RequestIdentityContext(BaseModel):
    """Safe caller metadata for protected route dependencies.

    This model intentionally has no token, cookie, authorization-header, or key field.
    """

    model_config = ConfigDict(extra="forbid")

    principal_type: Literal["anonymous", "authenticated"]
    principal_id: UUID
    user_id: UUID | None = None
    session_id: UUID | None = None
    is_anonymous: bool
    auth_backend: Literal["memory", "supabase"]
    request_id: str


class RequestIdentityError(Exception):
    """Safe, typed request-identity failure before HTTP mapping."""

    status_code = 401
    error_code = "REQUEST_IDENTITY_INVALID"
    message = "The request identity is invalid or unavailable."
    retryable = False


class IdentityCredentialsMissing(RequestIdentityError):
    error_code = "REQUEST_IDENTITY_MISSING"
    message = "Authentication credentials are required."


class IdentityRefreshCookieMissing(RequestIdentityError):
    error_code = "REQUEST_IDENTITY_REFRESH_REQUIRED"
    message = "A refresh credential is required."


class IdentityRefreshFailed(RequestIdentityError):
    error_code = "REQUEST_IDENTITY_REFRESH_FAILED"
    message = "The authentication session could not be refreshed."


class IdentityProviderTimeout(RequestIdentityError):
    status_code = 504
    error_code = "REQUEST_IDENTITY_PROVIDER_TIMEOUT"
    message = "The authentication provider timed out."
    retryable = True


class IdentityProviderUnavailable(RequestIdentityError):
    status_code = 503
    error_code = "REQUEST_IDENTITY_PROVIDER_UNAVAILABLE"
    message = "The authentication provider is unavailable."
    retryable = True


@dataclass(frozen=True)
class SupabaseIdentityResolution:
    identity: AuthIdentity
    refreshed_session: AuthSessionResult | None = None
    access_token: str = ""


def _request_id(request: Request) -> str:
    value = getattr(request.state, "request_id", "")
    return value if isinstance(value, str) and value else "unknown"


def _supabase_identity(
    request: Request,
    *,
    settings: Settings,
    gateway: AuthGateway,
) -> SupabaseIdentityResolution:
    access_token = request.cookies.get(settings.supabase_access_cookie_name)
    refresh_token = request.cookies.get(settings.supabase_refresh_cookie_name)
    if not access_token and not refresh_token:
        raise IdentityCredentialsMissing()

    if not access_token:
        if not refresh_token:
            raise IdentityCredentialsMissing()
        refreshed = gateway.refresh_access_token(refresh_token)
        return SupabaseIdentityResolution(
            identity=refreshed.identity,
            refreshed_session=refreshed,
            access_token=refreshed.session.access_token.get_secret_value(),
        )

    try:
        return SupabaseIdentityResolution(
            identity=gateway.get_current_user(access_token),
            access_token=access_token,
        )
    except AuthExpiredToken:
        if not refresh_token:
            raise IdentityRefreshCookieMissing() from None
    except AuthInvalidToken:
        if not refresh_token:
            raise

    refreshed = gateway.refresh_access_token(refresh_token)
    return SupabaseIdentityResolution(
        identity=refreshed.identity,
        refreshed_session=refreshed,
        access_token=refreshed.session.access_token.get_secret_value(),
    )


def resolve_supabase_identity(
    request: Request,
    *,
    settings: Settings,
    gateway: AuthGateway,
) -> SupabaseIdentityResolution:
    """Resolve Supabase cookies once, preserving typed gateway errors for callers."""

    return _supabase_identity(request, settings=settings, gateway=gateway)


def _resolve_memory_identity(
    request: Request,
    *,
    settings: Settings,
    service: IdentitySessionService,
) -> RequestIdentityContext:
    session_id = request.cookies.get(settings.session_cookie_name)
    if not session_id:
        raise IdentityCredentialsMissing()
    try:
        metadata = service.resolve_active_session(session_id)
    except (UnknownSessionError, ExpiredSessionError, RevokedSessionError):
        raise RequestIdentityError() from None

    return RequestIdentityContext(
        principal_type="anonymous",
        principal_id=UUID(metadata.principal.principal_id),
        user_id=None,
        session_id=UUID(metadata.scope.session_id),
        is_anonymous=True,
        auth_backend="memory",
        request_id=_request_id(request),
    )


def _context_from_auth_identity(
    request: Request,
    identity: AuthIdentity,
    *,
    backend: Literal["memory", "supabase"],
) -> RequestIdentityContext:
    return RequestIdentityContext(
        principal_type="anonymous" if identity.is_anonymous else "authenticated",
        principal_id=identity.user_id,
        user_id=identity.user_id,
        session_id=None,
        is_anonymous=identity.is_anonymous,
        auth_backend=backend,
        request_id=_request_id(request),
    )


def resolve_request_identity(
    request: Request,
    *,
    settings: Settings,
    service: IdentitySessionService,
    gateway: AuthGateway,
) -> RequestIdentityContext:
    """Resolve a caller without exposing provider credentials or cookie material."""

    if settings.auth_backend is AuthBackend.MEMORY:
        return _resolve_memory_identity(request, settings=settings, service=service)

    try:
        resolved = resolve_supabase_identity(request, settings=settings, gateway=gateway)
        request.state._profino_supabase_access_token = resolved.access_token
        request.state._profino_supabase_refreshed_session = resolved.refreshed_session
    except IdentityCredentialsMissing:
        raise
    except IdentityRefreshCookieMissing:
        raise
    except AuthRefreshFailed:
        raise IdentityRefreshFailed() from None
    except AuthInvalidToken:
        raise RequestIdentityError() from None
    except AuthProviderTimeout:
        raise IdentityProviderTimeout() from None
    except AuthProviderUnavailable:
        raise IdentityProviderUnavailable() from None
    return _context_from_auth_identity(request, resolved.identity, backend="supabase")


def _http_error(request: Request, error: RequestIdentityError) -> HTTPException:
    payload = ErrorResponse(
        error_code=error.error_code,
        message=error.message,
        request_id=_request_id(request),
        retryable=error.retryable,
    )
    return HTTPException(status_code=error.status_code, detail=payload.model_dump(mode="json"))


def get_request_identity(request: Request) -> RequestIdentityContext:
    """FastAPI dependency for future protected routes.

    Authentication is performed here; route-specific authorization remains the
    responsibility of the consuming route or a later authorization dependency.
    """

    settings: Settings = request.app.state.settings
    service: IdentitySessionService = request.app.state.identity_session_service
    gateway: AuthGateway = request.app.state.auth_gateway
    try:
        return resolve_request_identity(
            request,
            settings=settings,
            service=service,
            gateway=gateway,
        )
    except RequestIdentityError as error:
        raise _http_error(request, error) from None


def get_request_identity_access_token(request: Request) -> str | None:
    """Return the current request's internal RLS token, never part of the context."""

    value = getattr(request.state, "_profino_supabase_access_token", None)
    return value if isinstance(value, str) and value else None
