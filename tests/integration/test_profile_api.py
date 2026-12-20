from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import RequestIDMiddleware
from apps.api.app.profile_routes import router as profile_router
from packages.auth.gateway import AuthIdentity, AuthProvider, AuthSessionResult, AuthTokenSession
from packages.db.profile_repository import InMemoryProfileRepository
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore
from packages.domain.profile import (
    ProfileProviderTimeout,
    ProfileProviderUnavailable,
    ProfileRecord,
    ProfileService,
)


USER_ID = UUID("77777777-7777-4777-8777-777777777777")
OTHER_ID = UUID("88888888-8888-4888-8888-888888888888")
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


class ProfileGateway:
    def __init__(self, user_id: UUID = USER_ID, anonymous: bool = False) -> None:
        self.identity = AuthIdentity(user_id=user_id, is_anonymous=anonymous, role="authenticated")

    def _result(self):
        return AuthSessionResult(
            identity=self.identity,
            session=AuthTokenSession(
                access_token=SecretStr("profile-access-secret"),
                refresh_token=SecretStr("profile-refresh-secret"),
                expires_in=1800,
            ),
            provider=AuthProvider.SUPABASE,
        )

    def sign_in_anonymous(self, captcha_token=None):
        return self._result()

    def refresh_access_token(self, refresh_token):
        return self._result()

    def get_current_user(self, access_token):
        return self.identity

    def sign_out(self, access_token):
        return None

    def link_identity(self, access_token, provider):
        raise AssertionError("not used")


def make_app(gateway: ProfileGateway, repository=None) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )
    app.state.identity_session_service = object()
    app.state.auth_gateway = gateway
    app.state.profile_repository = repository or InMemoryProfileRepository()
    app.state.profile_service = ProfileService(app.state.profile_repository)
    app.include_router(profile_router)
    return app


def seeded_repository() -> InMemoryProfileRepository:
    return InMemoryProfileRepository(
        {
            USER_ID: ProfileRecord(
                id=USER_ID,
                display_name="Ada",
                avatar_url="https://example.invalid/ada.png",
                created_at=NOW,
                updated_at=NOW,
            ),
            OTHER_ID: ProfileRecord(
                id=OTHER_ID,
                display_name="Other",
                avatar_url=None,
                created_at=NOW,
                updated_at=NOW,
            ),
        }
    )


def test_get_and_patch_profile_return_only_safe_owned_data() -> None:
    client = TestClient(make_app(ProfileGateway(), seeded_repository()))
    client.cookies.set("profino_access_token", "access")

    response = client.get("/api/v1/profile", headers={"x-request-id": "profile-get"})
    assert response.status_code == 200
    assert response.json()["id"] == str(USER_ID)
    assert response.json()["display_name"] == "Ada"
    assert response.headers["x-request-id"] == "profile-get"
    assert "profile-access-secret" not in response.text
    assert "profile-refresh-secret" not in response.text
    assert "profino_access_token" not in response.text
    cross_user_query = client.get(f"/api/v1/profile?user_id={OTHER_ID}")
    assert cross_user_query.status_code == 200
    assert cross_user_query.json()["id"] == str(USER_ID)

    updated = client.patch(
        "/api/v1/profile",
        json={"display_name": "Grace", "avatar_url": None},
        headers={"x-request-id": "profile-patch"},
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Grace"
    assert updated.json()["avatar_url"] is None
    assert updated.json()["id"] == str(USER_ID)


def test_profile_rejects_anonymous_unknown_and_ownership_fields() -> None:
    anonymous = TestClient(make_app(ProfileGateway(anonymous=True), seeded_repository()))
    anonymous.cookies.set("profino_access_token", "access")
    response = anonymous.get("/api/v1/profile")
    assert response.status_code == 403
    assert response.json()["error_code"] == "PROFILE_ANONYMOUS_FORBIDDEN"

    client = TestClient(make_app(ProfileGateway(), seeded_repository()))
    client.cookies.set("profino_access_token", "access")
    unknown = client.patch("/api/v1/profile", json={"unknown": "value"})
    assert unknown.status_code == 422
    assert unknown.json()["error_code"] == "PROFILE_INVALID_UPDATE"
    assert "value" not in unknown.text

    ownership = client.patch(
        "/api/v1/profile",
        json={"id": str(OTHER_ID), "user_id": str(OTHER_ID)},
    )
    assert ownership.status_code == 422
    assert ownership.json()["error_code"] == "PROFILE_INVALID_UPDATE"


def test_profile_validates_fields_and_handles_missing_profile() -> None:
    client = TestClient(make_app(ProfileGateway(), seeded_repository()))
    client.cookies.set("profino_access_token", "access")
    invalid_name = client.patch("/api/v1/profile", json={"display_name": "   "})
    invalid_url = client.patch("/api/v1/profile", json={"avatar_url": "javascript:alert(1)"})
    empty = client.patch("/api/v1/profile", json={})

    assert invalid_name.status_code == 422
    assert invalid_url.status_code == 422
    assert empty.status_code == 422

    missing_id = UUID("99999999-9999-4999-8999-999999999999")
    missing_client = TestClient(make_app(ProfileGateway(missing_id), seeded_repository()))
    missing_client.cookies.set("profino_access_token", "access")
    missing_response = missing_client.get("/api/v1/profile")
    assert missing_response.status_code == 404
    assert missing_response.json()["error_code"] == "PROFILE_NOT_FOUND"


def test_memory_profile_mode_remains_deterministic_and_anonymous_is_rejected() -> None:
    from apps.api.app.config import AuthBackend

    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    app.state.settings = Settings(_env_file=None, environment=Environment.TEST, auth_backend=AuthBackend.MEMORY)
    app.state.identity_session_service = IdentitySessionService(InMemoryIdentitySessionStore())
    app.state.auth_gateway = ProfileGateway()
    app.state.profile_repository = InMemoryProfileRepository()
    app.state.profile_service = ProfileService(app.state.profile_repository)
    app.include_router(profile_router)
    session = app.state.identity_session_service.create_anonymous_session()
    client = TestClient(app)
    client.cookies.set("profino_session", session.scope.session_id)

    response = client.get("/api/v1/profile")
    assert response.status_code == 403
    assert response.json()["error_code"] == "PROFILE_ANONYMOUS_FORBIDDEN"


class FailingProfileRepository:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def get(self, user_id, *, access_token=None):
        raise self.error

    def update(self, user_id, changes, *, access_token=None):
        raise self.error


def test_profile_provider_errors_are_bounded_and_safe() -> None:
    timeout_client = TestClient(
        make_app(
            ProfileGateway(),
            FailingProfileRepository(ProfileProviderTimeout("private token detail")),
        )
    )
    timeout_client.cookies.set("profino_access_token", "access")
    timeout_response = timeout_client.get("/api/v1/profile")
    assert timeout_response.status_code == 504
    assert timeout_response.json()["error_code"] == "PROFILE_PROVIDER_TIMEOUT"
    assert "private token detail" not in timeout_response.text

    unavailable_client = TestClient(
        make_app(
            ProfileGateway(),
            FailingProfileRepository(ProfileProviderUnavailable("private provider detail")),
        )
    )
    unavailable_client.cookies.set("profino_access_token", "access")
    unavailable_response = unavailable_client.get("/api/v1/profile")
    assert unavailable_response.status_code == 503
    assert unavailable_response.json()["error_code"] == "PROFILE_PROVIDER_UNAVAILABLE"
    assert "private provider detail" not in unavailable_response.text
