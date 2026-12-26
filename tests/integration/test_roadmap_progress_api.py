from __future__ import annotations

from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.roadmap_progress_routes import router
from packages.auth.gateway import AuthIdentity
from packages.domain.roadmap import profino_curriculum_roadmap
from packages.domain.roadmap_progress import InMemoryRoadmapProgressRepository, RoadmapProgressService


OWNER = UUID("33333333-3333-4333-8333-333333333333")


class Gateway:
    def __init__(self, owner: UUID = OWNER, anonymous: bool = False) -> None:
        self.identity = AuthIdentity(user_id=owner, is_anonymous=anonymous, role="authenticated")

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


def make_app(gateway: Gateway) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(_env_file=None, environment=Environment.TEST, auth_backend=AuthBackend.SUPABASE, supabase_url="https://example.supabase.co", supabase_publishable_key=SecretStr("publishable-placeholder"))
    app.state.identity_session_service = object()
    app.state.auth_gateway = gateway
    app.state.roadmap_progress_service = RoadmapProgressService(InMemoryRoadmapProgressRepository(), profino_curriculum_roadmap())
    app.include_router(router)
    return app


def test_progress_routes_are_owned_and_do_not_return_owner_ids() -> None:
    client = TestClient(make_app(Gateway()))
    client.cookies.set("profino_access_token", "caller-token")
    updated = client.patch("/api/v1/roadmaps/profino-learning-foundation/progress/learning-workflow", json={"status": "completed"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "completed"
    assert "owner_id" not in updated.json()
    listed = client.get("/api/v1/roadmaps/profino-learning-foundation/progress")
    assert listed.status_code == 200
    assert len(listed.json()["progress"]) == 1
    reset = client.delete("/api/v1/roadmaps/profino-learning-foundation/progress/learning-workflow")
    assert reset.status_code == 200
    assert client.get("/api/v1/roadmaps/profino-learning-foundation/progress").json()["progress"] == []


def test_progress_routes_reject_anonymous_and_unknown_nodes_safely() -> None:
    anonymous = TestClient(make_app(Gateway(anonymous=True)))
    anonymous.cookies.set("profino_access_token", "caller-token")
    response = anonymous.get("/api/v1/roadmaps/profino-learning-foundation/progress")
    assert response.status_code == 403
    assert response.json()["error_code"] == "ROADMAP_PROGRESS_ANONYMOUS_FORBIDDEN"

    client = TestClient(make_app(Gateway()))
    client.cookies.set("profino_access_token", "caller-token")
    missing = client.patch("/api/v1/roadmaps/profino-learning-foundation/progress/not-a-node", json={"status": "completed"})
    assert missing.status_code == 404
    assert "not-a-node" not in missing.text
