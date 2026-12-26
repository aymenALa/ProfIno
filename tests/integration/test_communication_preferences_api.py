from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.communication_preferences_routes import router
from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from packages.auth.gateway import AuthIdentity, AuthProvider, AuthSessionResult, AuthTokenSession
from packages.domain.communication_preferences import CommunicationPreferencesService, InMemoryCommunicationPreferencesRepository
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore


USER_ID = UUID("77777777-7777-4777-8777-777777777777")


class Gateway:
    def __init__(self, anonymous: bool = False):
        self.identity = AuthIdentity(user_id=USER_ID, is_anonymous=anonymous, role="authenticated")

    def get_current_user(self, access_token):
        return self.identity


def make_app(anonymous: bool = False) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(_env_file=None, environment=Environment.TEST, auth_backend=AuthBackend.SUPABASE, supabase_url="https://example.supabase.co", supabase_publishable_key="publishable-placeholder")
    app.state.identity_session_service = IdentitySessionService(InMemoryIdentitySessionStore())
    app.state.auth_gateway = Gateway(anonymous)
    app.state.communication_preferences_service = CommunicationPreferencesService(InMemoryCommunicationPreferencesRepository())
    app.include_router(router)
    return app


def test_preferences_are_private_opt_in_and_safe() -> None:
    client = TestClient(make_app())
    client.cookies.set("profino_access_token", "access")
    default = client.get("/api/v1/communication-preferences")
    assert default.status_code == 200
    assert default.json()["newsletter_opt_in"] is False
    saved = client.put("/api/v1/communication-preferences", json={"newsletter_opt_in": True, "preferred_language": "  FR "})
    assert saved.status_code == 200
    assert saved.json()["newsletter_opt_in"] is True
    assert saved.json()["preferred_language"] == "fr"
    assert "owner_id" not in saved.json()
    assert client.post("/api/v1/communication-preferences/opt-out").json()["newsletter_opt_in"] is False
    assert client.put("/api/v1/communication-preferences", json={"owner_id": str(USER_ID)}).status_code == 422


def test_anonymous_preferences_are_denied_without_network_or_profile_changes() -> None:
    client = TestClient(make_app(anonymous=True))
    client.cookies.set("profino_access_token", "access")
    response = client.get("/api/v1/communication-preferences")
    assert response.status_code == 403
    assert response.json()["error_code"] == "COMMUNICATION_PREFERENCES_ANONYMOUS_FORBIDDEN"
