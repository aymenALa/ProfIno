from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.privacy_routes import router
from packages.auth.gateway import AuthIdentity
from packages.domain.communication_preferences import CommunicationPreferencesService, InMemoryCommunicationPreferencesRepository
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore
from packages.domain.privacy import PrivacyDataService
from packages.domain.profile import InMemoryProfileRepository, ProfileService
from packages.domain.roadmap import profino_curriculum_roadmap
from packages.domain.roadmap_progress import InMemoryRoadmapProgressRepository, RoadmapProgressService
from packages.domain.saved_learning_resource import InMemorySavedLearningResourceRepository, SavedLearningResourceService

USER_ID = UUID("77777777-7777-4777-8777-777777777777")


class Gateway:
    def __init__(self, anonymous=False): self.identity = AuthIdentity(user_id=USER_ID, is_anonymous=anonymous, role="authenticated")
    def get_current_user(self, access_token): return self.identity


def make_app(anonymous=False):
    app = FastAPI(); app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(_env_file=None, environment=Environment.TEST, auth_backend=AuthBackend.SUPABASE, supabase_url="https://example.supabase.co", supabase_publishable_key="placeholder")
    app.state.identity_session_service = IdentitySessionService(InMemoryIdentitySessionStore()); app.state.auth_gateway = Gateway(anonymous)
    roadmap = profino_curriculum_roadmap()
    app.state.privacy_service = PrivacyDataService(
        profile=ProfileService(InMemoryProfileRepository()),
        preferences=CommunicationPreferencesService(InMemoryCommunicationPreferencesRepository()),
        progress=RoadmapProgressService(InMemoryRoadmapProgressRepository(), roadmap),
        saved=SavedLearningResourceService(InMemorySavedLearningResourceRepository(), {node.node_id for node in roadmap.nodes}),
    )
    app.include_router(router); return app


def test_privacy_requires_confirmation_and_does_not_expose_sensitive_fields():
    client = TestClient(make_app()); client.cookies.set("profino_access_token", "access")
    assert client.get("/api/v1/privacy/summary").status_code == 200
    assert client.get("/api/v1/privacy/export").status_code == 200
    denied = client.request("DELETE", "/api/v1/privacy/saved_resources", json={"confirmation": "no"})
    assert denied.status_code == 422
    deleted = client.request("DELETE", "/api/v1/privacy/saved_resources", json={"confirmation": "DELETE"})
    assert deleted.status_code == 200
    assert "owner_id" not in deleted.text and "token" not in deleted.text


def test_privacy_denies_anonymous_callers():
    client = TestClient(make_app(anonymous=True)); client.cookies.set("profino_access_token", "access")
    response = client.get("/api/v1/privacy/summary")
    assert response.status_code == 403
    assert response.json()["error_code"] == "PRIVACY_ANONYMOUS_FORBIDDEN"


def test_privacy_delete_all_returns_bounded_category_statuses() -> None:
    client = TestClient(make_app()); client.cookies.set("profino_access_token", "access")
    response = client.post("/api/v1/privacy/delete-all", json={"confirmation": "DELETE ALL"})
    assert response.status_code == 200
    payload = response.json()
    assert {item["category"] for item in payload["category_statuses"]} == {
        "profile", "communication_preferences", "roadmap_progress", "saved_resources",
        "conversations", "documents", "chunks", "storage_objects",
    }
    assert all(item["status"] in {"deleted", "already_empty", "failed", "not_verified"} for item in payload["category_statuses"])
    assert "provider secret" not in response.text
