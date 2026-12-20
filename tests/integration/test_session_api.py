from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from apps.api.app.config import Environment, Settings
from apps.api.app.main import app
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore


class FakeClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value

    def advance(self, delta: timedelta) -> None:
        self.value += delta


@pytest.fixture
def session_context() -> tuple[TestClient, FakeClock]:
    original_settings = app.state.settings
    original_service = app.state.identity_session_service
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        anonymous_session_ttl_seconds=3600,
    )
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    app.state.settings = settings
    app.state.identity_session_service = IdentitySessionService(
        InMemoryIdentitySessionStore(),
        session_ttl=timedelta(hours=1),
        clock=clock,
    )
    try:
        with TestClient(app, base_url="http://testserver") as client:
            yield client, clock
    finally:
        app.state.settings = original_settings
        app.state.identity_session_service = original_service


def test_create_anonymous_session_sets_secure_local_cookie_and_safe_response(
    session_context: tuple[TestClient, FakeClock],
) -> None:
    client, _ = session_context

    response = client.post("/api/v1/sessions/anonymous")

    assert response.status_code == 201
    payload = response.json()
    assert payload["principal_type"] == "anonymous"
    assert payload["status"] == "active"
    assert payload["request_id"] == response.headers["x-request-id"]
    assert "session_id" not in payload
    assert "principal_id" not in payload
    cookie_value = client.cookies.get("profino_session")
    assert cookie_value
    assert cookie_value not in response.text
    set_cookie = response.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Path=/" in set_cookie
    assert "Max-Age=3600" in set_cookie
    assert "Secure" not in set_cookie


def test_current_session_resolves_from_cookie(session_context: tuple[TestClient, FakeClock]) -> None:
    client, _ = session_context
    created = client.post("/api/v1/sessions/anonymous")

    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["request_id"] == response.headers["x-request-id"]
    assert client.cookies.get("profino_session") not in response.text
    assert created.json()["created_at"] == response.json()["created_at"]


def test_missing_cookie_returns_typed_error(session_context: tuple[TestClient, FakeClock]) -> None:
    client, _ = session_context

    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "ANONYMOUS_SESSION_MISSING"
    assert response.json()["request_id"] == response.headers["x-request-id"]


def test_unknown_cookie_returns_typed_error(session_context: tuple[TestClient, FakeClock]) -> None:
    client, _ = session_context
    client.cookies.set("profino_session", str(uuid4()))

    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "ANONYMOUS_SESSION_UNKNOWN"
    assert "profino_session" not in response.text


def test_expired_cookie_returns_typed_error(session_context: tuple[TestClient, FakeClock]) -> None:
    client, clock = session_context
    client.post("/api/v1/sessions/anonymous")
    clock.advance(timedelta(hours=1))

    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "ANONYMOUS_SESSION_EXPIRED"


def test_revoked_cookie_returns_typed_error(session_context: tuple[TestClient, FakeClock]) -> None:
    client, _ = session_context
    client.post("/api/v1/sessions/anonymous")
    cookie_value = client.cookies.get("profino_session")
    client.delete("/api/v1/sessions/current")
    client.cookies.set("profino_session", cookie_value)

    response = client.get("/api/v1/sessions/current")

    assert response.status_code == 401
    assert response.json()["error_code"] == "ANONYMOUS_SESSION_REVOKED"


def test_delete_revokes_and_clears_cookie_and_is_idempotent(
    session_context: tuple[TestClient, FakeClock],
) -> None:
    client, _ = session_context
    client.post("/api/v1/sessions/anonymous")

    first = client.delete("/api/v1/sessions/current")
    second = client.delete("/api/v1/sessions/current")

    assert first.status_code == 200
    assert first.json()["status"] == "revoked"
    assert "Max-Age=0" in first.headers["set-cookie"]
    assert client.cookies.get("profino_session") is None
    assert second.status_code == 200
    assert second.json()["status"] == "revoked"


def test_two_clients_receive_isolated_sessions(session_context: tuple[TestClient, FakeClock]) -> None:
    _, _ = session_context
    client_a = TestClient(app, base_url="http://testserver")
    client_b = TestClient(app, base_url="http://testserver")
    try:
        client_a.post("/api/v1/sessions/anonymous")
        client_b.post("/api/v1/sessions/anonymous")
        cookie_a = client_a.cookies.get("profino_session")
        cookie_b = client_b.cookies.get("profino_session")

        assert cookie_a and cookie_b and cookie_a != cookie_b
        client_a.delete("/api/v1/sessions/current")
        client_a.cookies.set("profino_session", cookie_a)
        assert client_a.get("/api/v1/sessions/current").json()["error_code"] == (
            "ANONYMOUS_SESSION_REVOKED"
        )
        assert client_b.get("/api/v1/sessions/current").status_code == 200
    finally:
        client_a.close()
        client_b.close()
