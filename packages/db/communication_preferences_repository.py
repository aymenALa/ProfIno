from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID
from time import monotonic
import logging

import httpx

from packages.domain.communication_preferences import (
    CommunicationPreferencesProviderUnavailable,
    CommunicationPreferencesRecord,
    InMemoryCommunicationPreferencesRepository,
)
from packages.db.deletion_diagnostics import emit_deletion_diagnostic


_LOGGER = logging.getLogger(__name__)

ClientBuilder = Callable[[str], Any]


def _build_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise CommunicationPreferencesProviderUnavailable()
    timeout = settings.supabase_auth_timeout_seconds
    return create_client(
        settings.supabase_url,
        settings.supabase_publishable_key.get_secret_value(),
        options=SyncClientOptions(
            auto_refresh_token=False,
            persist_session=False,
            headers={"Authorization": f"Bearer {access_token}"},
            postgrest_client_timeout=timeout,
            httpx_client=httpx.Client(timeout=httpx.Timeout(timeout), follow_redirects=True, http2=True),
        ),
    )


def _row(response: Any) -> CommunicationPreferencesRecord | None:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if isinstance(data, list):
        data = data[0] if data else None
    if data is None:
        return None
    if not isinstance(data, Mapping):
        raise CommunicationPreferencesProviderUnavailable()
    try:
        return CommunicationPreferencesRecord.model_validate(dict(data))
    except Exception:
        raise CommunicationPreferencesProviderUnavailable() from None


def _response_has_row(response: Any) -> bool:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return bool(data)
    return data is not None


class SupabaseCommunicationPreferencesRepository:
    _columns = "owner_id,newsletter_opt_in,learning_updates_opt_in,product_updates_opt_in,preferred_language,update_frequency,consent_updated_at,updated_at"

    def __init__(self, settings: Any, *, client_builder: ClientBuilder | None = None) -> None:
        self._client_builder = client_builder or (lambda token: _build_client(settings, token))

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise CommunicationPreferencesProviderUnavailable()
        try:
            return self._client_builder(access_token)
        except CommunicationPreferencesProviderUnavailable:
            raise
        except Exception:
            raise CommunicationPreferencesProviderUnavailable() from None

    def get(self, owner_id: UUID, *, access_token: str | None = None) -> CommunicationPreferencesRecord | None:
        try:
            return _row(self._client(access_token).table("communication_preferences").select(self._columns).eq("owner_id", str(owner_id)).maybe_single().execute())
        except CommunicationPreferencesProviderUnavailable:
            raise
        except Exception:
            raise CommunicationPreferencesProviderUnavailable() from None

    def upsert(self, record: CommunicationPreferencesRecord, *, access_token: str | None = None) -> CommunicationPreferencesRecord:
        try:
            response = self._client(access_token).table("communication_preferences").upsert(record.model_dump(mode="json")).select(self._columns).maybe_single().execute()
            return _row(response) or record
        except CommunicationPreferencesProviderUnavailable:
            raise
        except Exception:
            raise CommunicationPreferencesProviderUnavailable() from None

    def delete(self, owner_id: UUID, *, access_token: str | None = None, request_id: str = "privacy-delete") -> bool:
        started = monotonic()
        try:
            client = self._client(access_token)
            current = (
                client.table("communication_preferences")
                .select("owner_id")
                .eq("owner_id", str(owner_id))
                .maybe_single()
                .execute()
            )
            if not _response_has_row(current):
                emit_deletion_diagnostic(_LOGGER, category="communication_preferences", request_id=request_id, duration_ms=int((monotonic() - started) * 1000), response=current, affected_rows=False)
                return False
            deleted = client.table("communication_preferences").delete().eq("owner_id", str(owner_id)).execute()
            remaining = (
                client.table("communication_preferences")
                .select("owner_id")
                .eq("owner_id", str(owner_id))
                .maybe_single()
                .execute()
            )
            if _response_has_row(remaining):
                emit_deletion_diagnostic(_LOGGER, category="communication_preferences", request_id=request_id, duration_ms=int((monotonic() - started) * 1000), response=deleted, affected_rows=False)
                raise CommunicationPreferencesProviderUnavailable()
            emit_deletion_diagnostic(_LOGGER, category="communication_preferences", request_id=request_id, duration_ms=int((monotonic() - started) * 1000), response=deleted, affected_rows=True)
            return True
        except CommunicationPreferencesProviderUnavailable:
            raise
        except Exception as exc:
            emit_deletion_diagnostic(_LOGGER, category="communication_preferences", request_id=request_id, duration_ms=int((monotonic() - started) * 1000), error=exc)
            raise CommunicationPreferencesProviderUnavailable() from None


def create_communication_preferences_repository(settings: Any):
    backend = getattr(getattr(settings, "persistence_backend", "memory"), "value", settings.persistence_backend)
    if backend == "memory":
        return InMemoryCommunicationPreferencesRepository()
    if backend == "supabase":
        return SupabaseCommunicationPreferencesRepository(settings)
    raise CommunicationPreferencesProviderUnavailable()
