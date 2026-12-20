from __future__ import annotations

from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi import Depends
from fastapi.exceptions import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.request_identity import (
    RequestIdentityError,
    RequestIdentityContext,
    get_request_identity,
    resolve_request_identity,
)
from packages.auth.gateway import (
    AuthExpiredToken,
    AuthIdentity,
    AuthInvalidToken,
    AuthProvider,
    AuthProviderTimeout,
    AuthProviderUnavailable,
    AuthRefreshFailed,
    AuthSessionResult,
    AuthTokenSession,
)
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore


ANON_ID = UUID("22222222-2222-4222-8222-222222222222")
USER_ID = UUID("33333333-3333-4333-8333-333333333333")


class FakeGateway:
    def __init__(self, *, anonymous: bool = True) -> None:
        self.identity = AuthIdentity(
            user_id=ANON_ID if anonymous else USER_ID,
            is_anonymous=anonymous,
            role="anon" if anonymous else "authenticated",
        )
        self.current_failure: Exception | None = None
        self.refresh_failure: Exception | None = None
        self.refresh_calls = 0

    def _result(self) -> AuthSessionResult:
        return AuthSessionResult(
            identity=self.identity,
            session=AuthTokenSession(
                access_token=SecretStr("access-secret"),
                refresh_token=SecretStr("refresh-secret"),
                expires_in=1800,
            ),
            provider=AuthProvider.SUPABASE,
        )

    def sign_in_anonymous(self, captcha_token=None):
        return self._result()

    def refresh_access_token(self, refresh_token):
        self.refresh_calls += 1
        if self.refresh_failure:
            raise self.refresh_failure
        return self._result()

    def get_current_user(self, access_token):
        if self.current_failure:
            raise self.current_failure
        return self.identity

    def sign_out(self, access_token):
        return None

    def link_identity(self, access_token, provider):
        raise AssertionError("not used")


def settings(backend: AuthBackend) -> Settings:
    return Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=backend,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )


def service() -> IdentitySessionService:
    return IdentitySessionService(InMemoryIdentitySessionStore())


def test_memory_principal_resolution_contains_safe_metadata_and_request_id() -> None:
    app = FastAPI()
    app.state.settings = settings(AuthBackend.MEMORY)
    app.state.identity_session_service = service()
    app.state.auth_gateway = FakeGateway()
    created = app.state.identity_session_service.create_anonymous_session()
    request = _request(app, {"profino_session": created.scope.session_id}, "req-memory")
    context = resolve_request_identity(
        request,
        settings=app.state.settings,
        service=app.state.identity_session_service,
        gateway=app.state.auth_gateway,
    )
    assert context.principal_type == "anonymous"
    assert context.session_id == UUID(created.scope.session_id)
    assert context.request_id == "req-memory"
    serialized = context.model_dump_json()
    assert "access_token" not in serialized
    assert "refresh_token" not in serialized


def _request(app: FastAPI, cookies: dict[str, str], request_id: str):
    from starlette.requests import Request

    cookie_header = "; ".join(f"{key}={value}" for key, value in cookies.items()).encode()
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/protected",
        "raw_path": b"/protected",
        "query_string": b"",
        "headers": [(b"cookie", cookie_header)] if cookie_header else [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "app": app,
    }
    request = Request(scope)
    request.state.request_id = request_id
    return request


def test_supabase_anonymous_and_permanent_principals_are_distinguished() -> None:
    app = FastAPI()
    app.state.settings = settings(AuthBackend.SUPABASE)
    app.state.identity_session_service = service()
    anonymous_gateway = FakeGateway(anonymous=True)
    anonymous = resolve_request_identity(
        _request(app, {"profino_access_token": "access"}, "req-anon"),
        settings=app.state.settings,
        service=app.state.identity_session_service,
        gateway=anonymous_gateway,
    )
    permanent_gateway = FakeGateway(anonymous=False)
    permanent = resolve_request_identity(
        _request(app, {"profino_access_token": "access"}, "req-user"),
        settings=app.state.settings,
        service=app.state.identity_session_service,
        gateway=permanent_gateway,
    )
    assert anonymous.principal_type == "anonymous"
    assert anonymous.is_anonymous is True
    assert permanent.principal_type == "authenticated"
    assert permanent.user_id == USER_ID
    assert permanent.session_id is None


def test_missing_supabase_credentials_are_safe() -> None:
    app = FastAPI()
    app.state.settings = settings(AuthBackend.SUPABASE)
    app.state.identity_session_service = service()
    with pytest.raises(RequestIdentityError) as exc_info:
        resolve_request_identity(
            _request(app, {}, "req-missing"),
            settings=app.state.settings,
            service=app.state.identity_session_service,
            gateway=FakeGateway(),
        )
    assert "access" not in str(exc_info.value).lower()
    assert "token" not in str(exc_info.value).lower()


def test_expired_access_token_refreshes_and_refresh_failure_is_typed() -> None:
    app = FastAPI()
    app.state.settings = settings(AuthBackend.SUPABASE)
    app.state.identity_session_service = service()
    gateway = FakeGateway()
    gateway.current_failure = AuthExpiredToken("private access token")
    context = resolve_request_identity(
        _request(app, {"profino_access_token": "expired", "profino_refresh_token": "refresh"}, "req-refresh"),
        settings=app.state.settings,
        service=app.state.identity_session_service,
        gateway=gateway,
    )
    assert context.principal_id == ANON_ID
    assert gateway.refresh_calls == 1

    gateway.refresh_failure = AuthRefreshFailed("private refresh token")
    with pytest.raises(RequestIdentityError) as exc_info:
        resolve_request_identity(
            _request(app, {"profino_access_token": "expired", "profino_refresh_token": "refresh"}, "req-refresh-fail"),
            settings=app.state.settings,
            service=app.state.identity_session_service,
            gateway=gateway,
        )
    assert "private" not in str(exc_info.value)
    assert "token" not in str(exc_info.value).lower()


@pytest.mark.parametrize("failure", [AuthInvalidToken("secret"), AuthProviderTimeout("secret"), AuthProviderUnavailable("secret")])
def test_provider_failures_are_safe(failure: Exception) -> None:
    app = FastAPI()
    app.state.settings = settings(AuthBackend.SUPABASE)
    app.state.identity_session_service = service()
    gateway = FakeGateway()
    gateway.current_failure = failure
    with pytest.raises(RequestIdentityError) as exc_info:
        resolve_request_identity(
            _request(app, {"profino_access_token": "access"}, "req-failure"),
            settings=app.state.settings,
            service=app.state.identity_session_service,
            gateway=gateway,
        )
    assert "secret" not in str(exc_info.value)


def test_fastapi_dependency_maps_failures_to_safe_http_errors_and_propagates_request_id() -> None:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = settings(AuthBackend.SUPABASE)
    app.state.identity_session_service = service()
    app.state.auth_gateway = FakeGateway()

    @app.get("/protected")
    def protected(identity: RequestIdentityContext = Depends(get_request_identity)):
        return identity.model_dump(mode="json")

    with TestClient(app) as client:
        response = client.get("/protected", headers={"x-request-id": "req-protected"})
    assert response.status_code == 401
    assert response.json()["detail"]["request_id"] == "req-protected"
    assert "token" not in response.text.lower()
    assert "cookie" not in response.text.lower()
