from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

import httpx

from packages.domain.conversation import (
    ConversationNotFound,
    ConversationOwner,
    ConversationOwnershipDenied,
    ConversationRecord,
    ConversationRepository,
    InMemoryConversationRepository,
    InMemoryMessageRepository,
    MessagePersistenceFailed,
    MessageRecord,
    MessageRepository,
    PersistenceProviderTimeout,
    PersistenceProviderUnavailable,
)
from packages.domain.conversation import ConversationMessageRole, ConversationStatus, MessageStatus


ClientBuilder = Callable[[str], Any]
_CONVERSATION_COLUMNS = "id,owner_id,title,status,created_at,updated_at,expires_at,metadata"
_MESSAGE_COLUMNS = "id,conversation_id,owner_id,role,content,status,input_tokens,output_tokens,created_at,metadata"


def _provider_error(exc: Exception, *, message: str) -> Exception:
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)) or "timeout" in type(exc).__name__.lower():
        return PersistenceProviderTimeout("The persistence backend timed out.")
    status = getattr(exc, "status_code", getattr(exc, "code", None))
    if str(status) in {"401", "403"}:
        return ConversationOwnershipDenied()
    return PersistenceProviderUnavailable(message)


def _response_data(response: Any) -> Any:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    return data


def _one_row(response: Any) -> Mapping[str, Any] | None:
    data = _response_data(response)
    if isinstance(data, list):
        data = data[0] if data else None
    if data is None:
        return None
    if not isinstance(data, Mapping):
        raise PersistenceProviderUnavailable("The persistence backend returned an invalid row.")
    return data


def _many_rows(response: Any) -> list[Mapping[str, Any]]:
    data = _response_data(response)
    if data is None:
        return []
    if not isinstance(data, list) or any(not isinstance(row, Mapping) for row in data):
        raise PersistenceProviderUnavailable("The persistence backend returned invalid rows.")
    return list(data)


def _build_supabase_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise PersistenceProviderUnavailable("Supabase persistence is not configured.")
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


def _conversation_from_row(row: Mapping[str, Any], owner: ConversationOwner) -> ConversationRecord:
    try:
        return ConversationRecord(
            id=UUID(str(row["id"])),
            owner=owner,
            title=row.get("title"),
            status=ConversationStatus(str(row["status"])),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            expires_at=row.get("expires_at"),
            metadata=dict(row.get("metadata") or {}),
        )
    except Exception:
        raise PersistenceProviderUnavailable("The persistence backend returned an invalid conversation.") from None


def _message_from_row(row: Mapping[str, Any], owner: ConversationOwner) -> MessageRecord:
    try:
        input_tokens = row.get("input_tokens")
        output_tokens = row.get("output_tokens")
        usage = None
        if input_tokens is not None and output_tokens is not None:
            from packages.domain.llm import LLMUsage

            usage = LLMUsage(
                prompt_tokens=input_tokens,
                completion_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
            )
        return MessageRecord(
            id=UUID(str(row["id"])),
            conversation_id=UUID(str(row["conversation_id"])),
            owner=owner,
            role=ConversationMessageRole(str(row["role"])),
            content=str(row["content"]),
            status=MessageStatus(str(row["status"])),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            usage=usage,
            created_at=row["created_at"],
            metadata=dict(row.get("metadata") or {}),
        )
    except Exception:
        raise PersistenceProviderUnavailable("The persistence backend returned an invalid message.") from None


class SupabaseConversationRepository(ConversationRepository):
    """RLS-bound conversation repository using only the caller's access token."""

    def __init__(self, settings: Any, *, client_builder: ClientBuilder | None = None) -> None:
        self._settings = settings
        self._client_builder = client_builder or (lambda token: _build_supabase_client(settings, token))

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise PersistenceProviderUnavailable("A caller access token is required for persistence.")
        try:
            return self._client_builder(access_token)
        except (PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The persistence backend is unavailable.") from None

    def create(
        self,
        owner: ConversationOwner,
        *,
        title: str | None = None,
        expires_at: datetime | None = None,
        metadata: dict[str, object] | None = None,
        access_token: str | None = None,
    ) -> ConversationRecord:
        client = self._client(access_token)
        payload = {
            "owner_id": str(owner.principal_id),
            "title": title,
            "status": ConversationStatus.ACTIVE.value,
            "expires_at": expires_at.isoformat() if expires_at else None,
            "metadata": metadata or {},
        }
        try:
            row = _one_row(
                client.table("conversations")
                .insert(payload)
                .select(_CONVERSATION_COLUMNS)
                .single()
                .execute()
            )
            if row is None:
                raise PersistenceProviderUnavailable("The persistence backend returned no conversation.")
            return _conversation_from_row(row, owner)
        except (PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The conversation could not be persisted.") from None

    def get(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> ConversationRecord | None:
        client = self._client(access_token)
        try:
            row = _one_row(
                client.table("conversations")
                .select(_CONVERSATION_COLUMNS)
                .eq("id", str(conversation_id))
                .eq("owner_id", str(owner.principal_id))
                .maybe_single()
                .execute()
            )
            return _conversation_from_row(row, owner) if row else None
        except (PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The conversation could not be read.") from None

    def list_owned(
        self,
        owner: ConversationOwner,
        *,
        limit: int,
        access_token: str | None = None,
    ) -> list[ConversationRecord]:
        client = self._client(access_token)
        try:
            response = (
                client.table("conversations")
                .select(_CONVERSATION_COLUMNS)
                .eq("owner_id", str(owner.principal_id))
                .order("updated_at", desc=True)
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            now = datetime.now().astimezone()
            conversations = [_conversation_from_row(row, owner) for row in _many_rows(response)]
            return [
                conversation
                for conversation in conversations
                if conversation.expires_at is None or conversation.expires_at > now
            ]
        except (PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The conversation list could not be read.") from None

    def update_title(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        title: str,
        access_token: str | None = None,
    ) -> ConversationRecord:
        client = self._client(access_token)
        try:
            row = _one_row(
                client.table("conversations")
                .update({"title": title})
                .eq("id", str(conversation_id))
                .eq("owner_id", str(owner.principal_id))
                .select(_CONVERSATION_COLUMNS)
                .single()
                .execute()
            )
            if row is None:
                raise ConversationNotFound()
            return _conversation_from_row(row, owner)
        except (ConversationNotFound, PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The conversation could not be renamed.") from None

    def delete(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> None:
        client = self._client(access_token)
        try:
            response = (
                client.table("conversations")
                .delete()
                .eq("id", str(conversation_id))
                .eq("owner_id", str(owner.principal_id))
                .select("id")
                .execute()
            )
            if not _many_rows(response):
                raise ConversationNotFound()
        except (ConversationNotFound, PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The conversation could not be deleted.") from None


class SupabaseMessageRepository(MessageRepository):
    """RLS-bound message repository scoped to the caller and parent conversation."""

    def __init__(self, settings: Any, *, client_builder: ClientBuilder | None = None) -> None:
        self._settings = settings
        self._client_builder = client_builder or (lambda token: _build_supabase_client(settings, token))

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise PersistenceProviderUnavailable("A caller access token is required for persistence.")
        try:
            return self._client_builder(access_token)
        except (PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The persistence backend is unavailable.") from None

    def create(self, message: MessageRecord, *, access_token: str | None = None) -> MessageRecord:
        client = self._client(access_token)
        payload = {
            "conversation_id": str(message.conversation_id),
            "owner_id": str(message.owner.principal_id),
            "role": message.role.value,
            "content": message.content,
            "status": message.status.value,
            "input_tokens": message.input_tokens,
            "output_tokens": message.output_tokens,
            "metadata": message.metadata,
        }
        try:
            row = _one_row(
                client.table("messages")
                .insert(payload)
                .select(_MESSAGE_COLUMNS)
                .single()
                .execute()
            )
            if row is None:
                raise MessagePersistenceFailed()
            return _message_from_row(row, message.owner)
        except (PersistenceProviderTimeout, PersistenceProviderUnavailable, MessagePersistenceFailed):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The message could not be persisted.") from None

    def list_for_conversation(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> list[MessageRecord]:
        client = self._client(access_token)
        try:
            response = (
                client.table("messages")
                .select(_MESSAGE_COLUMNS)
                .eq("conversation_id", str(conversation_id))
                .eq("owner_id", str(owner.principal_id))
                .order("created_at", desc=False)
                .execute()
            )
            return [_message_from_row(row, owner) for row in _many_rows(response)]
        except (PersistenceProviderTimeout, PersistenceProviderUnavailable):
            raise
        except Exception as exc:
            raise _provider_error(exc, message="The conversation history could not be read.") from None

    def delete_for_conversation(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> None:
        # public.messages is deleted by the conversations foreign-key cascade.
        # Deliberately avoid a second client-side delete that could diverge from RLS.
        return None


def create_conversation_repositories(settings: Any) -> tuple[ConversationRepository, MessageRepository]:
    backend = getattr(getattr(settings, "persistence_backend", "memory"), "value", settings.persistence_backend)
    if backend == "memory":
        return InMemoryConversationRepository(), InMemoryMessageRepository()
    if backend == "supabase":
        return SupabaseConversationRepository(settings), SupabaseMessageRepository(settings)
    raise ValueError("Unsupported persistence backend.")
