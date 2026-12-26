from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.roadmap_planner_routes import router
from packages.auth.gateway import AuthIdentity
from packages.db.profile_repository import InMemoryProfileRepository
from packages.domain.profile import ProfileRecord, ProfileService
from packages.domain.roadmap_planner import DeterministicRoadmapPlanner


OWNER = UUID("44444444-4444-4444-8444-444444444444")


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


def make_app(anonymous: bool = False) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(_env_file=None, environment=Environment.TEST, auth_backend=AuthBackend.SUPABASE, supabase_url="https://example.supabase.co", supabase_publishable_key=SecretStr("publishable-placeholder"))
    app.state.identity_session_service = object()
    app.state.auth_gateway = Gateway(anonymous)
    repository = InMemoryProfileRepository({OWNER: ProfileRecord(id=OWNER, study_field="development", current_level="beginner", created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))})
    app.state.profile_service = ProfileService(repository)
    app.state.roadmap_planner = DeterministicRoadmapPlanner()
    app.include_router(router)
    return app


def test_personalized_route_is_caller_scoped_and_safe() -> None:
    client = TestClient(make_app())
    client.cookies.set("profino_access_token", "caller-token")
    response = client.post("/api/v1/roadmaps/personalized", json={"selected_subject": "development"})
    assert response.status_code == 200
    assert response.json()["roadmap"]["personalization_summary"]
    assert "owner_id" not in response.text
    assert "access_token" not in response.text


def test_personalized_route_rejects_anonymous_callers() -> None:
    client = TestClient(make_app(anonymous=True))
    client.cookies.set("profino_access_token", "caller-token")
    response = client.post("/api/v1/roadmaps/personalized", json={})
    assert response.status_code == 403
    assert response.json()["error_code"] == "ROADMAP_PLANNER_ANONYMOUS_FORBIDDEN"
