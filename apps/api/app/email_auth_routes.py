from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from packages.auth.gateway import (
    AuthEmailConfirmationRequired,
    AuthGatewayError,
    AuthInvalidCredentials,
    AuthProviderTimeout,
    AuthProviderUnavailable,
    AuthRateLimited,
    AuthSessionResult,
)

from .auth_routes import _clear_legacy_session_cookie, _request_id, _safe_error, _set_supabase_cookies


router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class EmailAuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=128)
    confirmation_password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> str:
        normalized = str(value).strip().casefold()
        if not _EMAIL.fullmatch(normalized):
            raise ValueError("valid email required")
        return normalized


class EmailAuthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["signed_in", "email_confirmation_required"]
    email_confirmation_required: bool
    request_id: str


def _response(request: Request, *, status: Literal["signed_in", "email_confirmation_required"], confirmation_required: bool) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content=EmailAuthResponse(
            status=status,
            email_confirmation_required=confirmation_required,
            request_id=_request_id(request),
        ).model_dump(mode="json"),
    )


def _map_auth_error(request: Request, error: Exception, *, operation: str) -> JSONResponse:
    if isinstance(error, AuthEmailConfirmationRequired):
        return _safe_error(request, status_code=403, error_code="AUTH_EMAIL_CONFIRMATION_REQUIRED", message="Please confirm your email before signing in.")
    if isinstance(error, AuthInvalidCredentials):
        return _safe_error(request, status_code=401, error_code="AUTH_CREDENTIALS_INVALID", message="The email or password could not be verified.")
    if isinstance(error, AuthRateLimited):
        return _safe_error(request, status_code=429, error_code="AUTH_RATE_LIMITED", message="Too many authentication attempts. Try again later.", retryable=True)
    if isinstance(error, AuthProviderTimeout):
        return _safe_error(request, status_code=504, error_code="AUTH_PROVIDER_TIMEOUT", message="The authentication provider timed out.", retryable=True)
    if isinstance(error, AuthProviderUnavailable):
        return _safe_error(request, status_code=503, error_code="AUTH_PROVIDER_UNAVAILABLE", message="The authentication provider is unavailable.", retryable=True)
    if isinstance(error, AuthGatewayError):
        code = "AUTH_SIGN_UP_FAILED" if operation == "sign_up" else "AUTH_SIGN_IN_FAILED"
        return _safe_error(request, status_code=502, error_code=code, message="Authentication could not be completed.")
    return _safe_error(request, status_code=502, error_code="AUTH_PROVIDER_UNAVAILABLE", message="Authentication could not be completed.", retryable=True)


def _require_supabase(request: Request) -> JSONResponse | None:
    backend = getattr(request.app.state.settings.auth_backend, "value", request.app.state.settings.auth_backend)
    if backend != "supabase":
        return _safe_error(request, status_code=503, error_code="AUTH_EMAIL_UNAVAILABLE", message="Email authentication is not configured.", retryable=True)
    return None


@router.post("/signup", response_model=EmailAuthResponse)
def sign_up(payload: EmailAuthRequest, request: Request) -> JSONResponse:
    unavailable = _require_supabase(request)
    if unavailable:
        return unavailable
    if payload.confirmation_password is None or payload.confirmation_password != payload.password:
        return _safe_error(request, status_code=422, error_code="AUTH_PASSWORD_MISMATCH", message="Passwords do not match.")
    try:
        result = request.app.state.auth_gateway.sign_up_email(payload.email, payload.password)
    except Exception as error:
        return _map_auth_error(request, error, operation="sign_up")
    if result.session is None:
        return _response(request, status="email_confirmation_required", confirmation_required=True)
    response = _response(request, status="signed_in", confirmation_required=False)
    _set_supabase_cookies(response, request, AuthSessionResult(identity=result.identity, session=result.session, provider=result.provider))
    _clear_legacy_session_cookie(response, request)
    return response


@router.post("/signin", response_model=EmailAuthResponse)
def sign_in(payload: EmailAuthRequest, request: Request) -> JSONResponse:
    unavailable = _require_supabase(request)
    if unavailable:
        return unavailable
    try:
        result = request.app.state.auth_gateway.sign_in_email(payload.email, payload.password)
    except Exception as error:
        return _map_auth_error(request, error, operation="sign_in")
    response = _response(request, status="signed_in", confirmation_required=False)
    _set_supabase_cookies(response, request, result)
    _clear_legacy_session_cookie(response, request)
    return response
