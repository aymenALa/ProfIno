from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

import httpx

from packages.domain.roadmap_progress import (
    InMemoryRoadmapProgressRepository,
    RoadmapProgressProviderUnavailable,
    RoadmapProgressRecord,
)


ProgressClientBuilder = Callable[[str], Any]


def _safe_provider_error(exc: Exception) -> RoadmapProgressProviderUnavailable:
    return RoadmapProgressProviderUnavailable()


def _row(response: Any) -> RoadmapProgressRecord | None:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if isinstance(data, list):
        data = data[0] if data else None
    if data is None:
        return None
    if not isinstance(data, Mapping):
        raise RoadmapProgressProviderUnavailable()
    try:
        return RoadmapProgressRecord.model_validate(dict(data))
    except Exception:
        raise RoadmapProgressProviderUnavailable() from None


def _build_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RoadmapProgressProviderUnavailable()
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


class SupabaseRoadmapProgressRepository:
    _columns = "owner_id,roadmap_id,node_id,status,confidence_level,private_note,started_at,completed_at,updated_at"

    def __init__(self, settings: Any, *, client_builder: ProgressClientBuilder | None = None) -> None:
        self._client_builder = client_builder or (lambda token: _build_client(settings, token))

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise RoadmapProgressProviderUnavailable()
        try:
            return self._client_builder(access_token)
        except RoadmapProgressProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None

    def list(self, owner_id: UUID, roadmap_id: str, *, access_token: str | None = None) -> list[RoadmapProgressRecord]:
        client = self._client(access_token)
        try:
            response = client.table("roadmap_progress").select(self._columns).eq("owner_id", str(owner_id)).eq("roadmap_id", roadmap_id).order("updated_at", desc=True).execute()
            data = getattr(response, "data", None) or []
            return [record for item in data if (record := _row(type("Response", (), {"data": item})())) is not None]
        except RoadmapProgressProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None

    def get(self, owner_id: UUID, roadmap_id: str, node_id: str, *, access_token: str | None = None) -> RoadmapProgressRecord | None:
        client = self._client(access_token)
        try:
            response = client.table("roadmap_progress").select(self._columns).eq("owner_id", str(owner_id)).eq("roadmap_id", roadmap_id).eq("node_id", node_id).maybe_single().execute()
            return _row(response)
        except RoadmapProgressProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None

    def upsert(self, record: RoadmapProgressRecord, *, access_token: str | None = None) -> RoadmapProgressRecord:
        client = self._client(access_token)
        try:
            response = client.table("roadmap_progress").upsert(record.model_dump(mode="json")).select(self._columns).maybe_single().execute()
            return _row(response) or record
        except RoadmapProgressProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None

    def delete(self, owner_id: UUID, roadmap_id: str, node_id: str, *, access_token: str | None = None) -> bool:
        client = self._client(access_token)
        try:
            client.table("roadmap_progress").delete().eq("owner_id", str(owner_id)).eq("roadmap_id", roadmap_id).eq("node_id", node_id).execute()
            return True
        except RoadmapProgressProviderUnavailable:
            raise
        except Exception as exc:
            raise _safe_provider_error(exc) from None


def create_roadmap_progress_repository(settings: Any):
    backend = getattr(getattr(settings, "persistence_backend", "memory"), "value", settings.persistence_backend)
    if backend == "memory":
        return InMemoryRoadmapProgressRepository()
    if backend == "supabase":
        return SupabaseRoadmapProgressRepository(settings)
    raise RoadmapProgressProviderUnavailable()
