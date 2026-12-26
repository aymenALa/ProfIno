from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.account_routes import router
from apps.api.app.main import RequestIDMiddleware
from packages.auth.gateway import AuthGatewayError, AuthIdentity
from packages.domain.communication_preferences import CommunicationPreferencesService, InMemoryCommunicationPreferencesRepository
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore
from packages.domain.privacy import PrivacyDataService
from packages.domain.profile import InMemoryProfileRepository, ProfileService
from packages.domain.roadmap import profino_curriculum_roadmap
from packages.domain.roadmap_progress import InMemoryRoadmapProgressRepository, RoadmapProgressService
from packages.domain.saved_learning_resource import InMemorySavedLearningResourceRepository, SavedLearningResourceService

USER_ID = UUID("77777777-7777-4777-8777-777777777777")


class Gateway:
    def __init__(self, anonymous=False, failure=None):
        self.identity = AuthIdentity(user_id=USER_ID, is_anonymous=anonymous, role="authenticated")
        self.failure = failure
        self.signed_out = False

    def get_current_user(self, access_token):
        return self.identity

    def sign_out(self, access_token):
        if self.failure:
            raise self.failure
        self.signed_out = True


def make_app(*, anonymous=False, failure=None):
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="placeholder",
    )
    app.state.identity_session_service = IdentitySessionService(InMemoryIdentitySessionStore())
    app.state.auth_gateway = Gateway(anonymous, failure)
    roadmap = profino_curriculum_roadmap()
    app.state.privacy_service = PrivacyDataService(
        profile=ProfileService(InMemoryProfileRepository()),
        preferences=CommunicationPreferencesService(InMemoryCommunicationPreferencesRepository()),
        progress=RoadmapProgressService(InMemoryRoadmapProgressRepository(), roadmap),
        saved=SavedLearningResourceService(InMemorySavedLearningResourceRepository(), {node.node_id for node in roadmap.nodes}),
    )
    app.include_router(router)
    return app


def test_manual_auth_deletion_requires_explicit_confirmation_and_never_claims_auth_deleted():
    app = make_app()
    client = TestClient(app)
    client.cookies.set("profino_access_token", "access")
    denied = client.post("/api/v1/account/delete-personal-data", json={"confirmation": "DELETE ALL"})
    assert denied.status_code == 422
    result = client.post("/api/v1/account/delete-personal-data", json={"confirmation": "DELETE ACCOUNT DATA"})
    assert result.status_code == 200
    body = result.json()
    assert body["status"] == "application_data_deleted_auth_manual"
    assert body["auth_account_deletion"] == "manual_dashboard_required"
    assert body["session_status"] == "signed_out"
    assert app.state.auth_gateway.signed_out is True
    assert "token" not in result.text.lower()
    assert "owner_id" not in result.text


def test_manual_auth_deletion_denies_anonymous_callers():
    client = TestClient(make_app(anonymous=True))
    client.cookies.set("profino_access_token", "access")
    result = client.post("/api/v1/account/delete-personal-data", json={"confirmation": "DELETE ACCOUNT DATA"})
    assert result.status_code == 403
    assert result.json()["error_code"] == "ACCOUNT_DELETION_ANONYMOUS_FORBIDDEN"


def test_manual_auth_deletion_reports_sign_out_pending_without_claiming_auth_deleted():
    client = TestClient(make_app(failure=AuthGatewayError("provider failure")))
    client.cookies.set("profino_access_token", "access")
    result = client.post("/api/v1/account/delete-personal-data", json={"confirmation": "DELETE ACCOUNT DATA"})
    assert result.status_code == 200
    assert result.json()["status"] == "application_data_deleted_auth_manual"
    assert result.json()["session_status"] == "sign_out_pending"
    assert result.json()["auth_account_deletion"] == "manual_dashboard_required"
