from __future__ import annotations

from apps.api.app.config import AuthBackend, Settings
from packages.auth.factory import LazySupabaseAuthGateway, _build_supabase_client, create_auth_gateway
from packages.auth.gateway import (
    AuthCapabilityUnavailable,
    AuthConfigurationError,
    AuthGateway,
    FakeAuthGateway,
)


def memory_settings() -> Settings:
    return Settings(_env_file=None, auth_backend=AuthBackend.MEMORY)


def supabase_settings() -> Settings:
    return Settings(
        _env_file=None,
        auth_backend=AuthBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )


def test_memory_backend_returns_fake_gateway_without_constructing_client() -> None:
    calls: list[object] = []

    gateway = create_auth_gateway(memory_settings(), client_builder=lambda settings: calls.append(settings))

    assert isinstance(gateway, FakeAuthGateway)
    assert isinstance(gateway, AuthGateway)
    assert calls == []


def test_supabase_backend_returns_lazy_provider_neutral_gateway() -> None:
    calls: list[object] = []

    def builder(settings):
        calls.append(settings)
        return object()

    gateway = create_auth_gateway(supabase_settings(), client_builder=builder)

    assert isinstance(gateway, LazySupabaseAuthGateway)
    assert isinstance(gateway, AuthGateway)
    assert calls == []


def test_supabase_client_construction_is_deferred_until_first_operation() -> None:
    calls: list[object] = []

    class UnusedClient:
        pass

    def builder(settings):
        calls.append(settings)
        return UnusedClient()

    gateway = create_auth_gateway(supabase_settings(), client_builder=builder)
    assert calls == []

    try:
        gateway.link_identity("access-placeholder", "google")
    except AuthCapabilityUnavailable:
        pass

    assert len(calls) == 1


def test_official_supabase_client_constructs_with_sync_options_without_network() -> None:
    client = _build_supabase_client(supabase_settings())

    assert client.auth is not None
    assert client.options.persist_session is False
    assert client.options.auto_refresh_token is False
    assert hasattr(client.options, "storage")
    assert hasattr(client.options, "httpx_client")
    assert client.options.httpx_client is not None
    assert client.options.httpx_client.timeout.connect == 10.0
    assert client.options.httpx_client.timeout.read == 10.0
    assert client.options.httpx_client.timeout.write == 10.0
    assert client.options.httpx_client.timeout.pool == 10.0


def test_factory_rejects_missing_supabase_configuration_without_secret_output() -> None:
    settings = Settings(_env_file=None, auth_backend=AuthBackend.MEMORY)
    settings.auth_backend = AuthBackend.SUPABASE
    settings.supabase_publishable_key = None

    try:
        create_auth_gateway(settings)
    except AuthConfigurationError as error:
        assert "publishable key" in str(error)
        assert "service" not in str(error).lower()
    else:
        raise AssertionError("Expected missing Supabase configuration to fail")
