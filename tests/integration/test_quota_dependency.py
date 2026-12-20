from __future__ import annotations

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.quota_dependencies import require_request_quota
from packages.auth.gateway import FakeAuthGateway
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore
from packages.domain.quota import InMemoryQuotaRepository, QuotaService


def make_app() -> tuple[FastAPI, IdentitySessionService]:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.MEMORY,
        request_quota_per_minute=1,
        token_quota_per_day=10,
    )
    service = IdentitySessionService(InMemoryIdentitySessionStore())
    app.state.identity_session_service = service
    app.state.auth_gateway = FakeAuthGateway()
    app.state.quota_service = QuotaService(
        InMemoryQuotaRepository(),
        request_limit_per_minute=1,
        token_limit_per_day=10,
    )

    @app.get("/future-protected")
    def future_protected(quota=Depends(require_request_quota)):
        return {"admitted": quota.admitted, "request_id": quota.quota.request_id}

    return app, service


def test_quota_dependency_uses_request_identity_and_propagates_request_id() -> None:
    app, service = make_app()
    first = service.create_anonymous_session()
    second = service.create_anonymous_session()
    client_a = TestClient(app)
    client_b = TestClient(app)
    client_a.cookies.set("profino_session", first.scope.session_id)
    client_b.cookies.set("profino_session", second.scope.session_id)

    response_a = client_a.get("/future-protected", headers={"x-request-id": "quota-a"})
    response_a_rejected = client_a.get("/future-protected")
    response_b = client_b.get("/future-protected")

    assert response_a.status_code == 200
    assert response_a.json()["request_id"] == "quota-a"
    assert response_a_rejected.status_code == 429
    assert response_a_rejected.json()["detail"]["error_code"] == "REQUEST_QUOTA_EXCEEDED"
    assert response_a_rejected.json()["detail"]["request_id"]
    assert response_b.status_code == 200
