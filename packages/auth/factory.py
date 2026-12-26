from __future__ import annotations

from collections.abc import Callable

import httpx

from packages.auth.gateway import (
    AuthConfigurationError,
    AuthGateway,
    FakeAuthGateway,
    SupabaseAuthClientProtocol,
    SupabaseAuthConfigurationProtocol,
    SupabaseAuthGateway,
)


SupabaseClientBuilder = Callable[[SupabaseAuthConfigurationProtocol], SupabaseAuthClientProtocol]


def _build_supabase_client(settings: SupabaseAuthConfigurationProtocol) -> SupabaseAuthClientProtocol:
    """Construct the official client only after the first provider operation."""

    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise AuthConfigurationError("Supabase authentication requires URL and publishable key.")

    timeout = settings.supabase_auth_timeout_seconds
    http_client = httpx.Client(
        timeout=httpx.Timeout(timeout),
        follow_redirects=True,
        http2=True,
    )
    return create_client(
        settings.supabase_url,
        settings.supabase_publishable_key.get_secret_value(),
        options=SyncClientOptions(
            auto_refresh_token=False,
            persist_session=False,
            postgrest_client_timeout=timeout,
            storage_client_timeout=int(timeout),
            function_client_timeout=int(timeout),
            httpx_client=http_client,
        ),
    )


class LazySupabaseAuthGateway:
    """Provider-neutral gateway that defers SDK client creation until first use."""

    def __init__(
        self,
        settings: SupabaseAuthConfigurationProtocol,
        *,
        client_builder: SupabaseClientBuilder = _build_supabase_client,
    ) -> None:
        self._settings = settings
        self._client_builder = client_builder
        self._gateway: SupabaseAuthGateway | None = None

    def _get_gateway(self) -> SupabaseAuthGateway:
        if self._gateway is None:
            client = self._client_builder(self._settings)
            self._gateway = SupabaseAuthGateway(client, settings=self._settings)
        return self._gateway

    def sign_in_anonymous(self, captcha_token: str | None = None):
        return self._get_gateway().sign_in_anonymous(captcha_token)

    def sign_up_email(self, email: str, password: str):
        return self._get_gateway().sign_up_email(email, password)

    def sign_in_email(self, email: str, password: str):
        return self._get_gateway().sign_in_email(email, password)

    def refresh_access_token(self, refresh_token: str):
        return self._get_gateway().refresh_access_token(refresh_token)

    def get_current_user(self, access_token: str):
        return self._get_gateway().get_current_user(access_token)

    def sign_out(self, access_token: str) -> None:
        self._get_gateway().sign_out(access_token)

    def link_identity(self, access_token: str, provider: str):
        return self._get_gateway().link_identity(access_token, provider)


def create_auth_gateway(
    settings: SupabaseAuthConfigurationProtocol,
    *,
    client_builder: SupabaseClientBuilder = _build_supabase_client,
) -> AuthGateway:
    """Select the configured gateway without constructing a client in memory mode."""

    backend = getattr(settings, "auth_backend", "memory")
    backend_value = getattr(backend, "value", backend)
    if backend_value == "memory":
        return FakeAuthGateway()
    if backend_value == "supabase":
        if not settings.supabase_url or not settings.supabase_publishable_key:
            raise AuthConfigurationError("Supabase authentication requires URL and publishable key.")
        return LazySupabaseAuthGateway(settings, client_builder=client_builder)
    raise AuthConfigurationError("AUTH_BACKEND must be 'memory' or 'supabase'.")
