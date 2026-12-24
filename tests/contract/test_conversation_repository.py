from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from apps.api.app.config import AuthBackend, Environment, PersistenceBackend, Settings
from packages.db.conversation_repository import (
    SupabaseConversationRepository,
    SupabaseMessageRepository,
    create_conversation_repositories,
)
from packages.domain.conversation import (
    ConversationMessageRole,
    ConversationOwner,
    InMemoryConversationRepository,
    MessagePersistenceFailed,
    MessageRecord,
    MessageStatus,
    PersistenceProviderTimeout,
)


OWNER = UUID("77777777-7777-4777-8777-777777777777")
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.SUPABASE,
        persistence_backend=PersistenceBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )


def owner() -> ConversationOwner:
    return ConversationOwner(principal_type="authenticated", principal_id=OWNER)


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, table: str, rows: list[dict], *, failure: Exception | None = None) -> None:
        self.table_name = table
        self.rows = rows
        self.failure = failure
        self.payload = None
        self.inserted = False
        self.updated = False
        self.filters: dict[str, str] = {}
        self.deleted = False
        self.many = table == "messages"

    def insert(self, payload):
        self.payload = payload
        self.inserted = True
        return self

    def delete(self):
        self.deleted = True
        return self

    def update(self, payload):
        self.payload = payload
        self.updated = True
        return self

    def select(self, columns: str):
        return self

    def eq(self, name: str, value: str):
        self.filters[name] = value
        return self

    def maybe_single(self):
        return self

    def single(self):
        return self

    def order(self, name: str, desc: bool = False):
        self.many = True
        return self

    def limit(self, value: int):
        return self

    def execute(self):
        if self.failure:
            raise self.failure
        if self.inserted and self.payload is not None:
            row = {
                **self.payload,
                "id": str(uuid4()),
                "created_at": NOW.isoformat(),
                "updated_at": NOW.isoformat(),
            }
            if self.table_name == "messages":
                row.pop("updated_at", None)
            self.rows.append(row)
            return FakeResponse(row)
        selected = [
            row
            for row in self.rows
            if all(str(row.get(name)) == value for name, value in self.filters.items())
        ]
        if self.updated:
            for row in selected:
                row.update(self.payload or {})
            return FakeResponse(selected[0] if selected else None)
        if self.deleted:
            for row in selected:
                self.rows.remove(row)
        if self.deleted:
            return FakeResponse(selected)
        return FakeResponse(selected if self.many else (selected[0] if selected else None))


class FakeClient:
    def __init__(self, tables: dict[str, list[dict]], tokens: list[str], failure=None) -> None:
        self.tables = tables
        self.tokens = tokens
        self.failure = failure

    def table(self, name: str):
        self.tokens.append(self.current_token)
        return FakeQuery(name, self.tables.setdefault(name, []), failure=self.failure)


def client_builder(tables, tokens, failure=None):
    def build(token: str):
        client = FakeClient(tables, tokens, failure)
        client.current_token = token
        return client

    return build


def test_factory_selects_explicit_memory_or_supabase_without_fallback() -> None:
    memory = Settings(_env_file=None)
    conversation_repo, message_repo = create_conversation_repositories(memory)
    assert conversation_repo.__class__.__name__ == "InMemoryConversationRepository"
    assert message_repo.__class__.__name__ == "InMemoryMessageRepository"

    supabase = settings()
    conversation_repo, message_repo = create_conversation_repositories(supabase)
    assert isinstance(conversation_repo, SupabaseConversationRepository)
    assert isinstance(message_repo, SupabaseMessageRepository)


def test_supabase_persistence_uses_only_caller_token_and_returns_safe_rows() -> None:
    tables: dict[str, list[dict]] = {"conversations": [], "messages": []}
    tokens: list[str] = []
    builder = client_builder(tables, tokens)
    conversation_repo = SupabaseConversationRepository(settings(), client_builder=builder)
    message_repo = SupabaseMessageRepository(settings(), client_builder=builder)

    conversation = conversation_repo.create(owner(), access_token="caller-access-token")
    message = message_repo.create(
        MessageRecord(
            id=uuid4(),
            conversation_id=conversation.id,
            owner=owner(),
            role=ConversationMessageRole.USER,
            content="hello",
            status=MessageStatus.COMPLETED,
            created_at=NOW,
        ),
        access_token="caller-access-token",
    )
    loaded = conversation_repo.get(conversation.id, owner=owner(), access_token="caller-access-token")
    history = message_repo.list_for_conversation(
        conversation.id,
        owner=owner(),
        access_token="caller-access-token",
    )

    assert loaded is not None
    assert history[0].id == message.id
    assert tokens == ["caller-access-token"] * 4
    assert "caller-access-token" not in loaded.model_dump_json()
    assert "owner_id" not in message.model_dump_json()


def test_supabase_repository_maps_timeout_without_provider_details() -> None:
    repository = SupabaseConversationRepository(
        settings(),
        client_builder=lambda token: (_ for _ in ()).throw(TimeoutError("private token detail")),
    )

    with pytest.raises(PersistenceProviderTimeout) as error:
        repository.get(uuid4(), owner=owner(), access_token="caller-access-token")
    assert "private token detail" not in str(error.value)


def test_supabase_delete_is_caller_scoped_and_uses_database_cascade() -> None:
    tables: dict[str, list[dict]] = {
        "conversations": [{
            "id": str(uuid4()), "owner_id": str(OWNER), "title": "temporary",
            "status": "active", "created_at": NOW.isoformat(), "updated_at": NOW.isoformat(),
            "expires_at": None, "metadata": {},
        }],
        "messages": [{"id": str(uuid4()), "conversation_id": "unused", "owner_id": str(OWNER)}],
    }
    tokens: list[str] = []
    repository = SupabaseConversationRepository(
        settings(), client_builder=client_builder(tables, tokens)
    )
    conversation_id = UUID(tables["conversations"][0]["id"])

    repository.delete(conversation_id, owner=owner(), access_token="caller-access-token")

    assert tables["conversations"] == []
    assert tokens == ["caller-access-token"]


def test_supabase_list_owned_is_bounded_and_caller_scoped() -> None:
    conversation_id = str(uuid4())
    tables: dict[str, list[dict]] = {
        "conversations": [{
            "id": conversation_id, "owner_id": str(OWNER), "title": "hidden",
            "status": "active", "created_at": NOW.isoformat(), "updated_at": NOW.isoformat(),
            "expires_at": None, "metadata": {"private": "value"},
        }],
    }
    tokens: list[str] = []
    repository = SupabaseConversationRepository(
        settings(), client_builder=client_builder(tables, tokens)
    )

    listed = repository.list_owned(owner(), limit=1, access_token="caller-access-token")

    assert [str(item.id) for item in listed] == [conversation_id]
    assert tokens == ["caller-access-token"]
    assert "owner_id" not in listed[0].model_dump_json()
    assert "private" in listed[0].model_dump_json()


def test_memory_list_owned_omits_expired_conversations() -> None:
    repository = InMemoryConversationRepository()
    expired = repository.create(owner(), expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    active = repository.create(owner())

    listed = repository.list_owned(owner(), limit=50)

    assert expired.id not in {item.id for item in listed}
    assert active.id in {item.id for item in listed}


def test_supabase_update_title_is_caller_scoped() -> None:
    conversation_id = str(uuid4())
    tables: dict[str, list[dict]] = {
        "conversations": [{
            "id": conversation_id, "owner_id": str(OWNER), "title": "automatic",
            "status": "active", "created_at": NOW.isoformat(), "updated_at": NOW.isoformat(),
            "expires_at": None, "metadata": {},
        }],
    }
    tokens: list[str] = []
    repository = SupabaseConversationRepository(settings(), client_builder=client_builder(tables, tokens))

    renamed = repository.update_title(
        UUID(conversation_id), owner=owner(), title="custom", access_token="caller-access-token"
    )

    assert renamed.title == "custom"
    assert tokens == ["caller-access-token"]
    assert "owner_id" not in renamed.model_dump_json()


def test_supabase_message_failure_is_safe_and_requires_caller_token() -> None:
    repository = SupabaseMessageRepository(settings(), client_builder=lambda token: (_ for _ in ()).throw(RuntimeError("private db detail")))
    with pytest.raises(Exception) as error:
        repository.create(
            MessageRecord(
                id=uuid4(), conversation_id=uuid4(), owner=owner(),
                role=ConversationMessageRole.USER, content="hello",
                status=MessageStatus.COMPLETED, created_at=NOW,
            ),
            access_token="caller-access-token",
        )
    assert "private db detail" not in str(error.value)
    with pytest.raises(Exception):
        repository.create(
            MessageRecord(
                id=uuid4(), conversation_id=uuid4(), owner=owner(),
                role=ConversationMessageRole.USER, content="hello",
                status=MessageStatus.COMPLETED, created_at=NOW,
            )
        )
