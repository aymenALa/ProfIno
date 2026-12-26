from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.resource_routes import router
from packages.auth.gateway import AuthIdentity
from packages.domain.quota import InMemoryQuotaRepository, QuotaService
from packages.domain.resource_connectors import FreeAccessEvidence, ResourceConnectorResponse
from packages.domain.resource_source_registry import ResourceSourceRegistry


OWNER = UUID("55555555-5555-4555-8555-555555555555")


class Gateway:
    def __init__(self, anonymous: bool = False) -> None:
        self.identity = AuthIdentity(user_id=OWNER, is_anonymous=anonymous, role="authenticated")

    def get_current_user(self, access_token):
        return self.identity

    def sign_in_anonymous(self, captcha_token=None):
        raise AssertionError("not used")

    def refresh_access_token(self, refresh_token):
        raise AssertionError("not used")

    def sign_out(self, access_token):
        return None

    def link_identity(self, access_token, provider):
        raise AssertionError("not used")


class Connector:
    state = "configured"

    def __init__(self, failure_category=None) -> None:
        self.failure_category = failure_category
        self.requests = []

    def search(self, request):
        self.requests.append(request)
        if self.failure_category:
            return ResourceConnectorResponse(state="disabled", resources=[], failure_category=self.failure_category)
        return ResourceConnectorResponse(
            state="verified",
            resources=[
                {
                    "title": "Python functions",
                    "provider": "Approved channel",
                    "canonical_url": "https://www.youtube.com/watch?v=abc123",
                    "resource_type": "video",
                    "instructor_or_author": "Instructor",
                    "description": "A bounded educational overview.",
                    "free_access_evidence": {
                        "statement": "Public video access verified.",
                        "verified_at": datetime.now(timezone.utc).isoformat(),
                    },
                    "verification_status": "verified",
                    "embed_eligibility": "allowed",
                    "source_attribution": "Approved channel",
                    "accessed_at": datetime.now(timezone.utc).isoformat(),
                    "source_identifier": "youtube",
                    "video_id": "abc123",
                    "embed_url": "https://www.youtube-nocookie.com/embed/abc123",
                }
            ],
        )


def make_app(*, anonymous: bool = False, failure_category=None) -> tuple[FastAPI, Connector]:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key=SecretStr("publishable-placeholder"),
    )
    app.state.identity_session_service = object()
    app.state.auth_gateway = Gateway(anonymous)
    app.state.quota_service = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=100)
    connector = Connector(failure_category)
    app.state.youtube_connector = connector
    app.state.resource_source_registry = ResourceSourceRegistry({
        "youtube": connector,
        "official_documentation": Connector("disabled"),
        "university_open_course": Connector("disabled"),
        "learning_platform": Connector("disabled"),
    })
    app.include_router(router)
    return app, connector


def test_resource_search_is_explicit_bounded_and_returns_safe_projection() -> None:
    app, connector = make_app()
    client = TestClient(app)
    client.cookies.set("profino_access_token", "caller-token")

    response = client.post(
        "/api/v1/resources/search",
        json={"query": "  Python   functions ", "subject": "development", "level": "beginner", "max_results": 3},
    )

    assert response.status_code == 200
    assert connector.requests[0].search_terms == ["Python functions"]
    payload = response.json()
    assert payload["resources"][0]["title"] == "Python functions"
    assert "video_id" not in payload["resources"][0]
    assert "source_identifier" not in payload["resources"][0]
    assert "owner_id" not in response.text
    assert "access_token" not in response.text


def test_resource_search_rejects_anonymous_callers() -> None:
    app, _ = make_app(anonymous=True)
    client = TestClient(app)
    client.cookies.set("profino_access_token", "caller-token")

    response = client.post("/api/v1/resources/search", json={"query": "Python"})

    assert response.status_code == 403
    assert response.json()["error_code"] == "RESOURCE_SEARCH_AUTHENTICATED_REQUIRED"


def test_resource_search_reports_disabled_connector_without_fallback() -> None:
    app, _ = make_app(failure_category="disabled")
    client = TestClient(app)
    client.cookies.set("profino_access_token", "caller-token")

    response = client.post("/api/v1/resources/search", json={"query": "Python"})

    assert response.status_code == 503
    assert response.json()["error_code"] == "RESOURCE_SEARCH_CONNECTOR_DISABLED"


def test_resource_capabilities_are_safe_and_ordered() -> None:
    app, _ = make_app()
    client = TestClient(app)
    client.cookies.set("profino_access_token", "caller-token")

    response = client.get("/api/v1/resources/capabilities")

    assert response.status_code == 200
    sources = response.json()["sources"]
    assert [source["source_name"] for source in sources] == ["youtube", "official_documentation", "university_open_course", "learning_platform"]
    assert all("api_key" not in source for source in sources)
    assert all("endpoint" not in source for source in sources)


def test_resource_search_rejects_unavailable_explicit_source() -> None:
    app, _ = make_app()
    client = TestClient(app)
    client.cookies.set("profino_access_token", "caller-token")

    response = client.post("/api/v1/resources/search", json={"query": "Python", "source": "official_documentation"})

    assert response.status_code == 503
    assert response.json()["error_code"] == "RESOURCE_SEARCH_CONNECTOR_DISABLED"
