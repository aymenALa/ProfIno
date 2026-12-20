from __future__ import annotations

from uuid import UUID

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.request_identity import RequestIdentityContext, get_request_identity
from packages.auth.gateway import (
    AuthExpiredToken,
    AuthIdentity,
    AuthProvider,
    AuthProviderTimeout,
    AuthSessionResult,
    AuthTokenSession,
)
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore


class IntegrationGateway:
    def __init__(self, *, anonymous: bool = True) -> None:
        self.identity = AuthIdentity(
            user_id=UUID("44444444-4444-4444-8444-444444444444"),
            is_anonymous=anonymous,
            role="anon" if anonymous else "authenticated",
        )
        self.current_failure: Exception | None = None

    def _result(self) -> AuthSessionResult:
        return AuthSessionResult(
            identity=self.identity,
            session=AuthTokenSession(
                access_token=SecretStr("integration-access-secret"),
                refresh_token=SecretStr("integration-refresh-secret"),
                expires_in=1800,
            ),
            provider=AuthProvider.SUPABASE,
        )

    def sign_in_anonymous(self, captcha_token=None):
        return self._result()

    def refresh_access_token(self, refresh_token):
        return self._result()

    def get_current_user(self, access_token):
        if self.current_failure:
            raise self.current_failure
        return self.identity

    def sign_out(self, access_token):
        return None

    def link_identity(self, access_token, provider):
        raise AssertionError("not used")


def make_app(backend: AuthBackend, gateway: IntegrationGateway) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=backend,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )
    app.state.identity_session_service = IdentitySessionService(InMemoryIdentitySessionStore())
    app.state.auth_gateway = gateway

    @app.get("/protected")
    def protected(identity: RequestIdentityContext = Depends(get_request_identity)):
        return identity.model_dump(mode="json")

    return app


def test_memory_identity_dependency_resolves_isolated_sessions_and_request_id() -> None:
    gateway = IntegrationGateway()
    app = make_app(AuthBackend.MEMORY, gateway)
    first = app.state.identity_session_service.create_anonymous_session()
    second = app.state.identity_session_service.create_anonymous_session()
    client_a = TestClient(app)
    client_b = TestClient(app)
    client_a.cookies.set("profino_session", first.scope.session_id)
    client_b.cookies.set("profino_session", second.scope.session_id)

    response_a = client_a.get("/protected", headers={"x-request-id": "req-a"})
    response_b = client_b.get("/protected", headers={"x-request-id": "req-b"})

    assert response_a.status_code == 200
    assert response_b.status_code == 200
    assert response_a.json()["principal_id"] != response_b.json()["principal_id"]
    assert response_a.json()["request_id"] == "req-a"
    assert response_a.headers["x-request-id"] == "req-a"
    assert "profino_session" not in response_a.text


def test_supabase_anonymous_and_permanent_identity_contexts_are_safe() -> None:
    anonymous = TestClient(make_app(AuthBackend.SUPABASE, IntegrationGateway(anonymous=True)))
    permanent = TestClient(make_app(AuthBackend.SUPABASE, IntegrationGateway(anonymous=False)))
    anonymous.cookies.set("profino_access_token", "access")
    permanent.cookies.set("profino_access_token", "access")

    anonymous_response = anonymous.get("/protected")
    permanent_response = permanent.get("/protected")

    assert anonymous_response.status_code == 200
    assert anonymous_response.json()["principal_type"] == "anonymous"
    assert anonymous_response.json()["is_anonymous"] is True
    assert permanent_response.status_code == 200
    assert permanent_response.json()["principal_type"] == "authenticated"
    assert permanent_response.json()["is_anonymous"] is False
    assert "integration-access-secret" not in anonymous_response.text
    assert "integration-refresh-secret" not in anonymous_response.text


def test_missing_credentials_and_provider_timeout_are_safe_http_errors() -> None:
    missing = TestClient(make_app(AuthBackend.SUPABASE, IntegrationGateway()))
    missing_response = missing.get("/protected", headers={"x-request-id": "req-missing"})
    assert missing_response.status_code == 401
    assert missing_response.json()["detail"]["error_code"] == "REQUEST_IDENTITY_MISSING"
    assert missing_response.json()["detail"]["request_id"] == "req-missing"
    assert "token" not in missing_response.text.lower()
    assert "cookie" not in missing_response.text.lower()

    gateway = IntegrationGateway()
    gateway.current_failure = AuthProviderTimeout("private timeout detail")
    timed_out = TestClient(make_app(AuthBackend.SUPABASE, gateway))
    timed_out.cookies.set("profino_access_token", "access")
    timeout_response = timed_out.get("/protected")
    assert timeout_response.status_code == 504
    assert timeout_response.json()["detail"]["error_code"] == "REQUEST_IDENTITY_PROVIDER_TIMEOUT"
    assert "private timeout detail" not in timeout_response.text


def test_expired_access_cookie_uses_refresh_without_returning_credentials() -> None:
    gateway = IntegrationGateway()
    gateway.current_failure = AuthExpiredToken("expired access detail")
    client = TestClient(make_app(AuthBackend.SUPABASE, gateway))
    client.cookies.set("profino_access_token", "expired-access")
    client.cookies.set("profino_refresh_token", "refresh")

    response = client.get("/protected")

    assert response.status_code == 200
    assert response.json()["principal_type"] == "anonymous"
    assert "expired access detail" not in response.text
    assert "integration-access-secret" not in response.text
