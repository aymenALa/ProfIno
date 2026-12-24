from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import app
from packages.auth.gateway import (
    AuthExpiredToken,
    AuthIdentity,
    AuthInvalidToken,
    AuthProvider,
    AuthProviderTimeout,
    AuthProviderUnavailable,
    AuthRefreshFailed,
    AuthSessionResult,
    AuthSignOutFailed,
    AuthTokenSession,
)


class FakeRouteGateway:
    def __init__(self, *, anonymous: bool = True) -> None:
        self.identity = AuthIdentity(
            user_id=UUID("22222222-2222-4222-8222-222222222222"),
            is_anonymous=anonymous,
            role="anon" if anonymous else "authenticated",
        )
        self.fail_current: Exception | None = None
        self.fail_sign_in: Exception | None = None
        self.fail_refresh: Exception | None = None
        self.fail_sign_out: Exception | None = None
        self.sign_out_calls = 0

    def _result(self) -> AuthSessionResult:
        return AuthSessionResult(
            identity=self.identity,
            session=AuthTokenSession(
                access_token=SecretStr("access-token-secret"),
                refresh_token=SecretStr("refresh-token-secret"),
                expires_in=1800,
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=1800),
            ),
            provider=AuthProvider.SUPABASE,
        )

    def sign_in_anonymous(self, captcha_token=None):
        if self.fail_sign_in:
            raise self.fail_sign_in
        return self._result()

    def refresh_access_token(self, refresh_token):
        if self.fail_refresh:
            raise self.fail_refresh
        return self._result()

    def get_current_user(self, access_token):
        if self.fail_current:
            raise self.fail_current
        return self.identity

    def sign_out(self, access_token):
        self.sign_out_calls += 1
        if self.fail_sign_out:
            raise self.fail_sign_out

    def link_identity(self, access_token, provider):
        raise AssertionError("not used in session routes")


@pytest.fixture
def supabase_context() -> tuple[TestClient, FakeRouteGateway]:
    original_settings = app.state.settings
    original_gateway = app.state.auth_gateway
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
        anonymous_session_ttl_seconds=7200,
    )
    gateway = FakeRouteGateway()
    app.state.settings = settings
    app.state.auth_gateway = gateway
    try:
        with TestClient(app, base_url="http://testserver") as client:
            yield client, gateway
    finally:
        app.state.settings = original_settings
        app.state.auth_gateway = original_gateway


def test_supabase_anonymous_creation_sets_safe_cookies_and_no_tokens_in_json(
    supabase_context: tuple[TestClient, FakeRouteGateway],
) -> None:
    client, _ = supabase_context
    response = client.post("/api/v1/sessions/anonymous")

    assert response.status_code == 201
    assert response.json()["principal_type"] == "anonymous"
    assert response.json()["is_anonymous"] is True
    assert response.json()["user_id"] == "22222222-2222-4222-8222-222222222222"
    assert "access-token-secret" not in response.text
    assert "refresh-token-secret" not in response.text
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 2
    assert any("profino_access_token=access-token-secret" in value for value in cookies)
    assert any("profino_refresh_token=refresh-token-secret" in value for value in cookies)
    for value in cookies:
        assert "HttpOnly" in value
        assert "SameSite=lax" in value
        assert "Path=/" in value
        assert "Secure" not in value
    assert any("Max-Age=1800" in value for value in cookies)
    assert any("Max-Age=7200" in value for value in cookies)


def test_supabase_current_user_resolution_returns_safe_metadata(supabase_context) -> None:
    client, _ = supabase_context
    client.post("/api/v1/sessions/anonymous")
    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 200
    assert response.json()["is_anonymous"] is True
    assert "access-token-secret" not in response.text
    assert response.json()["request_id"] == response.headers["x-request-id"]


def test_missing_access_cookie_has_stable_error(supabase_context) -> None:
    response = supabase_context[0].get("/api/v1/sessions/current")
    assert response.status_code == 401
    assert response.json()["error_code"] == "SUPABASE_ACCESS_COOKIE_MISSING"


def test_invalid_access_token_is_rejected_without_refresh_cookie(supabase_context) -> None:
    client, gateway = supabase_context
    client.cookies.set("profino_access_token", "invalid-token")
    gateway.fail_current = AuthInvalidToken("private token detail")
    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "SUPABASE_ACCESS_TOKEN_INVALID"
    assert "private token detail" not in response.text
    assert "invalid-token" not in response.text


def test_expired_access_token_refreshes_and_rotates_both_cookies(supabase_context) -> None:
    client, gateway = supabase_context
    client.cookies.set("profino_access_token", "expired-token")
    client.cookies.set("profino_refresh_token", "old-refresh-token")
    gateway.fail_current = AuthExpiredToken("expired-token")
    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 200
    cookies = response.headers.get_list("set-cookie")
    assert any("profino_access_token=access-token-secret" in value for value in cookies)
    assert any("profino_refresh_token=refresh-token-secret" in value for value in cookies)


def test_expired_access_token_without_refresh_cookie_is_rejected(supabase_context) -> None:
    client, gateway = supabase_context
    client.cookies.set("profino_access_token", "expired-token")
    gateway.fail_current = AuthExpiredToken("expired-token")
    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "SUPABASE_REFRESH_COOKIE_MISSING"


def test_failed_refresh_is_safe(supabase_context) -> None:
    client, gateway = supabase_context
    client.cookies.set("profino_access_token", "expired-token")
    client.cookies.set("profino_refresh_token", "refresh-token")
    gateway.fail_current = AuthExpiredToken("expired-token")
    gateway.fail_refresh = AuthRefreshFailed("private refresh detail")
    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "SUPABASE_SESSION_REFRESH_FAILED"
    assert "private refresh detail" not in response.text


def test_supabase_delete_signs_out_locally_clears_cookies_and_is_idempotent(supabase_context) -> None:
    client, gateway = supabase_context
    client.post("/api/v1/sessions/anonymous")
    first = client.delete("/api/v1/sessions/current")
    second = client.delete("/api/v1/sessions/current")

    assert first.status_code == 200
    assert second.status_code == 200
    assert gateway.sign_out_calls == 1
    assert all("Max-Age=0" in value for value in first.headers.get_list("set-cookie"))


def test_supabase_sign_out_is_isolated_between_independent_clients(supabase_context) -> None:
    _, gateway = supabase_context
    with TestClient(app, base_url="http://testserver") as client_a, TestClient(
        app, base_url="http://testserver"
    ) as client_b:
        assert client_a.post("/api/v1/sessions/anonymous").status_code == 201
        assert client_b.post("/api/v1/sessions/anonymous").status_code == 201
        assert client_a.get("/api/v1/sessions/current").status_code == 200
        assert client_b.get("/api/v1/sessions/current").status_code == 200

        signed_out_a = client_a.delete("/api/v1/sessions/current")
        assert signed_out_a.status_code == 200
        assert client_a.get("/api/v1/sessions/current").status_code == 401
        assert client_b.get("/api/v1/sessions/current").status_code == 200

        signed_out_b = client_b.delete("/api/v1/sessions/current")
        assert signed_out_b.status_code == 200
        assert client_b.delete("/api/v1/sessions/current").status_code == 200
        assert gateway.sign_out_calls == 2
        assert "access-token-secret" not in signed_out_a.text
        assert "refresh-token-secret" not in signed_out_a.text
        assert "access-token-secret" not in signed_out_b.text
        assert "refresh-token-secret" not in signed_out_b.text


def test_permanent_user_metadata_is_not_mislabeled_as_anonymous(supabase_context) -> None:
    client, gateway = supabase_context
    gateway.identity = AuthIdentity(
        user_id=UUID("33333333-3333-4333-8333-333333333333"),
        is_anonymous=False,
        role="authenticated",
    )
    client.cookies.set("profino_access_token", "access-token")
    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 200
    assert response.json()["principal_type"] == "authenticated"
    assert response.json()["is_anonymous"] is False
    assert response.json()["user_id"] == "33333333-3333-4333-8333-333333333333"


def test_sign_out_failure_does_not_expose_provider_details(supabase_context) -> None:
    client, gateway = supabase_context
    client.cookies.set("profino_access_token", "access-token")
    gateway.fail_sign_out = AuthSignOutFailed("private sign-out detail")
    response = client.delete("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "SUPABASE_SIGN_OUT_FAILED"
    assert "private sign-out detail" not in response.text
    assert "access-token" not in response.text


def test_provider_timeout_returns_safe_bounded_error(supabase_context) -> None:
    client, gateway = supabase_context
    gateway.fail_sign_in = AuthProviderTimeout("access-token-secret timeout")

    response = client.post("/api/v1/sessions/anonymous")

    assert response.status_code == 504
    assert response.json()["error_code"] == "SUPABASE_PROVIDER_TIMEOUT"
    assert response.json()["retryable"] is True
    assert "access-token-secret" not in response.text


def test_provider_unavailable_returns_safe_error(supabase_context) -> None:
    client, gateway = supabase_context
    gateway.fail_sign_in = AuthProviderUnavailable("private provider detail")

    response = client.post("/api/v1/sessions/anonymous")

    assert response.status_code == 503
    assert response.json()["error_code"] == "SUPABASE_PROVIDER_UNAVAILABLE"
    assert response.json()["retryable"] is True
    assert "private provider detail" not in response.text
