from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

import httpx

from packages.domain.saved_learning_resource import (
    InMemorySavedLearningResourceRepository,
    SavedLearningResourceProviderUnavailable,
    SavedLearningResourceRecord,
)


SavedResourceClientBuilder = Callable[[str], Any]
_COLUMNS = "id,owner_id,title,provider,canonical_url,resource_type,subject,level,language,instructor_or_author,description,free_access_evidence,verification_status,source_attribution,embed_eligibility,embed_url,roadmap_node_id,private_note,private_label,saved_at,updated_at"


def _safe_provider_error(error: Exception) -> SavedLearningResourceProviderUnavailable:
    return SavedLearningResourceProviderUnavailable()


def _build_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise SavedLearningResourceProviderUnavailable()
    timeout = settings.supabase_auth_timeout_seconds
    client = httpx.Client(timeout=httpx.Timeout(timeout), follow_redirects=True, http2=True)
    return create_client(
        settings.supabase_url,
        settings.supabase_publishable_key.get_secret_value(),
        options=SyncClientOptions(
            auto_refresh_token=False,
            persist_session=False,
            headers={"Authorization": f"Bearer {access_token}"},
            postgrest_client_timeout=timeout,
            httpx_client=client,
        ),
    )


def _records(response: Any) -> list[SavedLearningResourceRecord]:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if not isinstance(data, list) or any(not isinstance(item, Mapping) for item in data):
        raise SavedLearningResourceProviderUnavailable()
    try:
        return [SavedLearningResourceRecord.model_validate(dict(item)) for item in data]
    except Exception:
        raise SavedLearningResourceProviderUnavailable() from None


def _record(response: Any) -> SavedLearningResourceRecord | None:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if isinstance(data, list):
        data = data[0] if data else None
    if data is None:
        return None
    if not isinstance(data, Mapping):
        raise SavedLearningResourceProviderUnavailable()
    try:
        return SavedLearningResourceRecord.model_validate(dict(data))
    except Exception:
        raise SavedLearningResourceProviderUnavailable() from None


class SupabaseSavedLearningResourceRepository:
    def __init__(self, settings: Any, *, client_builder: SavedResourceClientBuilder | None = None) -> None:
        self._client_builder = client_builder or (lambda token: _build_client(settings, token))

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise SavedLearningResourceProviderUnavailable()
        try:
            return self._client_builder(access_token)
        except SavedLearningResourceProviderUnavailable:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def list(self, owner_id: UUID, *, access_token: str | None = None) -> list[SavedLearningResourceRecord]:
        try:
            response = self._client(access_token).table("saved_learning_resources").select(_COLUMNS).eq("owner_id", str(owner_id)).order("updated_at", desc=True).execute()
            return _records(response)
        except SavedLearningResourceProviderUnavailable:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def create(self, record: SavedLearningResourceRecord, *, access_token: str | None = None) -> SavedLearningResourceRecord:
        try:
            payload = record.model_dump(mode="json")
            response = self._client(access_token).table("saved_learning_resources").insert(payload).select(_COLUMNS).maybe_single().execute()
            return _record(response) or record
        except SavedLearningResourceProviderUnavailable:
            raise
        except Exception as error:
            if "duplicate" in type(error).__name__.lower() or "unique" in str(error).lower():
                from packages.domain.saved_learning_resource import SavedLearningResourceDuplicate
                raise SavedLearningResourceDuplicate() from None
            raise _safe_provider_error(error) from None

    def get(self, owner_id: UUID, resource_id: UUID, *, access_token: str | None = None) -> SavedLearningResourceRecord | None:
        try:
            response = self._client(access_token).table("saved_learning_resources").select(_COLUMNS).eq("owner_id", str(owner_id)).eq("id", str(resource_id)).maybe_single().execute()
            return _record(response)
        except SavedLearningResourceProviderUnavailable:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def update(self, record: SavedLearningResourceRecord, *, access_token: str | None = None) -> SavedLearningResourceRecord:
        try:
            response = self._client(access_token).table("saved_learning_resources").update({"private_note": record.private_note, "private_label": record.private_label, "roadmap_node_id": record.roadmap_node_id, "updated_at": record.updated_at.isoformat()}).eq("owner_id", str(record.owner_id)).eq("id", str(record.id)).select(_COLUMNS).maybe_single().execute()
            return _record(response) or record
        except SavedLearningResourceProviderUnavailable:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def delete(self, owner_id: UUID, resource_id: UUID, *, access_token: str | None = None) -> bool:
        try:
            self._client(access_token).table("saved_learning_resources").delete().eq("owner_id", str(owner_id)).eq("id", str(resource_id)).execute()
            return True
        except SavedLearningResourceProviderUnavailable:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None


def create_saved_learning_resource_repository(settings: Any):
    backend = getattr(getattr(settings, "persistence_backend", "memory"), "value", settings.persistence_backend)
    if backend == "memory":
        return InMemorySavedLearningResourceRepository()
    if backend == "supabase":
        return SupabaseSavedLearningResourceRepository(settings)
    raise SavedLearningResourceProviderUnavailable()
