from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

import httpx

from packages.domain.profile import (
    InMemoryProfileRepository,
    ProfileProviderTimeout,
    ProfileProviderUnavailable,
    ProfileRecord,
    ProfileRepository,
)


ProfileClientBuilder = Callable[[str], Any]


def _safe_provider_error(exc: Exception) -> ProfileProviderUnavailable:
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)) or "timeout" in type(exc).__name__.lower():
        return ProfileProviderTimeout("Profile persistence provider timed out.")
    return ProfileProviderUnavailable("Profile persistence provider is unavailable.")


def _row_from_response(response: Any) -> ProfileRecord | None:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if isinstance(data, list):
        data = data[0] if data else None
    if data is None:
        return None
    if not isinstance(data, Mapping):
        raise ProfileProviderUnavailable("Profile persistence provider returned an invalid row.")
    try:
        return ProfileRecord.model_validate(dict(data))
    except Exception:
        raise ProfileProviderUnavailable("Profile persistence provider returned an invalid row.") from None


def _build_supabase_profile_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise ProfileProviderUnavailable("Supabase profile persistence is not configured.")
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
            headers={"Authorization": f"Bearer {access_token}"},
            postgrest_client_timeout=timeout,
            storage_client_timeout=int(timeout),
            function_client_timeout=int(timeout),
            httpx_client=http_client,
        ),
    )


class SupabaseProfileRepository:
    """RLS-bound profile repository using the caller's access token."""

    _columns = "id,display_name,avatar_url,created_at,updated_at"

    def __init__(self, settings: Any, *, client_builder: ProfileClientBuilder | None = None) -> None:
        self._settings = settings
        self._client_builder = client_builder or (lambda token: _build_supabase_profile_client(settings, token))

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise ProfileProviderUnavailable("A caller access token is required for profile persistence.")
        try:
            return self._client_builder(access_token)
        except ProfileProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None

    def get(self, user_id: UUID, *, access_token: str | None = None) -> ProfileRecord | None:
        client = self._client(access_token)
        try:
            response = (
                client.table("profiles")
                .select(self._columns)
                .eq("id", str(user_id))
                .maybe_single()
                .execute()
            )
            return _row_from_response(response)
        except ProfileProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None

    def update(
        self,
        user_id: UUID,
        changes: Mapping[str, str | None],
        *,
        access_token: str | None = None,
    ) -> ProfileRecord | None:
        client = self._client(access_token)
        try:
            response = (
                client.table("profiles")
                .update(dict(changes))
                .eq("id", str(user_id))
                .select(self._columns)
                .maybe_single()
                .execute()
            )
            return _row_from_response(response)
        except ProfileProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None


def create_profile_repository(settings: Any) -> ProfileRepository:
    backend = getattr(getattr(settings, "auth_backend", "memory"), "value", settings.auth_backend)
    if backend == "memory":
        return InMemoryProfileRepository()
    if backend == "supabase":
        return SupabaseProfileRepository(settings)
    raise ProfileProviderUnavailable("Unsupported profile persistence backend.")
