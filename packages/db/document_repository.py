from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

import httpx

from packages.domain.document import (
    DocumentOwner,
    DocumentProviderTimeout,
    DocumentProviderUnavailable,
    DocumentRecord,
    DocumentRepository,
    DocumentSourceType,
    DocumentStatus,
    MAX_DOCUMENT_LIST_LIMIT,
    InMemoryDocumentRepository,
)


DocumentClientBuilder = Callable[[str], Any]
_DOCUMENT_COLUMNS = (
    "id,owner_id,conversation_id,original_filename,storage_path,content_type,size_bytes,"
    "checksum_sha256,status,source_type,page_count,error_code,error_message,expires_at,"
    "created_at,updated_at,metadata"
)


def _safe_provider_error(error: Exception) -> Exception:
    if isinstance(error, (httpx.TimeoutException, TimeoutError)) or "timeout" in type(error).__name__.lower():
        return DocumentProviderTimeout()
    return DocumentProviderUnavailable()


def _build_supabase_document_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise DocumentProviderUnavailable("Supabase document persistence is not configured.")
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


def _row(response: Any) -> Mapping[str, Any] | None:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if isinstance(data, list):
        data = data[0] if data else None
    if data is None:
        return None
    if not isinstance(data, Mapping):
        raise DocumentProviderUnavailable()
    return data


def _rows(response: Any) -> list[Mapping[str, Any]]:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if data is None:
        return []
    if not isinstance(data, list) or any(not isinstance(item, Mapping) for item in data):
        raise DocumentProviderUnavailable()
    return list(data)


def _record(data: Mapping[str, Any], owner: DocumentOwner) -> DocumentRecord:
    try:
        return DocumentRecord(
            id=UUID(str(data["id"])),
            owner=owner,
            conversation_id=UUID(str(data["conversation_id"])) if data.get("conversation_id") else None,
            original_filename=str(data["original_filename"]),
            storage_path=str(data["storage_path"]) if data.get("storage_path") else None,
            content_type=str(data["content_type"]),
            size_bytes=int(data["size_bytes"]),
            checksum_sha256=str(data["checksum_sha256"]),
            status=DocumentStatus(str(data["status"])),
            source_type=DocumentSourceType(str(data["source_type"])),
            page_count=data.get("page_count"),
            error_code=data.get("error_code"),
            error_message=data.get("error_message"),
            expires_at=data.get("expires_at"),
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            metadata=dict(data.get("metadata") or {}),
        )
    except Exception:
        raise DocumentProviderUnavailable() from None


class SupabaseDocumentRepository(DocumentRepository):
    """RLS-bound document metadata repository using only the caller access token."""

    def __init__(self, settings: Any, *, client_builder: DocumentClientBuilder | None = None) -> None:
        self._settings = settings
        self._client_builder = client_builder or (
            lambda token: _build_supabase_document_client(settings, token)
        )

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise DocumentProviderUnavailable("A caller access token is required for document persistence.")
        try:
            return self._client_builder(access_token)
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def create(self, document: DocumentRecord, *, access_token: str | None = None) -> DocumentRecord:
        client = self._client(access_token)
        payload = document.model_dump(mode="json", exclude={"owner"})
        payload["owner_id"] = str(document.owner.principal_id)
        try:
            response = (
                client.table("documents")
                .insert(payload)
                .select(_DOCUMENT_COLUMNS)
                .single()
                .execute()
            )
            row = _row(response)
            if row is None:
                raise DocumentProviderUnavailable()
            return _record(row, document.owner)
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def get(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord | None:
        client = self._client(access_token)
        try:
            response = (
                client.table("documents")
                .select(_DOCUMENT_COLUMNS)
                .eq("id", str(document_id))
                .eq("owner_id", str(owner.principal_id))
                .maybe_single()
                .execute()
            )
            row = _row(response)
            return _record(row, owner) if row else None
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def list_owned(
        self,
        *,
        owner: DocumentOwner,
        limit: int,
        access_token: str | None = None,
    ) -> list[DocumentRecord]:
        client = self._client(access_token)
        bounded_limit = min(max(limit, 1), MAX_DOCUMENT_LIST_LIMIT)
        try:
            response = (
                client.table("documents")
                .select(_DOCUMENT_COLUMNS)
                .eq("owner_id", str(owner.principal_id))
                .neq("status", DocumentStatus.DELETED.value)
                .order("updated_at", desc=True)
                .order("id", desc=True)
                .limit(bounded_limit)
                .execute()
            )
            return [_record(row, owner) for row in _rows(response)]
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def delete(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord:
        existing = self.get(document_id, owner=owner, access_token=access_token)
        if existing is None:
            from packages.domain.document import DocumentNotFound

            raise DocumentNotFound()
        client = self._client(access_token)
        try:
            response = (
                client.table("documents")
                .delete()
                .eq("id", str(document_id))
                .eq("owner_id", str(owner.principal_id))
                .select(_DOCUMENT_COLUMNS)
                .single()
                .execute()
            )
            row = _row(response)
            if row is None:
                from packages.domain.document import DocumentNotFound

                raise DocumentNotFound()
            return _record(row, owner)
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def update_status(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        status: DocumentStatus,
        error_code: str | None = None,
        error_message: str | None = None,
        access_token: str | None = None,
    ) -> DocumentRecord:
        client = self._client(access_token)
        try:
            response = (
                client.table("documents")
                .update({"status": status.value, "error_code": error_code, "error_message": error_message})
                .eq("id", str(document_id))
                .eq("owner_id", str(owner.principal_id))
                .select(_DOCUMENT_COLUMNS)
                .single()
                .execute()
            )
            row = _row(response)
            if row is None:
                from packages.domain.document import DocumentNotFound

                raise DocumentNotFound()
            return _record(row, owner)
        except (DocumentProviderTimeout, DocumentProviderUnavailable):
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None


def create_document_repository(settings: Any) -> DocumentRepository:
    backend = getattr(
        getattr(settings, "document_persistence_backend", "memory"),
        "value",
        settings.document_persistence_backend,
    )
    if backend == "memory":
        return InMemoryDocumentRepository()
    if backend == "supabase":
        return SupabaseDocumentRepository(settings)
    raise DocumentProviderUnavailable("Unsupported document persistence backend.")
