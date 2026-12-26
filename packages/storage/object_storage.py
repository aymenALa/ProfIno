from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from packages.domain.document import (
    DocumentOwner,
    DocumentProviderTimeout,
    DocumentProviderUnavailable,
    InMemoryObjectStorage,
    ObjectStorage,
)


StorageClientBuilder = Callable[[str], Any]


def _safe_storage_error(error: Exception) -> Exception:
    if isinstance(error, (httpx.TimeoutException, TimeoutError)) or "timeout" in type(error).__name__.lower():
        return DocumentProviderTimeout()
    return DocumentProviderUnavailable()


def _build_supabase_storage_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise DocumentProviderUnavailable("Supabase document storage is not configured.")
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


class SupabaseObjectStorage(ObjectStorage):
    """Caller-scoped Supabase Storage adapter; bucket creation is intentionally absent."""

    def __init__(self, settings: Any, *, client_builder: StorageClientBuilder | None = None) -> None:
        self._settings = settings
        self._client_builder = client_builder or (
            lambda token: _build_supabase_storage_client(settings, token)
        )

    def _bucket(self, access_token: str | None) -> Any:
        if not access_token:
            raise DocumentProviderUnavailable("A caller access token is required for document storage.")
        try:
            client = self._client_builder(access_token)
            return client.storage.from_(self._settings.storage_bucket)
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_storage_error(error) from None

    def put(
        self,
        path: str,
        content: bytes,
        *,
        content_type: str,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> None:
        try:
            self._bucket(access_token).upload(
                path,
                content,
                file_options={"content-type": content_type, "upsert": False},
            )
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_storage_error(error) from None

    def get(
        self,
        path: str,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> bytes:
        try:
            return bytes(self._bucket(access_token).download(path))
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_storage_error(error) from None

    def delete(
        self,
        path: str,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> None:
        try:
            self._bucket(access_token).remove([path])
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_storage_error(error) from None

    def count_existing(
        self,
        paths: list[str],
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> int:
        if not paths:
            return 0
        try:
            bucket = self._bucket(access_token)
            existing = 0
            for path in paths:
                parent, _, name = path.rpartition("/")
                entries = bucket.list(parent, {"limit": 1, "offset": 0, "search": name})
                if any(isinstance(entry, dict) and entry.get("name") == name for entry in (entries or [])):
                    existing += 1
            return existing
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_storage_error(error) from None


def create_object_storage(settings: Any) -> ObjectStorage:
    backend = getattr(
        getattr(settings, "document_storage_backend", "memory"),
        "value",
        settings.document_storage_backend,
    )
    if backend == "memory":
        return InMemoryObjectStorage()
    if backend == "supabase":
        return SupabaseObjectStorage(settings)
    raise DocumentProviderUnavailable("Unsupported document storage backend.")
