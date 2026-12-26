from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import app
from packages.auth.gateway import AuthIdentity, AuthProvider, AuthRegistrationResult, AuthSessionResult, AuthTokenSession


class EmailGateway:
    def __init__(self, *, anonymous=False, confirmation=False):
        self.identity = AuthIdentity(user_id=UUID("33333333-3333-4333-8333-333333333333"), is_anonymous=anonymous, role="authenticated")
        self.confirmation = confirmation
        self.sign_out_calls = 0

    def sign_up_email(self, email, password):
        return AuthRegistrationResult(identity=self.identity, session=None if self.confirmation else self._session(), provider=AuthProvider.SUPABASE)

    def sign_in_email(self, email, password):
        return AuthSessionResult(identity=self.identity, session=self._session(), provider=AuthProvider.SUPABASE)

    def _session(self):
        return AuthTokenSession(access_token=SecretStr("email-access-secret"), refresh_token=SecretStr("email-refresh-secret"), expires_in=1800, expires_at=datetime.now(timezone.utc) + timedelta(seconds=1800))

    def sign_out(self, access_token):
        self.sign_out_calls += 1


def context(*, confirmation=False):
    old_settings, old_gateway = app.state.settings, app.state.auth_gateway
    app.state.settings = Settings(_env_file=None, environment=Environment.TEST, auth_backend=AuthBackend.SUPABASE, supabase_url="https://example.supabase.co", supabase_publishable_key="placeholder")
    app.state.auth_gateway = EmailGateway(confirmation=confirmation)
    return old_settings, old_gateway


def test_email_signup_confirmation_and_signin_use_http_only_cookies_without_secret_json():
    old_settings, old_gateway = context(confirmation=True)
    try:
        with TestClient(app) as client:
            signup = client.post("/api/v1/auth/signup", json={"email": "Learner@Example.com", "password": "password-secret", "confirmation_password": "password-secret"})
            assert signup.status_code == 200
            assert signup.json()["status"] == "email_confirmation_required"
            assert "password-secret" not in signup.text
            signin = client.post("/api/v1/auth/signin", json={"email": "learner@example.com", "password": "password-secret"})
            assert signin.status_code == 200
            assert signin.json()["status"] == "signed_in"
            assert "email-access-secret" not in signin.text
            assert any("HttpOnly" in value for value in signin.headers.get_list("set-cookie"))
            assert any("profino_session=" in value and "Max-Age=0" in value for value in signin.headers.get_list("set-cookie"))
    finally:
        app.state.settings, app.state.auth_gateway = old_settings, old_gateway


def test_email_signup_rejects_password_mismatch_and_extra_fields():
    old_settings, old_gateway = context()
    try:
        with TestClient(app) as client:
            mismatch = client.post("/api/v1/auth/signup", json={"email": "a@example.com", "password": "password-one", "confirmation_password": "password-two"})
            assert mismatch.status_code == 422
            extra = client.post("/api/v1/auth/signin", json={"email": "a@example.com", "password": "password-one", "owner_id": "forbidden"})
            assert extra.status_code == 422
    finally:
        app.state.settings, app.state.auth_gateway = old_settings, old_gateway
