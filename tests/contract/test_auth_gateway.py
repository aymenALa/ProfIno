from __future__ import annotations

from uuid import UUID

import pytest

from packages.auth.gateway import (
    AuthCapabilityUnavailable,
    AuthIdentity,
    AuthInvalidToken,
    AuthInvalidCredentials,
    AuthEmailConfirmationRequired,
    AuthRateLimited,
    AuthProvider,
    AuthProviderTimeout,
    AuthProviderUnavailable,
    AuthRefreshFailed,
    AuthSignOutFailed,
    FakeAuthGateway,
    SupabaseAuthGateway,
    AuthGateway,
    redact_sensitive_mapping,
    redact_token,
)
from apps.api.app.config import Settings


USER_ID = UUID("11111111-1111-1111-1111-111111111111")


class FakeSupabaseAuth:
    def __init__(self, *, user: dict, access: str = "access-secret", refresh: str = "refresh-secret") -> None:
        self.user = user
        self.access = access
        self.refresh = refresh
        self.sign_in_args = None
        self.sign_out_args = None
        self.failure: Exception | None = None

    def _response(self) -> dict:
        return {
            "user": self.user,
            "session": {
                "access_token": self.access,
                "refresh_token": self.refresh,
                "expires_in": 3600,
                "token_type": "bearer",
            },
        }

    def sign_in_anonymously(self, credentials=None):
        self.sign_in_args = credentials
        if self.failure:
            raise self.failure
        return self._response()

    def sign_up(self, credentials):
        if self.failure:
            raise self.failure
        return self._response()

    def sign_in_with_password(self, credentials):
        if self.failure:
            raise self.failure
        return self._response()

    def refresh_session(self, refresh_token=None):
        if self.failure:
            raise self.failure
        return self._response()

    def get_user(self, jwt=None):
        if self.failure:
            raise self.failure
        return {"user": self.user}

    def sign_out(self, options=None):
        self.sign_out_args = options
        if self.failure:
            raise self.failure


class FakeSupabaseClient:
    def __init__(self, auth: FakeSupabaseAuth) -> None:
        self.auth = auth


def gateway(auth: FakeSupabaseAuth) -> SupabaseAuthGateway:
    return SupabaseAuthGateway(
        FakeSupabaseClient(auth),
        settings=Settings(
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="publishable-placeholder",
        ),
    )


def test_fake_gateway_is_provider_neutral_and_extracts_anonymous_identity() -> None:
    fake: AuthGateway = FakeAuthGateway()
    result = fake.sign_in_anonymous()

    assert result.provider is AuthProvider.FAKE
    assert result.identity.is_anonymous is True
    assert result.safe_metadata()["user_id"] == "00000000-0000-0000-0000-000000000001"
    assert isinstance(fake, AuthGateway)


def test_permanent_identity_is_not_anonymous() -> None:
    fake = FakeAuthGateway(identity=AuthIdentity(user_id=USER_ID, is_anonymous=False, role="authenticated"))

    assert fake.get_current_user("ignored").is_anonymous is False


def test_session_serialization_and_redaction_never_include_raw_tokens_in_safe_metadata() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": True})
    result = gateway(auth).sign_in_anonymous()

    assert result.session.access_token.get_secret_value() == "access-secret"
    assert "access-secret" not in result.model_dump_json()
    assert "refresh-secret" not in result.model_dump_json()
    assert "access-secret" not in str(result.safe_metadata())
    assert redact_token("access-secret") == "[REDACTED]"
    assert redact_sensitive_mapping({"access_token": "access-secret", "nested": {"api_key": "key"}}) == {
        "access_token": "[REDACTED]",
        "nested": {"api_key": "[REDACTED]"},
    }


def test_supabase_anonymous_sign_in_uses_publishable_key_boundary_and_captcha_shape() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": True})

    result = gateway(auth).sign_in_anonymous(captcha_token="captcha-value")

    assert result.identity.user_id == USER_ID
    assert auth.sign_in_args == {"options": {"captcha_token": "captcha-value"}}


def test_email_signup_and_signin_use_injected_auth_transport_without_exposing_credentials() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": False})
    signup = gateway(auth).sign_up_email("Learner@Example.com", "password-secret")
    signin = gateway(auth).sign_in_email("Learner@Example.com", "password-secret")
    assert signup.email_confirmation_required is False
    assert signin.identity.is_anonymous is False
    assert "password-secret" not in signup.model_dump_json()
    assert "password-secret" not in signin.model_dump_json()


def test_email_signup_without_session_requires_confirmation() -> None:
    class ConfirmationAuth(FakeSupabaseAuth):
        def sign_up(self, credentials):
            return {"user": self.user, "session": None}

    result = gateway(ConfirmationAuth(user={"id": str(USER_ID), "is_anonymous": False})).sign_up_email("a@example.com", "password-secret")
    assert result.email_confirmation_required is True
    assert result.session is None


@pytest.mark.parametrize("failure, expected", [(ValueError("invalid credentials"), AuthInvalidCredentials), (ValueError("email confirmation required"), AuthEmailConfirmationRequired), (ValueError("rate limited"), AuthRateLimited)])
def test_email_auth_failures_map_to_safe_typed_categories(failure, expected) -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": False})
    auth.failure = failure
    with pytest.raises(expected):
        gateway(auth).sign_in_email("a@example.com", "password-secret")


def test_refresh_success_and_failure_are_typed() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": False})
    assert gateway(auth).refresh_access_token("refresh-secret").identity.user_id == USER_ID

    auth.failure = RuntimeError("refresh-secret provider detail")
    with pytest.raises(AuthRefreshFailed, match="refresh failed") as exc_info:
        gateway(auth).refresh_access_token("refresh-secret")
    assert "refresh-secret" not in str(exc_info.value)


def test_current_user_success_and_invalid_token_are_typed() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": True})
    assert gateway(auth).get_current_user("access-secret").is_anonymous is True

    auth.failure = ValueError("access-secret invalid")
    with pytest.raises(AuthInvalidToken, match="invalid or expired") as exc_info:
        gateway(auth).get_current_user("access-secret")
    assert "access-secret" not in str(exc_info.value)


def test_local_sign_out_and_provider_failure() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": True})
    gateway(auth).sign_out("access-secret")
    assert auth.sign_out_args == {"scope": "local"}

    auth.failure = TimeoutError("refresh-secret timeout")
    with pytest.raises(AuthProviderTimeout, match="timed out") as exc_info:
        gateway(auth).sign_out("access-secret")
    assert "refresh-secret" not in str(exc_info.value)


def test_sign_out_failure_is_safe_and_linking_is_explicitly_deferred() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": True})
    auth.failure = RuntimeError("private provider detail")
    with pytest.raises(AuthSignOutFailed) as exc_info:
        gateway(auth).sign_out("access-secret")
    assert "private provider detail" not in str(exc_info.value)

    with pytest.raises(AuthCapabilityUnavailable):
        gateway(FakeSupabaseAuth(user={"id": str(USER_ID)})).link_identity("access", "google")


def test_provider_timeout_is_typed_and_logs_no_secret(caplog: pytest.LogCaptureFixture) -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": True})
    auth.failure = TimeoutError("access-secret should never be logged")

    with caplog.at_level("INFO"):
        with pytest.raises(AuthProviderTimeout):
            gateway(auth).sign_in_anonymous()

    assert "access-secret" not in caplog.text
    assert "operation_timed_out" in caplog.text


def test_provider_unavailable_is_typed_without_provider_details() -> None:
    auth = FakeSupabaseAuth(user={"id": str(USER_ID), "is_anonymous": True})
    auth.failure = ConnectionError("private provider detail")

    with pytest.raises(AuthProviderUnavailable, match="unavailable") as exc_info:
        gateway(auth).sign_in_anonymous()

    assert "private provider detail" not in str(exc_info.value)
