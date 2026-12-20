from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.responses import Response

from packages.auth.gateway import (
    AuthGateway,
    AuthGatewayError,
    AuthIdentity,
    AuthExpiredToken,
    AuthInvalidToken,
    AuthProviderTimeout,
    AuthProviderUnavailable,
    AuthRefreshFailed,
    AuthSessionResult,
    AuthSignOutFailed,
)

from .config import Settings
from .contracts import AnonymousSessionResponse, ErrorResponse, SessionRevocationResponse


def _request_id(request: Request) -> str:
    return request.state.request_id


def _safe_error(
    request: Request,
    *,
    status_code: int,
    error_code: str,
    message: str,
    retryable: bool = False,
) -> JSONResponse:
    payload = ErrorResponse(
        error_code=error_code,
        message=message,
        request_id=_request_id(request),
        retryable=retryable,
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _supabase_response(
    request: Request,
    identity: AuthIdentity,
    *,
    expires_at: datetime | None = None,
    created_at: datetime | None = None,
) -> AnonymousSessionResponse:
    settings: Settings = request.app.state.settings
    created = created_at or _now()
    expiry = expires_at or (created + timedelta(seconds=settings.anonymous_session_ttl_seconds))
    return AnonymousSessionResponse(
        principal_type="anonymous" if identity.is_anonymous else "authenticated",
        status="active",
        created_at=created,
        expires_at=expiry,
        revoked_at=None,
        request_id=_request_id(request),
        user_id=str(identity.user_id),
        is_anonymous=identity.is_anonymous,
    )


def _set_supabase_cookies(response: Response, request: Request, result: AuthSessionResult) -> None:
    settings: Settings = request.app.state.settings
    access_max_age = result.session.expires_in
    refresh_max_age = settings.anonymous_session_ttl_seconds
    cookie_options = {
        "httponly": True,
        "samesite": settings.session_cookie_same_site,
        "secure": settings.session_cookie_secure,
        "path": "/",
    }
    response.set_cookie(
        key=settings.supabase_access_cookie_name,
        value=result.session.access_token.get_secret_value(),
        max_age=access_max_age,
        **cookie_options,
    )
    response.set_cookie(
        key=settings.supabase_refresh_cookie_name,
        value=result.session.refresh_token.get_secret_value(),
        max_age=refresh_max_age,
        **cookie_options,
    )


def _clear_supabase_cookies(response: Response, request: Request) -> None:
    settings: Settings = request.app.state.settings
    cookie_options = {
        "httponly": True,
        "samesite": settings.session_cookie_same_site,
        "secure": settings.session_cookie_secure,
        "path": "/",
    }
    response.delete_cookie(key=settings.supabase_access_cookie_name, **cookie_options)
    response.delete_cookie(key=settings.supabase_refresh_cookie_name, **cookie_options)


def _supabase_gateway(request: Request) -> AuthGateway:
    return request.app.state.auth_gateway


def create_supabase_session(request: Request) -> Response:
    try:
        result = _supabase_gateway(request).sign_in_anonymous()
    except AuthProviderTimeout:
        return _safe_error(
            request,
            status_code=504,
            error_code="SUPABASE_PROVIDER_TIMEOUT",
            message="The authentication provider timed out.",
            retryable=True,
        )
    except AuthProviderUnavailable:
        return _safe_error(
            request,
            status_code=503,
            error_code="SUPABASE_PROVIDER_UNAVAILABLE",
            message="The authentication provider is unavailable.",
            retryable=True,
        )
    except AuthGatewayError:
        return _safe_error(
            request,
            status_code=502,
            error_code="SUPABASE_ANONYMOUS_AUTH_FAILED",
            message="Anonymous authentication could not be completed.",
        )

    response = JSONResponse(
        status_code=201,
        content=_supabase_response(
            request,
            result.identity,
            expires_at=result.session.expires_at,
            created_at=_now(),
        ).model_dump(mode="json"),
    )
    _set_supabase_cookies(response, request, result)
    return response


def get_supabase_session(request: Request) -> Response:
    settings: Settings = request.app.state.settings
    access_token = request.cookies.get(settings.supabase_access_cookie_name)
    refresh_token = request.cookies.get(settings.supabase_refresh_cookie_name)
    if not access_token and not refresh_token:
        return _safe_error(
            request,
            status_code=401,
            error_code="SUPABASE_ACCESS_COOKIE_MISSING",
            message="A Supabase access cookie is required.",
        )

    gateway = _supabase_gateway(request)
    refreshed: AuthSessionResult | None = None
    identity: AuthIdentity
    try:
        if not access_token:
            if not refresh_token:
                raise AuthInvalidToken("missing")
            refreshed = gateway.refresh_access_token(refresh_token)
            identity = refreshed.identity
        else:
            try:
                identity = gateway.get_current_user(access_token)
            except AuthExpiredToken:
                if not refresh_token:
                    return _safe_error(
                        request,
                        status_code=401,
                        error_code="SUPABASE_REFRESH_COOKIE_MISSING",
                        message="A Supabase refresh cookie is required.",
                    )
                refreshed = gateway.refresh_access_token(refresh_token)
                identity = refreshed.identity
            except AuthInvalidToken:
                if not refresh_token:
                    raise
                refreshed = gateway.refresh_access_token(refresh_token)
                identity = refreshed.identity
    except AuthRefreshFailed:
        return _safe_error(
            request,
            status_code=401,
            error_code="SUPABASE_SESSION_REFRESH_FAILED",
            message="The Supabase session could not be refreshed.",
        )
    except AuthInvalidToken:
        return _safe_error(
            request,
            status_code=401,
            error_code="SUPABASE_ACCESS_TOKEN_INVALID",
            message="The Supabase access token is invalid or expired.",
        )
    except AuthProviderTimeout:
        return _safe_error(
            request,
            status_code=504,
            error_code="SUPABASE_PROVIDER_TIMEOUT",
            message="The authentication provider timed out.",
            retryable=True,
        )
    except AuthProviderUnavailable:
        return _safe_error(
            request,
            status_code=503,
            error_code="SUPABASE_PROVIDER_UNAVAILABLE",
            message="The authentication provider is unavailable.",
            retryable=True,
        )
    except AuthGatewayError:
        return _safe_error(
            request,
            status_code=502,
            error_code="SUPABASE_SESSION_ERROR",
            message="The Supabase session could not be resolved.",
        )

    response = JSONResponse(
        status_code=200,
        content=_supabase_response(
            request,
            identity,
            expires_at=refreshed.session.expires_at if refreshed else None,
        ).model_dump(mode="json"),
    )
    if refreshed:
        _set_supabase_cookies(response, request, refreshed)
    return response


def delete_supabase_session(request: Request) -> Response:
    settings: Settings = request.app.state.settings
    access_token = request.cookies.get(settings.supabase_access_cookie_name)
    if access_token:
        try:
            _supabase_gateway(request).sign_out(access_token)
        except AuthProviderTimeout:
            return _safe_error(
                request,
                status_code=504,
                error_code="SUPABASE_PROVIDER_TIMEOUT",
                message="The authentication provider timed out.",
                retryable=True,
            )
        except AuthProviderUnavailable:
            return _safe_error(
                request,
                status_code=503,
                error_code="SUPABASE_PROVIDER_UNAVAILABLE",
                message="The authentication provider is unavailable.",
                retryable=True,
            )
        except AuthSignOutFailed:
            return _safe_error(
                request,
                status_code=401,
                error_code="SUPABASE_SIGN_OUT_FAILED",
                message="The Supabase session could not be signed out.",
            )
        except AuthGatewayError:
            return _safe_error(
                request,
                status_code=502,
                error_code="SUPABASE_SIGN_OUT_FAILED",
                message="The Supabase session could not be signed out.",
            )

    response = JSONResponse(
        status_code=200,
        content=SessionRevocationResponse(
            status="revoked", request_id=_request_id(request)
        ).model_dump(mode="json"),
    )
    _clear_supabase_cookies(response, request)
    return response
