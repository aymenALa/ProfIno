from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.saved_resource_routes import router
from packages.auth.gateway import AuthIdentity
from packages.domain.roadmap import profino_curriculum_roadmap
from packages.domain.saved_learning_resource import InMemorySavedLearningResourceRepository, SavedLearningResourceService


OWNER = UUID("66666666-6666-4666-8666-666666666666")
OTHER_OWNER = UUID("77777777-7777-4777-8777-777777777777")


class Gateway:
    def __init__(self, owner: UUID = OWNER, anonymous: bool = False) -> None:
        self.owner = owner
        self.anonymous = anonymous

    def get_current_user(self, access_token):
        return AuthIdentity(user_id=self.owner, is_anonymous=self.anonymous, role="authenticated")

    def sign_in_anonymous(self, captcha_token=None):
        raise AssertionError("not used")

    def refresh_access_token(self, refresh_token):
        raise AssertionError("not used")

    def sign_out(self, access_token):
        return None

    def link_identity(self, access_token, provider):
        raise AssertionError("not used")


def make_app(*, owner: UUID = OWNER, anonymous: bool = False) -> tuple[FastAPI, Gateway]:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(_env_file=None, environment=Environment.TEST, auth_backend=AuthBackend.SUPABASE, supabase_url="https://example.supabase.co", supabase_publishable_key=SecretStr("publishable-placeholder"))
    app.state.identity_session_service = object()
    gateway = Gateway(owner, anonymous)
    app.state.auth_gateway = gateway
    app.state.saved_learning_resource_service = SavedLearningResourceService(InMemorySavedLearningResourceRepository(), {node.node_id for node in profino_curriculum_roadmap().nodes})
    app.include_router(router)
    return app, gateway


def resource_payload() -> dict[str, object]:
    return {
        "title": "  Python  functions ",
        "provider": "YouTube",
        "canonical_url": "https://www.youtube.com/watch?v=abc123",
        "resource_type": "video",
        "subject": "development",
        "level": "beginner",
        "language": "en",
        "instructor_or_author": "Instructor",
        "description": "A bounded explanation.",
        "free_access_evidence": {"statement": "Public access verified.", "verified_at": datetime.now(timezone.utc).isoformat()},
        "verification_status": "verified",
        "source_attribution": "YouTube Data API",
        "embed_eligibility": "allowed",
        "embed_url": "https://www.youtube-nocookie.com/embed/abc123",
        "roadmap_node_id": "learning-workflow",
        "private_note": "Review this later.",
    }


def client_for(app: FastAPI) -> TestClient:
    client = TestClient(app)
    client.cookies.set("profino_access_token", "caller-token")
    return client


def test_saved_resource_lifecycle_is_caller_owned_and_safe() -> None:
    app, _ = make_app()
    client = client_for(app)
    created = client.post("/api/v1/resources/saved", json=resource_payload())
    assert created.status_code == 201
    saved = created.json()
    resource_id = saved["id"]
    assert saved["title"] == "Python functions"
    assert "owner_id" not in created.text
    assert "access_token" not in created.text

    listed = client.get("/api/v1/resources/saved")
    assert listed.status_code == 200
    assert len(listed.json()["resources"]) == 1
    updated = client.patch(f"/api/v1/resources/saved/{resource_id}", json={"private_note": "  Updated note  ", "private_label": "  Exam prep  "})
    assert updated.status_code == 200
    assert updated.json()["private_note"] == "Updated note"
    assert updated.json()["private_label"] == "Exam prep"
    omitted = client.patch(f"/api/v1/resources/saved/{resource_id}", json={"private_note": "Still here"})
    assert omitted.json()["private_label"] == "Exam prep"
    removed = client.delete(f"/api/v1/resources/saved/{resource_id}")
    assert removed.status_code == 200
    assert client.get("/api/v1/resources/saved").json()["resources"] == []


def test_saved_resource_rejects_duplicates_unverified_and_arbitrary_urls() -> None:
    app, _ = make_app()
    client = client_for(app)
    assert client.post("/api/v1/resources/saved", json=resource_payload()).status_code == 201
    assert client.post("/api/v1/resources/saved", json=resource_payload()).status_code == 409
    unverified = resource_payload()
    unverified["free_access_evidence"] = None
    assert client.post("/api/v1/resources/saved", json=unverified).status_code == 422
    arbitrary = resource_payload()
    arbitrary["canonical_url"] = "https://example.com/not-approved"
    assert client.post("/api/v1/resources/saved", json=arbitrary).status_code == 422


def test_saved_resource_rejects_anonymous_and_cross_owner_access() -> None:
    app, gateway = make_app()
    client = client_for(app)
    created = client.post("/api/v1/resources/saved", json=resource_payload())
    resource_id = created.json()["id"]
    gateway.owner = OTHER_OWNER
    assert client.patch(f"/api/v1/resources/saved/{resource_id}", json={"private_note": "no"}).status_code == 404
    assert client.delete(f"/api/v1/resources/saved/{resource_id}").status_code == 404

    anonymous_app, _ = make_app(anonymous=True)
    anonymous = client_for(anonymous_app)
    assert anonymous.get("/api/v1/resources/saved").status_code == 403
    assert anonymous.post("/api/v1/resources/saved", json=resource_payload()).status_code == 403
